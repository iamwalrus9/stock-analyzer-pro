"""Independent, transparent financial quality scoring. Not a validated return predictor."""
import numpy as np
import pandas as pd

DEFAULT_WEIGHTS = dict(profitability=25, growth=20, strength=20, stability=15, valuation=20)

def ramp(x, low, high):
    return float(np.clip(100*(x-low)/(high-low),0,100)) if np.isfinite(x) else np.nan

def score_company(frame, pe=np.nan, historical_pe=None):
    d=frame.sort_values('year').drop_duplicates('year').tail(5).copy()
    cols=['revenue','operating','profit','equity','liabilities','total_equity']
    for c in cols:
        d[c]=pd.to_numeric(d[c],errors='coerce')
    def ratio(a,b):
        return a/b.where(b>0)
    def med(s):
        return float(s.median()) if s.notna().sum()>=3 else np.nan
    roe=med(ratio(d.profit,d.equity))
    margin=med(ratio(d.operating,d.revenue))
    debt=med(ratio(d.liabilities,d.total_equity))
    def growth(c):
        a,b=d[c].iloc[0],d[c].iloc[-1]
        years=d.year.iloc[-1]-d.year.iloc[0]
        return (b/a)**(1/years)-1 if years>=3 and a>0 and b>0 else np.nan
    def mean_valid(values):
        return float(np.mean(values)) if all(np.isfinite(values)) else np.nan
    p=d.profit.dropna()
    stability=np.nan
    if len(p)>=4 and p.abs().mean()>0:
        stability=mean_valid([100*(p>0).mean(),ramp(p.std()/p.abs().mean(),1,0)])
    h=pd.Series([] if historical_pe is None else historical_pe,dtype=float).dropna()
    h=h[(h>0)&np.isfinite(h)]
    value=float(100*(h>=pe).mean()) if len(h)>=60 and np.isfinite(pe) and pe>0 else np.nan
    return dict(profitability=mean_valid([ramp(roe,0,.20),ramp(margin,0,.25)]),
                growth=mean_valid([ramp(growth('revenue'),-.10,.15),ramp(growth('profit'),-.10,.20)]),
                strength=ramp(debt,2,0),stability=stability,valuation=value)

def weighted_score(scores, weights):
    if any(not np.isfinite(w) or w<0 for w in weights.values()):
        raise ValueError('Invalid weights')
    total=sum(weights.values())
    valid=[k for k,w in weights.items() if w>0 and np.isfinite(scores.get(k,np.nan))]
    used=sum(weights[k] for k in valid)
    coverage=used/total if total else 0
    score=sum(scores[k]*weights[k] for k in valid)/used if used and coverage>=.8 else np.nan
    return score,coverage
