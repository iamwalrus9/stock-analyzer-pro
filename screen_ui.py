from pathlib import Path

import pandas as pd
import streamlit as st

from ranking import FACTORS, rank
from universe import directory
from display_units import table_unit


@st.cache_data(show_spinner=False)
def snapshot():
    base = directory()
    saved = pd.read_csv(Path(__file__).with_name("screen.csv.gz"), dtype={"code":str}, keep_default_na=False,
                        na_values={key:[""] for key in FACTORS + ["multiple","fy"]})
    if set(saved.code) != set(base.code):
        raise ValueError("Directory and screening snapshot differ")
    return base.merge(saved, on="code", validate="1:1")


def open_ranked(codes):
    from watchlist import open_company
    state = st.session_state["ranked"]["selection"]
    rows, cells = state.get("rows", []), state.get("cells", [])
    pos = cells[0][0] if cells else rows[0] if rows else None
    if isinstance(pos, int) and 0 <= pos < len(codes):
        open_company(codes[pos])


def render(t, labels, weights, target, data):
    st.subheader(t("저평가 우량주 랭킹","Quality & value ranking","Xếp hạng chất lượng và định giá"))
    cols = st.columns(3)
    saved_market, saved_quality, saved_discount = st.session_state.get("filters", (0,60,10))
    market = cols[0].selectbox(t("시장","Market","Thị trường"),
                               [t("전체","All","Tất cả"),"KR","US"], index=saved_market, key="filter_market")
    quality = cols[1].slider(t("최소 품질 점수","Minimum quality","Chất lượng tối thiểu"),0,100,saved_quality, key="filter_quality")
    discount = cols[2].slider(t("최소 할인율 (%)","Minimum discount (%)","Chiết khấu tối thiểu (%)"),0,100,saved_discount, key="filter_discount")
    st.session_state.filters = ({"KR":1,"US":2}.get(market,0),quality,discount)
    if market in ("KR","US"):
        data = data[data.market == market]
    if not sum(weights[k] for k in FACTORS):
        st.warning(t("품질 가중치를 하나 이상 설정하세요.","Set a positive quality weight.",
                     "Chọn ít nhất một trọng số chất lượng dương."))
        return
    result = rank(data,weights,target,quality,discount)
    st.markdown(f"**{len(result):,} / {len(data):,}** · {target}× " +
                t("영업이익","operating income","lợi nhuận hoạt động"))
    keys = ["code","name","market","score","quality","discount","multiple","fy",*FACTORS,"valuation"]
    titles = [t("코드","Code","Mã"),t("기업","Company","Doanh nghiệp"),
              t("시장","Market","Thị trường"),t("종합","Score","Điểm"),
              t("품질","Quality","Chất lượng"),t("할인율 %","Discount %","Chiết khấu %"),
              t("EV/영업이익","EV/operating income","EV/LN hoạt động"),"FY",*labels]
    table = result[keys].round(1)
    table["fy"] = table.fy.astype("Int64")
    table.columns = titles
    table.index.name = "#"
    if table.empty:
        st.info(t("조건을 충족한 종목이 없습니다.","No matches.","Không có kết quả phù hợp."))
    else:
        st.caption(t("종목을 클릭하면 상세 분석으로 이동합니다.",
                     "Select a stock to open its analysis.", "Chọn một mã để xem phân tích."))
        table_unit(t, t("점수 · % · 배","Points · % · multiple","Điểm · % · hệ số"))
        st.dataframe(table, width="stretch", height=min(490, 40+35*len(table)),
                     key="ranked", selection_mode=["single-row", "single-cell"],
                     on_select=lambda: open_ranked(result.code.tolist()))
        st.download_button(t("순위 CSV","Ranking CSV","Tải xếp hạng CSV"),
                           table.to_csv().encode("utf-8-sig"),"ranking.csv")
    with st.expander(t("연동 현황 · 계산 기준","Coverage & methodology","Độ phủ và phương pháp")):
        for field,label in zip(["quote_ok","fy_ok","ev_ok"],[t("시세","Price","Giá"),
                         t("연간 매출·영업이익·순이익","Annual sales, operating and net income",
                           "Doanh thu, lợi nhuận hoạt động và ròng năm"),"EV"]):
            st.write(f"{label}   {data[field].sum():,} / {len(data):,}")
        st.write(t(
            "상세 화면과 동일하게 최신 연간 영업이익률·분기 기준 ROE, 매출·순이익 전년비, 분기 부채비율, 순이익 증감률의 절댓값으로 품질을 평가합니다. 품질 가중치 80% 이상이 필요합니다. 할인율 = 1 − EV ÷ (영업이익 × 목표 배수). 할인율이 양수인 흑자 기업만 포함합니다.",
            "As in the detail view, quality uses annual operating margin, ROE, annual sales and profit growth, quarterly liabilities/equity and absolute annual profit change. Requires 80% quality coverage. Discount = 1 − EV / (operating income × target). Only profitable firms with a positive discount qualify.",
            "Như trang chi tiết, điểm dùng biên hoạt động năm, ROE, tăng trưởng doanh thu và lợi nhuận, nợ/vốn quý và độ biến động lợi nhuận năm. Cần độ phủ chất lượng 80%. Chiết khấu = 1 − EV / (lợi nhuận hoạt động × hệ số). Chỉ chọn doanh nghiệp có lãi và chiết khấu dương."))
        st.caption(t("가격이 7일보다 오래되거나 거래정지·비대상 증권·자료 부족인 경우 제외합니다. 투자 추천이 아닙니다.",
                     "Excludes stale prices over 7 days, halts, other instruments and incomplete data. Not investment advice.",
                     "Loại giá cũ hơn 7 ngày, mã đình chỉ, công cụ khác và dữ liệu thiếu. Không phải khuyến nghị đầu tư."))

