from pathlib import Path

import pandas as pd
import streamlit as st

from ranking import FACTORS, rank
from universe import directory
from display_units import table_unit
from eligibility import gate_frame
from technical_scan import render_technical_scan, render_track_research
from risk_lab import render_risk_lab
from point_in_time import render_pit_lab


@st.cache_data(show_spinner=False)
def snapshot():
    base = directory()
    saved = pd.read_csv(Path(__file__).with_name("screen.csv.gz"), dtype={"code":str}, keep_default_na=False,
                        na_values={key:[""] for key in FACTORS + ["multiple","fy"]})
    if set(saved.code) != set(base.code):
        raise ValueError("Directory and screening snapshot differ")
    return base.merge(saved, on="code", validate="1:1")


def open_ranked(codes, key="ranked"):
    from watchlist import open_company
    state = st.session_state[key]["selection"]
    rows, cells = state.get("rows", []), state.get("cells", [])
    pos = cells[0][0] if cells else rows[0] if rows else None
    if isinstance(pos, int) and 0 <= pos < len(codes):
        open_company(codes[pos])


def market_name(t,market):
    return {"KR":t("한국","South Korea","Hàn Quốc"),"US":t("미국","United States","Hoa Kỳ"),
            "ALL":t("전체","All","Tất cả")}[market]


def render(t, labels, weights, target, data, page="ranking"):
    screening=page=="screen"
    st.subheader(t("종목 스크리너","Stock screener","Bộ lọc cổ phiếu") if screening else
                 t("국가별 우량주 랭킹","Country rankings","Xếp hạng theo quốc gia"))
    if screening:
        cols=st.columns(3)
        saved_market,saved_quality,saved_discount=st.session_state.get("filters",(0,60,10))
        market=cols[0].selectbox(t("시장","Market","Thị trường"),["ALL","KR","US"],
                    index=saved_market,format_func=lambda k:market_name(t,k),key="filter_market")
        quality=cols[1].slider(t("최소 품질 점수","Minimum quality","Chất lượng tối thiểu"),0,100,saved_quality,key="filter_quality")
        discount=cols[2].slider(t("최소 할인율 (%)","Minimum discount (%)","Chiết khấu tối thiểu (%)"),0,100,saved_discount,key="filter_discount")
        st.session_state.filters=({"KR":1,"US":2}.get(market,0),quality,discount)
    else:
        saved=st.session_state.get("_rank_country","KR")
        market=st.selectbox(t("국가","Country","Quốc gia"),["KR","US"],index=int(saved=="US"),
                format_func=lambda k:market_name(t,k),key="rank_country")
        st.session_state["_rank_country"]=market
        quality,discount=60,10
        st.caption(t("순위 기준: 품질 60점 이상 · EV 할인율 10% 이상. 별도 조건 검색은 스크리너에서.",
                     "Ranking: quality ≥60 · EV discount ≥10%. Use the screener for custom filters.",
                     "Xếp hạng: chất lượng ≥60 · chiết khấu EV ≥10%. Tùy chỉnh trong bộ lọc."))
        st.caption(t("지원 시장: 한국 · 미국 (베트남 시장 데이터 미연동)",
                     "Markets: South Korea · United States (Vietnam market not connected)",
                     "Thị trường: Hàn Quốc · Hoa Kỳ (chưa kết nối dữ liệu Việt Nam)"))
    if market in ("KR","US"):
        data = data[data.market == market]
    if not sum(weights[k] for k in FACTORS):
        st.warning(t("품질 가중치를 하나 이상 설정하세요.","Set a positive quality weight.",
                     "Chọn ít nhất một trọng số chất lượng dương."))
        return
    data = gate_frame(data)
    verified=data[data.gate.eq("pass")]
    unknown=data[data.gate.eq("missing") & data.reason.eq("ok")]
    finance=data[data.gate.eq("finance")]
    result=rank(verified,weights,target,quality,discount)
    verified_ranked=result.copy()
    st.caption(t("재무 기준: 시가총액 3,000억 원 이상 · ROE 5% 이상 · 부채비율 200% 이하 · 영업이익 흑자. 금융주 별도.",
                 "Financial screen: KRW 300bn equivalent market cap, ROE ≥5%, debt/equity ≤200%, positive operating profit. Finance separate.",
                 "Tiêu chí tài chính: vốn hóa tương đương 300 tỷ KRW, ROE ≥5%, nợ/vốn ≤200%, lợi nhuận hoạt động dương. Tách tài chính."))
    st.caption(t("재무 통과","Financial pass","Đạt tài chính")+f" {len(verified):,} · "+
               t("재무 미검증 (평가 가능)","Unverified (scorable)","Chưa xác minh (có điểm)")+f" {len(unknown):,} · "+
               t("금융주 별도","Finance separate","Tài chính riêng")+f" {len(finance):,}")
    if verified.empty and not unknown.empty and not screening:
        st.warning(t("시가총액·ROE·업종 등 검증 자료가 없는 저장본입니다. 아래는 참고 순위이며 우량주 필수 조건 충족으로 분류하지 않습니다.",
                     "Saved data lack cap, ROE or sector verification. The ranking below is reference only, not financially qualified.",
                     "Dữ liệu lưu thiếu vốn hóa, ROE hoặc ngành. Xếp hạng dưới đây chỉ tham khảo, không xác nhận đủ tiêu chí."))
        result=rank(unknown,weights,target,quality,discount)
    elif not unknown.empty:
        st.caption(t("재무 미검증 종목은 후보에서 제외됩니다.","Unverified securities are excluded from candidates.","Mã chưa xác minh bị loại khỏi danh sách."))
    st.markdown(f"**{len(result):,} / {len(data):,}** · {target}× " +
                t("영업이익","operating income","lợi nhuận hoạt động"))
    # Show the actual mandatory financial inputs, not just the derived score.
    # CSV columns retain the unscaled currency value; the UI uses trillions of KRW.
    for field in ("cap_krw","roe_pct","debt_pct"):
        if field not in result:
            result[field]=float("nan")
    keys = ["code","name","market","score","quality","discount","cap_krw","roe_pct","debt_pct","multiple","fy",*FACTORS,"valuation"]
    titles = [t("코드","Code","Mã"),t("기업","Company","Doanh nghiệp"),
              t("시장","Market","Thị trường"),t("종합","Score","Điểm"),
              t("품질","Quality","Chất lượng"),t("할인율 %","Discount %","Chiết khấu %"),
              t("시총 (원 환산)","Cap (KRW equivalent)","Vốn hóa (quy đổi KRW)"),"ROE %",t("부채비율 %","Debt/equity %","Nợ/vốn %"),
              t("EV/영업이익","EV/operating income","EV/LN hoạt động"),"FY",*labels]
    raw_table = result[keys].copy()
    raw_table.columns = titles
    show_factors=st.checkbox(t("세부 평가 점수 표시","Show factor scores","Hiện điểm thành phần"),key="show_screen_factors" if screening else "show_rank_factors")
    table = result[keys if show_factors else keys[:-len(FACTORS)-1]].round(1)
    table["cap_krw"]=(result.cap_krw/1e12).round(2)
    table["fy"] = table.fy.astype("Int64")
    shown_titles=dict(zip(keys,titles)); shown_titles["cap_krw"]=t("시총 (조 원)","Cap (T KRW)","Vốn hóa (nghìn tỷ KRW)")
    table=table.rename(columns=shown_titles)
    table.index.name = "#"
    if table.empty:
        if screening and not unknown.empty and verified.empty:
            st.warning(t("재무 검증 자료가 부족해 검색 후보를 확정할 수 없습니다.",
                         "Financial verification is insufficient; unverified stocks are not screening candidates.",
                         "Thiếu xác minh tài chính; không đưa mã chưa xác minh vào ứng viên."))
        st.info(t("조건을 충족한 종목이 없습니다.","No matches.","Không có kết quả phù hợp."))
    else:
        st.caption(t("종목을 클릭하면 상세 분석으로 이동합니다.",
                     "Select a stock to open its analysis.", "Chọn một mã để xem phân tích."))
        table_unit(t, t("점수 · % · 조 원 · 배","Points · % · T KRW · multiple","Điểm · % · nghìn tỷ KRW · hệ số"))
        st.dataframe(table, width="stretch", height=min(490, 40+35*len(table)),
                     column_config={shown_titles["cap_krw"]:st.column_config.NumberColumn(format="%.2f")},
                     key="screened" if screening else "ranked", selection_mode=["single-row", "single-cell"],
                     on_select=lambda: open_ranked(result.code.tolist(),"screened" if screening else "ranked"))
        st.download_button(t("후보 CSV","Candidates CSV","CSV ứng viên") if screening else t("순위 CSV","Ranking CSV","Tải xếp hạng CSV"),
                           raw_table.to_csv().encode("utf-8-sig"),"candidates.csv" if screening else "ranking.csv")
    if not screening:
        return
    render_technical_scan(t,verified_ranked,tuple(data.groupby("market")["asof"].first().items()))
    with st.expander(t("금융주 · 제외 · 데이터 누락","Finance · exclusions · missing data","Tài chính · loại trừ · dữ liệu thiếu")):
        if not finance.empty:
            st.write(t("금융주는 EV/영업이익 일반기업 순위에 포함하지 않습니다.",
                       "Financial companies are not included in the general EV/operating-profit ranking.",
                       "Doanh nghiệp tài chính không thuộc xếp hạng EV/lợi nhuận hoạt động chung."))
            table_unit(t,t("조 원 · %","T KRW · %","Nghìn tỷ KRW · %"))
            st.dataframe(finance[["code","name","market","cap_krw","roe_pct"]].assign(cap_krw=lambda f:f.cap_krw/1e12).rename(columns={"cap_krw":t("시총 (조 원)","Cap (T KRW)","Vốn hóa (nghìn tỷ KRW)"),"roe_pct":"ROE %"}).round(2),hide_index=True,width="stretch")
        reasons=data.groupby(["gate","reason"]).size().rename(t("종목 수","Count","Số mã")).reset_index()
        st.dataframe(reasons,hide_index=True,width="stretch")
        st.download_button(t("전체 검증 결과 CSV","Full screening audit CSV","CSV kiểm tra toàn bộ"),
                           data.to_csv(index=False).encode("utf-8-sig"),"screening_audit.csv")
        st.caption(t("거래정지·관리종목·우선주 공식 지정 정보는 아직 완전히 연동되지 않았습니다. 알려진 정지와 비대상 명칭은 제외합니다.",
                     "Official halt, management designation and preferred-share coverage is incomplete. Known halts and instrument-name matches are excluded.",
                     "Chưa đầy đủ dữ liệu chính thức về đình chỉ, cảnh báo và cổ phiếu ưu đãi. Loại các trường hợp đã biết và tên phù hợp."))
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



def render_research(t,weights,target,data):
    st.subheader(t("전체 전략 연구","Portfolio strategy research","Nghiên cứu chiến lược danh mục"))
    market=st.selectbox(t("연구 시장","Research market","Thị trường nghiên cứu"),["ALL","KR","US"],
                        format_func=lambda k:market_name(t,k),key="research_country")
    if market!="ALL":
        data=data[data.market.eq(market)]
    data=gate_frame(data)
    if not sum(weights[k] for k in FACTORS):
        st.warning(t("품질 가중치를 하나 이상 설정하세요.","Set a positive quality weight.","Chọn ít nhất một trọng số chất lượng dương."))
        candidates=data.iloc[:0]
    else:
        _,q,d=st.session_state.get("filters",(0,60,10))
        candidates=rank(data[data.gate.eq("pass")],weights,target,q,d)
    st.caption(t("현재 재무 검증 후보","Current verified candidates","Ứng viên hiện tại đã xác minh")+f" · {len(candidates):,}")
    window=tuple(data.groupby("market")["asof"].first().items())
    render_track_research(t,candidates,window)
    render_risk_lab(t,candidates,window)
    render_pit_lab(t)
