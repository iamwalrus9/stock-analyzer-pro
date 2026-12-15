import streamlit as st
import pandas as pd
import numpy as np
import yfinance as yf

@st.cache_data(ttl=3600)
def universe():
    import requests
    from io import StringIO
    errors=[]
    for url in ['https://raw.githubusercontent.com/FinanceData/marcap/master/data/krx.csv']:
        try:
            r=requests.get(url,timeout=20)
            r.raise_for_status()
            t=pd.read_csv(StringIO(r.content.decode('utf-8-sig')),dtype=str)
            rows=[(str(v.Code).zfill(6)+('.KS' if v.Market=='KOSPI' else '.KQ'),v.Name) for v in t.itertuples() if v.Market in ('KOSPI','KOSDAQ')]
            if len(rows)>1500: return rows,'공개 종목 목록 (최신성 미검증)'
        except Exception as e: errors.append(str(e))
    for listing in ['KRX','KRX-DESC']:
        try:
            import FinanceDataReader as fdr
            t=fdr.StockListing(listing)
            rows=[(str(v.Code).zfill(6)+('.KS' if v.Market=='KOSPI' else '.KQ'),v.Name) for v in t.itertuples() if v.Market in ('KOSPI','KOSDAQ')]
            if len(rows)>1500: return rows,'FinanceDataReader '+listing
        except Exception as e: errors.append(str(e))
    try:
        rows=[]
        for market,suffix in [('0','.KS'),('1','.KQ')]:
            for page in range(1,100):
                resp=requests.get('https://finance.naver.com/sise/sise_market_sum.naver',params={'sosok':market,'page':page},headers={'User-Agent':'Mozilla/5.0'},timeout=15)
                resp.raise_for_status()
                from bs4 import BeautifulSoup
                soup=BeautifulSoup(resp.content,'html.parser',from_encoding='euc-kr')
                links=soup.select('table.type_2 a.tltle')
                if not links: break
                from urllib.parse import urlparse,parse_qs
                new=[]
                for a in links:
                    code=parse_qs(urlparse(a.get('href','')).query).get('code',[''])[0]
                    if len(code)==6 and code.isdigit(): new.append((code+suffix,a.get_text(strip=True)))
                if not new or all(x in rows for x in new): break
                rows.extend(new)
        rows=list(dict.fromkeys(rows))
        if len(rows)>1500: return rows,'네이버 금융 시장 목록 (우선주 등 포함 가능)'
    except Exception as e: errors.append(str(e))
    from scanner import KR, KR_NAMES_KO
    return [(t,KR_NAMES_KO.get(t,t)) for t in KR], '기존 주요 50종목 (전체 목록 조회 실패)'

def values(d):
    out={}
    cross=False
    for label,rule in [('일','D'),('주','W-FRI'),('월','ME')]:
        if label=='일':
            b=d
        else:
            b=d.resample(rule).agg({'High':'max','Low':'min','Close':'last'}).dropna()
        for n,s in [(5,3),(10,5),(20,10)]:
            lo=b.Low.rolling(n).min()
            hi=b.High.rolling(n).max()
            k=(100*(b.Close-lo)/(hi-lo).replace(0,np.nan)).rolling(s).mean()
            signal=k.rolling(s).mean()
            out[f'{label} {n}']=float(k.iloc[-1])
            if label=='일' and n==5 and len(k)>1:
                cross=bool(k.iloc[-2]<=signal.iloc[-2] and k.iloc[-1]>signal.iloc[-1])
    return out,cross

@st.cache_data(ttl=3600,show_spinner=False)
def batch(tickers):
    return yf.download(list(tickers),period='4y',auto_adjust=True,group_by='ticker',threads=4,progress=False,timeout=20)

def render_multi():
    st.subheader('일·주·월봉 9중 스토캐스틱 과매도')
    st.caption('검색 엔진 v5 · CSV 직접 등록 지원')
    st.caption('Slow %K 단순이동평균 방식 (5,3,3), (10,5,5), (20,10,10). 진행 중인 일·주·월봉 포함. 증권사 계산 방식과 차이가 있을 수 있습니다.')
    market=st.selectbox('시장',['전체','코스피','코스닥'],key='multi_market')
    threshold=st.slider('과매도 기준',5,40,20,key='multi_threshold')
    minimum=st.selectbox('최소 충족 개수',[9,8,7],key='multi_min')
    uploaded=st.file_uploader('전체 종목 CSV (선택: 종목코드, 회사명, 시장구분)',type=['csv'],key='multi_csv')
    if st.button('전 종목 검색',key='multi_run'):
        try:
            if uploaded is not None:
                import io
                raw=uploaded.getvalue()
                try: table=pd.read_csv(io.BytesIO(raw),dtype=str,encoding='utf-8-sig')
                except UnicodeDecodeError: table=pd.read_csv(io.BytesIO(raw),dtype=str,encoding='cp949')
                table=table.rename(columns={'종목코드':'Code','단축코드':'Code','회사명':'Name','종목명':'Name','한글 종목약명':'Name','시장구분':'Market','시장':'Market'})
                items=[]
                for v in table.itertuples():
                    m=str(v.Market).strip().upper()
                    code=str(v.Code).strip().zfill(6)
                    if len(code)==6 and code.isdigit() and m in ('KOSPI','KOSDAQ','코스피','코스닥','유가증권'):
                        items.append((code+('.KQ' if m in ('KOSDAQ','코스닥') else '.KS'),str(v.Name)))
                items=list(dict.fromkeys(items))
                if not items: raise ValueError('CSV에서 유효한 종목을 찾지 못했습니다.')
                source='사용자 CSV 목록'
            else:
                items,source=universe()
            if '실패' in source: st.warning('전체 시장 목록 조회 실패. 기존 주요 50종목만 검색합니다.')
            st.info(source)
        except Exception as e:
            st.error(f'대체 종목 목록 조회 실패: {e}')
            return
        items=[(t,n) for t,n in items if market=='전체' or t.endswith('.KS' if market=='코스피' else '.KQ')]
        if not items:
            st.error('선택한 시장에 종목이 없습니다.')
            return
        results=[]; failed=[]; progress=st.progress(0)
        for i in range(0,len(items),40):
            chunk=items[i:i+40]
            try:
                data=batch(tuple(t for t,n in chunk))
            except Exception:
                failed.extend(t for t,n in chunk)
                progress.progress(min(1,(i+len(chunk))/len(items)))
                continue
            for t,n in chunk:
                try:
                    d=(data[t] if isinstance(data.columns,pd.MultiIndex) else data).dropna(subset=['High','Low','Close'])
                    if d.empty: raise ValueError()
                    if (pd.Timestamp.now(tz='Asia/Seoul').date()-d.index[-1].date()).days>7: raise ValueError()
                    v,c=values(d)
                    if not all(np.isfinite(x) for x in v.values()): raise ValueError()
                    count=sum(x<=threshold for x in v.values())
                    results.append({'종목명':n,'티커':t,'기준일':str(d.index[-1].date()),'충족':count,'등급':{9:'S',8:'A',7:'B'}.get(count,'-'),'일봉 단기 골든크로스':c,**v})
                except Exception:
                    failed.append(t)
            progress.progress(min(1,(i+len(chunk))/len(items)))
        st.session_state['multi_result']=(pd.DataFrame(results),failed,len(items),threshold,market+' / '+source)
    if 'multi_result' in st.session_state:
        df,failed,total,used,used_market=st.session_state['multi_result']
        st.caption(f'{used_market} · 기준 {used} · 전체 {total} / 계산 성공 {len(df)} / 실패 {len(failed)}')
        if failed:
            st.warning('조회 실패 또는 데이터 부족 종목은 제외되었습니다. 전체 시장의 완전한 결과가 아닐 수 있습니다.')
            with st.expander('실패 티커'): st.write(', '.join(failed))
        if df.empty: return
        if threshold!=used: st.warning('과매도 기준 변경: 다시 검색하면 적용됩니다.')
        result=df[df['충족']>=minimum].sort_values('충족',ascending=False)
        st.write(f'조건 충족: {len(result)}개')
        cols=[f'{p} {n}' for p in ['일','주','월'] for n in [5,10,20]]
        st.dataframe(result.style.format({c:'{:.2f}' for c in cols}).map(lambda x:'background-color:#d1fae5;color:#065f46' if x<=used else '',subset=cols),use_container_width=True,hide_index=True)
        st.download_button('검색 결과 CSV',result.to_csv(index=False).encode('utf-8-sig'),'multi_stoch.csv','text/csv')
        st.caption('과매도는 매수 확정 신호가 아닙니다. 종목 목록 출처는 위에 표시이며 시가총액·관리종목·거래정지 별도 필터는 아직 없습니다.')
