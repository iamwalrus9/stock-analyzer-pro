"""Public, entry-date US pilot results; fail closed on unreconciled records."""
from pathlib import Path
import numpy as np
import pandas as pd
import streamlit as st
from us_pit import SCORE_MIN, QUALITY_MIN, DISCOUNT_MIN, HORIZONS, END, START, FEE_BPS, CAP_MIN_USD

@st.cache_data(show_spinner=False)
def load_results(path=None):
    root=Path(path) if path else Path(__file__).parent
    s=pd.read_csv(root/"us_pit_snapshot.csv").sort_values("days")
    c=pd.read_csv(root/"us_pit_coverage.csv")
    a=pd.read_csv(root/"us_pit_trades.csv")
    if len(s)!=2 or tuple(s.days)!=HORIZONS or not s.market.eq("US").all() or not s.score_min.eq(SCORE_MIN).all():
        raise ValueError("Invalid study metadata")
    if len(c)!=100 or c.name.duplicated().any() or not s.universe.eq(len(c)).all():
        raise ValueError("Invalid historical universe")
    if not s.processed.eq(c.status.eq("processed").sum()).all() or not s.eligible_months.eq(c.eligible_months.sum()).all():
        raise ValueError("Invalid coverage")
    if not s["asof"].eq(END.strftime("%Y-%m-%d")).all():
        raise ValueError("Invalid cutoff")
    if not a.empty:
        dates=a[["filing_date","decision","entry","exit"]].apply(pd.to_datetime,errors="raise")
        if not (dates.filing_date.lt(dates.decision)&dates.decision.lt(dates.entry)&dates.entry.lt(dates.exit)&dates.exit.le(END)).all():
            raise ValueError("Invalid point-in-time trades")
        if not (a.score.ge(SCORE_MIN)&a.quality.ge(QUALITY_MIN)&a.discount.ge(DISCOUNT_MIN)&a.days.isin(HORIZONS)&np.isfinite(a.return_pct)).all():
            raise ValueError("Invalid eligible trades")
        if not set(a.ticker).issubset(set(c.loc[c.status.eq("processed"),"ticker"])):
            raise ValueError("Invalid traded universe")
    for r in s.itertuples(index=False):
        g=a[a.days.eq(r.days)]
        n=len(g); wins=int(g.return_pct.gt(0).sum())
        if (r.trades,r.wins,r.trade_stocks)!=(n,wins,g.ticker.nunique()):
            raise ValueError("Invalid trade counts")
        if n:
            if not np.isclose(r.avg,g.return_pct.mean()) or not np.isclose(r.winrate,100*wins/n):
                raise ValueError("Invalid reported returns")
        elif pd.notna(r.avg) or pd.notna(r.winrate):
            raise ValueError("No trades cannot imply 0% return")
    return s,c,a

def render_us_pit(t,full=False,details=False):
    st.subheader(t("미국 · MyStockQuant 80점 이상","US · MyStockQuant score 80+","Mỹ · MyStockQuant từ 80 điểm"))
    try:
        s,c,a=load_results()
    except (OSError,ValueError,KeyError,TypeError):
        st.info(t("미국 당시 기준 검증자료 없음","Entry-date US research unavailable","Chưa có kiểm định tại thời điểm mua"))
        return
    n=int(s.iloc[0].processed); total=len(c)
    st.caption(t(f"2016.12–2026.12 · 당시 공시 기준 · {n}/{total}종목 점수 산출 가능",
                 f"Dec 2016–Dec 2026 · filings at the time · {n}/{total} stocks scorable",
                 f"12/2016–12/2026 · công bố tại thời điểm đó · {n}/{total} mã có điểm"))
    cards=[]
    for r in s.itertuples(index=False):
        label=f"{r.days//21}"+t("개월"," months"," tháng")
        avg=f"{r.avg:+.1f}%" if r.trades else "—"
        color=("positive" if r.avg>=0 else "negative") if r.trades else ""
        status=t(f"승률 {r.winrate:.1f}% · {r.trades}건",f"Win {r.winrate:.1f}% · {r.trades} trades",f"Thắng {r.winrate:.1f}% · {r.trades} GD") if r.trades else t("완료 거래 없음","No completed trades","Chưa có GD hoàn tất")
        cards.append(f'<div class="msq-return-card"><b>{label}</b><strong class="{color}">{avg}</strong><small>{status}</small></div>')
    st.markdown('<div class="msq-return-grid">'+"".join(cards)+'</div>',unsafe_allow_html=True)
    if s.trades.min()<10:
        st.caption(t("표본 부족 · 수익률 검증 진행 중","Insufficient sample · validation in progress","Mẫu chưa đủ · đang kiểm định"))
    st.caption(t("고정 표본의 완료 거래 평균 · 편도 비용 0.15% · 표본 편향 가능. 실제 투자 수익률이 아닙니다.",
                 "Mean of closed trades in a fixed sample · 0.15% per side · possible sample bias; not realized investment returns.",
                 "Trung bình GD đã đóng trong mẫu cố định · phí 0,15% mỗi chiều · có thể lệch mẫu; không phải lợi nhuận thực tế."))
    if not details:return
    with st.expander(t("검증 범위 및 데이터","Study scope & data","Phạm vi và dữ liệu")):
        st.write(t("2016년 SEC에 보고된 미국 S&P 500 추종 펀드 구성종목 중 사전 고정 100종목. 매수 시점 이전에 제출된 연간 10-K 공시만 사용합니다. 월말 80점·품질 60점·저평가 10% 이상 및 기존 재무 필터, 시가총액 5천만 달러 이상을 충족하면 다음 거래일 시가 매수합니다. 252/504거래일 보유 후 시가 매도합니다.",
                   "100 preselected holdings from a 2016 SEC-filed US S&P 500 tracking fund report. Only annual 10-K filings available before the decision are used. Month-end score ≥80, quality ≥60, discount ≥10%, existing financial gates and market cap ≥USD 50m; buy next open, sell after 252/504 sessions.",
                   "100 mã cố định từ báo cáo quỹ theo S&P 500 nộp SEC năm 2016. Chỉ dùng 10-K đã nộp trước quyết định. Cuối tháng điểm ≥80, chất lượng ≥60, chiết khấu ≥10%, điều kiện tài chính và vốn hóa ≥50 triệu USD; mua phiên sau, bán sau 252/504 phiên."))
        st.caption(t("전체 미국 시장 검증 아님 · 금융/리츠 별도 · 종목 식별/공시 누락 · EV 추정 · 세금·슬리피지·환율 제외. 수익률 보장 없음.",
                     "Not a full US-market test · financials/REITs separate · missing identity/filings · estimated EV · excludes tax, slippage, FX. No return guarantee.",
                     "Không phải toàn thị trường Mỹ · tài chính/REIT tách riêng · thiếu định danh/báo cáo · EV ước tính · chưa gồm thuế, trượt giá, tỷ giá."))
        counts=c.status.value_counts()
        labels={"processed":t("점수 산출 가능","Scorable","Có điểm"),"finance_separate":t("금융·리츠 별도","Financials/REITs","Tài chính/REIT"),"historical_identity_missing":t("과거 법인 식별 불가","Historical identity missing","Thiếu định danh cũ"),"price_identity_missing":t("가격 종목 식별 불가","Price identity missing","Thiếu định danh giá"),"financial_criteria_failed":t("재무 조건 미충족","Financial gates failed","Không đạt tài chính"),"financial_data_missing":t("재무 데이터 부족","Financial data missing","Thiếu tài chính"),"filings_missing":t("공시 자료 부족","Filings missing","Thiếu công bố"),"source_missing":t("원본 자료 부족","Source missing","Thiếu nguồn"),"price_coverage_missing":t("가격 이력 부족","Price coverage missing","Thiếu lịch sử giá")}
        st.table(pd.DataFrame({t("구분","Status","Trạng thái"):[labels.get(k,k) for k in counts.index],t("종목 수","Stocks","Số mã"):counts.values}))
        st.caption(t("자료: 미국 SEC 공시 및 과거 가격 자료. 2016년에 공개된 고정 표본이며 2026년 점수로 소급 선정하지 않았습니다.",
                     "Sources: SEC filings and historical prices. Fixed sample disclosed in 2016; no selection by 2026 scores.",
                     "Nguồn: công bố SEC và giá lịch sử. Mẫu cố định công bố năm 2016, không chọn theo điểm 2026."))
        if full:
            st.dataframe(c,hide_index=True)
            st.download_button(t("검증 범위 CSV","Coverage CSV","CSV phạm vi"),c.to_csv(index=False).encode("utf-8-sig"),"us_pit_coverage.csv",key="us_pit_coverage")
            st.download_button(t("완료 거래 CSV","Closed trades CSV","CSV giao dịch"),a.to_csv(index=False).encode("utf-8-sig"),"us_pit_trades.csv",key="us_pit_trades")
