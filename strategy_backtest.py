"""Price-only A/B/C research. No point-in-time financial data is implied."""
from datetime import date, timedelta
import numpy as np
import pandas as pd
import streamlit as st
import yfinance as yf

HORIZONS=(21,63,126,252)
STRATEGIES=("A","B","C")

def stoch(frame, n, smooth):
    low=frame.Low.rolling(n).min()
    high=frame.High.rolling(n).max()
    k=(100*(frame.Close-low)/(high-low).replace(0,np.nan)).rolling(smooth).mean()
    signal=k.rolling(smooth).mean()
    cross=(k.shift(1)<=signal.shift(1)) & (k>signal)
    return k,cross

def oscillator(frame, lookback):
    result=pd.DataFrame(index=frame.index)
    for n,smooth in ((5,3),(10,5),(20,10)):
        result[str(n)],cross=stoch(frame,n,smooth)
        if n==5:
            result["cross"]=cross.rolling(lookback,min_periods=1).max().astype(bool)
    return result

def signals(prices):
    """Only published calendar-end weekly/monthly bars may be used at a daily close."""
    d=prices.sort_index()
    day=oscillator(d,5)
    frames=[day]
    for rule in ("W-FRI","ME"):
        bars=d.resample(rule).agg({"High":"max","Low":"min","Close":"last"}).dropna()
        # Resample labels are period end, so a partial period is never exposed early.
        frames.append(oscillator(bars,4).reindex(d.index,method="ffill"))
    day,week,month=frames
    limits=((30,35,40),(30,35,40),(40,45,50))
    counts=[sum(f[str(n)].le(limit).astype(int) for n,limit in zip((5,10,20),ls))
            for f,ls in zip(frames,limits)]
    complete=pd.concat([f[["5","10","20"]] for f in frames],axis=1).notna().all(axis=1)
    common=complete & (sum(counts)>=6) & (counts[1]>=2) & (counts[2]>=2)
    ma=d.Close.rolling(200).mean()
    rising=ma.gt(ma.shift(20))
    bullish=d.Close.gt(ma)&rising
    dc=day["cross"].eq(True)
    wc=week["cross"].eq(True)
    return pd.DataFrame({
        "A":common&dc&d.Close.le(ma*1.10),     # price near/below long moving average
        "B":common&dc&bullish,                # uptrend pullback
        "C":common&dc&wc&ma.ge(ma.shift(20)), # weekly + daily turns, long MA no longer falling
        "count":sum(counts),
        "week_count":counts[1],
        "month_count":counts[2],
    },index=d.index)

def backtest(prices, signal, holding, fee_bps):
    """Enter at next open, close after holding trading sessions or retain a marked open position."""
    if holding<1 or not 0<=fee_bps<10000:
        raise ValueError("Invalid holding period or cost")
    flag=signal.reindex(prices.index).fillna(False)
    cash=1.; units=0.; entry=None; entry_price=None; exit_at=None
    curve=[]; trades=[]; pending=False
    fee=fee_bps/10000.
    for i,(stamp,row) in enumerate(prices.iterrows()):
        o,c=float(row.Open),float(row.Close)
        if units and i>=exit_at:
            cash=units*o*(1-fee)
            trades.append({"entry":entry,"exit":stamp,"return":(o/entry_price)*(1-fee)**2-1})
            units=0.
        if not units and pending:
            entry=stamp; entry_price=o; units=cash*(1-fee)/o; cash=0.; exit_at=i+holding
        pending=bool(flag.iloc[i]) and not units
        # Liquidation-value mark includes estimated closing fee; open trades are not counted as wins.
        curve.append(cash if not units else units*c*(1-fee))
    return pd.DataFrame(trades,columns=["entry","exit","return"]),pd.Series(curve,index=prices.index,dtype=float),bool(units)

def summarize(prices, sig, fee_bps, start):
    evaluation=prices.loc[prices.index>=pd.Timestamp(start)]
    if len(evaluation)<2:
        raise ValueError("Not enough observations")
    result=[]; curves={}
    for mode in STRATEGIES:
        for hold in HORIZONS:
            trades,curve,opened=backtest(evaluation,sig[mode],hold,fee_bps)
            result.append({"strategy":mode,"days":hold,"trades":len(trades),
                           "winrate":100*trades["return"].gt(0).mean() if len(trades) else np.nan,
                           "avg":100*trades["return"].mean() if len(trades) else np.nan,
                           "total":100*(curve.iloc[-1]-1),
                           "mdd":100*(curve/curve.cummax()-1).min(),"open":opened})
            curves[(mode,hold)]=curve
    benchmark=evaluation.Close/evaluation.Close.iloc[0]
    return pd.DataFrame(result),curves,benchmark

@st.cache_data(ttl=3600,max_entries=64,show_spinner=False)
def price_history(symbol):
    end=date.today()+timedelta(days=1)
    start=end-timedelta(days=13*366)
    d=yf.Ticker(symbol).history(start=start.isoformat(),end=end.isoformat(),
                                auto_adjust=True,actions=False,timeout=12)
    if d.empty:
        raise ValueError("Price history unavailable")
    d=d[["Open","High","Low","Close"]].apply(pd.to_numeric,errors="coerce").dropna()
    d=d[(d>0).all(axis=1)]
    d.index=pd.to_datetime(d.index).tz_localize(None).normalize()
    d=d[~d.index.duplicated(keep="last")].sort_index()
    return completed_history(d,symbol)

def completed_history(d,symbol,now=None):
    # Same conservative calendar cutoff as the candidate scanner. Exclude today's
    # bar even after the close because an intraday partial bar may remain cached.
    tz="Asia/Seoul" if symbol.endswith((".KS",".KQ")) else "America/New_York"
    local=pd.Timestamp.now(tz=tz) if now is None else pd.Timestamp(now)
    if local.tzinfo is not None:
        local=local.tz_convert(tz)
    return d.loc[d.index<pd.Timestamp(local.date())]

def render_backtest(t,code,name,symbol):
    st.subheader(t("10년 전략 백테스트","10-year strategy backtest","Kiểm định chiến lược 10 năm"))
    st.write(f"**{name} · {code}**")
    st.caption(t("A 장기 바닥 · B 상승 추세 눌림목 · C 중장기 추세 전환. 9개 중 6개 이상, 주봉·월봉 각각 2개 이상 공통 적용.",
                 "A long-term base · B uptrend pullback · C trend reversal. All require 6/9 and at least 2 weekly and 2 monthly conditions.",
                 "A đáy dài hạn · B điều chỉnh trong xu hướng tăng · C đảo chiều. Mỗi chiến lược cần 6/9 và ít nhất 2 điều kiện tuần, 2 điều kiện tháng."))
    st.caption(t("일봉 30 / 주봉 30 / 월봉 40에 중기 +5, 장기 +10. 완료 봉, 다음 시가, 편도 비용. 현재 재무조건은 과거에 적용하지 않습니다.",
                 "Daily 30 / weekly 30 / monthly 40, +5 medium, +10 long. Completed bars, next open, per-side costs. No historical financial filter.",
                 "Ngày 30 / tuần 30 / tháng 40, +5 trung hạn, +10 dài hạn. Nến hoàn tất, giá mở cửa kế tiếp, chi phí mỗi chiều. Không lọc tài chính quá khứ."))
    cost=st.number_input(t("편도 거래비용 (bp)","Cost per side (bp)","Chi phí một chiều (bp)"),0,300,15,key="bt_cost")
    key=(code,cost)
    if st.button(t("백테스트 실행","Run backtest","Chạy kiểm định"),key="run_bt",type="primary"):
        try:
            with st.spinner(t("가격 조회 및 계산 중","Loading prices and calculating","Đang tải và tính toán")):
                d=price_history(symbol)
                start=pd.Timestamp(date.today())-pd.DateOffset(years=10)
                table,curves,benchmark=summarize(d,signals(d),cost,start)
                st.session_state["_bt_result"]=(key,table,curves,benchmark)
        except Exception:
            st.session_state.pop("_bt_result",None)
            st.error(t("가격 데이터 또는 계산 오류. 잠시 후 다시 시도하세요.","Price or calculation unavailable. Please retry.","Lỗi dữ liệu hoặc tính toán. Vui lòng thử lại."))
    saved=st.session_state.get("_bt_result")
    if not saved or saved[0]!=key:
        return
    _,table,curves,benchmark=saved
    st.caption(f"{benchmark.index[0].date()} – {benchmark.index[-1].date()} · {len(benchmark):,} "+t("거래일","sessions","phiên"))
    if len(benchmark)<2300:
        st.warning(t("10년보다 짧은 가격 이력입니다.","Less than ten years of price history.","Dữ liệu giá dưới mười năm."))
    if not table.trades.any():
        st.info(t("완료 거래가 없습니다. 매매 신호가 없거나 아직 청산되지 않았습니다.",
                  "No completed trades; signals may be absent or still open.",
                  "Không có giao dịch hoàn tất; có thể chưa có tín hiệu hoặc chưa đóng."))
    labels=[t("전략","Strategy","Chiến lược"),t("보유일","Holding days","Ngày giữ"),
            t("완료 거래","Trades","Giao dịch"),t("승률 %","Win rate %","Tỷ lệ thắng %"),
            t("평균 %","Avg return %","Lợi nhuận TB %"),t("누적 %","Total return %","Tổng %"),
            "MDD %",t("미청산","Open position","Vị thế mở")]
    result=table.copy();result.columns=labels
    from display_units import table_unit
    table_unit(t,t("거래일 · 회 · %","Trading days · count · %","Phiên giao dịch · số lần · %"))
    st.dataframe(result.round(1),hide_index=True,width="stretch")
    hold=st.select_slider(t("차트 보유일","Chart holding days","Số ngày giữ trên biểu đồ"),options=HORIZONS,value=63,key="bt_hold")
    chart=pd.DataFrame({mode:curves[(mode,hold)] for mode in STRATEGIES})
    chart[t("매수 후 보유","Buy & hold","Mua và giữ")]=benchmark
    st.line_chart((chart-1)*100,y_label="%")
    st.download_button(t("백테스트 CSV","Backtest CSV","CSV kiểm định"),
                       table.to_csv(index=False).encode("utf-8-sig"),f"{code}_strategies.csv")
    st.caption(t("미청산 포지션은 마지막 종가로 평가하며 승률에서는 제외합니다. 단일 종목의 기술적 연구이며 과거 수익률은 미래 결과를 보장하지 않습니다.",
                 "Open positions are marked at the last close and excluded from win rate. Single-stock technical study; past returns do not guarantee future results.",
                 "Định giá vị thế mở theo giá đóng cửa cuối và loại khỏi tỷ lệ thắng. Kết quả quá khứ không bảo đảm tương lai."))
