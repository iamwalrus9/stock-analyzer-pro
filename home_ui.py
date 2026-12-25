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
    from us_pit_ui import render_us_pit
    render_us_pit(t)
    st.button(t("검증 결과 자세히","View backtest details","Xem chi tiết kiểm định"),key="home_research",on_click=open_research)

def open_research():
    st.session_state.view=2
    st.session_state["backtest_view"]="batch"
