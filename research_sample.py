"""Frozen constituent-level evidence for the landing-page A strategy returns."""
from pathlib import Path
import numpy as np
import pandas as pd
import streamlit as st
from home_ui import holding_examples


@st.cache_data(show_spinner=False)
def sample_rows(path=None):
    path=Path(path) if path else Path(__file__).with_name("research_sample.csv")
    rows=pd.read_csv(path,dtype={"code":str})
    if rows.duplicated(["market","code","days"]).any() or set(rows.days)!={252,504,756}:
        raise ValueError("Duplicate or invalid sample horizons")
    summary=holding_examples()
    for h in summary.itertuples(index=False):
        g=rows[rows.days.eq(h.days)]
        if (len(g)!=h.companies or g.code.nunique()!=h.companies or
            g.groupby("market").code.nunique().to_dict()!={"KR":27,"US":54} or
            g.trades.sum()!=h.trades or g.wins.sum()!=h.wins or
            (g.trades<0).any() or (g.wins<0).any() or (g.wins>g.trades).any() or
            not np.isfinite(g.loc[g.trades.gt(0),"avg"]).all() or
            not np.isclose((g.avg*g.trades).sum()/h.trades,h.avg,atol=1e-5,rtol=0)):
            raise ValueError("Stock-level evidence does not reconcile")
    return rows


# A fixed, round-number high-score threshold, not optimized against returns.
HOME_SCORE_THRESHOLD=80


@st.cache_data(show_spinner=False)
def score_candidates(path=None):
    """The 121 candidates' scores at the original selection date, not entry-date scores."""
    path=Path(path) if path else Path(__file__).with_name("research_scores.csv")
    scores=pd.read_csv(path,dtype={"code":str})
    if len(scores)!=121 or scores.duplicated(["market","code"]).any():
        raise ValueError("Invalid frozen score cohort")
    if not scores.score.between(0,100).all() or scores["asof"].nunique()!=1:
        raise ValueError("Invalid frozen score or date")
    if scores["asof"].iloc[0]!=holding_examples()["asof"].iloc[0]:
        raise ValueError("Score and return snapshots differ")
    return scores.rename(columns={"score":"snapshot_score","asof":"score_asof"})


@st.cache_data(show_spinner=False)
def scored_rows():
    rows=sample_rows().merge(score_candidates(),on=["market","code"],how="left",validate="many_to_one")
    if rows.snapshot_score.isna().any():
        raise ValueError("Missing constituent score")
    return rows


@st.cache_data(show_spinner=False)
def score_examples(threshold=HOME_SCORE_THRESHOLD):
    """Completed-trade means for a retrospective score subset (not PIT performance)."""
    if not 0<=threshold<=100:
        raise ValueError("Invalid score threshold")
    candidates=score_candidates()
    rows=scored_rows()
    cohort=rows[rows.snapshot_score.ge(threshold)]
    total=int(candidates.snapshot_score.ge(threshold).sum())
    out=[]
    for h in holding_examples().itertuples(index=False):
        g=cohort[cohort.days.eq(h.days)]
        n=int(g.trades.sum())
        wins=int(g.wins.sum())
        if n==0:
            raise ValueError("No completed trades in score cohort")
        out.append(dict(days=h.days,avg=float((g.avg*g.trades).sum()/n),
                        trades=n,wins=wins,winrate=100*wins/n,
                        companies=len(g),candidates=total,asof=h.asof,
                        fee_bps=h.fee_bps))
    return pd.DataFrame(out)


def render_sample(t, full=False):
    try:
        rows=scored_rows()
        cohort=score_examples()
    except (OSError,ValueError,KeyError,TypeError):
        st.info(t("검증 종목 자료를 불러올 수 없습니다.","Sample details unavailable.","Không thể tải danh sách kiểm định."))
        return
    with st.expander(t("수익률 산정 기준 · 검증 종목","Return basis & sample","Cơ sở lợi nhuận và mẫu")):
        st.write(t("한국 27개 · 미국 54개. 2026-12-24 당시 시총 3,000억 원 이상 등 기존 재무·가치 필터로 선정한 121개 후보 중 장기 가격 자료 검증이 완료된 81개 종목입니다.",
                   "27 Korean and 54 US stocks. The 81 completed long-horizon price-history tests out of 121 candidates selected on 2026-12-24 using the former KRW 300bn cap and financial/value filters.",
                   "27 mã Hàn Quốc và 54 mã Mỹ. 81/121 ứng viên có dữ liệu giá dài hạn đủ để kiểm định, chọn ngày 24-12-2026 theo bộ lọc tài chính, định giá và vốn hóa cũ 300 tỷ KRW."))
        first=cohort.iloc[0]
        n,total=int(first.companies),int(first.candidates)
        st.write(t(f"기존 탐색적 연구: 2026-12-24 평가 기준 {HOME_SCORE_THRESHOLD}점 이상 후보 {total}개 중 검증 완료 {n}개 종목(매수 당시 점수 아님). 나머지 {total-n}개는 장기 가격 검증 미완료입니다.",
                   f"Legacy exploratory study: {n} completed stocks out of {total} candidates scoring {HOME_SCORE_THRESHOLD}+ on 2026-12-24 (not their score at entry); {total-n} did not complete the long-history test.",
                   f"Nghiên cứu cũ: {n}/{total} mã đạt từ {HOME_SCORE_THRESHOLD} điểm ngày 24-12-2026 có kiểm định hoàn tất (không phải điểm tại lúc mua); {total-n} mã chưa hoàn tất." ))
        st.write(t("A 장기 바닥 기술 신호 다음 거래일 시가에 매수, 252·504 거래일 보유 후 시가 청산. 매수·매도 각각 0.15% 비용을 반영한 완료 거래 수익률의 산술평균입니다. 승률은 순수익이 양수인 거래 비율입니다.",
                   "Buy at the next open after the A long-base technical signal and exit at the open after 252 or 504 sessions. Arithmetic mean of closed trades after 0.15% costs each side; win rate is the share of positive net trades.",
                   "Mua lúc mở cửa phiên sau tín hiệu kỹ thuật A, bán lúc mở cửa sau 252 hoặc 504 phiên. Trung bình số học lợi nhuận giao dịch đã đóng, phí 0,15% mỗi chiều; tỷ lệ thắng là tỷ lệ giao dịch có lãi."))
        st.caption(t("현재 후보를 과거에 적용한 탐색적 검증입니다. 가치선 기준 매매/실제 포트폴리오 성과가 아니며, 표본 편향과 세금·슬리피지·환율 미반영의 한계가 있습니다.",
                     "Exploratory historical tests on current candidates. Not valuation-line trading or actual portfolio performance; sample bias and excluded taxes, slippage and FX.",
                     "Kiểm định thăm dò quá khứ trên ứng viên hiện tại, không phải giao dịch theo đường định giá hay lợi nhuận danh mục thực tế; lệch mẫu, chưa gồm thuế, trượt giá và tỷ giá."))
        if not full:
            st.caption(t("전체 종목별 검증 결과는 로그인 후 확인할 수 있습니다.",
                         "Sign in to view the full stock-level sample.","Đăng nhập để xem toàn bộ kết quả theo mã."))
            return
        market=st.radio(t("국가","Market","Thị trường"),["KR","US"],format_func=lambda k:t("한국","Korea","Hàn Quốc") if k=="KR" else t("미국","US","Mỹ"),horizontal=True,key="sample_market")
        d=rows[rows.market.eq(market)&rows.days.isin([252,504])]
        view=d.pivot(index=["code","name","snapshot_score"],columns="days",values=["trades","avg"]).reset_index()
        view.columns=[t("티커","Ticker","Mã"),t("종목","Stock","Cổ phiếu"),t("당시 저장 점수","Snapshot score","Điểm đã lưu"),
                      t("12개월 거래","12m trades","GD 12 tháng"),t("24개월 거래","24m trades","GD 24 tháng"),
                      t("12개월 평균 %","12m mean %","TB 12 tháng %"),t("24개월 평균 %","24m mean %","TB 24 tháng %")]
        st.dataframe(view.round(1),hide_index=True,width="stretch")
        st.download_button(t("전체 검증 종목 CSV","Full sample CSV","CSV toàn bộ mẫu"),
                           rows.to_csv(index=False).encode("utf-8-sig"),"research_sample.csv",key="sample_csv")
