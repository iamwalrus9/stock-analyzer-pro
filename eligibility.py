"""Hard financial screening; missing values never qualify as verified."""
import re
import numpy as np
import pandas as pd

MIN_CAP_KRW=50_000_000_000
SMALL_CAP_KRW=300_000_000_000
MIN_ROE=5.0
MAX_DEBT=2.0
KR_NON_EQUITY=r"(?:스팩|기업인수목적|관리종목|우선주|(?:\d)?우(?:[BC])?$|ETF)"
US_NON_EQUITY=r"\b(?:warrants?|rights?|units?|notes?|debentures?|bonds?|preferred|SPAC|blank check|acquisition corp(?:oration)?)\b"
FINANCE={"finance","financial services","financials","banking","insurance"}

def _numeric(d,key):
    return pd.to_numeric(d.get(key,pd.Series(np.nan,index=d.index)),errors="coerce").replace([np.inf,-np.inf],np.nan)

def assess_quality(d,usdkrw=None):
    """Pass only with known cap, ROE, annual operating profit, sector and (non-finance) debt."""
    s=d.get("sector",pd.Series("",index=d.index)).fillna("").astype(str).str.strip().str.casefold()
    finance=s.isin(FINANCE)
    sector_known=~s.isin(["","unknown","none","nan","n/a","-"])
    name=d.name.fillna("").astype(str)
    kr=d.market.eq("KR")
    instrument=(d.kind.isin(["fund","structured","preferred","warrant","right","etf"])
                | (kr & name.str.contains(KR_NON_EQUITY,regex=True,case=False))
                | (~kr & name.str.contains(US_NON_EQUITY,regex=True,case=False)))
    currency_ok=d.currency.eq(d.market.map({"KR":"KRW","US":"USD"}))
    cap=_numeric(d,"cap")
    cap_krw=cap.where(kr,cap*(usdkrw if usdkrw and np.isfinite(usdkrw) else np.nan)).where(currency_ok)
    roe=_numeric(d,"roe").where(currency_ok)
    op=_numeric(d,"operating").where(currency_ok)
    liabilities=_numeric(d,"liabilities").where(currency_ok)
    equity=_numeric(d,"equity").where(currency_ok)
    debt=liabilities/equity.where(equity>0)
    halted=d.get("halted",pd.Series(False,index=d.index)).fillna(False).astype(bool)
    missing=(cap_krw.isna()|roe.isna()|op.isna()|~sector_known|
             (~finance & (liabilities.isna()|equity.isna())))
    status=np.select(
        [instrument,halted,cap_krw.lt(MIN_CAP_KRW),roe.lt(MIN_ROE),op.le(0),
         (~finance & sector_known & (equity.le(0)|liabilities.lt(0)|debt.gt(MAX_DEBT))),
         missing,finance],
        ["instrument","halted","market_cap","roe","operating_loss","debt","missing","finance"],
        default="pass")
    return pd.DataFrame({"gate":status,"cap_krw":cap_krw,"roe_pct":roe,"debt_pct":debt*100},index=d.index)

def gate_frame(data):
    """Old saved snapshots lack the necessary raw financial data; preserve as unverified."""
    data=data.copy()
    if "gate" not in data:
        data["gate"]="missing"
    data["gate"]=data.gate.fillna("missing")
    # Never allow a recognized halted/non-equity listing to enter the candidate set.
    kr=data.market.eq("KR")
    other=(kr & data.name.str.contains(KR_NON_EQUITY,case=False,na=False)) | (~kr & data.name.str.contains(US_NON_EQUITY,case=False,na=False))
    data.loc[other|data.reason.eq("instrument"),"gate"]="instrument"
    data.loc[data.reason.eq("halted"),"gate"]="halted"
    data.loc[data.reason.eq("earnings")&data.gate.isin(["pass","missing"]),"gate"]="earnings"
    return data
