"""Price-only A/B/C research. No point-in-time financial data is implied."""
from datetime import date, timedelta
import numpy as np
import pandas as pd
import streamlit as st
import yfinance as yf

HORIZONS=(21,63,126,252,504,756)
STRATEGIES=("A","B","C")
TRACKS={"short":(1,3,5,10,21),"mid":(63,126,252),"long":(252,504,756)}
SHORT_METHODS=("RSI30","MACD","STOCH","BB20","MA20","BREAK20")
MIN_TRADES=20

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

def short_signals(prices):
    """Fixed, independently tested entry rules. Every input is known at the signal-day close."""
    p=prices.sort_index(); c=p.Close
    change=c.diff()
    gain=change.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    loss=-change.clip(upper=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    rsi=100-100/(1+gain/loss.replace(0,np.nan))
    rsi=rsi.where(loss.ne(0),100).where(gain.ne(0)|loss.ne(0),50)
    rsi=rsi.where(gain.notna()&loss.notna())
    fast=c.ewm(span=12,adjust=False,min_periods=12).mean()
    slow=c.ewm(span=26,adjust=False,min_periods=26).mean()
    macd=fast-slow; macds=macd.ewm(span=9,adjust=False,min_periods=9).mean()
    k,scross=stoch(p,5,3)
    ma=c.rolling(20).mean(); band=ma-2*c.rolling(20).std(ddof=0)
    prior_high=p.High.shift(1).rolling(20).max()
    cross=lambda x,y:(x.shift(1)<=y.shift(1))&(x>y)
    return pd.DataFrame({"RSI30":rsi.shift(1).le(30)&rsi.gt(30),
                         "MACD":cross(macd,macds),
                         "STOCH":scross&k.shift(1).le(30),
                         "BB20":cross(c,band),"MA20":cross(c,ma),
                         "BREAK20":cross(c,prior_high)},index=p.index)

def backtest(prices, signal, holding, fee_bps):
    """Enter at next open, close after holding trading sessions or retain a marked open position."""
    if holding<1 or not 0<=fee_bps<10000:
        raise ValueError("Invalid holding period or cost")
    flag=signal.reindex(prices.index).fillna(False)
    cash=1.; units=0.; entry=None; entry_price=None; exit_at=None
    curve=[]; trades=[]; pending=False
    fee=fee_bps/10000.
    opens=prices.Open.to_numpy(dtype=float); closes=prices.Close.to_numpy(dtype=float)
    flags=flag.to_numpy(dtype=bool)
    for i,(stamp,o,c) in enumerate(zip(prices.index,opens,closes)):
        if units and i>=exit_at:
            cash=units*o*(1-fee)
            trades.append({"entry":entry,"exit":stamp,"return":(o/entry_price)*(1-fee)**2-1})
            units=0.
        if not units and pending:
            entry=stamp; entry_price=o; units=cash*(1-fee)/o; cash=0.; exit_at=i+holding
        pending=bool(flags[i]) and not units
        # Liquidation-value mark includes estimated closing fee; open trades are not counted as wins.
        curve.append(cash if not units else units*c*(1-fee))
    return pd.DataFrame(trades,columns=["entry","exit","return"]),pd.Series(curve,index=prices.index,dtype=float),bool(units)

def summarize(prices, sig, fee_bps, start, horizons=HORIZONS, methods=STRATEGIES, end=None, market_prices=None):
    evaluation=prices.loc[prices.index>=pd.Timestamp(start)]
    if end is not None:
        evaluation=evaluation.loc[evaluation.index<pd.Timestamp(end)]
    if len(evaluation)<2:
        raise ValueError("Not enough observations")
    result=[]; curves={}
    years=max((evaluation.index[-1]-evaluation.index[0]).days/365.2425,1/365.2425)
    benchmark=evaluation.Close/evaluation.Close.iloc[0]
    benchmark_cagr=100*(benchmark.iloc[-1]**(1/years)-1)
    for mode in methods:
        for hold in horizons:
            trades,curve,opened=backtest(evaluation,sig[mode],hold,fee_bps)
            r=trades["return"]; n=len(r); wins=int(r.gt(0).sum())
            cagr=100*(curve.iloc[-1]**(1/years)-1)
            market_count=0; market_excess=np.nan; market_wins=0
            if market_prices is not None and n:
                op=market_prices.Open
                entry=op.reindex(pd.DatetimeIndex(trades.entry)).to_numpy(dtype=float)
                exit=op.reindex(pd.DatetimeIndex(trades.exit)).to_numpy(dtype=float)
                valid=np.isfinite(entry)&np.isfinite(exit)&(entry>0)&(exit>0)
                if valid.any():
                    market_count=int(valid.sum())
                    excess=r.to_numpy()[valid]-(exit[valid]/entry[valid]*(1-fee_bps/10000.)**2-1)
                    market_excess=100*excess.mean(); market_wins=int((excess>0).sum())
            result.append({"strategy":mode,"days":hold,"trades":n,"wins":wins,
                           "winrate":100*wins/n if n else np.nan,
                           "avg":100*r.mean() if n else np.nan,
                           "median":100*r.median() if n else np.nan,
                           "daily":100*((1+r)**(1/hold)-1).mean() if n else np.nan,
                           "total":100*(curve.iloc[-1]-1),
                           "cagr":cagr,"benchmark_cagr":benchmark_cagr,"excess_cagr":cagr-benchmark_cagr,
                           "mdd":100*(curve/curve.cummax()-1).min(),"open":opened,
                           "market_count":market_count,"market_excess":market_excess,"market_wins":market_wins})
            curves[(mode,hold)]=curve
    return pd.DataFrame(result),curves,benchmark

def track_summary(prices,track,fee,start,period="full",horizons=None,experiments=False,market_prices=None):
    """Use unchanged rules across a fixed 10-year window and the final four-year check."""
    methods=SHORT_METHODS if track=="short" else STRATEGIES
    sig=short_signals(prices) if track=="short" else signals(prices)
    if experiments:
        from research_lab import lab_signals
        sig,methods=lab_signals(prices,track,market_prices)
    stop=pd.Timestamp(start)+pd.DateOffset(years=6) if period=="early" else None
    start=pd.Timestamp(start)+(pd.DateOffset(years=6) if period=="recent" else pd.DateOffset(years=0))
    return summarize(prices,sig,fee,start,horizons or TRACKS[track],methods,end=stop,market_prices=market_prices)

def rank_performance(table,sort_field="daily",min_trades=MIN_TRADES):
    """Do not place sparse signals at the top merely because their observed win rate is high."""
    out=table.copy()
    out["enough_samples"]=out.trades.ge(min_trades)&out[sort_field].notna()
    if "active_companies" in out: out["enough_samples"] &= out.active_companies.ge(5)
    if sort_field=="market_excess" and "market_count" in out: out["enough_samples"] &= out.market_count.ge(min_trades)&out.market_count.ge(.8*out.trades)
    out=out.sort_values(["enough_samples",sort_field,"trades"],ascending=[False,False,False],na_position="last")
    out["rank"]=pd.Series(pd.NA,index=out.index,dtype="Int64")
    ok=out.enough_samples
    out.loc[ok,"rank"]=np.arange(1,int(ok.sum())+1)
    return out

def track_label(t,track):
    return {"short":t("단기 · 기술지표","Short · indicators","Ngắn hạn · chỉ báo"),
            "mid":t("중기 · 3~12개월","Medium · 3–12 months","Trung hạn · 3–12 tháng"),
            "long":t("장기 · 12~36개월","Long · 12–36 months","Dài hạn · 12–36 tháng")}[track]

def hold_label(t,days):
    if days<63: return f"{days} "+t("거래일","sessions","phiên")
    return f"{days//21} "+t("개월","months","tháng")+f" ({days})"

def method_label(t,m):
    return {"A":t("A · 장기 바닥","A · Long-term base","A · Đáy dài hạn"),
            "B":t("B · 상승 눌림목","B · Uptrend pullback","B · Điều chỉnh tăng"),
            "C":t("C · 추세 전환","C · Trend reversal","C · Đảo chiều"),
            "RSI30":"RSI 30 "+t("회복","recovery","phục hồi"),"MACD":t("MACD 골든크로스","MACD bullish cross","MACD giao cắt tăng"),
            "STOCH":t("스토캐스틱 과매도 골든크로스","Oversold stochastic cross","Stochastic quá bán giao cắt tăng"),
            "BB20":t("볼린저 하단 회복","Bollinger lower-band recovery","Hồi phục dải Bollinger dưới"),
            "MA20":t("20일 이평선 돌파","20-day MA cross","Vượt MA 20 ngày"),
            "BREAK20":t("20일 고점 돌파","20-day breakout","Vượt đỉnh 20 ngày"),
            "RSI_MKT":"RSI + "+t("시장 추세","market trend","xu hướng thị trường"),
            "BB_MKT":t("볼린저 + 시장 추세","Bollinger + market trend","Bollinger + xu hướng thị trường"),
            "RSI_MV":"RSI + "+t("시장·거래량","market & volume","thị trường & khối lượng"),
            "BB_MV":t("볼린저 + 시장·거래량","Bollinger + market & volume","Bollinger + thị trường & khối lượng"),
            "A_MKT":"A + "+t("시장 추세","market trend","xu hướng thị trường"),
            "A_CONFIRM":"A + "+t("50일선 확인","MA50 confirmation","xác nhận MA50"),
            "D_RECOVER":t("D · 52주 낙폭 회복","D · 52-week drawdown recovery","D · hồi phục sụt giảm 52 tuần"),
            "E_TREND":t("E · 200일선 추세 돌파","E · MA200 trend breakout","E · vượt xu hướng MA200")}.get(m,m)

@st.cache_data(ttl=3600,max_entries=64,show_spinner=False)
def price_history(symbol):
    end=date.today()+timedelta(days=1)
    start=end-timedelta(days=13*366)
    d=yf.Ticker(symbol).history(start=start.isoformat(),end=end.isoformat(),
                                auto_adjust=True,actions=False,timeout=12)
    if d.empty:
        raise ValueError("Price history unavailable")
    ohlc=["Open","High","Low","Close"]
    d=d[ohlc+(["Volume"] if "Volume" in d else [])].apply(pd.to_numeric,errors="coerce").dropna(subset=ohlc)
    d=d[(d[ohlc]>0).all(axis=1)]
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

def performance_table(t,table,track):
    table=table.copy()
    table["strategy"]=table.strategy.map(lambda m:method_label(t,m))
    table["days"]=table.days.map(lambda d:hold_label(t,d))
    table["enough_samples"]=table.trades.ge(MIN_TRADES).map({True:t("충분","Meets threshold","Đủ ngưỡng"),False:t("부족","Too few","Quá ít")})
    cols={"rank":t("순위","Rank","Hạng"),"strategy":t("지표 / 전략","Indicator / Strategy","Chỉ báo / chiến lược"),
          "days":t("보유기간","Holding","Thời gian giữ"),"trades":t("완료 거래","Trades","Giao dịch"),
          "winrate":t("승률 %","Win rate %","Tỷ lệ thắng %"),"avg":t("평균 %","Avg return %","Lợi nhuận TB %"),
          "daily":t("일 환산 %","Daily equiv. %","% quy đổi/ngày"),"median":t("중앙값 %","Median %","Trung vị %"),
          "total":t("누적 %","Total %","Tổng %"),"cagr":"CAGR %","excess_cagr":t("보유 대비 CAGR 차이 %p","CAGR vs buy/hold pp","Chênh CAGR với nắm giữ đpt"),
          "mdd":"MDD %","open":t("미청산","Open","Vị thế mở"),"enough_samples":t("표본","Sample","Mẫu")}
    keys=["strategy","days","trades","winrate","avg","median"]
    if track=="short": keys=["rank",*keys,"daily"] if "rank" in table else [*keys,"daily"]
    keys+= ["cagr","excess_cagr","mdd","open","enough_samples"]
    if table.market_count.gt(0).any():
        cols.update({"market_count":t("ETF 비교 거래","ETF matched trades","Giao dịch so ETF"),"market_excess":t("ETF 초과 %p","ETF excess pp","Vượt ETF đpt")})
        keys+=["market_count","market_excess"]
    return table[keys].rename(columns=cols).round(3 if track=="short" else 1)


def render_backtest(t,code,name,symbol):
    st.subheader(t("3트랙 전략 백테스트","Three-track backtest","Kiểm định ba nhóm chiến lược"))
    st.write(f"**{name} · {code}**")
    track=st.radio(t("투자기간","Investment horizon","Thời hạn đầu tư"),list(TRACKS),index=2,
                   format_func=lambda k:track_label(t,k),horizontal=True,key="bt_track")
    if track=="short":
        st.caption(t("RSI(14) 30 회복 · MACD(12,26,9) 골든크로스 · 과매도 스토캐스틱(5,3) · 볼린저(20,2σ) 하단 회복 · 20일 이평선 및 고점 돌파. 규칙 고정, 1·3·5·10·21거래일 비교.",
                     "Fixed RSI(14) 30 recovery, MACD(12,26,9), oversold stochastic(5,3), Bollinger(20,2σ) recovery, 20-day MA and high breakouts. Compare 1/3/5/10/21 sessions.",
                     "Quy tắc cố định: RSI(14) phục hồi 30, MACD(12,26,9), stochastic(5,3) quá bán, Bollinger(20,2σ), MA và đỉnh 20 ngày. So sánh 1/3/5/10/21 phiên."))
    else:
        st.caption(t("A 장기 바닥 · B 상승 추세 눌림목 · C 중장기 추세 전환. 9개 중 6개 이상, 주봉·월봉 각각 2개 이상. 기존 신호 유지.",
                     "A long-term base · B uptrend pullback · C trend reversal. Original signals: ≥6/9, ≥2 weekly and monthly each.",
                     "A đáy dài hạn · B điều chỉnh tăng · C đảo chiều. Giữ tín hiệu gốc: ≥6/9, ≥2 điều kiện tuần và tháng."))
    st.caption(t("완료 일봉 · 다음 시가 진입 · 다음 시가 청산 · 비용 반영. 장기 보유기간은 252거래일=약 1년. 현재 재무조건은 과거에 적용하지 않습니다.",
                 "Completed bars; next-open entry and exit; costs included. 252 sessions ≈ one year. No retrospective current financial filter.",
                 "Nến đã hoàn tất; vào/ra tại giá mở cửa tiếp theo; có chi phí. 252 phiên ≈ một năm. Không áp bộ lọc tài chính hiện tại về quá khứ."))
    cost=st.number_input(t("편도 거래비용 (bp)","Cost per side (bp)","Chi phí một chiều (bp)"),0,300,15,key="bt_cost")
    experiments=st.checkbox(t("개선 전략·시장 ETF 비교 포함","Include experimental rules and market ETFs","Gồm quy tắc thử nghiệm và ETF thị trường"),value=True,key="bt_experiments")
    key=(code,cost,experiments)
    if st.button(t("백테스트 실행","Run backtest","Chạy kiểm định"),key="run_bt",type="primary"):
        try:
            with st.spinner(t("세 트랙 가격 조회 및 계산","Loading and calculating three tracks","Tải và tính ba nhóm")):
                d=price_history(symbol)
                start=pd.Timestamp(date.today())-pd.DateOffset(years=10)
                reports={}; market_prices=None
                if experiments:
                    from research_lab import MARKET_PROXIES
                    market="KR" if symbol.endswith((".KS",".KQ")) else "US"
                    try: market_prices=price_history(MARKET_PROXIES[market])
                    except Exception: pass
                split=start+pd.DateOffset(years=6)
                periods=["full"]
                if len(d.loc[d.index>=split])>=2: periods.append("recent")
                if experiments and len(d.loc[(d.index>=start)&(d.index<split)])>=2: periods.append("early")
                for tr in TRACKS:
                    for period in periods:
                        reports[(tr,period)]=track_summary(d,tr,cost,start,period,experiments=experiments,market_prices=market_prices)
                st.session_state["_bt_3track"]=(key,reports)
                st.session_state["_bt_risk_input"]=(key,d,market_prices)
        except Exception:
            st.session_state.pop("_bt_3track",None)
            st.session_state.pop("_bt_risk_input",None)
            st.error(t("가격 데이터 또는 계산 오류. 잠시 후 다시 시도하세요.","Price or calculation unavailable. Please retry.","Lỗi dữ liệu hoặc tính toán. Vui lòng thử lại."))
    saved=st.session_state.get("_bt_3track")
    if not saved or saved[0]!=key:
        return
    _,reports=saved
    periods=[p for tr,p in reports if tr==track]
    period=st.radio(t("성과 기간","Evaluation period","Giai đoạn đánh giá"),periods,index=int(track=="short" and "recent" in periods),
                    format_func=lambda k:{"full":t("전체 10년","Full 10 years","Toàn bộ 10 năm"),"recent":t("최근 4년","Recent 4 years","4 năm gần đây"),"early":t("이전 6년","Earlier 6 years","6 năm trước")}[k],
                    horizontal=True,key="bt_period_"+track)
    table,curves,benchmark=reports[(track,period)]
    if experiments:
        st.caption(t("실험: A의 50일선 회복 확인, D는 52주 고점 대비 20% 이상 낙폭 후 50일선 회복, E는 상승 중인 200일선 돌파. 별도 고정 규칙이며 A/B/C의 6/9 조건을 적용하지 않는 D/E도 포함됩니다.",
                     "Experiments: A confirmed above MA50; D recovers MA50 after ≥20% 52-week drawdown; E crosses above a rising MA200. Separate fixed rules; D/E do not use the A/B/C 6/9 gate.",
                     "Thử nghiệm: A xác nhận MA50; D hồi phục MA50 sau giảm ≥20% từ đỉnh 52 tuần; E vượt MA200 đang tăng. D/E không dùng điều kiện 6/9 A/B/C."))
    if experiments and not table.market_count.gt(0).any():
        st.caption(t("ETF 비교 가능 거래 없음. 시장·거래량 필터는 자료 확인 시에만 제공됩니다.","No matched ETF trades; market and volume rules only shown when inputs are available.","Không có giao dịch so ETF; quy tắc thị trường và khối lượng cần dữ liệu."))
    st.caption(f"{benchmark.index[0].date()} – {benchmark.index[-1].date()} · {len(benchmark):,} "+t("거래일","sessions","phiên"))
    if (period=="full" and len(benchmark)<2300) or (period=="recent" and len(benchmark)<850):
        st.warning(t("목표 검증기간보다 짧은 가격 이력입니다.","Price history is shorter than the target window.","Lịch sử giá ngắn hơn giai đoạn mục tiêu."))
    h=st.select_slider(t("비교 보유기간","Comparison holding period","Thời gian giữ so sánh"),options=TRACKS[track],
                       value=TRACKS[track][0],format_func=lambda d:hold_label(t,d),key="bt_hold_"+track)
    selected=table[table.days.eq(h)].copy()
    if track=="short": selected=rank_performance(selected)
    if not selected.trades.any():
        st.info(t("완료 거래가 없습니다. 승률은 계산하지 않습니다.","No completed trades; no win rate.","Không có giao dịch hoàn tất; không tính tỷ lệ thắng."))
    st.caption(t("20회 미만 거래는 표본 부족입니다. 최근 4년 구간은 고정 규칙의 별도 확인이며, 미래 성과 또는 독립적인 최종 표본 외 검증을 보장하지 않습니다.",
                 "Fewer than 20 trades are flagged as sparse. Recent four years check fixed rules; it is not a guarantee or untouched final holdout.",
                 "Dưới 20 giao dịch là mẫu ít. Bốn năm gần đây kiểm tra quy tắc cố định; không bảo đảm tương lai hay mẫu kiểm định độc lập cuối cùng."))
    from display_units import table_unit
    table_unit(t,t("거래일 · 회 · % · %p","Sessions · count · % · pp","Phiên · số lần · % · đpt"))
    st.dataframe(performance_table(t,selected,track),hide_index=True,width="stretch")
    st.caption(t("매수 후 보유 연환산 수익률","Buy & hold CAGR","CAGR mua và giữ")+f" {float(selected.benchmark_cagr.iloc[0]):.1f}%")
    methods=table.strategy.unique()
    chart=pd.DataFrame({method_label(t,mode):curves[(mode,h)] for mode in methods})
    chart[t("매수 후 보유","Buy & hold","Mua và giữ")]=benchmark
    st.line_chart((chart-1)*100,y_label="%")
    with st.expander(t("전체 보유기간 결과","All holding periods","Tất cả thời gian giữ")):
        st.dataframe(performance_table(t,table,track),hide_index=True,width="stretch")
    risk_input=st.session_state.get("_bt_risk_input")
    if risk_input and risk_input[0]==key:
        from risk_lab import render_stock_risk
        render_stock_risk(t,risk_input[1],risk_input[2],code,cost,track,period,h,methods,experiments,benchmark.index)
    csv=pd.concat([v[0].assign(track=k[0],period=k[1],start=str(v[2].index[0].date()),end=str(v[2].index[-1].date())) for k,v in reports.items()],ignore_index=True)
    st.download_button(t("세 트랙 백테스트 CSV","All three tracks CSV","CSV cả ba nhóm"),csv.to_csv(index=False).encode("utf-8-sig"),f"{code}_three_tracks.csv")
    st.caption(t("일 환산 수익률은 완료 거래별 보유 수익률의 기하 환산 평균입니다. CAGR은 현금 대기까지 포함한 전체 검증기간 자산곡선 기준, MDD는 최대낙폭. 미청산은 승률에서 제외합니다.",
                 "Daily equivalent averages geometric per-trade daily returns. CAGR includes idle cash over the full evaluation window; MDD is max drawdown. Open positions excluded from win rate.",
                 "% ngày là trung bình lợi nhuận quy đổi hình học từng giao dịch. CAGR gồm tiền chờ trong cả kỳ; MDD là sụt giảm tối đa. Vị thế mở không tính tỷ lệ thắng."))
