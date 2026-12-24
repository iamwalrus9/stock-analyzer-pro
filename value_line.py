"""Presentation-only EV-to-price scenario, not a point-in-time backtest."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

STATIC_CONFIG={"staticPlot":True,"displayModeBar":False,"scrollZoom":False,"doubleClick":False}


def positive(value):
    try:
        v=float(value)
        return v if np.isfinite(v) and v>0 else None
    except (ValueError,TypeError):
        return None


def recent_quote(value, traded, now):
    price=positive(value)
    try:
        stamp=pd.to_datetime(traded,utc=True,errors="coerce")
        age=pd.Timestamp(now)-stamp
        if price and pd.notna(stamp) and pd.Timedelta(hours=-24)<=age<=pd.Timedelta(days=7):
            return price
    except (TypeError,ValueError,OverflowError):
        pass
    return None


def fair_series(data, multiple, anchor, today):
    """Current EV−market-cap bridge and equivalent equity units, fixed across FYs.

    Historical values are retrospective illustrations on the current capital
    structure, not values known on historical trading dates.
    """
    empty=pd.Series(dtype=float,name="fair")
    if not anchor or not positive(multiple):
        return empty,None
    cap=positive(anchor.get("cap"))
    price=positive(anchor.get("price"))
    try:
        ev=float(anchor.get("ev"))
    except (TypeError,ValueError):
        return empty,None
    if not cap or not price or not np.isfinite(ev):
        return empty,None
    shares=cap/price
    f=data.copy()
    f["year"]=pd.to_numeric(f.year,errors="coerce")
    f=f.dropna(subset=["year"]).sort_values("year").drop_duplicates("year",keep="last")
    if f.empty:
        return empty,None
    # Keep explicit gaps for missing fiscal years, including nonpositive operating income.
    years=f.year.astype(int)
    f=f.assign(year=years).set_index("year").reindex(range(int(years.min()),int(years.max())+1))
    op=pd.to_numeric(f.operating,errors="coerce").where(lambda x:x.gt(0))
    fair=((op*multiple-(ev-cap))/shares).where(lambda x:x.gt(0)&np.isfinite(x))
    year_end=pd.Series(pd.to_datetime(fair.index.astype(str)+"-12-31"),index=f.index)
    if "fiscal_end" in f:
        reported=pd.to_datetime(f.fiscal_end,errors="coerce")
        year_end=reported.where(reported.dt.year.eq(f.index.to_series()),year_end)
    fair.index=pd.DatetimeIndex(year_end)
    fair.name="fair"
    today=pd.Timestamp(today).normalize()
    # Latest annual period must not be older than 550 days. No historical values
    # are permitted to masquerade as fresh current estimates.
    current=None
    if len(fair) and fair.index[-1]<=today and (today-fair.index[-1]).days<=550:
        current=positive(fair.iloc[-1])
        if current is not None:
            fair.loc[today]=current
    return fair.sort_index(),current


def scenario_chart(prices,fair,current,estimate,t,currency,today,quote_date=None):
    today=pd.Timestamp(today).normalize()
    start=today-pd.DateOffset(years=10)
    f=go.Figure()
    if len(prices):
        prices=prices.loc[(prices.index>=start)&(prices.index<=today)]
        f.add_scatter(x=prices.index,y=prices,mode="lines",name=t("주가 (주간 종가)","Market price (weekly close)","Thị giá (đóng cửa tuần)"),
                      line=dict(color="#8498a5",width=2),connectgaps=False)
    if fair.notna().any():
        # Retain a preceding point when a step spans the start of the window.
        prior=fair.loc[fair.index<start].tail(1)
        visible=pd.concat([prior,fair.loc[(fair.index>=start)&(fair.index<=today)]])
        f.add_scatter(x=visible.index,y=visible,mode="lines+markers",name="MyStockQuant Line",
                      line=dict(color="#0da78a",width=3,shape="hv"),marker=dict(size=4),
                      connectgaps=False)
    if current is not None:
        f.add_scatter(x=[quote_date if quote_date is not None else today],y=[current],mode="markers",name=t("현재 주가","Current price","Giá hiện tại"),
                      marker=dict(size=10,color="#637c8c",line=dict(width=1,color="white")),showlegend=False)
    if estimate is not None:
        f.add_scatter(x=[today],y=[estimate],mode="markers",name="MyStockQuant Line",
                      marker=dict(size=10,color="#0da78a",line=dict(width=1,color="white")),showlegend=False)
    f.update_layout(height=360,margin=dict(l=0,r=14,t=10,b=10),hovermode=False,dragmode=False,
                    legend=dict(orientation="h",y=-.14),xaxis=dict(range=[start,today+pd.Timedelta(days=3)],
                        dtick="M24",tickformat="%Y",fixedrange=True),
                    yaxis=dict(title=currency,fixedrange=True,rangemode="tozero",automargin=True,tickformat=",.0f" if currency=="KRW" else ",.2f"))
    return f


def render_value_line(t, name, data, multiple, anchor, current, traded, prices,
                      currency, source_fy, gate, now=None):
    now=pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    today=now.tz_convert("Asia/Seoul" if currency=="KRW" else "America/New_York").tz_localize(None).normalize()
    st.subheader(f"{name} · MyStockQuant Line")
    st.caption(t("최근 10년 · 주가와 모델 적정가치 비교","Last 10 years · market price vs modeled value",
                 "10 năm gần nhất · thị giá và giá trị mô hình"))
    if gate in ("finance","instrument"):
        st.info(t("금융주 및 비대상 증권은 일반 기업 EV 모델을 적용하지 않습니다.",
                  "Financial firms and excluded instruments require a separate valuation model.",
                  "Doanh nghiệp tài chính và chứng khoán loại trừ cần mô hình khác."))
        return
    if data.empty:
        anchor=None
    if anchor and not recent_quote(anchor.get("price"),anchor.get("traded"),now):
        anchor=None
    fair,estimate=fair_series(data,multiple,anchor,today) if not data.empty else (pd.Series(dtype=float),None)
    current=recent_quote(current,traded,now)
    quote_date=None if current is None else pd.to_datetime(traded,utc=True).tz_convert("Asia/Seoul" if currency=="KRW" else "America/New_York").tz_localize(None).normalize()
    if gate=="halted":
        current=None
    digits=0 if currency=="KRW" else 2
    def fmt(x):
        return f"{x:,.{digits}f} {currency}" if x is not None else "—"
    a,b,c=st.columns(3)
    a.metric(t("최근 주가","Market price","Thị giá"),fmt(current))
    if current is not None:
        a.caption(str(traded)[:16].replace("T"," "))
    b.metric("MyStockQuant Line",fmt(estimate))
    discount=None if current is None or estimate is None else 100*(1-current/estimate)
    if discount is None:
        c.metric(t("가치 대비","Value gap","Chênh lệch"),"—")
    else:
        # Use the same rounded value for label and display.
        gap=round(discount,1)
        if gap>0:
            state=t("저평가","Below value","Dưới giá trị")
        elif gap<0:
            state=t("고평가","Above value","Trên giá trị")
        else:
            state=t("가치선 부근","Near value","Gần giá trị")
        c.metric(t("모델 기준","Model basis","Theo mô hình"),state, f"{gap:+.1f}%",delta_color="normal")
    if len(prices) or len(fair.dropna()) or current is not None:
        with st.container(key="msq_value_chart"):
            st.plotly_chart(scenario_chart(prices,fair,current,estimate,t,currency,today,quote_date),
                            width="stretch",config=STATIC_CONFIG)
    if len(prices):
        st.caption(f"{t('주가 자료','Price history','Lịch sử giá')} · {prices.index.min():%Y-%m} – {prices.index.max():%Y-%m} · {len(prices):,} {t('주간 종가','weekly closes','giá đóng cửa tuần')}")
    else:
        st.caption(t("10년 주가자료 조회 불가 · 최근 확인값만 표시",
                     "10-year price history unavailable · latest verified values only",
                     "Không có lịch sử giá 10 năm · chỉ hiển thị giá trị đã xác minh"))
    coverage=int(fair.loc[(fair.index>=today-pd.DateOffset(years=10))&(fair.index<=today)].drop(index=today,errors="ignore").notna().sum()) if len(fair) else 0
    sources=source_fy+(" + "+anchor.get("source","") if anchor and anchor.get("source") else "")
    st.caption(f"{sources} · {t('가치선 유효 연도','Valued fiscal years','Số năm định giá')} {coverage} · {multiple:g}× · "
               +t("연간 영업이익에 현재 자본구조 적용한 결산일 기준 소급 시나리오 (당시 공시 기준 아님).",
                  "Retrospective annual operating profit with today's capital structure; not historical signals.",
                  "Kịch bản hồi cứu: lợi nhuận hoạt động năm và cơ cấu vốn hiện tại; không phải tín hiệu quá khứ."))
    if estimate is None:
        st.caption(t("현재 가치선 산출에 필요한 시가총액·EV·최근 영업이익이 부족하거나 보통주 가치가 양수가 아닙니다.",
                     "Current value unavailable: missing market cap, EV, recent operating profit, or nonpositive equity value.",
                     "Không đủ vốn hóa, EV, lợi nhuận hoạt động gần đây, hoặc giá trị vốn không dương."))
    with st.expander(t("가치선 계산 방식","Value line method","Cách tính đường giá trị")):
        st.write(t("주당 추정 가치 = [연간 영업이익 × 목표 배수 − (현재 EV − 현재 시가총액)] ÷ (현재 시가총액 / 기준주가). 현재의 자본구조와 주식수 환산값을 고정합니다. 과거 실제 적정주가나 목표수익률을 보장하지 않습니다.",
                   "Modeled price = [annual operating profit × target multiple − (current EV − current market cap)] / (current market cap / reference quote). Fixed current capital structure and equivalent equity units; not verified historical intrinsic prices or guaranteed returns.",
                   "Giá mô hình = [lợi nhuận hoạt động năm × hệ số − (EV hiện tại − vốn hóa hiện tại)] / (vốn hóa hiện tại / giá tham chiếu). Cố định cơ cấu vốn hiện tại; không phải giá trị nội tại lịch sử hay lợi nhuận đảm bảo."))
        st.caption(t("할인율은 1 − 주가 / 추정 주당 가치입니다. 시나리오 EV 할인율과 분모가 달라 수치가 다를 수 있습니다.",
                     "Price gap = 1 − price / modeled price; differs from the EV discount because the denominator differs.",
                     "Chênh lệch giá = 1 − thị giá / giá mô hình; khác chiết khấu EV do mẫu số khác."))
