import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import yfinance as yf
from scanner import render_scanner
from stoch_compare import render_stoch_comparison
from exit_lab import render_exit_lab

st.set_page_config(page_title='MyStockQuant', page_icon='📈', layout='wide')
st.title('📈 MyStockQuant')
st.caption('배포 확인: v12.3 · 전체 목록 자동완성 / 최근 100개')
st.caption('주식 가치평가 · 3중 기술적 신호 · 최대 10년 백테스트')

@st.cache_data(ttl=3600, show_spinner=False)
def get_data(ticker):
    obj = yf.Ticker(ticker)
    hist = obj.history(period='10y', auto_adjust=True, actions=False)
    if hist.empty:
        raise ValueError('주가 데이터가 없습니다. 티커를 확인하거나 잠시 후 다시 시도하세요.')
    hist = hist[['Open','High','Low','Close','Volume']].dropna().copy()
    hist.index = pd.to_datetime(hist.index).tz_localize(None)
    try:
        info = obj.info or {}
    except Exception:
        info = {}
    return hist, info

def indicators(df, oversold=20, adx_level=25):
    d = df.copy()
    lo = d.Low.rolling(14).min()
    hi = d.High.rolling(14).max()
    raw = 100 * (d.Close - lo) / (hi - lo).replace(0, np.nan)
    d['K'] = raw.rolling(3).mean()
    d['D'] = d.K.rolling(3).mean()
    e12 = d.Close.ewm(span=12, adjust=False).mean()
    e26 = d.Close.ewm(span=26, adjust=False).mean()
    d['MACD'] = e12-e26
    d['MACD_signal'] = d.MACD.ewm(span=9, adjust=False).mean()
    prev = d.Close.shift()
    tr = pd.concat([d.High-d.Low,(d.High-prev).abs(),(d.Low-prev).abs()],axis=1).max(axis=1)
    up, down = d.High.diff(), -d.Low.diff()
    plus = pd.Series(np.where((up>down)&(up>0),up,0.0),index=d.index)
    minus = pd.Series(np.where((down>up)&(down>0),down,0.0),index=d.index)
    atr = tr.ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    pdi = 100*plus.ewm(alpha=1/14,adjust=False,min_periods=14).mean()/atr.replace(0,np.nan)
    mdi = 100*minus.ewm(alpha=1/14,adjust=False,min_periods=14).mean()/atr.replace(0,np.nan)
    dx = 100*(pdi-mdi).abs()/(pdi+mdi).replace(0,np.nan)
    d['ADX'] = dx.ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    d['plusDI'], d['minusDI'] = pdi,mdi
    cross_stoch = (d.K.shift(1)<=d.D.shift(1)) & (d.K>d.D)
    d['stoch_event'] = (cross_stoch & (pd.concat([d.K.shift(1),d.D.shift(1)],axis=1).min(axis=1)<=oversold)).fillna(False)
    d['macd_event'] = ((d.MACD.shift(1)<=d.MACD_signal.shift(1)) & (d.MACD>d.MACD_signal)).fillna(False)
    d['adx_event'] = ((d.ADX>=adx_level) & (d.plusDI>d.minusDI) & (d.ADX>d.ADX.shift(1))).fillna(False)
    d['SMA200'] = d.Close.rolling(200).mean()
    return d

def get_signals(d, validity):
    s = d.stoch_event.rolling(validity,min_periods=1).max().astype(bool)
    m = d.macd_event.rolling(validity,min_periods=1).max().astype(bool)
    a = d.adx_event.astype(bool)
    return s,m,a,s&m&a

def run_backtest(d, combined, hold, fee_bps):
    # Signals are observed after closing. Trades enter/exit at the next available open.
    # One position at a time; mark to market at each close. Cash stays flat when not invested.
    n=len(d)
    curve=np.ones(n,dtype=float)
    trades=[]
    capital=1.0
    i=0
    while i<n:
        if i+hold+1<n and bool(combined.iloc[i]):
            entry=i+1
            exit_idx=entry+hold
            buy=float(d.Open.iloc[entry]); sell=float(d.Open.iloc[exit_idx])
            if not (np.isfinite(buy) and np.isfinite(sell) and buy>0 and sell>0):
                curve[i]=capital
                i+=1
                continue
            cost=fee_bps/10000.0
            curve[i]=capital
            units=capital*(1-cost)/buy
            # Values are measured at each day's close, including entry day.
            for j in range(entry,exit_idx):
                curve[j]=units*float(d.Close.iloc[j])
            capital=units*sell*(1-cost)
            curve[exit_idx]=capital
            net_return=(sell/buy)*(1-cost)**2-1
            trades.append({'신호일':d.index[i].date(), '매수일':d.index[entry].date(),
                           '매도일':d.index[exit_idx].date(), '매수가':round(buy,4),
                           '매도가':round(sell,4), '수익률(%)':round(net_return*100,3),
                           '장세': '상승 추세' if pd.notna(d.SMA200.iloc[i]) and d.Close.iloc[i]>d.SMA200.iloc[i] else ('하락 추세' if pd.notna(d.SMA200.iloc[i]) else '판별 불가')})
            i=exit_idx+1
        else:
            curve[i]=capital
            i+=1
    return pd.DataFrame(trades),pd.Series(curve,index=d.index,name='전략')

def mdd(x):
    return float((x/x.cummax()-1).min()*100)

def fmt(x):
    return f'{float(x):.2f}' if pd.notna(x) else '자료 없음'

def last_event_date(series):
    dates=series.index[series.fillna(False)]
    return str(dates[-1].date()) if len(dates) else '발생 기록 없음'

@st.cache_data(ttl=3600)
def universe():
    import requests
    from pathlib import Path
    from datetime import date, timedelta
    errors=[]
    def parse(t):
        t=t.rename(columns={'srtnCd':'Code','itmsNm':'Name','mrktCtg':'Market'})
        rows={}
        for v in t.itertuples():
            code=str(v.Code).strip().upper()
            if len(code)==7 and code.startswith('A'): code=code[1:]
            code=code.zfill(6)
            market=str(v.Market).strip().upper()
            market={'유가증권':'KOSPI','유가증권시장':'KOSPI','코스피':'KOSPI','코스피시장':'KOSPI','코스닥':'KOSDAQ','코스닥시장':'KOSDAQ'}.get(market,market)
            if len(code)==6 and code.isdigit() and market in ('KOSPI','KOSDAQ'):
                rows[code+('.KS' if market=='KOSPI' else '.KQ')]=str(v.Name)
        if len(rows)<1500 or not any(k.endswith('.KS') for k in rows) or not any(k.endswith('.KQ') for k in rows):
            raise ValueError('전체 목록 검증 실패: '+str(len(rows))+' / 원본 '+str(len(t))+' / 시장 '+repr(t['Market'].astype(str).value_counts().head(8).to_dict())+' / 코드 예시 '+repr(t['Code'].astype(str).head(5).tolist()))
        return list(rows.items())
    try:
        key=st.secrets.get('DATA_GO_KR_KEY','')
    except Exception:
        key=''
    if key:
        try:
            for offset in range(10):
                day=(date.today()-timedelta(days=offset)).strftime('%Y%m%d')
                all_items=[]
                page=1
                while True:
                    r=requests.get('https://apis.data.go.kr/1160100/GetKrxListedInfoService_V2/getItemInfo_V2',params={'serviceKey':key,'resultType':'json','numOfRows':1000,'pageNo':page,'basDt':day},timeout=25)
                    r.raise_for_status()
                    try:
                        response=r.json()['response']
                    except (ValueError, KeyError):
                        import xml.etree.ElementTree as ET
                        try:
                            root=ET.fromstring(r.content)
                            status=root.findtext('.//returnReasonCode') or root.findtext('.//resultCode') or 'unknown'
                            status=status if status.isalnum() and len(status)<20 else 'unknown'
                        except ET.ParseError:
                            status='non-JSON'
                        raise ValueError('API 응답 형식 오류 / 코드 '+status) from None
                    if str(response['header']['resultCode'])!='00': raise ValueError('API 응답 코드 '+str(response['header']['resultCode']))
                    body=response['body']
                    total=int(body['totalCount'])
                    if not total: break
                    items=body['items']['item']
                    all_items.extend(items if isinstance(items,list) else [items])
                    if len(all_items)>=total: break
                    page+=1
                    if page>20: raise ValueError('API 페이지 제한')
                if all_items:
                    try:
                        parsed=parse(pd.DataFrame(all_items))
                        try:
                            pd.DataFrame([(t[:-3],n,'KOSPI' if t.endswith('.KS') else 'KOSDAQ') for t,n in parsed],columns=['Code','Name','Market']).to_csv(Path(__file__).resolve().parent/'krx_tickers.csv',index=False)
                        except OSError: pass
                        return parsed, '공공데이터 API '+day
                    except ValueError as e:
                        errors.append(day+' '+str(e))
            errors.append('최근 10일 유효 목록 없음')
        except requests.HTTPError as e:
            errors.append('공공데이터 API HTTP '+str(e.response.status_code if e.response is not None else 'unknown'))
        except ValueError as e:
            msg=str(e)
            errors.append('공공데이터 API: '+(msg if msg.startswith(('API 응답','API 페이지','전체 목록 검증')) and len(msg)<150 else '응답 해석 실패'))
        except Exception as e: errors.append('공공데이터 API: '+type(e).__name__)
    else: errors.append('공공데이터 API 키 미설정')
    try:
        path=Path(__file__).resolve().parent/'krx_tickers.csv'
        return parse(pd.read_csv(path,dtype=str)), '내장 CSV (파일 기준일 확인 필요)'
    except Exception as e: errors.append('내장 CSV: '+str(e))
    raise ValueError(' | '.join(errors)+' — 전체 종목 CSV를 등록해 주세요.')


ALIASES={'조선선재':'120030.KS','CHOSUN WELDING':'120030.KS','네이버':'035420.KS','NAVER':'035420.KS','삼성전자':'005930.KS','SAMSUNG ELECTRONICS':'005930.KS','SK하이닉스':'000660.KS','SK HYNIX':'000660.KS','마이크로소프트':'MSFT','MICROSOFT':'MSFT','애플':'AAPL','APPLE':'AAPL','엔비디아':'NVDA','NVIDIA':'NVDA','테슬라':'TSLA','TESLA':'TSLA'}

def norm_name(s):
    return ''.join(ch for ch in str(s).casefold() if ch.isalnum())

@st.cache_data(ttl=900,show_spinner=False)
def remote_search(q):
    try:
        return [(str(x['symbol']),str(x.get('shortname') or x.get('longname') or x['symbol'])) for x in yf.Search(q,max_results=12,news_count=0).quotes if x.get('symbol') and x.get('quoteType') in ('EQUITY','ETF')]
    except Exception:
        return []

def search_sidebar():
    import json
    # URL-backed history is browser/bookmark scoped, not shared server storage.
    if 'recent_stocks' not in st.session_state:
        try:
            raw=json.loads(st.query_params.get('history','[]'))
            st.session_state.recent_stocks=[x for x in raw if isinstance(x,str) and len(x)<=32 and x.replace('.','').replace('-','').isalnum()][:100] if isinstance(raw,list) else []
        except Exception:
            st.session_state.recent_stocks=[]
    names={v:k for k,v in ALIASES.items() if any('가'<=ch<='힣' for ch in k)}
    try:
        items,_=universe()
        names.update(dict(items))
    except Exception:
        st.caption('한국 전체 목록 조회 실패: 주요 별칭 및 온라인 검색 사용')
    english={}
    for name,t in ALIASES.items():
        if name.isascii(): english.setdefault(t,[]).append(name)
    def label(t):
        return f"{names.get(t,t)} ({t})" + (" / "+", ".join(english[t]) if t in english else "")
    options=sorted(set(names)|set(st.session_state.recent_stocks),key=lambda t:label(t).casefold())
    st.caption(f'자동완성 목록: {len(options):,}종목')
    selected=st.selectbox('종목 자동완성 (한글·영어·티커)',options,index=None,format_func=label,key='stock_autocomplete_v123',placeholder='조선선재, NAVER, 120030')
    with st.expander('목록에 없는 해외 종목 검색'):
        query=st.text_input('영어 종목명 또는 티커',key='stock_query_remote')
        if query.strip():
            remote=dict(remote_search(query.strip()))
            if query.strip().isascii() and query.strip().replace('.','').replace('-','').isalnum() and not query.strip().isdigit():
                remote.setdefault(query.strip().upper(),query.strip().upper())
            pick=st.selectbox('해외 검색 결과',list(remote),index=None,format_func=lambda t:f'{remote[t]} ({t})',key='remote_pick_'+norm_name(query)) if remote else None
            if pick:
                names.update(remote)
                if st.button('해외 종목 분석',key='remote_apply'):
                    st.session_state.active_stock=pick
    if 'active_stock' not in st.session_state:
        st.session_state.active_stock=st.session_state.recent_stocks[0] if st.session_state.recent_stocks else 'MSFT'
    if st.button('선택 종목 분석',disabled=selected is None,key='stock_apply') and selected:
        st.session_state.active_stock=selected
    with st.expander('최근 분석 기록 (최대 100개)'):
        recent=st.session_state.recent_stocks
        chosen=st.selectbox('기록에서 선택',recent,index=None,format_func=lambda t:f'{names.get(t,t)} ({t})',key='history_pick') if recent else None
        if st.button('기록 종목 다시 분석',disabled=chosen is None,key='history_apply') and chosen:
            st.session_state.active_stock=chosen
        st.caption('현재 브라우저 주소에 기록을 보존합니다. 주소를 북마크하면 재접속 시 복원할 수 있습니다. 다른 기기에는 자동 동기화되지 않습니다.')
        if st.button('기록 지우기',key='history_clear'):
            st.session_state.recent_stocks=[]
            st.session_state['skip_history_once']=True
            if 'history' in st.query_params: del st.query_params['history']
    return st.session_state.active_stock,names

def remember_stock(ticker):
    import json
    if st.session_state.pop('skip_history_once',False): return
    recent=st.session_state.recent_stocks
    if not recent or recent[0]!=ticker:
        recent=[ticker]+[t for t in recent if t!=ticker]
        st.session_state.recent_stocks=recent[:100]
        st.query_params['history']=json.dumps(recent[:100],separators=(',',':'))

with st.sidebar:
    st.header('분석 설정')
    ticker,stock_names=search_sidebar()
    validity=st.number_input('신호 유효기간 (거래일)',min_value=1,max_value=20,value=5)
    hold=st.number_input('보유기간 (거래일)',min_value=1,max_value=120,value=20)
    fee=st.number_input('편도 거래비용 (bps)',min_value=0,max_value=100,value=10,help='10bps = 0.1%; 매수와 매도 각각 반영')
    oversold=st.slider('스토캐스틱 과매도 기준',5,50,20,5)
    adx_level=st.slider('ADX 최소 기준',15,40,25,1)
    chart_days=st.selectbox('기술 차트 표시 구간',['최근 1년','최근 3년','최대 10년'],index=0)
    st.caption('Yahoo Finance 데이터를 사용합니다. 요청 제한 시 잠시 후 다시 시도하세요. 지표는 일봉 종가 확정 후 계산합니다.')
if not ticker:
    st.info('티커를 입력하세요.');st.stop()
try:
    with st.spinner('데이터 분석 중...'):
        hist,info=get_data(ticker)
        d=indicators(hist,oversold,adx_level)
        ss,ms,ads,combined=get_signals(d,validity)
        trades,equity=run_backtest(d,combined,hold,fee)
except Exception as exc:
    st.error(f'데이터 로딩 실패: {exc}')
    st.info('무료 데이터 공급원의 요청 제한일 수 있습니다. 잠시 후 새로고침하거나 다른 종목을 확인해 보세요.')
    st.stop()

remember_stock(ticker)
st.subheader(f"{stock_names.get(ticker) or info.get('shortName') or ticker} ({ticker})")
st.caption(f'마지막 데이터 날짜: {d.index[-1].date()} · 실제 거래 권유가 아닌 연구용 신호')
last=d.iloc[-1]
labels=[('스토캐스틱',bool(ss.iloc[-1]),f"%K {fmt(last.K)} / %D {fmt(last.D)}",f'최근 {validity}거래일 내 과매도 상향교차',last_event_date(d.stoch_event)),
        ('MACD',bool(ms.iloc[-1]),f"MACD {fmt(last.MACD)} / Signal {fmt(last.MACD_signal)}",f'최근 {validity}거래일 내 상향교차',last_event_date(d.macd_event)),
        ('ADX',bool(ads.iloc[-1]),f"ADX {fmt(last.ADX)} / +DI {fmt(last.plusDI)} / -DI {fmt(last.minusDI)}",f'ADX ≥ {adx_level}, 상승 중, +DI > -DI',last_event_date(d.adx_event))]

t1,t2,t3,t4,t5,t6,t7=st.tabs(['🧭 신호 대시보드','📉 기술적 분석','🧪 백테스트','🏆 한미 종목 랭킹','📊 스토캐스틱 3중 비교','🧪 B 전략 개선 실험','🔎 일주월 9중 과매도'])
with t1:
    st.subheader('현재 3중 매수 후보 상태')
    cols=st.columns(3)
    for col,(name,ok,values,rule,event_date) in zip(cols,labels):
        with col:
            st.metric(name,'✅ 조건 충족' if ok else '⚪ 미충족')
            st.caption(values)
            st.write(rule)
            st.caption(f'마지막 개별 신호: {event_date}')
    if bool(combined.iloc[-1]):
        st.success('3중 조건 충족: 매수 후보 신호입니다. 수익이 보장되는 것은 아닙니다.')
    else:
        st.info('3중 조건 미충족: 현재 설정의 신규 매수 후보 신호가 없습니다.')
    st.caption('스토캐스틱·MACD 이벤트는 최근 N거래일 동안 유효하며, ADX 조건은 현재 거래일에 충족해야 합니다. 각 조건은 독립적으로 계산됩니다.')
    fig=go.Figure()
    fig.add_trace(go.Scatter(x=d.index,y=d.Close,name='조정 종가',line=dict(color='#2678d4')))
    if len(trades):
        ent=pd.to_datetime(trades['매수일']); ex=pd.to_datetime(trades['매도일'])
        fig.add_trace(go.Scatter(x=ent,y=d.loc[ent,'Open'],mode='markers',name='매수',marker=dict(symbol='triangle-up',size=11,color='#159f75')))
        fig.add_trace(go.Scatter(x=ex,y=d.loc[ex,'Open'],mode='markers',name='매도',marker=dict(symbol='triangle-down',size=11,color='#df5b59')))
    fig.update_layout(title='주가와 백테스트 매수·매도 시점',height=470,xaxis_title='날짜',yaxis_title='조정 가격',hovermode='x unified')
    st.plotly_chart(fig,use_container_width=True)
    st.caption('매수·매도 표시는 실제 주문이 아니라 백테스트에서 가정한 다음 거래일 시가입니다.')
    c1,c2,c3=st.columns(3)
    c1.metric('최근 조정 종가',fmt(last.Close))
    pe=info.get('trailingPE');pb=info.get('priceToBook')
    c2.metric('현재 PER',f'{pe:.2f}배' if isinstance(pe,(int,float)) and np.isfinite(pe) else '자료 없음')
    c3.metric('현재 PBR',f'{pb:.2f}배' if isinstance(pb,(int,float)) and np.isfinite(pb) else '자료 없음')
    st.warning('10년 PER/PBR 밴드는 아직 구현되지 않았습니다. 실제 과거 EPS/BPS 시계열 확보 후 추가해야 하며, 현재 PER/PBR을 과거에 소급 적용하지 않습니다.')
with t2:
    days={'최근 1년':252,'최근 3년':756,'최대 10년':len(d)}[chart_days]
    v=d.tail(days)
    st.markdown('**읽는 법:** 초록색 조건은 매수 후보 필터를 충족했다는 뜻이며, 향후 상승을 보장하지 않습니다.')
    f=go.Figure()
    f.add_trace(go.Scatter(x=v.index,y=v.K,name='%K'))
    f.add_trace(go.Scatter(x=v.index,y=v.D,name='%D'))
    f.add_hline(y=oversold,line_dash='dot',annotation_text=f'과매도 {oversold}')
    f.add_hline(y=80,line_dash='dot',annotation_text='과매수 80')
    f.update_layout(title='스토캐스틱 (14,3,3) — 과매도권 상향교차 관찰',height=310)
    st.plotly_chart(f,use_container_width=True)
    f=go.Figure()
    f.add_trace(go.Scatter(x=v.index,y=v.MACD,name='MACD'))
    f.add_trace(go.Scatter(x=v.index,y=v.MACD_signal,name='Signal'))
    f.add_hline(y=0,line_dash='dot')
    f.update_layout(title='MACD (12,26,9) — MACD선이 Signal선을 상향 돌파하는지 확인',height=310)
    st.plotly_chart(f,use_container_width=True)
    f=go.Figure()
    for col,name in [('ADX','ADX'),('plusDI','+DI'),('minusDI','-DI')]:
        f.add_trace(go.Scatter(x=v.index,y=v[col],name=name))
    f.add_hline(y=adx_level,line_dash='dot',annotation_text=f'ADX {adx_level}')
    f.update_layout(title='ADX / +DI / -DI (14) — 추세 강도와 방향 확인',height=310)
    st.plotly_chart(f,use_container_width=True)
    st.info('ADX가 높아도 -DI가 +DI보다 높으면 하락 방향이 우세할 수 있습니다. ADX는 방향이 아니라 추세 강도를 나타냅니다.')
with t3:
    n=len(trades)
    bench=(d.Close/d.Close.iloc[0]).rename('매수 후 보유')
    # Strategy and benchmark are compared over identical observation dates.
    cols=st.columns(4)
    cols[0].metric('완료된 거래',f'{n}회')
    cols[1].metric('승률',f"{(trades['수익률(%)']>0).mean()*100:.1f}%" if n else '거래 없음')
    cols[2].metric('평균 거래 수익률',f"{trades['수익률(%)'].mean():+.2f}%" if n else '거래 없음')
    cols[3].metric('전략 MDD',f'{mdd(equity):.2f}%')
    c1,c2,c3=st.columns(3)
    c1.metric('전략 누적 수익률',f'{(equity.iloc[-1]-1)*100:+.2f}%')
    c2.metric('동일 종목 매수 후 보유',f'{(bench.iloc[-1]-1)*100:+.2f}%')
    c3.metric('매수 후 보유 MDD',f'{mdd(bench):.2f}%')
    f=go.Figure()
    f.add_trace(go.Scatter(x=equity.index,y=equity,name='3중 신호 전략'))
    f.add_trace(go.Scatter(x=bench.index,y=bench,name='동일 종목 매수 후 보유'))
    f.update_layout(title='자산곡선 비교 (초기 자산 = 1)',height=420,yaxis_title='자산 배수')
    st.plotly_chart(f,use_container_width=True)
    if n:
        st.subheader('장세별 완료 거래 성과')
        grouped=trades.groupby('장세',dropna=False)['수익률(%)'].agg(거래횟수='count',평균수익률='mean',승률=lambda x:(x>0).mean()*100).round(2)
        st.dataframe(grouped,use_container_width=True)
        st.caption('장세는 신호일의 종가와 200일 이동평균 비교로 분류합니다. 미래 장세를 미리 알았다고 가정하지 않습니다.')
        st.subheader('거래 내역')
        st.dataframe(trades.iloc[::-1],use_container_width=True,hide_index=True)
        st.download_button('거래 내역 CSV 다운로드',trades.to_csv(index=False).encode('utf-8-sig'),file_name=f'{ticker}_trades.csv',mime='text/csv')
    else:
        st.info('현재 조건에서는 완료된 거래가 없습니다. 신호 조건을 완화해 비교해 보세요.')
    st.caption('신호는 종가 확정 후 확인하며, 다음 거래일 시가에 진입하고 20거래일 뒤 시가에 청산합니다. 거래비용은 매수·매도 각각 반영합니다. 마지막 미완료 거래는 제외합니다.')
    st.warning('연구용 백테스트입니다. Yahoo Finance의 자동 조정 OHLC를 사용하므로 실제 체결가와 차이가 있습니다. 세금·슬리피지·유동성·배당 현금흐름·데이터 오류를 완전히 반영하지 않습니다. 수익률은 미래 성과를 보장하지 않습니다.')

with t4:
    render_scanner(indicators,get_signals,run_backtest,validity,hold,fee,oversold,adx_level)

with t5:
    render_stoch_comparison()

with t6:
    render_exit_lab()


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
    return yf.download(list(tickers),period='4y',auto_adjust=True,group_by='ticker',threads=2,progress=False,timeout=20)

def render_multi():
    st.subheader('일·주·월봉 9중 스토캐스틱 과매도')
    st.caption('검색 엔진 v11 · 검색 결과 오류 수정')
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
        st.info(f'검색 대상: {len(items):,}종목')
        results=[]; failed=[]; progress=st.progress(0)
        status=st.empty()
        import time
        for i in range(0,len(items),50):
            chunk=items[i:i+50]
            status.caption(f'검색 중: {i:,} / {len(items):,}종목')
            if i: time.sleep(2)
            try:
                data=batch(tuple(t for t,n in chunk))
                if data.empty:
                    time.sleep(5)
                    data=yf.download([t for t,n in chunk],period='4y',auto_adjust=True,group_by='ticker',threads=2,progress=False,timeout=20)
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
        status.caption(f'검색 완료: {len(items):,}종목')
        st.session_state['multi_result_v11']=(pd.DataFrame(results),failed,len(items),threshold,market+' / '+source)
    if 'multi_result_v11' in st.session_state:
        df,failed,total,used,used_market=st.session_state['multi_result_v11']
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

def strategy_signals(d):
    # Completed weekly/monthly bars only; publish at actual last session of each period.
    d=d.copy()
    d.index=pd.to_datetime(d.index).tz_localize(None)
    def calc(b):
        out=pd.DataFrame(index=b.index)
        for n,s in [(5,3),(10,5),(20,10)]:
            lo=b.Low.rolling(n).min(); hi=b.High.rolling(n).max()
            k=(100*(b.Close-lo)/(hi-lo).replace(0,np.nan)).rolling(s).mean()
            out[str(n)]=k
            if n==5:
                sig=k.rolling(s).mean()
                out['cross']=((k.shift()<=sig.shift())&(k>sig)).rolling(4 if len(b)<len(d) else 5,min_periods=1).max()
        return out
    frames=[calc(d)]
    for rule in ['W-FRI','ME']:
        b=d.resample(rule).agg({'High':'max','Low':'min','Close':'last'}).dropna()
        # Calendar period end alignment is conservative and avoids future data.
        frames.append(calc(b).reindex(d.index,method='ffill'))
    day,week,month=frames
    counts=[sum(f[str(n)]<=v for n,v in zip([5,10,20],limits)) for f,limits in zip(frames,[[30,35,40],[30,35,40],[40,45,50]])]
    valid=pd.concat([f[['5','10','20']] for f in frames],axis=1).notna().all(axis=1)
    ma=d.Close.rolling(200).mean()
    dc=day.cross.eq(1); wc=week.cross.eq(1)
    return pd.DataFrame({'A':valid&(sum(counts)>=6)&(counts[1]>=2)&(counts[2]>=2)&dc,'B':valid&(d.Close>ma)&(ma>ma.shift(20))&(counts[0]>=2)&(sum(week[str(n)]<=50 for n in [5,10,20])>=2),'C':valid&(month['10']<=50)&(month['20']<=50)&wc&dc,'충족':sum(counts)},index=d.index)

@st.cache_data(ttl=86400,show_spinner=False)
def quality(t):
    q=yf.Ticker(t)
    info=q.info or {}
    return {k:info.get(k) for k in ['marketCap','returnOnEquity','debtToEquity','operatingMargins','sector','quoteType','priceToBook','trailingPE']}

def render_quality():
    import time
    st.subheader('v12 우량주 A/B/C 전략')
    st.caption('완료 주·월봉 기준 / 현재 재무 필터 / 기술적 백테스트는 별도')
    cap=st.number_input('최소 시가총액 (억원)',value=3000,min_value=0,key='qcap')
    roe=st.number_input('최소 ROE (%)',value=5.0,key='qroe')
    debt=st.number_input('최대 부채비율 (%)',value=200.0,key='qdebt')
    if st.button('우량주 전체 검색',key='qrun'):
        try: items,source=universe()
        except Exception as e: st.error(str(e)); return
        rows=[]; failures=[]; missing=[]; excluded=[]
        backup=pd.DataFrame([(t[:-3],n,'KOSPI' if t.endswith('.KS') else 'KOSDAQ') for t,n in items],columns=['Code','Name','Market'])
        progress=st.progress(0)
        def examine(t,n,d):
            if d.empty: raise ValueError('가격 없음')
            if (pd.Timestamp.now(tz='Asia/Seoul').date()-d.index[-1].date()).days>7: raise ValueError('최근 거래 없음')
            if len(d)<200: raise ValueError('이력 부족')
            sig=strategy_signals(d).iloc[-1]
            modes=[k for k in ['A','B','C'] if sig[k]]
            if not modes: return
            if '스팩' in n or 'SPAC' in n.upper() or '관리종목' in n or n.endswith(('우','우B','우C')) or d.Volume.tail(5).sum()==0:
                excluded.append((t,'명칭/거래량 제외')); return
            q=quality(t)
            financial=q.get('sector')=='Financial Services'
            keys=['marketCap','returnOnEquity','operatingMargins','quoteType','sector']+([] if financial else ['debtToEquity'])
            if any(q.get(k) is None for k in keys):
                missing.append((t,n,'재무 누락')); return
            if q['quoteType']!='EQUITY' or q['marketCap']<cap*1e8 or q['returnOnEquity']<roe/100 or q['operatingMargins']<=0 or (not financial and not 0<=q['debtToEquity']<=debt):
                excluded.append((t,'재무 기준 미충족')); return
            # Provisional transparent score; no historical valuation claims.
            score=30+25*float(sig['충족'])/9+20*len(modes)/3
            pe=q.get('trailingPE'); pb=q.get('priceToBook')
            score+=7.5*int(pe is not None and 0<pe<=15)+7.5*int(pb is not None and 0<pb<=1.5)
            avg=d.Volume.tail(20).mean()
            score+=10*int(avg>0 and d.Volume.iloc[-1]>avg)
            rows.append({'종목명':n,'티커':t,'전략':','.join(modes),'점수':round(score,1),'시총(억)':round(q['marketCap']/1e8),'ROE':round(q['returnOnEquity']*100,2),'부채비율':q.get('debtToEquity'),'금융주':financial,'영업마진(TTM)':q['operatingMargins'],'충족':int(sig['충족'])})
        retry=[]
        for i in range(0,len(items),50):
            chunk=items[i:i+50]
            try: data=batch(tuple(t for t,n in chunk))
            except Exception: data=pd.DataFrame()
            for t,n in chunk:
                try:
                    d=(data[t] if isinstance(data.columns,pd.MultiIndex) else data).dropna(subset=['High','Low','Close'])
                    examine(t,n,d)
                except Exception: retry.append((t,n))
            progress.progress((i+len(chunk))/len(items))
            time.sleep(1)
        for t,n in retry:
            try:
                d=yf.Ticker(t).history(period='4y',auto_adjust=True)
                examine(t,n,d)
            except Exception as e:
                failures.append((t,n,type(e).__name__,str(e) if isinstance(e,ValueError) else '조회/계산 실패'))
            time.sleep(.2)
        st.session_state['quality_v12']=(pd.DataFrame(rows),pd.DataFrame(missing,columns=['티커','종목명','사유']),pd.DataFrame(failures,columns=['티커','종목명','유형','사유']),backup,len(excluded))
    if 'quality_v12' in st.session_state:
        r,m,f,b,e=st.session_state['quality_v12']
        st.write(f'후보 {len(r)} / 재무 누락 {len(m)} / 재시도 실패 {len(f)} / 필터 제외 {e}')
        st.dataframe(r.sort_values('점수',ascending=False) if not r.empty else r)
        st.dataframe(m); st.dataframe(f)
        st.download_button('전체 종목 CSV 백업',b.to_csv(index=False).encode('utf-8-sig'),'krx_tickers.csv')
    st.warning('영업마진 TTM은 연간 영업이익의 대용 지표입니다. 관리종목/우선주 명칭 필터는 불완전하며 공식 지정 정보는 미연동입니다. 점수는 임시 기준입니다.')
    st.subheader(f'선택 종목 {stock_names.get(ticker,ticker)} ({ticker}) A/B/C 기술적 10년 백테스트')
    st.caption('현재 재무조건을 과거에 적용하지 않습니다. 완료 주·월봉, 다음 시가 진입, 편도 비용 적용. 단일 종목 연구이며 시장 전체 검증 아님.')
    if st.button('전략별 백테스트',key='qback'):
        backtest_data=indicators(hist,oversold,adx_level)
        sig=strategy_signals(backtest_data)
        out=[]
        for mode in ['A','B','C']:
            for h in [21,63,126,252]:
                tr,eq=run_backtest(backtest_data,sig[mode],h,fee)
                out.append({'전략':mode,'보유 거래일':h,'거래수':len(tr),'승률':(tr['수익률(%)']>0).mean()*100 if len(tr) else None,'평균 수익률':tr['수익률(%)'].mean() if len(tr) else None,'MDD':mdd(eq),'누적 수익률':(eq.iloc[-1]-1)*100})
        st.dataframe(pd.DataFrame(out))

with t7:
    render_multi()
    st.divider()
    render_quality()
