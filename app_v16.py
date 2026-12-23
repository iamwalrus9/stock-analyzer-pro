import streamlit as st
import pandas as pd
import numpy as np
from pathlib import Path
from quality_engine import score_company, weighted_score, DEFAULT_WEIGHTS

st.set_page_config(page_title="MyStockQuant",layout="wide")
lang=st.sidebar.selectbox("Language / 언어 / Ngôn ngữ",["한국어","English","Tiếng Việt"])
i=["한국어","English","Tiếng Việt"].index(lang)
def t(a,b,c): return (a,b,c)[i]
st.title("MyStockQuant")
st.caption(t("기업의 질과 가격을 분석합니다","Understand business quality and valuation","Phân tích chất lượng và định giá doanh nghiệp"))
root=Path(__file__).resolve().parent
files=sorted((root/"financial_data").glob("*.csv"))
names={"120030":("조선선재","Chosun Welding"),"005930":("삼성전자","Samsung Electronics"),"035420":("네이버","NAVER")}
if not files:
    st.error(t("재무 데이터 없음","No financial data","Không có dữ liệu tài chính")); st.stop()
f=st.selectbox(t("기업 검색","Find a company","Tìm doanh nghiệp"),files,format_func=lambda p: names.get(p.stem,(p.stem,p.stem))[0 if i==0 else 1]+" · "+p.stem)
d=pd.read_csv(f,dtype={"receipt":str}).sort_values("year")
labels=dict(zip(DEFAULT_WEIGHTS,[t("수익성","Profitability","Khả năng sinh lời"),t("성장성","Growth","Tăng trưởng"),t("재무건전성","Financial strength","Sức khỏe tài chính"),t("이익 안정성","Earnings stability","Ổn định lợi nhuận"),t("가격 매력도","Valuation","Định giá")]))
with st.sidebar.expander(t("평가 가중치","Scoring weights","Trọng số"),expanded=True):
    weights={k:st.slider(labels[k],0,100,v,5,key=k) for k,v in DEFAULT_WEIGHTS.items()}
scores=score_company(d)
score,coverage=weighted_score(scores,weights)
a,b,c=st.tabs([t("기업 개요","Overview","Tổng quan"),t("재무 실적","Financials","Tài chính"),t("평가 방법","Methodology","Phương pháp")])
with a:
    st.subheader(names.get(f.stem,(f.stem,f.stem))[0 if i==0 else 1])
    x,y=st.columns(2)
    x.metric(t("잠정 종합점수","Provisional score","Điểm tạm tính"),f"{score:.1f}/100" if np.isfinite(score) else "—")
    y.metric(t("평가 데이터 충족률","Weighted coverage","Độ phủ dữ liệu"),f"{coverage:.0%}")
    for k,v in scores.items():
        st.write(labels[k],f"{v:.1f}/100" if np.isfinite(v) else "—")
        if np.isfinite(v): st.progress(v/100)
    st.info(t("가격 평가는 검증된 역사적 배수 확보 후 제공됩니다.","Valuation awaits verified historical multiples.","Định giá cần dữ liệu hệ số lịch sử đã xác minh."))
with b:
    unit=100000000
    chart=d.set_index("year")[["revenue","operating","profit"]]/unit
    chart.columns=[t("매출","Revenue","Doanh thu"),t("영업이익","Operating profit","Lợi nhuận hoạt động"),t("순이익","Net income","Lợi nhuận ròng")]
    st.caption(t("단위: 억 원","Unit: KRW 100 million","Đơn vị: 100 triệu KRW"))
    st.line_chart(chart)
    st.dataframe(chart,use_container_width=True)
    st.download_button("CSV",d.to_csv(index=False).encode("utf-8-sig"),file_name=f.name)
with c:
    st.write(t("최근 5개 연도 재무 기반의 독립적인 규칙형 평가입니다. 수익률 예측 모델이 아닙니다.","Independent rule-based scoring using the latest five annual observations. Not a return prediction model.","Chấm điểm theo quy tắc độc lập dựa trên năm năm tài chính gần nhất. Không dự báo lợi suất."))
    st.write(t("유효 가중치 80% 이상일 때만 점수를 표시하며 누락 항목은 제외하고 재정규화합니다.","Scores require at least 80% weighted coverage; missing factors are excluded and weights renormalized.","Chỉ hiển thị điểm khi độ phủ trọng số đạt 80%; loại bỏ dữ liệu thiếu và chuẩn hóa lại trọng số."))
    st.caption("Source: OpenDART / stored annual CSV")
