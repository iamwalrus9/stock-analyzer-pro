import os, time, io, zipfile, requests
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path
import pandas as pd
import numpy as np
import argparse

def dart_key():
    key = os.environ.get('DART_API_KEY', '').strip().strip('"').strip("'").strip()
    if len(key) != 40 or not key.isascii() or not key.isalnum():
        raise ValueError('DART 인증키 형식 오류: 영문/숫자 40자리 필요 (실제 키는 출력하지 않음)')
    return key

def dart_get(url, params, stage):
    for attempt in range(3):
        try:
            return requests.get(url, params=params, timeout=(12, 60))
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            if attempt == 2:
                raise ValueError(f'DART 연결 실패: {stage} / {type(e).__name__} / 3회 시도') from None
            time.sleep(2 ** attempt)

@lru_cache(maxsize=1)
def corp_map():
    r=dart_get('https://opendart.fss.or.kr/api/corpCode.xml',{'crtfc_key':dart_key()},'기업코드 ZIP')
    if not r.ok: raise ValueError(f'DART 기업목록 HTTP {r.status_code}')
    if not zipfile.is_zipfile(io.BytesIO(r.content)):
        root=ET.fromstring(r.content)
        raise ValueError('DART 응답 코드 '+str(root.findtext('status'))+' / '+str(root.findtext('message','')).replace(dart_key(),'[REDACTED]')[:300])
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
            r=dart_get('https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json',{'crtfc_key':dart_key(),'corp_code':corp,'bsns_year':year,'reprt_code':'11011','fs_div':fs},f'{year}년 {fs}')
            if not r.ok: raise ValueError(f'DART 응답 코드 HTTP {r.status_code}')
            j=r.json()
            diagnostics.append({'year':year,'scope':fs,'status':j.get('status')})
            if j.get('status')=='013': continue
            if j.get('status')!='000': raise ValueError('DART 응답 코드 '+str(j.get('status'))+' / '+str(j.get('message','')).replace(dart_key(),'[REDACTED]')[:300])
            items=j.get('list',[])
            def val(ids,names=()):
                for target in ids:
                    for x in items:
                        if x.get('account_id') in (target, target.replace('ifrs-full_', 'ifrs_')):
                            try: return float(x['thstrm_amount'].replace(',',''))
                            except (ValueError,KeyError,AttributeError): pass
                for x in items:
                    if ''.join(x.get('account_nm','').split()) in names:
                        try: return float(x['thstrm_amount'].replace(',',''))
                        except (ValueError,KeyError,AttributeError): pass
                return np.nan
            equity=val(['ifrs-full_EquityAttributableToOwnersOfParent'], ['지배기업소유주지분','지배기업의소유주에게귀속되는자본','지배기업소유주에게귀속되는자본','지배기업소유주지분합계']) if fs=='CFS' else val(['ifrs-full_Equity'], ['자본총계'])
            profit=val(['ifrs-full_ProfitLossAttributableToOwnersOfParent'], ['지배기업소유주지분순이익','지배기업의소유주에게귀속되는당기순이익','지배기업소유주에게귀속되는당기순이익','지배기업소유주지분당기순이익']) if fs=='CFS' else val(['ifrs-full_ProfitLoss'], ['당기순이익','당기순이익(손실)','당기순손익'])
            rows.append({'year':year,'scope':fs,'revenue':val(['ifrs-full_Revenue','ifrs-full_RevenueFromContractsWithCustomers'],['매출액','영업수익','매출','수익(매출액)','매출수익']),'operating':val(['dart_OperatingIncomeLoss'],['영업이익','영업이익(손실)']),'profit':profit,'equity':equity,'liabilities':val(['ifrs-full_Liabilities'],['부채총계']),'total_equity':val(['ifrs-full_Equity'],['자본총계']),'eps':val(['ifrs-full_BasicEarningsLossPerShare'],['기본주당이익','기본주당이익(손실)','기본주당순이익','기본주당순이익(손실)','기본주당손익']),'receipt':str(items[0].get('rcept_no','')) if items else ''})
            # Historical year-end share counts from the annual report.
            sr=dart_get('https://opendart.fss.or.kr/api/stockTotqySttus.json',{'crtfc_key':dart_key(),'corp_code':corp,'bsns_year':year,'reprt_code':'11011'},f'{year}년 주식수')
            sj=sr.json() if sr.ok else {}
            rows[-1]['shares_status']=sj.get('status',str(sr.status_code))
            rows[-1]['common_shares']=np.nan
            rows[-1]['preferred_shares']=np.nan
            if sj.get('status')=='000':
                def share_count(x):
                    try: return float(str(x.get('distb_stock_co','')).replace(',',''))
                    except ValueError: return np.nan
                common=[share_count(x) for x in sj.get('list',[]) if ''.join(x.get('se','').split()) in ('보통주','보통주식')]
                preferred=[share_count(x) for x in sj.get('list',[]) if '우선' in x.get('se','') or '종류' in x.get('se','')]
                rows[-1]['common_shares']=common[0] if len(common)==1 else np.nan
                rows[-1]['preferred_shares']=sum(preferred) if preferred and all(np.isfinite(preferred)) else np.nan
            break
    progress.progress(1.0, text='연간 재무 조회 완료')
    return pd.DataFrame(rows), diagnostics


class Progress:
    def progress(self, *args, **kwargs): pass

if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--limit',type=int,default=0)
    p.add_argument('--tickers',nargs='*')
    args=p.parse_args()
    codes=corp_map()
    tickers=args.tickers or sorted(codes)
    if args.limit: tickers=tickers[:args.limit]
    root=Path(__file__).resolve().parent/'financial_data'
    root.mkdir(exist_ok=True)
    for ticker in tickers:
        code=ticker.split('.')[0]
        try:
            f,_=annual_kr(code,Progress())
            if f.empty: continue
            target=root/(code+'.csv')
            if target.exists():
                f=pd.concat([pd.read_csv(target),f]).drop_duplicates('year',keep='last')
            tmp=target.with_suffix('.tmp')
            f.to_csv(tmp,index=False)
            tmp.replace(target)
            print(code,len(f), 'non-null:', f[['revenue','operating','profit','equity','liabilities','total_equity','eps']].notna().sum().to_dict(),flush=True)
        except Exception as e:
            print(code,type(e).__name__,flush=True)
            if isinstance(e,ValueError) and str(e).startswith(('DART 연결 실패','DART 응답 코드 020','DART 응답 코드 010')): raise SystemExit('DART unavailable or quota exhausted') from None
        time.sleep(0.3)
