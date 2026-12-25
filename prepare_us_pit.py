"""Rebuild the frozen 2016 sample from archived SEC source files.
Source report: https://www.sec.gov/Archives/edgar/data/884394/000119312516777823/d235904dn30d.htm
Run: python prepare_us_pit.py CACHE (requires beautifulsoup4)."""
from pathlib import Path
import pandas as pd,re,json,hashlib,unicodedata
from bs4 import BeautifulSoup
import sys
p=Path(sys.argv[1])
soup=BeautifulSoup((p/'spy2016.html').read_text(),'html.parser')
names=[]
for table in soup.find_all('table'):
 if not table.get_text(' ',strip=True).startswith('Common Stocks Shares Value'):continue
 for tr in table.find_all('tr'):
  z=[x.get_text(' ',strip=True) for x in tr.find_all('td')]
  if len(z)==9 and z[0] and re.fullmatch(r'[\d,]+',z[3]) and re.fullmatch(r'[\d,]+',z[7]):
   names.append(re.sub(r'\([a-z]\)','',z[0]).strip().replace('\xa0',' '))
assert 490<len(names)<520,(len(names),names[-5:])
assert len(names)==len(set(names))
# Deterministic sample of 100 from the filing before mapping, missing data and returns.
sample=sorted(names,key=lambda x:hashlib.sha256(('MSQ-US-2016:'+x).encode()).hexdigest())[:100]
def norm(x):
 x=unicodedata.normalize('NFKD',x).upper().replace('&',' AND ')
 x=re.sub(r'\bCLASS\s+[A-Z]\b|\bREIT\b',' ',x)
 x=re.sub(r'[^A-Z0-9]+',' ',x)
 x=re.sub(r'\b(INCORPORATED|INC|CORPORATION|CORP|COMPANY|CO|PLC|LTD|LIMITED|LLC|LP|THE)\b',' ',x)
 return re.sub(r'\s+',' ',x).strip()
sub=pd.read_csv(p/'sub2016q3.tsv',sep='\t',encoding='latin1',dtype={'cik':str,'sic':str},usecols=['cik','name','sic','filed','form'])
sub=sub[sub.form.isin(['10-K','10-Q','20-F','40-F'])&sub.filed.le(20160930)].copy()
sub['norm']=sub.name.map(norm)
ticks=pd.DataFrame(json.loads((p/'tickers.json').read_text()).values())
rows=[]
for name in sample:
 n=norm(name)
 hit=sub[sub.norm.eq(n)]
 row=dict(name=name,cik='',ticker='',sic='',status='historical_identity_missing')
 if 'REIT' in name.upper():row['status']='finance_separate'
 elif hit.cik.nunique()==1:
  h=hit.sort_values('filed').iloc[-1];cik=int(h.cik);row.update(cik=cik,sic=h.sic)
  si=int(h.sic) if pd.notna(h.sic) else 0
  if 6000<=si<=6999:row['status']='finance_separate'
  elif not si:row['status']='historical_sector_missing'
  else:
   match=ticks[ticks.cik_str.eq(cik)]
   # exact identity via CIK; only unique price ticker; aliases are not inferred.
   if len(match)==1:
    row['ticker']=match.ticker.iloc[0];row['status']='ready'
   else:row['status']='price_identity_missing'
 rows.append(row)
r=pd.DataFrame(rows)
print('universe',len(names),'sample',len(r),r.status.value_counts().to_dict())
print(r[r.status.eq('ready')][['ticker','name']].to_string(index=False))
r.to_csv(p/'sp100_manifest.csv',index=False)
