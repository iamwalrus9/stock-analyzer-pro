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

    Validate every stored horizon, including the 36-month result retained in
    detailed research. The home page displays the requested fixed 12/24 months.
    These are not valuation-line returns or realized portfolio performance.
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
    from research_sample import score_examples,HOME_SCORE_THRESHOLD
    try:
        demo=score_examples()
    except (OSError,ValueError,KeyError,TypeError):
        st.info(t("검증된 연구자료를 불러올 수 없습니다.","Verified research is unavailable.","Không thể tải kết quả kiểm định."))
        return

    first=demo.iloc[0]
    n,total=int(first.companies),int(first.candidates)
    stamp=first["asof"]
    fee=f'{first["fee_bps"]/100:.2f}%'
    st.subheader(t(f"MyStockQuant {HOME_SCORE_THRESHOLD}점 이상",f"MyStockQuant score {HOME_SCORE_THRESHOLD}+",f"MyStockQuant từ {HOME_SCORE_THRESHOLD} điểm"))
    st.caption(t(f"{stamp} 기본 점수 기준 · {n}/{total}종목 검증 완료 · 과거 A전략 평균 수익률",
                 f"Default-model scores as of {stamp} · {n}/{total} stocks completed · Historical strategy A average return",
                 f"Điểm mô hình mặc định ngày {stamp} · {n}/{total} mã đã kiểm định · Lợi nhuận TB chiến lược A"))
    cards=[]
    for r in demo[demo.days.isin([252,504])].itertuples(index=False):
        label=f"{int(r.days/21)}{t('개월',' months',' tháng')}"
        avg=f"{r.avg:+.1f}%"
        win=t(f"승률 {r.winrate:.1f}%",f"Win {r.winrate:.1f}%",f"Thắng {r.winrate:.1f}%")
        count=t(f"{int(r.trades):,}건",f"{int(r.trades):,} trades",f"{int(r.trades):,} giao dịch")
        # Color distinguishes returns without implying a forecast or a guarantee.
        color="positive" if r.avg>=0 else "negative"
        cards.append(f'<div class="msq-return-card"><b>{label}</b><strong class="{color}">{avg}</strong><small>{win} · {count}</small></div>')
    st.markdown('<div class="msq-return-grid">'+"".join(cards)+'</div>',unsafe_allow_html=True)
    st.caption(t(f"매수 당시 점수 기준 아님 · 완료 거래 평균 · 3,000억 원 기준 · 편도 비용 {fee}. 표본 편향 가능. 실제 투자·가치선 수익률이 아닙니다. 세금·슬리피지·환율 미반영.",
                 f"Not entry-date scores · closed-trade mean · prior KRW 300bn cap floor · cost {fee}/side. Sample bias; not realized or valuation-line returns. Taxes, slippage and FX excluded.",
                 f"Không phải điểm lúc mua · TB giao dịch đã đóng · ngưỡng vốn hóa cũ 300 tỷ KRW · phí {fee}/chiều. Lệch mẫu; không phải lợi nhuận thực tế hay đường định giá. Chưa gồm thuế, trượt giá và tỷ giá."))
    st.button(t("검증 결과 자세히","View backtest details","Xem chi tiết kiểm định"),key="home_research",on_click=open_research)

def open_research():
    st.session_state.view=2
    st.session_state["backtest_view"]="batch"
