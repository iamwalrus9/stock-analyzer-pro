"""Fast public landing page using the checked-in historical research snapshot."""
from pathlib import Path
import pandas as pd
import numpy as np
import streamlit as st


PERFORMANCE_COLUMNS=["market","days","sleeves","trades","winrate","cagr","benchmark_cagr","same_stock_cagr","mdd","asof","fee_bps"]

@st.cache_data(show_spinner=False)
def performance_examples(path=None):
    path=Path(path) if path else Path(__file__).with_name("risk_snapshot.csv")
    data=pd.read_csv(path)
    demo=data.loc[(data.track=="long")&(data.period=="full")&(data.strategy=="A")&
                  (data.rule=="HOLD")&(data.allocation_pct==100)&
                  data.days.isin([504,756])&data.market.isin(["KR","US"]),PERFORMANCE_COLUMNS]
    if demo.duplicated(["market","days"]).any():
        raise ValueError("Duplicate saved examples")
    metrics=["sleeves","trades","winrate","cagr","benchmark_cagr","same_stock_cagr","mdd","fee_bps"]
    if demo[metrics].isna().any().any():
        raise ValueError("Incomplete research metrics")
    dates=pd.to_datetime(demo["asof"],errors="coerce")
    if dates.isna().any():
        raise ValueError("Invalid research date")
    demo=demo.assign(asof=dates.dt.strftime("%Y-%m-%d"))
    return demo.sort_values(["market","days"]).reset_index(drop=True)


def intro(t):
    st.markdown(f"""<div class="msq-home-title">
    <h1>MyStockQuant</h1>
    <p>{t("가격보다 먼저, 기업의 가치를 보세요.","See the business value behind the price.","Nhìn giá trị doanh nghiệp trước giá cổ phiếu.")}</p>
    </div>""",unsafe_allow_html=True)


@st.cache_data(show_spinner=False)
def holding_examples(path=None):
    """Actual completed-trade averages from the saved fixed-candidate A study.

    Require all preset horizons; never select only the best results. These are
    not the per-share valuation-line returns or realized portfolio performance.
    """
    path=Path(path) if path else Path(__file__).with_name("research_snapshot.csv")
    data=pd.read_csv(path)
    fields=["days","avg","winrate","trades","wins","companies","asof","fee_bps"]
    rows=data.loc[data.track.eq("long")&data.period.eq("full")&
                  data.strategy.eq("A")&data.days.isin([252,504,756]),fields].copy()
    if len(rows)!=3 or set(rows.days)!={252,504,756}:
        raise ValueError("Incomplete or duplicate preset holding horizons")
    dates=pd.to_datetime(rows["asof"],errors="coerce")
    nums=rows[["avg","winrate","trades","wins","companies","fee_bps"]]
    if dates.isna().any() or dates.nunique()!=1 or not np.isfinite(nums.to_numpy(dtype=float)).all():
        raise ValueError("Invalid stored holding metrics")
    if not (rows.trades.gt(0)&rows.companies.gt(0)&rows.winrate.between(0,100)&
            rows.wins.between(0,rows.trades)&rows.fee_bps.ge(0)).all():
        raise ValueError("Invalid holding sample statistics")
    if not np.allclose(rows.winrate,100*rows.wins/rows.trades,atol=0.001):
        raise ValueError("Win rate inconsistent with trade counts")
    return rows.assign(asof=dates.dt.strftime("%Y-%m-%d")).sort_values("days").reset_index(drop=True)


def home_content(t,weights,target):
    st.subheader(t("보유기간별 전략 성과","Returns by holding period","Hiệu quả theo thời gian nắm giữ"))
    st.caption(t("10년 가격 신호 연구 · 한·미 현재 후보군 · 완료 거래 평균 수익률",
                 "10-year price-signal study · current KR/US candidates · mean closed-trade return",
                 "Nghiên cứu tín hiệu giá 10 năm · ứng viên KR/US hiện tại · lợi nhuận TB giao dịch đã đóng"))
    try:
        demo=holding_examples()
        risk=performance_examples()
    except (OSError,ValueError,KeyError,TypeError):
        st.info(t("검증된 연구자료를 불러올 수 없습니다.","Verified research is unavailable.","Không thể tải kết quả kiểm định."))
        return

    cards=[]
    for r in demo.itertuples(index=False):
        label=f"{int(r.days/21)}{t('개월',' months',' tháng')}"
        avg=f"{r.avg:+.1f}%"
        win=t(f"승률 {r.winrate:.1f}%",f"Win {r.winrate:.1f}%",f"Thắng {r.winrate:.1f}%")
        count=t(f"{int(r.trades):,}건",f"{int(r.trades):,} trades",f"{int(r.trades):,} giao dịch")
        # Color distinguishes returns without implying a forecast or a guarantee.
        color="positive" if r.avg>=0 else "negative"
        cards.append(f'<div class="msq-return-card"><b>{label}</b><strong class="{color}">{avg}</strong><small>{win} · {count}</small></div>')
    st.markdown('<div class="msq-return-grid">'+"".join(cards)+'</div>',unsafe_allow_html=True)
    first=demo.iloc[0]
    n=int(first["companies"])
    stamp=first["asof"]
    fee=f'{first["fee_bps"]/100:.2f}%'
    st.caption(t(f"{n}종목 · 기준일 {stamp} · 편도 비용 {fee}",
                 f"{n} stocks · {stamp} · Cost {fee}/side",
                 f"{n} mã · {stamp} · Phí {fee}/chiều"))
    # Keep material context adjacent to the summary, even though the detailed
    # benchmark table and technical rules no longer clutter the landing page.
    st.caption(t("개별 완료 거래의 과거 평균이며 포트폴리오 연복리 수익률이 아닙니다. 현재 후보군의 선택·생존 편향이 있습니다.",
                 "Historical mean of individual closed trades, not portfolio CAGR. Current-candidate selection and survivorship bias apply.",
                 "Trung bình giao dịch đã đóng trong quá khứ, không phải CAGR danh mục. Có thiên lệch chọn mẫu và sống sót."))
    late=risk[risk.days.eq(756)]
    lagging=late[late.cagr.lt(late.benchmark_cagr)]
    if not lagging.empty:
        markets=t("한국·미국" if len(lagging)==2 else ("한국" if lagging.iloc[0].market=="KR" else "미국"),
                  "KR and US" if len(lagging)==2 else ("KR" if lagging.iloc[0].market=="KR" else "US"),
                  "KR và US" if len(lagging)==2 else ("KR" if lagging.iloc[0].market=="KR" else "US"))
        st.caption(t(f"36개월 포트폴리오 성과는 {markets}에서 시장 ETF보다 낮았습니다.",
                     f"36-month portfolio performance trailed the market ETF in {markets}.",
                     f"Danh mục 36 tháng thấp hơn ETF thị trường tại {markets}."))
    st.caption(t("MyStockQuant Line 자체의 과거 보유 성과는 시점별 재무·자본구조 검증이 완료된 후 별도로 표시합니다.",
                 "Historical MyStockQuant Line holding performance will be shown separately after point-in-time financial and capital-structure validation.",
                 "Hiệu quả nắm giữ theo MyStockQuant Line sẽ hiển thị riêng sau khi xác minh dữ liệu tại từng thời điểm."))
    st.button(t("상세 성과 · 위험 확인","Detailed results & risk","Chi tiết hiệu quả và rủi ro"),key="home_research",on_click=open_research)
    st.caption(t("세금·슬리피지·환율 미반영. 미래 수익을 보장하지 않습니다.",
                 "Taxes, slippage and FX excluded. No guarantee of future returns.",
                 "Chưa gồm thuế, trượt giá, tỷ giá. Không đảm bảo lợi nhuận tương lai."))

def open_research():
    st.session_state.view=2
    st.session_state["backtest_view"]="batch"
