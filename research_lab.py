"""Fixed experimental signals. All input observations precede the next-open entry."""
import pandas as pd

MARKET_PROXIES={"US":"SPY","KR":"069500.KS"}
SHORT_VARIANTS=("RSI_MKT","BB_MKT","RSI_MV","BB_MV")
LONG_VARIANTS=("A_MKT","A_CONFIRM","D_RECOVER","E_TREND")

def market_regime(prices,benchmark):
    """Previous benchmark session, never a future or incomplete market bar."""
    if benchmark is None or benchmark.empty:
        return None
    close=benchmark.Close.sort_index()
    mean=close.rolling(200).mean()
    regime=(close>mean).astype("boolean").where(mean.notna()).shift(1)
    return regime.reindex(prices.index,method="ffill").fillna(False).astype(bool)

def lab_signals(prices,track,benchmark=None):
    from strategy_backtest import short_signals,signals,SHORT_METHODS,STRATEGIES
    d=prices.sort_index()
    if track=="short":
        result=short_signals(d); methods=list(SHORT_METHODS)
        regime=market_regime(d,benchmark)
        if regime is not None:
            for key,base in (("RSI_MKT","RSI30"),("BB_MKT","BB20")):
                result[key]=result[base]&regime; methods.append(key)
            if "Volume" in d:
                vol=d.Volume
                med=vol.shift(1).rolling(20).median()
                valid=vol.notna()&(vol>0)&med.gt(0)
                if valid.mean()>=.8:
                    high=valid&vol.ge(1.2*med)
                    for key,base in (("RSI_MV","RSI30"),("BB_MV","BB20")):
                        result[key]=result[base]&regime&high; methods.append(key)
        return result,tuple(methods)
    result=signals(d); methods=list(STRATEGIES)
    close=d.Close; ma50=close.rolling(50).mean(); ma200=close.rolling(200).mean()
    cross=lambda x,y:(x.shift(1)<=y.shift(1))&(x>y)
    regime=market_regime(d,benchmark)
    if regime is not None:
        result["A_MKT"]=result.A&regime; methods.append("A_MKT")
    # A signal followed by the first confirmation within 20 completed sessions.
    confirmation=result.A.rolling(20,min_periods=1).max().astype(bool)&close.gt(ma50)&ma50.gt(ma50.shift(10))
    result["A_CONFIRM"]=confirmation&~confirmation.shift(1,fill_value=False)
    dd=close/close.rolling(252).max()-1
    # Long alternatives explicitly separate from A/B/C (not the 6/9 setup).
    result["D_RECOVER"]=dd.rolling(60).min().le(-.20)&cross(close,ma50)&ma50.gt(ma50.shift(10))
    result["E_TREND"]=cross(close,ma200)&ma200.gt(ma200.shift(20))
    methods.extend(("A_CONFIRM","D_RECOVER","E_TREND"))
    return result,tuple(methods)
