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


@st.cache_data(ttl=86400,show_spinner=False)
def valuation_prices(ticker):
    h=yf.Ticker(ticker).history(period='10y',auto_adjust=False,actions=True)
    if h.empty: return h
    h.index=h.index.tz_localize(None) if h.index.tz is not None else h.index
    return h

def render_bands(ticker,f):
    st.subheader('역사적 가치평가 · 연구용 참고 밴드')
    st.caption('저장 공시 접수일 다음 거래일부터 연간 재무 적용. 정정공시 원본 및 자본변동 미검증으로 투자 백테스트에는 사용하지 않습니다.')
    if not st.checkbox('참고 밴드 표시 (미검증 데이터 포함)',key='bands15_'+ticker): return
    h=valuation_prices(ticker)
    if h.empty:
        st.warning('과거 주가 없음'); return
    if 'Stock Splits' not in h or h['Stock Splits'].fillna(0).ne(0).any():
        st.warning('주식분할 이력 존재 또는 확인 불가: 배수 밴드 산출 보류'); return
    x=f.copy()
    x['date']=pd.to_datetime(x.receipt.astype(str).str[:8],format='%Y%m%d',errors='coerce')
    x=x.dropna(subset=['date']).sort_values('date')
    if x.empty: return
    x['bps']=x.equity/x.common_shares.where((x.common_shares>0)&(x.preferred_shares==0)&(x.equity>0))
    p=h[['Close']].dropna().rename_axis('date').reset_index().sort_values('date')
    p=pd.merge_asof(p,x[['date','eps','bps','year']],on='date',direction='backward',allow_exact_matches=False)
    p=p[(p.date.dt.year-p.year)<=2].copy()
    for label,field in [('PER','eps'),('PBR','bps')]:
        valid=p[(p[field]>0)&(p.Close>0)].copy()
        if len(valid)<252 or valid.year.nunique()<5:
            st.info(label+' 밴드: 유효 재무 5개 연도 및 252거래일 미충족'); continue
        valid['multiple']=valid.Close/valid[field]
        monthly=valid.set_index('date').resample(pd.offsets.MonthEnd()).last().dropna(subset=['multiple'])
        levels=monthly.multiple.quantile([.1,.25,.5,.75,.9])
        fig=go.Figure()
        fig.add_trace(go.Scatter(x=p.date,y=p.Close,name='주가 (Yahoo Close)'))
        for q,m in levels.items():
            fig.add_trace(go.Scatter(x=p.date,y=p[field].where(p[field]>0)*m,name=f'{q:.0%} · {m:.2f}배',connectgaps=False))
        fig.update_layout(title=label+' 역사적 분위수 밴드 (전체 표본, 사후 분석)',height=420)
        st.plotly_chart(fig,use_container_width=True)
        last=p.iloc[-1]
        if last[field]>0 and last.date==h.index[-1] and last.Close>0:
            fair=last[field]*levels.loc[.5]
            a,b,c=st.columns(3)
            a.metric('최근 참고 '+label,f'{last.Close/last[field]:.2f}배')
            b.metric('중앙 배수 기준 참고가격',f'{fair:,.0f}원')
            c.metric('참고 할인율',f'{100*(1-last.Close/fair):.1f}%')
        st.caption(f'유효 월별 관측 {len(monthly)}개 / 전체 표본 분위수는 미래 정보가 포함된 사후 비교용입니다. 적정가 보장 아님.')


def render_value(ticker,info):
    st.subheader('기업 가치평가 v15 · 실제 연간 재무제표')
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
        kr=ticker.endswith(('.KS','.KQ'))
        unit='억원' if kr else '백만 (재무제표 통화)'
        scale=1e8 if kr else 1e6
        names={'year':'연도','scope':'재무 구분','revenue':'매출액','operating':'영업이익','profit':'순이익','equity':'지배주주 자본 / 별도 자본','liabilities':'부채총계','total_equity':'자본총계','eps':'EPS','receipt':'공시 접수번호','common_shares':'보통주 유통주식수','preferred_shares':'우선주 유통주식수','shares_status':'주식수 조회 상태'}
        display=f.copy()
        for k in ['revenue','operating','profit','equity','liabilities','total_equity']:
            display[k]=(display[k]/scale).round(2)
            names[k]+=' ('+unit+')'
        display['year']=display.year.astype(str)
        display['scope']=display.scope.replace({'CFS':'연결','OFS':'별도'})
        display=display.rename(columns=names)
        st.dataframe(display,hide_index=True)
        st.markdown('**매출액 및 이익 추이 ('+unit+')**')
        st.line_chart(display.set_index('연도')[[names[k] for k in ['revenue','operating','profit']]])
        st.markdown('**재무 건전성 추이 (%)**')
        st.line_chart(display.set_index('연도')[['ROE(%)','부채비율(%)']])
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
            st.line_chart(display.set_index('연도')[['EPS']])
            shares=pd.to_numeric(latest.get('common_shares'),errors='coerce')
            pref=pd.to_numeric(latest.get('preferred_shares'),errors='coerce')
            equity=pd.to_numeric(latest.get('equity'),errors='coerce')
            if pd.notna(shares) and shares>0 and pd.notna(pref) and pref==0 and pd.notna(equity) and equity>0:
                bps=equity/shares
                st.metric('연말 유통주식수 기준 참고 PBR',f'{price/bps:.2f}배' if price else '산출 불가')
            else:
                st.info('우선주 권리 또는 주식수 미확인: PBR 산출 보류 (누락은 0으로 간주하지 않음).')
            st.caption('DART 유통주식수는 발행주식수에서 자기주식을 제외한 수량입니다.')
            st.markdown('**공시 기준일 검토**')
            if 'receipt' in f:
                dates=pd.to_datetime(f.receipt.astype(str).str[:8],format='%Y%m%d',errors='coerce')
                st.dataframe(pd.DataFrame({'연도':f.year.astype(str),'저장 공시 접수일':dates.dt.strftime('%Y-%m-%d'),'EPS':f.eps}),hide_index=True)
            try:
                render_bands(ticker,f)
            except Exception as e:
                st.warning('참고 밴드 조회 실패: '+type(e).__name__)
        st.download_button('연간 재무 CSV',f.to_csv(index=False).encode('utf-8-sig'),'financials.csv')
        st.warning('참고 밴드는 검증 전 연구용입니다. 확정 적정주가 및 종합점수는 아직 제공하지 않습니다.')
    except Exception as e:
        st.error('재무 조회 실패: '+(str(e) if isinstance(e,ValueError) and str(e).startswith(('DART 응답 코드','DART 기업코드','DART 인증키','DART 기업목록','DART 연결 실패','저장 데이터:')) else type(e).__name__))
