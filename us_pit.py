"""US filing-date research pilot, with no present-day score or constituent selection.

Source: SEC companyfacts, original 10-K accession records; prices are a vendor
historical series. This is a fixed historical cohort research pilot, not a
survivorship-free full-exchange simulation and not exact daily EV.
"""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from ranking import scale, evaluate
from quality_engine import DEFAULT_WEIGHTS

SCORE_MIN=80
QUALITY_MIN=60
DISCOUNT_MIN=10
CAP_MIN_USD=50_000_000  # explicit US research cap floor, not a historical FX conversion
FEE_BPS=15
START=pd.Timestamp("2016-12-27")
END=pd.Timestamp("2026-12-24")
HORIZONS=(252,504)
COHORT_FILED=pd.Timestamp("2016-12-15")
COHORT_SOURCE="https://www.sec.gov/Archives/edgar/data/1041130/000119312516794541/d285550dn30d.htm"
# 2016-10-31 holdings of the DIA annual report, published 2016-12-15.
COHORT="MMM AXP AAPL BA CAT CVX CSCO KO DD XOM GE GS HD INTC IBM JNJ JPM MCD MRK MSFT NKE PFE PG TRV UTX UNH VZ V WMT DIS".split()
# Predetermined scope exclusions, not based on returns. UNH/V are conservatively
# treated separately; historical issuer continuity for the latter group not verified.
FINANCE=set("AXP GS JPM TRV UNH V".split())
IDENTITY=set("DD UTX GE DIS XOM".split())
CIKS=dict(MMM=66740,AAPL=320193,BA=12927,CAT=18230,CVX=93410,CSCO=858877,KO=21344,
          HD=354950,INTC=50863,IBM=51143,JNJ=200406,MCD=63908,MRK=310158,MSFT=789019,
          NKE=320187,PFE=78003,PG=80424,VZ=732712,WMT=104169)
REVENUE=("RevenueFromContractWithCustomerExcludingAssessedTax","Revenues","SalesRevenueNet",
         "RevenueFromContractWithCustomerIncludingAssessedTax","SalesRevenueGoodsNet")
NET=("NetIncomeLoss","ProfitLoss","NetIncomeLossAvailableToCommonStockholdersBasic")
EQUITY=("StockholdersEquity","StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest")
OP=("OperatingIncomeLoss",)
CASH=("CashAndCashEquivalentsAtCarryingValue","Cash")
TOTAL_DEBT=("DebtLongtermAndShorttermCombinedAmount","DebtAndCapitalLeaseObligations")
DEBT_PAIRS=(
    (("DebtCurrent",),("LongTermDebtAndFinanceLeaseObligationsNoncurrent","LongTermDebtAndCapitalLeaseObligationsNoncurrent","LongTermDebtNoncurrent")),
    (("LongTermDebtAndFinanceLeaseObligationsCurrent","LongTermDebtAndCapitalLeaseObligationsCurrent","LongTermDebtCurrent"),
     ("LongTermDebtAndFinanceLeaseObligationsNoncurrent","LongTermDebtAndCapitalLeaseObligationsNoncurrent","LongTermDebtNoncurrent")),
)
SHORT=("ShortTermBorrowings","ShortTermDebtCurrent","CommercialPaper")
LONG_TOTAL=("LongTermDebtAndFinanceLeaseObligations","LongTermDebtAndCapitalLeaseObligations","LongTermDebt")


def _annual(x):
    if "start" not in x:return False
    return 300<=(pd.Timestamp(x["end"])-pd.Timestamp(x["start"])).days<=400


def filing_records(payload):
    """Only same-accession numbers, never use later restatements before filing."""
    facts=payload["facts"]
    gaap=facts.get("us-gaap",{})
    dei=facts.get("dei",{})
    def units(tag,unit="USD",namespace=gaap):
        return namespace.get(tag,{}).get("units",{}).get(unit,[])
    # Index 10-K accession records for fields we actually use.
    tags=set(REVENUE+NET+EQUITY+OP+CASH+TOTAL_DEBT+SHORT+LONG_TOTAL+("Liabilities","Assets",
              "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest","MinorityInterest","PreferredStockValue"))
    for a,b in DEBT_PAIRS:tags.update(a+b)
    rows={}
    for tag in sorted(tags):
        for x in units(tag):
            if x.get("form")=="10-K" and x.get("accn") and x.get("filed") and x.get("end"):
                rows.setdefault(x["accn"],{}).setdefault(tag,[]).append(x)
    sharemap={}
    for namespace,tag in [(dei,"EntityCommonStockSharesOutstanding"),(gaap,"CommonStockSharesOutstanding")]:
        for x in units(tag,"shares",namespace):
            if x.get("form")=="10-K" and x.get("accn") and x.get("end"):
                sharemap.setdefault(x["accn"],[]).append((0 if namespace is dei else 1,x))
    output=[]
    for accn,g in rows.items():
        annual_op=[x for x in g.get(OP[0],[]) if _annual(x)]
        if not annual_op:continue
        end=max(x["end"] for x in annual_op)
        date=max(x["filed"] for x in annual_op if x["end"]==end)
        if not "2014-01-01"<=date<=END.strftime("%Y-%m-%d") or end>date:continue
        def get(tags,end_=end,annual=False):
            for tag in tags:
                selected=[x for x in g.get(tag,[]) if x["end"]==end_ and (_annual(x) if annual else "start" not in x)]
                vals={float(x["val"]) for x in selected}
                if len(vals)==1:return vals.pop()
                if len(vals)>1:return np.nan
            return np.nan
        prior_ends=sorted({x["end"] for tag in REVENUE for x in g.get(tag,[]) if _annual(x)
                           and 300<=(pd.Timestamp(end)-pd.Timestamp(x["end"])).days<=430},reverse=True)
        prev=prior_ends[0] if prior_ends else None
        rev=get(REVENUE,annual=True); net=get(NET,annual=True); op=get(OP,annual=True)
        equity=get(EQUITY); liabilities=get(("Liabilities",))
        if not np.isfinite(liabilities):
            assets=get(("Assets",)); total_equity=get(("StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",))
            if np.isfinite(assets) and np.isfinite(total_equity):liabilities=assets-total_equity
        cash=get(CASH); debt=get(TOTAL_DEBT); debt_basis="combined"
        if not np.isfinite(debt):
            debt_basis="disclosed_components"
            for current,noncurrent in DEBT_PAIRS:
                a,b=get(current),get(noncurrent)
                if np.isfinite(a) and np.isfinite(b):
                    debt=a+b
                    # DebtCurrent already includes disclosed short-term debt.
                    if current!=("DebtCurrent",):
                        extra=get(SHORT)
                        if np.isfinite(extra):debt+=extra
                    break
            if not np.isfinite(debt):
                long=get(LONG_TOTAL); short=get(SHORT)
                if np.isfinite(long):
                    debt_basis="long_term_plus_disclosed_short"
                    debt=long+(short if np.isfinite(short) else 0)
        ships=[(priority,x["end"],float(x["val"])) for priority,x in sharemap.get(accn,[])
               if x["end"]<=date and (pd.Timestamp(date)-pd.Timestamp(x["end"])).days<=180 and float(x["val"])>0]
        shares=share_date=None
        if ships:
            priority=min(p for p,_,_ in ships)
            share_date=max(dt for p,dt,_ in ships if p==priority)
            vals={val for p,dt,val in ships if p==priority and dt==share_date}
            if len(vals)==1:shares=vals.pop()
        # Prefer original numbers from that accession. Do not replace missing inputs
        # with data from later files or assume missing interest-bearing debt is zero.
        prior_rev=get(REVENUE,prev,True) if prev else np.nan
        prior_net=get(NET,prev,True) if prev else np.nan
        minority=get(("MinorityInterest",)); preferred=get(("PreferredStockValue",))
        output.append(dict(accession=accn,filed=date,fiscal_end=end,share_date=share_date,shares=shares,
                           revenue=rev,operating=op,profit=net,equity=equity,liabilities=liabilities,
                           cash=cash,debt=debt,debt_basis=debt_basis,prior_rev=prior_rev,prior_net=prior_net,
                           minority=minority,preferred=preferred))
    return pd.DataFrame(output).sort_values(["filed","fiscal_end","accession"]).reset_index(drop=True) if output else pd.DataFrame()


def validate_prices(p):
    cols=["Open","High","Low","Close","Adj Close","Stock Splits"]
    if not set(cols).issubset(p.columns):raise ValueError("Missing price/action columns")
    p=p[cols].copy().sort_index()
    p.index=pd.DatetimeIndex(p.index).tz_localize(None).normalize()
    if p.index.has_duplicates or p.empty:raise ValueError("Duplicate or missing price dates")
    p=p.apply(pd.to_numeric,errors="coerce")
    valid=np.isfinite(p[cols]).all(axis=1)&p[cols[:5]].gt(0).all(axis=1)&p["Stock Splits"].ge(0)
    return p[valid]


def score_at(filings,prices,day):
    """Use previous-day-or-earlier filing dates to avoid ambiguity in release time."""
    avail=filings[filings.filed.lt(day.strftime("%Y-%m-%d"))] if not filings.empty else filings
    if avail.empty:return None,"filing_missing"
    latest=avail[avail.fiscal_end.eq(avail.fiscal_end.max())].iloc[-1]
    if (day-pd.Timestamp(latest.fiscal_end)).days>550:return None,"filing_stale"
    fields=["shares","revenue","operating","profit","equity","liabilities","cash","debt","prior_rev","prior_net"]
    try:vals=np.array([float(latest[k]) for k in fields])
    except (ValueError,TypeError):return None,"financial_missing"
    if not np.isfinite(vals).all() or not latest.share_date:return None,"financial_missing"
    if min(latest.shares,latest.revenue,latest.operating,latest.profit,latest.equity,latest.prior_rev,latest.prior_net)<=0:
        return None,"financial_fail"
    if min(latest.liabilities,latest.debt,latest.cash)<0:return None,"financial_fail"
    # Vendor historical Close is split-adjusted; express previously disclosed
    # shares in the same units via split ratios. Future splits here only undo
    # vendor unit normalization, not an economic variable or trading signal.
    splits=prices.loc[prices.index>pd.Timestamp(latest.share_date),"Stock Splits"]
    ratio=float(splits[splits.gt(0)].prod())
    if not np.isfinite(ratio) or ratio<=0 or day not in prices.index:return None,"price_missing"
    cap=float(prices.at[day,"Close"])*float(latest.shares)*ratio
    roe=100*latest.profit/latest.equity
    debt_ratio=latest.liabilities/latest.equity
    if cap<CAP_MIN_USD or roe<5 or not 0<=debt_ratio<=2:return None,"financial_fail"
    # Standard approximate enterprise value uses reported cash and debt;
    # add disclosed preferred/minority balances where available.
    ev=cap+latest.debt-latest.cash
    for k in ("minority","preferred"):
        if pd.notna(latest[k]) and latest[k]>0:ev+=latest[k]
    if ev<=0:return None,"financial_fail"
    sg=100*(latest.revenue/latest.prior_rev-1); pg=100*(latest.profit/latest.prior_net-1)
    frame=pd.DataFrame([dict(reason="ok",multiple=ev/latest.operating,
              profitability=(scale(roe,0,20)+scale(latest.operating/latest.revenue,0,.25))/2,
              growth=(scale(sg,-10,15)+scale(pg,-10,20))/2,
              strength=scale(debt_ratio,2,0),stability=scale(abs(pg),100,0))])
    r=evaluate(frame,DEFAULT_WEIGHTS,10).iloc[0]
    values=dict(score=float(r.score),quality=float(r.quality),discount=float(r.discount),
                cap_usd=cap,roe_pct=roe,debt_pct=100*debt_ratio,filing_date=latest.filed,
                fiscal_end=latest.fiscal_end,accession=latest.accession,shares_date=latest.share_date)
    return values,"ok"


def study_symbol(ticker,filings,prices,calendar):
    """Monthly decisions; next open, two non-overlapping fixed holding horizons."""
    calendar=pd.DatetimeIndex(calendar)
    decisions=pd.Series(calendar,index=calendar).groupby(calendar.to_period("M")).last()
    # Last sample month deliberately not regarded as complete.
    decisions=pd.DatetimeIndex(decisions[decisions.index<END.to_period("M")])
    decisions=decisions[(decisions>=START)&(decisions<=END)]
    rows=[]; checks=[]
    for day in decisions:
        s,reason=score_at(filings,prices,day)
        checks.append(dict(ticker=ticker,decision=day.date().isoformat(),status=reason,**(s or {})))
    for hold in HORIZONS:
        next_allowed=-1
        for d in checks:
            if d["status"]!="ok" or d["score"]<SCORE_MIN or d["quality"]<QUALITY_MIN or d["discount"]<DISCOUNT_MIN:continue
            signal=pd.Timestamp(d["decision"]); i=calendar.get_loc(signal)+1
            if i<next_allowed or i>=len(calendar):continue
            j=i+hold
            if calendar[i] not in prices.index:continue
            next_allowed=j+1
            if j>=len(calendar):continue  # open trade, not a completed return
            entry,exit=calendar[i],calendar[j]
            if exit not in prices.index:continue
            # Split/dividend-normalized execution price, costs each side.
            adj=lambda dt:float(prices.at[dt,"Open"])*float(prices.at[dt,"Adj Close"])/float(prices.at[dt,"Close"])
            ret=100*(adj(exit)/adj(entry)*(1-FEE_BPS/10000)**2-1)
            rows.append(dict(ticker=ticker,days=hold,decision=d["decision"],
                             entry=entry.date().isoformat(),exit=exit.date().isoformat(),return_pct=ret,
                             score=d["score"],quality=d["quality"],discount=d["discount"],
                             filing_date=d["filing_date"],fiscal_end=d["fiscal_end"],accession=d["accession"]))
    return pd.DataFrame(rows),pd.DataFrame(checks)


def dow_manifest():
    return pd.DataFrame([dict(name=ticker,ticker=ticker,cik=CIKS.get(ticker),
                status="finance_separate" if ticker in FINANCE else
                "identity_unverified" if ticker in IDENTITY else "ready") for ticker in COHORT])


def run_pilot(cache,manifest=None):
    """Run a predeclared historical constituent sample; never replace missing names."""
    cache=Path(cache)
    universe=dow_manifest() if manifest is None else manifest.copy()
    ready=universe[universe.status.eq("ready")]
    if ready.ticker.isna().any() or ready.ticker.duplicated().any():
        raise ValueError("Ambiguous price identifiers")
    pmap={}
    for ticker in ready.ticker:
        p=cache/f"{ticker}.csv"
        if p.exists():
            try:pmap[ticker]=validate_prices(pd.read_csv(p,index_col=0,parse_dates=True))
            except (ValueError,TypeError):pass
    if not pmap:raise ValueError("No verified price series")
    calendar=pd.DatetimeIndex(sorted(set().union(*(set(x.index) for x in pmap.values()))))
    calendar=calendar[(calendar>=START)&(calendar<=END)]
    if len(calendar)<2400:raise ValueError("Insufficient historical sessions")
    trades=[];checks=[];coverage=[]
    for row in universe.itertuples(index=False):
        ticker=row.ticker
        status=row.status
        valid_months=failed_months=missing_months=eligible_months=0
        if status=="ready":
            if ticker not in pmap or not (cache/f"{ticker}.json").exists():status="source_missing"
            else:
                payload=json.loads((cache/f"{ticker}.json").read_text())
                if int(payload["cik"])!=int(row.cik):raise ValueError("Wrong issuer identity")
                f=filing_records(payload); p=pmap[ticker]
                if f.empty:status="filings_missing"
                elif len(p.index.intersection(calendar))<len(calendar)*.97:status="price_coverage_missing"
                else:
                    a,b=study_symbol(ticker,f,p,calendar)
                    if len(b):
                        checks.append(b)
                        valid_months=int(b.status.eq("ok").sum())
                        failed_months=int(b.status.eq("financial_fail").sum())
                        missing_months=len(b)-valid_months-failed_months
                        valid=b[b.status.eq("ok")]
                        if not valid.empty:
                            eligible_months=int((valid.score.ge(SCORE_MIN)&valid.quality.ge(QUALITY_MIN)&valid.discount.ge(DISCOUNT_MIN)).sum())
                    if len(a):trades.append(a)
                    status="processed" if valid_months else "financial_criteria_failed" if failed_months else "financial_data_missing"
        coverage.append(dict(name=row.name,ticker=ticker if pd.notna(ticker) else "",status=status,
                             valid_months=valid_months,failed_months=failed_months,missing_months=missing_months,
                             eligible_months=eligible_months))
    cols=["ticker","days","decision","entry","exit","return_pct","score","quality","discount","filing_date","fiscal_end","accession"]
    return (pd.concat(trades,ignore_index=True) if trades else pd.DataFrame(columns=cols),
            pd.concat(checks,ignore_index=True) if checks else pd.DataFrame(),
            pd.DataFrame(coverage))


def results_summary(trades,coverage):
    """Small publishable aggregate, no raw third-party price series."""
    rows=[]
    for hold in HORIZONS:
        g=trades[trades.days.eq(hold)]
        n=len(g); wins=int(g.return_pct.gt(0).sum())
        rows.append(dict(market="US",days=hold,score_min=SCORE_MIN,avg=g.return_pct.mean(),
                    trades=n,wins=wins,winrate=100*wins/n if n else np.nan,
                    trade_stocks=g.ticker.nunique(),processed=int(coverage.status.eq("processed").sum()),
                    eligible_months=int(coverage.eligible_months.sum()),
                    universe=len(coverage),asof=END.date().isoformat()))
    return pd.DataFrame(rows)
