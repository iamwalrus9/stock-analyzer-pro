"""Fixed-rule risk experiments and market-separated equal-capital sleeve portfolios.

Every signal/exit is decided at completed close and filled next available stock open.
No leverage, interest, intraday stop fills, rebalancing, or historical fundamental claims.
"""
from pathlib import Path
import numpy as np
import pandas as pd

DESIGNS={
    "short":(("RSI30","RSI_MV","BB20"),(5,21),("HOLD","STOP5","STOP10","TRAIL10")),
    "mid":(("A","C"),(63,126,252),("HOLD","STOP15","STOP25","TRAIL20","MA200")),
    "long":(("A","C"),(252,504,756),("HOLD","STOP15","STOP25","TRAIL20","MA200")),
}
STOP={"STOP5":.05,"STOP10":.10,"STOP15":.15,"STOP25":.25}
TRAIL={"TRAIL10":.10,"TRAIL20":.20}
ALLOCATIONS=(100,70,50)

def risk_backtest(prices,signal,holding,fee_bps,rule="HOLD",ma_break=None):
    """Risk triggers on close; even a stop can gap past its threshold next open."""
    if rule not in ("HOLD","MA200",*STOP,*TRAIL) or holding<1 or not 0<=fee_bps<10000:
        raise ValueError("Invalid risk configuration")
    idx=prices.index
    flags=signal.reindex(idx).fillna(False).to_numpy(dtype=bool)
    if ma_break is None:
        c=prices.Close; ma=c.rolling(200).mean()
        ma_break=(c.shift(1)>=ma.shift(1))&(c<ma)
    breaks=ma_break.reindex(idx).fillna(False).to_numpy(dtype=bool)
    opens=prices.Open.to_numpy(float); closes=prices.Close.to_numpy(float)
    fee=fee_bps/10000.; cash=1.; units=0.; entry_price=peak=0.; entry_i=exit_at=0
    pending=False; risk_pending=False; curve=np.empty(len(idx)); exposure=np.zeros(len(idx),dtype=bool)
    trades=[]
    for i,(o,c) in enumerate(zip(opens,closes)):
        if units and (risk_pending or i>=exit_at):
            cash=units*o*(1-fee)
            trades.append((i-entry_i,o/entry_price*(1-fee)**2-1,bool(risk_pending and i<exit_at)))
            units=0.; risk_pending=False
        if not units and pending:
            entry_i=i; exit_at=i+holding; entry_price=peak=o
            units=cash*(1-fee)/o; cash=0.
        risk_pending=False
        if units:
            peak=max(peak,c)
            if rule in STOP: risk_pending=c<=entry_price*(1-STOP[rule])
            elif rule in TRAIL: risk_pending=c<=peak*(1-TRAIL[rule])
            elif rule=="MA200": risk_pending=bool(breaks[i])
        pending=bool(flags[i]) and not units
        exposure[i]=bool(units)
        curve[i]=units*c*(1-fee) if units else cash
    return pd.DataFrame(trades,columns=["days","return","risk_exit"]),pd.Series(curve,index=idx),pd.Series(exposure,index=idx),bool(units)

def metrics(curve):
    """Include initial capital in drawdown; no annualisation with fewer than 2 dates."""
    if len(curve)<2: return {"cagr":np.nan,"mdd":np.nan,"total":np.nan,"calmar":np.nan}
    years=max((curve.index[-1]-curve.index[0]).days/365.2425,1/365.2425)
    cagr=100*(curve.iloc[-1]**(1/years)-1)
    draw=100*(curve/curve.cummax().clip(lower=1)-1).min()
    return {"cagr":cagr,"mdd":draw,"total":100*(curve.iloc[-1]-1),"calmar":cagr/abs(draw) if draw<0 else np.nan}

def collect_prices(candidates,fetch=None,progress=None,now=None):
    """Use one shared price download per group, retry only missing symbols once."""
    from technical_scan import download_research,extract
    from research_lab import MARKET_PROXIES
    from markets import yahoo_symbol
    if fetch is None:fetch=download_research
    items=[(str(r.code),yahoo_symbol(r.code,r.symbol),r.market) for r in candidates.itertuples()]
    markets={m:MARKET_PROXIES[m] for m in candidates.market.unique() if m in MARKET_PROXIES}
    frames={}; proxies={}; reasons={}
    def get(group,loader,output):
        if not group:return
        try:raw=loader(tuple(x[1] for x in group))
        except Exception:
            for code,_,_ in group: reasons[code]="download"
            return
        for code,sym,m in group:
            try:
                if len(group)>1 and not isinstance(raw.columns,pd.MultiIndex):raise ValueError("no_price")
                output[code]=extract(raw,sym,m,now);reasons.pop(code,None)
            except ValueError as err:reasons[code]=str(err)
            except Exception:reasons[code]="calculation"
    get([(m,s,m) for m,s in markets.items()],fetch,proxies)
    for i in range(0,len(items),20):
        get(items[i:i+20],fetch,frames)
        if progress:progress(.35*min(1,(i+20)/max(1,len(items))),"price")
    retry=[x for x in items if x[0] not in frames and reasons.get(x[0]) in ("download","no_price","calculation")]
    fresh=download_research.__wrapped__ if fetch is download_research else fetch
    for i in range(0,len(retry),5):
        get(retry[i:i+5],fresh,frames)
        if progress:progress(.35+.15*min(1,(i+5)/max(1,len(retry))),"retry")
    return frames,proxies,reasons

def portfolio_research(candidates,frames,proxies,fee_bps=15,now=None,progress=None,designs=None):
    """Equal initial capital per eligible stock; independent sleeves, no rebalance.
    All comparisons use the same eligible stocks within a method/market/period.
    Returns are local-currency per market; no cross-market FX pooling.
    """
    from research_lab import lab_signals
    designs=designs or DESIGNS
    now=pd.Timestamp(now or pd.Timestamp.today()).normalize().tz_localize(None)
    start=now-pd.DateOffset(years=10); split=start+pd.DateOffset(years=6)
    periods=(("full",start,now),("early",start,split),("recent",split,now))
    prepared={}
    for row in candidates.itertuples():
        code=str(row.code);frame=frames.get(code)
        if frame is None:continue
        if len(frame.loc[(frame.index>=start)&(frame.index<now)])<2300:continue
        close=frame.Close;ma=close.rolling(200).mean()
        br=(close.shift(1)>=ma.shift(1))&(close<ma)
        sigs={}
        for tr in designs:
            if tr!="short" and len(frame.loc[frame.index<start])<560:continue
            family="short" if tr=="short" else "abc"
            if family not in sigs:sigs[family]=lab_signals(frame,tr,proxies.get(row.market))[0]
            sigs[tr]=sigs[family]
        prepared[code]=(row.market,frame,br,sigs)
    rows=[]
    groups=sorted(set(candidates.market))
    total=len(groups)*len(designs)*len(periods);done=0
    for market in groups:
        requested=int(candidates.market.eq(market).sum())
        for tr,(methods,horizons,rules) in designs.items():
            base=[(f,b,s[tr]) for m,f,b,s in prepared.values() if m==market and tr in s]
            for period,left,right in periods:
                done+=1
                if not base:
                    if progress:progress(.5+.5*done/max(1,total),"calc")
                    continue
                windows=[(f.loc[(f.index>=left)&(f.index<right)],b,s) for f,b,s in base]
                windows=[(f,b,s) for f,b,s in windows if len(f)>=2]
                if not windows:
                    if progress:progress(.5+.5*done/max(1,total),"calc")
                    continue
                calendar=windows[0][0].index
                for f,_,_ in windows[1:]:calendar=calendar.union(f.index)
                bench=proxies.get(market)
                bm={"cagr":np.nan,"mdd":np.nan,"total":np.nan}; bcurve=None
                if bench is not None:
                    bmframe=bench.loc[(bench.index>=left)&(bench.index<right)]
                    if len(bmframe)>=2:
                        calendar=calendar.union(bmframe.index)
                        bcurve=bmframe.Close/bmframe.Open.iloc[0]*(1-fee_bps/10000.)**2
                        bcurve=bcurve.reindex(calendar).ffill().fillna(1.)
                        bm=metrics(bcurve)
                for method in methods:
                    sleeves=[(f,b,s[method]) for f,b,s in windows if method in s]
                    if not sleeves:continue
                    passive=np.zeros(len(calendar))
                    for f,_,_ in sleeves:
                        buyhold=f.Close/f.Open.iloc[0]*(1-fee_bps/10000.)**2
                        passive+=buyhold.reindex(calendar).ffill().fillna(1.).to_numpy()
                    passive=pd.Series(passive/len(sleeves),index=calendar)
                    passive_metrics={a:metrics((1-a/100)+a/100*passive) for a in ALLOCATIONS}
                    for h in horizons:
                        for rule in rules:
                            wealth=np.zeros(len(calendar)); invested=np.zeros(len(calendar))
                            trades=[];active=0;opened=0;worst=0.
                            for f,b,s in sleeves:
                                ts,curve,exposure,open_pos=risk_backtest(f,s,h,fee_bps,rule,b)
                                eq=curve.reindex(calendar).ffill().fillna(1.).to_numpy()
                                exp=exposure.astype("boolean").reindex(calendar).ffill().fillna(False).to_numpy(dtype=bool)
                                wealth+=eq;invested+=eq*exp
                                if len(ts):trades.append(ts);active+=1
                                opened+=int(open_pos);worst=min(worst,metrics(curve)["mdd"])
                            curve=pd.Series(wealth/len(sleeves),index=calendar)
                            t=pd.concat(trades,ignore_index=True) if trades else pd.DataFrame(columns=["days","return","risk_exit"])
                            n=len(t);win=int(t["return"].gt(0).sum())
                            for allocation in ALLOCATIONS:
                                w=allocation/100.
                                m=metrics((1-w)+w*curve)
                                same_bm=metrics((1-w)+w*bcurve) if bcurve is not None else bm
                                same_stock=passive_metrics[allocation]
                                allocated_wealth=(1-w)*len(sleeves)+w*wealth
                                rows.append(dict(market=market,track=tr,period=period,strategy=method,days=h,rule=rule,
                                    allocation_pct=allocation,sleeves=len(sleeves),requested=requested,active=active,trades=n,winrate=100*win/n if n else np.nan,
                                    avg=100*t["return"].mean() if n else np.nan,median_trade=100*t["return"].median() if n else np.nan,
                                    avg_days=t.days.mean() if n else np.nan,risk_exits=int(t.risk_exit.sum()) if n else 0,
                                    exposure_pct=100*np.mean(np.divide(w*invested,allocated_wealth,out=np.zeros_like(wealth),where=allocated_wealth>0)),
                                    open_positions=opened,worst_stock_mdd=worst,benchmark_cagr=same_bm["cagr"],benchmark_mdd=same_bm["mdd"],
                                    benchmark_total=same_bm["total"],benchmark_full_cagr=bm["cagr"],excess_cagr=m["cagr"]-same_bm["cagr"],
                                    same_stock_cagr=same_stock["cagr"],same_stock_mdd=same_stock["mdd"],timing_excess_cagr=m["cagr"]-same_stock["cagr"],**m))
                if progress:progress(.5+.5*done/max(1,total),"calc")
    result=pd.DataFrame(rows)
    if not result.empty:
        keys=["market","track","period","strategy","days","allocation_pct"]
        ref=result[result.rule.eq("HOLD")][keys+["cagr","mdd"]].rename(columns={"cagr":"hold_cagr","mdd":"hold_mdd"})
        result=result.merge(ref,on=keys,how="left",validate="many_to_one")
        result["mdd_improvement"]=result.mdd-result.hold_mdd
        result["cagr_change"]=result.cagr-result.hold_cagr
    return result

def run_portfolio_lab(candidates,fee_bps,progress=None,fetch=None,now=None):
    frames,proxies,errors=collect_prices(candidates,fetch,progress,now)
    return portfolio_research(candidates,frames,proxies,fee_bps,now,progress),errors

def rule_label(t,rule):
    if rule=="HOLD":return t("기간 만료 (기준)","Time exit (baseline)","Hết thời hạn (gốc)")
    if rule=="MA200":return t("200일선 하향 이탈","MA200 downward cross","Cắt xuống MA200")
    if rule in STOP:return t("고정 손절","Fixed stop","Cắt lỗ cố định")+f" {STOP[rule]*100:.0f}%"
    if rule in TRAIL:return t("추적 손절","Trailing stop","Cắt lỗ theo đỉnh")+f" {TRAIL[rule]*100:.0f}%"
    return rule

def render_risk_lab(t,ranked,window_id):
    import streamlit as st
    from strategy_backtest import method_label,hold_label,track_label
    from display_units import table_unit
    with st.expander(t("포트폴리오 · 손실 위험 검증","Portfolio · downside risk lab","Danh mục · kiểm định rủi ro")):
        st.caption(t("후보별 최초 동일 자본, 독립 운용·현금 대기, 시장별 현지 통화. 매도는 완료 일봉 신호 후 다음 시가이며 손절가 체결을 보장하지 않습니다.",
                     "Equal initial capital per candidate, independent sleeves and idle cash, market-specific local currency. Exit next open after completed close; stop price is not guaranteed.",
                     "Vốn ban đầu bằng nhau, từng mã độc lập và tiền chờ, nội tệ từng thị trường. Thoát giá mở cửa sau nến hoàn tất, không bảo đảm giá cắt lỗ."))
        if not ranked.empty:
            sizes=sorted(set(min(len(ranked),x) for x in (20,50,len(ranked))))
            count=st.selectbox(t("새 검증 후보 수","New research candidate count","Số ứng viên kiểm định mới"),sizes,key="risk_n")
            fee=st.number_input(t("편도 거래비용 (bp)","Cost per side (bp)","Phí mỗi chiều (bp)"),0,300,15,key="risk_fee")
            signature=(tuple(ranked.head(count).code),window_id,fee)
            if st.button(t("위험관리 재검증","Run risk research","Kiểm định lại rủi ro"),key="risk_run"):
                bar=st.progress(0)
                result,errors=run_portfolio_lab(ranked.head(count),fee,progress=lambda f,p:bar.progress(f,text={"price":t("가격 조회","Prices","Tải giá"),"retry":t("누락 재시도","Retry","Thử lại"),"calc":t("포트폴리오 계산","Portfolio calculation","Tính danh mục")}[p]))
                bar.empty()
                result=result.assign(asof=pd.Timestamp.now().date().isoformat(),fee_bps=fee)
                st.session_state["_risk_live"]=(signature,result,errors)
        else:signature=None
        saved=st.session_state.get("_risk_live")
        if saved:
            prior,data,errors=saved
            if signature!=prior:st.warning(t("이전 실행 결과입니다.","Previous run results.","Kết quả lần chạy trước."))
            if errors:st.caption(t("가격 조회 단계 제외","Price retrieval exclusions","Loại trừ khi tải giá")+": "+str(len(errors)))
        else:
            p=Path(__file__).with_name("risk_snapshot.csv")
            if not p.is_file():return
            data=pd.read_csv(p)
            st.caption(t("저장된 고정 후보 검증 · 현재 검색 조건과 별개","Saved fixed-candidate research · independent of current filters","Kết quả ứng viên cố định đã lưu · độc lập bộ lọc hiện tại"))
        if data.empty:
            st.info(t("검증 가능한 가격이 부족합니다.","Not enough validated price history.","Thiếu lịch sử giá xác minh."));return
        st.caption(t("현재 후보군의 과거 가격 연구로 생존·선택 편향이 있으며 독립 검증이 아닙니다. 동일종목 단순보유와도 비교. 거래비용 외 세금·슬리피지·FX·충격 비용 미반영.",
                     "Historical prices of current candidates; selection/survivorship bias, not independent validation. Also compare passive ownership of identical stocks. No tax, slippage, FX or market impact beyond trading fee.",
                     "Giá quá khứ của ứng viên hiện tại; thiên lệch lựa chọn/sống sót, không kiểm định độc lập. Chưa gồm thuế, trượt giá, FX, tác động thị trường."))
        market=st.radio(t("시장","Market","Thị trường"),sorted(data.market.unique()),horizontal=True,key="risk_market")
        tr=st.radio(t("투자기간","Horizon","Kỳ đầu tư"),list(DESIGNS),index=2,format_func=lambda k:track_label(t,k),horizontal=True,key="risk_track")
        p=st.radio(t("검증 기간","Evaluation period","Kỳ kiểm định"),["full","recent","early"],format_func=lambda k:{"full":t("전체 10년","Full 10 years","10 năm"),"recent":t("최근 4년","Recent 4 years","4 năm gần đây"),"early":t("이전 6년","Earlier 6 years","6 năm trước")}[k],horizontal=True,key="risk_period")
        allocation=st.radio(t("최초 전략 자본 배정","Initial strategy capital allocation","Vốn phân bổ chiến lược ban đầu"),list(ALLOCATIONS),format_func=lambda n:f"{n}%",horizontal=True,key="risk_allocation")
        st.caption(t("미배정 자본은 무이자 현금으로 유지하며 재조정하지 않습니다. ETF도 같은 최초 배정 비율로 비교합니다.",
                     "Unallocated capital stays in zero-yield cash without rebalancing. ETF uses the same initial allocation.",
                     "Vốn không phân bổ giữ tiền mặt không lãi, không tái cân bằng. ETF dùng cùng tỷ lệ ban đầu."))
        d=data[(data.market==market)&(data.track==tr)&(data.period==p)&(data.allocation_pct==allocation)]
        if d.empty:st.info(t("해당 시장·기간 자료 없음","No data for this market/period","Không có dữ liệu kỳ/thị trường"));return
        method=st.selectbox(t("진입 전략","Entry strategy","Chiến lược vào"),list(d.strategy.unique()),format_func=lambda m:method_label(t,m),key="risk_entry_"+tr)
        d=d[d.strategy.eq(method)]
        hs=sorted(d.days.unique())
        h=st.select_slider(t("최대 보유기간","Maximum holding period","Thời gian giữ tối đa"),options=hs,value=hs[1] if len(hs)>1 else hs[0],format_func=lambda n:hold_label(t,n),key="risk_hold_"+tr)
        d=d[d.days.eq(h)].copy()
        first=d.iloc[0]
        st.caption(f"{first['asof']} · "+t("검증 종목","Eligible stocks","Mã đủ điều kiện")+f" {int(first.sleeves)}/{int(first.requested)} · {int(first.fee_bps)} bp · "+t("동일 배정 ETF CAGR","Equal allocation ETF CAGR","CAGR ETF cùng phân bổ")+f" {first.benchmark_cagr:.1f}% · MDD {first.benchmark_mdd:.1f}% · "+t("동일종목 단순보유 CAGR","Same-stock buy & hold CAGR","CAGR mua giữ cùng mã")+f" {first.same_stock_cagr:.1f}% · MDD {first.same_stock_mdd:.1f}%")
        d["rule"]=d.rule.map(lambda r:rule_label(t,r))
        fields={"rule":t("청산 규칙","Exit rule","Quy tắc thoát"),"cagr":t("포트 CAGR %","Portfolio CAGR %","CAGR danh mục %"),"excess_cagr":t("ETF 차이 %p","ETF excess pp","Vượt ETF đpt"),"timing_excess_cagr":t("동일종목 보유 차이 %p","Same-stock hold excess pp","Vượt mua giữ cùng mã đpt"),"mdd":"MDD %","mdd_improvement":t("낙폭 개선 %p","MDD improvement pp","Giảm sụt giảm đpt"),"cagr_change":t("수익 변화 %p","CAGR change pp","Đổi CAGR đpt"),"calmar":"Calmar","exposure_pct":t("투자 비중 %","Exposure %","Tỷ trọng đầu tư %"),"trades":t("완료 거래","Trades","Giao dịch"),"winrate":t("승률 %","Win %","Thắng %"),"avg_days":t("평균 보유일","Avg sessions","Phiên giữ TB"),"risk_exits":t("조기 청산","Risk exits","Thoát sớm")}
        table_unit(t,t("% · %p · 일 · 회","% · pp · sessions · count","% · đpt · phiên · lần"))
        st.dataframe(d[list(fields)].rename(columns=fields).round(2),hide_index=True,width="stretch")
        st.caption(t("낙폭 개선은 같은 진입·기간 기준 만기 청산 대비 MDD 차이. Calmar는 CAGR/최대낙폭. 완료 거래 승률과 전체 포트폴리오 성과는 다릅니다.",
                     "MDD improvement is vs time-only exit for identical entries/horizon. Calmar = CAGR/max drawdown. Trade win rate differs from portfolio returns.",
                     "Giảm sụt giảm so thoát đúng hạn cùng tín hiệu/kỳ giữ. Calmar = CAGR/sụt giảm tối đa. Tỷ lệ thắng giao dịch khác lợi nhuận danh mục."))
        st.download_button(t("위험 검증 전체 CSV","All risk research CSV","CSV toàn bộ kiểm định rủi ro"),data.to_csv(index=False).encode("utf-8-sig"),"risk_research.csv",key="risk_dl")

def render_stock_risk(t,prices,proxy,code,cost,track,period,holding,methods,experiments,calendar):
    """Reuse the already loaded prices, no additional vendor request."""
    import streamlit as st
    from strategy_backtest import method_label,short_signals,signals
    from research_lab import lab_signals
    from display_units import table_unit
    with st.expander(t("선택 종목 · 청산 규칙 비교","Selected stock · exit rule comparison","Mã đã chọn · so sánh quy tắc thoát")):
        method=st.selectbox(t("진입 전략","Entry method","Phương pháp vào"),list(methods),format_func=lambda k:method_label(t,k),key="stock_risk_method_"+track)
        signature=(code,cost,track,period,holding,method,experiments,str(calendar[0]),str(calendar[-1]))
        if st.button(t("청산 규칙 비교 계산","Compare exit rules","Tính so sánh quy tắc thoát"),key="stock_risk_run"):
            if experiments:sig,_=lab_signals(prices,track,proxy)
            else:sig=short_signals(prices) if track=="short" else signals(prices)
            close=prices.Close;ma=close.rolling(200).mean()
            br=(close.shift(1)>=ma.shift(1))&(close<ma)
            frame=prices.loc[calendar]
            rows=[]
            for rule in DESIGNS[track][2]:
                tr,curve,exposure,_=risk_backtest(frame,sig[method],holding,cost,rule,br)
                m=metrics(curve)
                rows.append(dict(rule=rule,trades=len(tr),winrate=100*tr["return"].gt(0).mean() if len(tr) else np.nan,
                                 avg=100*tr["return"].mean() if len(tr) else np.nan,risk_exits=int(tr.risk_exit.sum()),**m))
            d=pd.DataFrame(rows)
            d["mdd_improvement"]=d.mdd-d.iloc[0].mdd
            d["cagr_change"]=d.cagr-d.iloc[0].cagr
            st.session_state["_stock_risk_result"]=(signature,d)
        saved=st.session_state.get("_stock_risk_result")
        if not saved or saved[0]!=signature:return
        d=saved[1].copy()
        d.rule=d.rule.map(lambda k:rule_label(t,k))
        keys={"rule":t("청산 규칙","Exit rule","Quy tắc thoát"),"trades":t("거래","Trades","Giao dịch"),
              "winrate":t("승률 %","Win %","Thắng %"),"avg":t("평균 %","Mean %","TB %"),"cagr":"CAGR %","mdd":"MDD %",
              "mdd_improvement":t("낙폭 개선 %p","MDD improvement pp","Giảm sụt giảm đpt"),
              "cagr_change":t("CAGR 변화 %p","CAGR change pp","Đổi CAGR đpt"),"risk_exits":t("조기 청산","Risk exits","Thoát sớm")}
        table_unit(t,t("회 · % · %p","Count · % · pp","Lần · % · đpt"))
        st.dataframe(d[list(keys)].rename(columns=keys).round(2),hide_index=True,width="stretch")
        st.caption(t("손절 신호는 종가 기준, 다음 시가 체결입니다. 가격 급락 시 지정 손절폭보다 손실이 커질 수 있습니다.",
                     "Stop signals use close; fill at next open. Gaps can cause larger losses than the stated stop.",
                     "Tín hiệu cắt lỗ theo giá đóng cửa, khớp giá mở cửa sau. Khoảng trống giá có thể làm lỗ lớn hơn."))
