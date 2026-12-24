"""Fast public landing page using the checked-in historical research snapshot."""
from pathlib import Path
import pandas as pd
import streamlit as st

from display_units import table_unit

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


def home_content(t,weights,target):
    st.subheader(t("기업을 평가하는 기준","How we value a business","Cách đánh giá doanh nghiệp"))
    criteria=[
        (t("수익성","Profitability","Sinh lời"),"profitability",t("ROE · 영업이익률","ROE · operating margin","ROE · biên lợi nhuận")),
        (t("성장성","Growth","Tăng trưởng"),"growth",t("매출 · 순이익 성장","Revenue · profit growth","Tăng doanh thu · lợi nhuận")),
        (t("재무 건전성","Balance sheet","Tài chính"),"strength",t("부채비율","Debt / equity","Nợ / vốn")),
        (t("안정성","Stability","Ổn định"),"stability",t("이익 변동성","Earnings variability","Biến động lợi nhuận")),
        (t("가치 여유율","Valuation","Định giá"),"valuation",t("EV 대비 추정가치","Estimated value vs EV","Giá trị so với EV"))]
    total=sum(weights.values())
    cards=[]
    for label,key,detail in criteria:
        share=weights[key]/total*100 if total else 0
        cards.append(f'<div class="msq-factor"><strong>{share:.0f}%</strong><b>{label}</b><small>{detail}</small></div>')
    st.markdown('<div class="msq-factor-grid">'+"".join(cards)+'</div>',unsafe_allow_html=True)
    st.caption(t("시가총액 3,000억 원 이상 · ROE 5% 이상 · 부채비율 200% 이하 · 영업이익 흑자. 금융주 별도.",
                 "KRW 300bn equivalent market cap · ROE ≥5% · debt/equity ≤200% · positive operating profit. Finance separate.",
                 "Vốn hóa tương đương 300 tỷ KRW · ROE ≥5% · nợ/vốn ≤200% · lợi nhuận hoạt động dương. Tách tài chính."))
    st.write(t("추정 EV = 연간 영업이익 × 목표 배수","Estimated EV = annual operating profit × target multiple",
               "EV ước tính = lợi nhuận hoạt động năm × hệ số mục tiêu")+f" · **{target:g}×**")
    st.caption(t("MyStockQuant Line은 추정 EV를 현재 자본구조로 주당 가치로 환산합니다. 가중치와 배수는 직접 변경할 수 있습니다.",
                 "MyStockQuant Line converts modeled EV into a per-share value using the current capital structure. Weights and multiple are adjustable.",
                 "MyStockQuant Line quy đổi EV ước tính sang giá trị mỗi cổ phiếu theo cơ cấu vốn hiện tại. Có thể chỉnh trọng số và hệ số."))

    st.subheader(t("10년 전략 검증 예시","10-year strategy research examples","Ví dụ kiểm định chiến lược 10 năm"))
    try:
        demo=performance_examples()
    except (OSError,ValueError,KeyError):
        st.info(t("저장된 과거 연구자료를 불러올 수 없습니다.","Saved research is unavailable.","Không thể tải kết quả nghiên cứu đã lưu."))
        return
    if demo.empty:
        st.info(t("해당 검증 결과 없음","No matching research","Không có kết quả phù hợp"))
        return
    st.caption(t("전략 A 장기 바닥 신호 · 24/36개월 보유 · 비용 포함 · 저장된 고정 후보 연구 (현재 설정과 별개)",
                 "Strategy A long-term base signal · 24/36-month holds · costs included · saved fixed-candidate research, independent of current settings",
                 "Tín hiệu A đáy dài hạn · giữ 24/36 tháng · đã gồm phí · kết quả ứng viên cố định, độc lập cài đặt hiện tại"))
    columns=st.columns(2)
    for col,market,country,proxy in zip(columns,["KR","US"],
        [t("한국","South Korea","Hàn Quốc"),t("미국","United States","Hoa Kỳ")],["KODEX 200","SPY"]):
        d=demo[demo.market.eq(market)]
        with col:
            st.markdown(f"**{country} · {proxy}**")
            if d.empty:
                st.caption(t("검증 자료 없음","No research available","Không có dữ liệu"))
                continue
            first=d.iloc[0]
            n=int(first["sleeves"])
            day=first["asof"]
            fee=f'{first["fee_bps"]/100:.2f}%'
            st.caption(t(f"{n}종목 · 기준일 {day} · 편도 비용 {fee}",
                         f"{n} stocks · {day} · Cost {fee}/side",
                         f"{n} mã · {day} · Phí {fee}/chiều"))
            # Show both preset horizons, including the weaker results; no best-case cherry picking.
            cards=st.columns(2)
            for j,days in enumerate([504,756]):
                part=d[d.days.eq(days)]
                if part.empty: continue
                r=part.iloc[0]
                cards[j].metric(f"{int(days/21)}{t('개월','m',' tháng')} CAGR",f"{r.cagr:.1f}%",
                    f"{r.cagr-r.benchmark_cagr:+.1f}%p vs ETF")
            table=pd.DataFrame({
                t("보유","Hold","Giữ"):d.days.map(lambda n:f"{int(n/21)}{t('개월','m',' tháng')}"),
                "CAGR":d.cagr.map(lambda n:f"{n:.1f}"),
                "ETF":d.benchmark_cagr.map(lambda n:f"{n:.1f}"),
                t("동일종목 보유","Same stocks","Cùng mã"):d.same_stock_cagr.map(lambda n:f"{n:.1f}"),
                "MDD":d.mdd.map(lambda n:f"{n:.1f}"),
                t("승률","Win","Thắng"):d.winrate.map(lambda n:f"{n:.1f}"),
            })
            table_unit(t,"%")
            st.table(table,hide_index=True,border="horizontal")
    st.caption(t("CAGR=연복리 수익률 · MDD=최대 낙폭 · 승률=완료 거래 중 수익 거래 비율.",
                 "CAGR = annualized compound return · MDD = maximum drawdown · win rate = profitable closed trades.",
                 "CAGR = lợi nhuận kép năm · MDD = giảm tối đa · thắng = tỷ lệ giao dịch đã đóng có lãi."))
    st.warning(t("가치선 단독 수익률이 아닌 기술적 진입전략의 과거 시뮬레이션입니다. 현재 후보군을 과거에 적용해 선택·생존 편향이 있으며, 동일 종목 단순보유보다 낮은 결과도 있습니다. 세금·슬리피지·환율 미반영. 미래 수익 보장 없음.",
                 "These are historical simulations of technical entries, not returns of the valuation line alone. Today's candidate selection creates selection and survivorship bias; some results trail same-stock buy and hold. No taxes, slippage or FX. No guarantee of future returns.",
                 "Đây là mô phỏng lịch sử tín hiệu kỹ thuật, không phải lợi nhuận riêng đường định giá. Chọn ứng viên hiện tại gây thiên lệch lựa chọn/sống sót; một số kết quả thấp hơn mua giữ cùng mã. Chưa gồm thuế, trượt giá, tỷ giá. Không đảm bảo lợi nhuận tương lai."))
    st.button(t("전체 전략 검증 보기","Explore all strategy research","Xem toàn bộ kiểm định"),key="home_research",on_click=open_research)

def open_research():
    st.session_state.view=2
    st.session_state["backtest_view"]="batch"
