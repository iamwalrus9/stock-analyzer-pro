import streamlit as st
import pandas as pd
import numpy as np
import requests
import time
import zipfile
import io
import xml.etree.ElementTree as ET
import yfinance as yf
import plotly.graph_objects as go

from pathlib import Path

@st.cache_data(show_spinner=False)
def read_saved(path, modified):
    return pd.read_csv(path)

def annual_kr(ticker, progress):
    code=ticker.split('.')[0]
    if not (len(code)==6 and code.isdigit()):
        raise ValueError('저장 데이터: 잘못된 종목코드')
    path=Path(__file__).resolve().parent/'financial_data'/(code+'.csv')
    if not path.exists():
        raise ValueError('저장 데이터: 아직 수집되지 않은 종목입니다. 재무 CSV 수집 후 이용 가능합니다.')
    f=read_saved(str(path),path.stat().st_mtime_ns)
    progress.progress(1.0,text='저장 재무 조회 완료')
    return f, []

def render_value(ticker,info):
    st.subheader('기업 가치평가 · 실제 연간 재무제표')
    st.caption('연간 공시 기준. 현재 배수는 Yahoo Finance 제공값이며, 과거 배수와 혼용하지 않습니다.')
    a,b=st.columns(2)
    for col,label,key in [(a,'현재 PER','trailingPE'),(b,'현재 PBR','priceToBook')]:
        v=info.get(key)
        col.metric(label,f'{v:.2f}배' if isinstance(v,(float,int)) and np.isfinite(v) else '자료 없음')
    state_key='valuation14_'+ticker
    clicked=st.button('가치평가 데이터 조회 / 새로고침',key='value13')
    saved=Path(__file__).resolve().parent/'financial_data'/(ticker.split('.')[0]+'.csv')
    if ticker.endswith(('.KS','.KQ')) and saved.is_file() and state_key not in st.session_state:
        clicked=True
    if not clicked and state_key not in st.session_state: return
    try:
        diagnostics=[]
        if not clicked:
            f,diagnostics=st.session_state[state_key]
            f=f.copy()
        elif ticker.endswith(('.KS','.KQ')):
            st.info('저장된 연간 재무 데이터 조회 중')
            progress=st.progress(0)
            f,diagnostics=annual_kr(ticker,progress)
            st.success('저장 재무 조회 성공')
        else:
            q=yf.Ticker(ticker)
            inc=q.income_stmt.T
            bs=q.balance_sheet.T
            f=pd.DataFrame(index=inc.index.union(bs.index))
            for name,source,key in [('revenue',inc,'Total Revenue'),('operating',inc,'Operating Income'),('profit',inc,'Net Income Common Stockholders'),('equity',bs,'Stockholders Equity'),('total_equity',bs,'Total Equity Gross Minority Interest'),('liabilities',bs,'Total Liabilities Net Minority Interest'),('eps',inc,'Basic EPS')]:
                f[name]=source[key] if key in source else np.nan
            f['year']=f.index.year
            f['scope']='Yahoo'
            f=f.reset_index(drop=True)
        st.session_state[state_key]=(f.copy(),diagnostics)
        if diagnostics:
            with st.expander('연도별 API 응답 (000 성공 / 013 데이터 없음)'):
                st.dataframe(pd.DataFrame(diagnostics),hide_index=True)
        if f.empty: st.warning('재무 데이터 없음'); return
        f=f.sort_values('year').drop_duplicates('year',keep='last')
        f['ROE(%)']=100*f.profit/((f.equity+f.equity.shift())/2).where((f.equity>0)&(f.equity.shift()>0)&(f.year.diff()==1)&(f.scope==f.scope.shift()))
        f['부채비율(%)']=100*f.liabilities/f.total_equity.where(f.total_equity>0)
        st.caption(f'확보 기간: {f.year.min()}~{f.year.max()} / {len(f)}개 연도. 연결 우선, 별도 대체 시 표에 표시.')
        st.dataframe(f,hide_index=True)
        st.line_chart(f.set_index('year')[['revenue','operating','profit']])
        st.line_chart(f.set_index('year')[['ROE(%)','부채비율(%)']])
        if ticker.endswith(('.KS','.KQ')):
            st.subheader('저장 재무 기반 가치평가')
            latest=f.iloc[-1]
            st.caption(f"최근 확보 연간 재무: {int(latest.year)}년 / TTM 아님")
            price=info.get('regularMarketPrice') or info.get('currentPrice')
            if not isinstance(price,(int,float)) or not np.isfinite(price) or price<=0:
                price=None
            eps=pd.to_numeric(latest.get('eps'),errors='coerce')
            a,b=st.columns(2)
            a.metric('연간 EPS 기준 PER',f'{price/eps:.2f}배' if price and pd.notna(eps) and eps>0 else '산출 불가')
            b.metric('최근 연간 EPS',f'{eps:,.0f}원' if pd.notna(eps) else '자료 없음')
            st.caption('현재 비수정 주가와 연간 공시 EPS 기준 참고값. 주식분할 등 자본변동 미검증.')
            st.line_chart(f.set_index('year')[['eps']])
            st.info('PBR 및 역사적 밴드는 주식 수 정의와 자본변동 검증 전까지 산출을 보류합니다.')
        st.download_button('연간 재무 CSV',f.to_csv(index=False).encode('utf-8-sig'),'financials.csv')
        st.warning('역사적 PER/PBR 밴드, 적정주가 및 종합점수는 공시시점·주식수·주식분할 검증 후 추가합니다. 현재 배수를 과거에 적용하지 않습니다.')
    except Exception as e:
        st.error('재무 조회 실패: '+(str(e) if isinstance(e,ValueError) and str(e).startswith(('DART 응답 코드','DART 기업코드','DART 인증키','DART 기업목록','DART 연결 실패','저장 데이터:')) else type(e).__name__))
