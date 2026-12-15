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

def dart_get(url, params, stage):
    for attempt in range(3):
        try:
            return requests.get(url, params=params, timeout=(12, 60))
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            if attempt == 2:
                raise ValueError(f'DART 연결 실패: {stage} / {type(e).__name__} / 3회 시도') from None
            time.sleep(2 ** attempt)

@st.cache_data(ttl=86400, show_spinner=False)
def corp_map():
    r=dart_get('https://opendart.fss.or.kr/api/corpCode.xml',{'crtfc_key':st.secrets['DART_API_KEY']},'기업코드 ZIP')
    if not r.ok: raise ValueError(f'DART 기업목록 HTTP {r.status_code}')
    if not zipfile.is_zipfile(io.BytesIO(r.content)):
        root=ET.fromstring(r.content)
        raise ValueError('DART 응답 코드 '+str(root.findtext('status')))
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        root=ET.fromstring(z.read(z.namelist()[0]))
    return {x.findtext('stock_code','').strip():x.findtext('corp_code') for x in root.findall('list') if x.findtext('stock_code','').strip()}

def annual_kr(ticker, progress):
    progress.progress(0, text='DART 기업코드 연결 중 (최대 3회 시도)')
    corp=corp_map().get(ticker.split('.')[0])
    if not corp: raise ValueError('DART 기업코드 없음')
    rows=[]
    years=list(range(pd.Timestamp.today().year-11,pd.Timestamp.today().year))
    diagnostics=[]
    for i,year in enumerate(years):
        progress.progress(i/len(years), text=f'{year}년 재무 조회 중 ({i+1}/{len(years)})')
        for fs in ['CFS','OFS']:
            r=dart_get('https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json',{'crtfc_key':st.secrets['DART_API_KEY'],'corp_code':corp,'bsns_year':year,'reprt_code':'11011','fs_div':fs},f'{year}년 {fs}')
            if not r.ok: raise ValueError(f'DART 응답 코드 HTTP {r.status_code}')
            j=r.json()
            diagnostics.append({'year':year,'scope':fs,'status':j.get('status')})
            if j.get('status')=='013': continue
            if j.get('status')!='000': raise ValueError('DART 응답 코드 '+str(j.get('status')))
            items=j.get('list',[])
            def val(ids,names=()):
                for target in ids:
                    for x in items:
                        if x.get('account_id')==target:
                            try: return float(x['thstrm_amount'].replace(',',''))
                            except (ValueError,KeyError,AttributeError): pass
                for x in items:
                    if x.get('account_nm','').replace(' ','') in names:
                        try: return float(x['thstrm_amount'].replace(',',''))
                        except (ValueError,KeyError,AttributeError): pass
                return np.nan
            equity=val(['ifrs-full_EquityAttributableToOwnersOfParent'] if fs=='CFS' else ['ifrs-full_Equity'])
            profit=val(['ifrs-full_ProfitLossAttributableToOwnersOfParent'] if fs=='CFS' else ['ifrs-full_ProfitLoss'])
            rows.append({'year':year,'scope':fs,'revenue':val(['ifrs-full_Revenue','ifrs-full_RevenueFromContractsWithCustomers'],['매출액','영업수익']),'operating':val(['dart_OperatingIncomeLoss'],['영업이익','영업이익(손실)']),'profit':profit,'equity':equity,'liabilities':val(['ifrs-full_Liabilities']),'total_equity':val(['ifrs-full_Equity']),'eps':val(['ifrs-full_BasicEarningsLossPerShare'],['기본주당이익','기본주당이익(손실)']),'receipt':str(items[0].get('rcept_no','')) if items else ''})
            break
    progress.progress(1.0, text='연간 재무 조회 완료')
    return pd.DataFrame(rows), diagnostics

def render_value(ticker,info):
    st.subheader('기업 가치평가 · 실제 연간 재무제표')
    st.caption('연간 공시 기준. 현재 배수는 Yahoo Finance 제공값이며, 과거 배수와 혼용하지 않습니다.')
    a,b=st.columns(2)
    for col,label,key in [(a,'현재 PER','trailingPE'),(b,'현재 PBR','priceToBook')]:
        v=info.get(key)
        col.metric(label,f'{v:.2f}배' if isinstance(v,(float,int)) and np.isfinite(v) else '자료 없음')
    state_key='valuation13_'+ticker
    clicked=st.button('가치평가 데이터 조회',key='value13')
    if not clicked and state_key not in st.session_state: return
    try:
        diagnostics=[]
        if not clicked:
            f,diagnostics=st.session_state[state_key]
            f=f.copy()
        elif ticker.endswith(('.KS','.KQ')):
            if not st.secrets.get('DART_API_KEY'): raise ValueError('DART 인증키 없음')
            st.info('OpenDART 기업코드 및 연간 재무 조회 중')
            progress=st.progress(0)
            f,diagnostics=annual_kr(ticker,progress)
            st.success('OpenDART 기업코드 조회 성공')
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
        st.download_button('연간 재무 CSV',f.to_csv(index=False).encode('utf-8-sig'),'financials.csv')
        st.warning('역사적 PER/PBR 밴드, 적정주가 및 종합점수는 공시시점·주식수·주식분할 검증 후 추가합니다. 현재 배수를 과거에 적용하지 않습니다.')
    except Exception as e:
        st.error('재무 조회 실패: '+(str(e) if isinstance(e,ValueError) and str(e).startswith(('DART 응답 코드','DART 기업코드','DART 인증키','DART 기업목록','DART 연결 실패')) else type(e).__name__))
