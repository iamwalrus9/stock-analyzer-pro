import csv
import gzip
import math
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests
import streamlit as st
import yfinance as yf

FIELDS = dict(OperatingRevenue="op_revenue", TotalRevenue="revenue", OperatingIncome="operating", NetIncome="profit",
              StockholdersEquity="equity", TotalLiabilitiesNetMinorityInterest="liabilities",
              TotalEquityGrossMinorityInterest="total_equity")


def listing_date():
    with gzip.open(Path(__file__).with_name("listings.csv.gz"), "rb") as f:
        f.read(1)
        return datetime.fromtimestamp(f.mtime, timezone.utc).date()


@st.cache_resource
def listings():
    with gzip.open(Path(__file__).with_name("listings.csv.gz"), "rt", encoding="utf8") as f:
        return {code: (name, symbol) for code, name, symbol in csv.reader(f)}


def fetch(url, **params):
    response = requests.get(url, params=params, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
    response.raise_for_status()
    return response.json()


@st.cache_data(ttl=21600, max_entries=512, show_spinner=False)
def annual(symbol, currency):
    now = int(time.time())
    payload = fetch("https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/" + symbol,
                    symbol=symbol, type=",".join("annual"+k for k in FIELDS),
                    period1=now-11*366*86400, period2=now)
    records = {}
    for group in payload["timeseries"]["result"]:
        for field, key in FIELDS.items():
            for item in group.get("annual"+field, []):
                if item and item.get("currencyCode") == currency and item.get("periodType") == "12M":
                    records.setdefault(item["asOfDate"], {})[key] = item["reportedValue"]["raw"]
    if not records:
        raise ValueError("No matching annual data")
    frame = pd.DataFrame.from_dict(records, orient="index").reindex(columns=list(FIELDS.values()))
    frame["revenue"] = frame["revenue"].fillna(frame.pop("op_revenue"))
    frame["fiscal_end"] = pd.to_datetime(frame.index)
    frame["year"] = frame["fiscal_end"].dt.year
    return frame.sort_index().drop_duplicates("year", keep="last").reset_index(drop=True)


@st.cache_data(ttl=60, max_entries=512, show_spinner=False)
def quote(symbol, currency):
    if currency == "KRW":
        try:
            row = fetch("https://polling.finance.naver.com/api/realtime/domestic/stock/" + symbol[:6])["datas"][0]
            if row["itemCode"] == symbol[:6] and float(row["closePriceRaw"]) > 0:
                return float(row["closePriceRaw"]), row["localTradedAt"], ("NAVER HALTED" if (row.get("tradeStopType") or {}).get("name") == "HALTED" else "NAVER")
        except (LookupError, TypeError, ValueError, requests.RequestException):
            pass
    meta = fetch("https://query1.finance.yahoo.com/v8/finance/chart/"+symbol,
                 interval="1d", range="5d")["chart"]["result"][0]["meta"]
    if meta["currency"] != currency or meta["regularMarketPrice"] <= 0:
        raise ValueError("Unexpected quote")
    return meta["regularMarketPrice"], datetime.fromtimestamp(
        meta["regularMarketTime"], timezone.utc).isoformat(), "Yahoo Finance"


@st.cache_data(ttl=300, max_entries=512, show_spinner=False)
def enterprise(symbol, currency, include_anchor=False):
    info = yf.Ticker(symbol).info
    ev = info.get("enterpriseValue")
    if info.get("currency") != currency or info.get("financialCurrency") not in (None, currency):
        raise ValueError("Currency mismatch")
    if not isinstance(ev, (float, int)) or not math.isfinite(ev):
        raise ValueError("Missing EV")
    fetched=datetime.now(timezone.utc).isoformat(timespec="seconds")
    stamp=info.get("regularMarketTime")
    traded=datetime.fromtimestamp(stamp,timezone.utc).isoformat() if isinstance(stamp,(int,float)) and math.isfinite(stamp) and 0<stamp<4102444800 else None
    if not include_anchor:
        return ev,fetched
    return ev, fetched, dict(ev=ev,cap=info.get("marketCap"),price=info.get("regularMarketPrice") or info.get("currentPrice"),traded=traded,source="Yahoo Finance",sector=info.get("sector"))



@st.cache_data(ttl=21600,max_entries=256,show_spinner=False)
def value_price_history(symbol,currency):
    """Ten years of weekly closes, split-adjusted by Yahoo but not dividend-adjusted."""
    try:
        result=fetch("https://query1.finance.yahoo.com/v8/finance/chart/"+symbol,
                     interval="1wk",range="10y")["chart"]["result"][0]
    except (requests.RequestException,LookupError,TypeError,ValueError):
        # Reuse the existing provider's authenticated chart route when the
        # direct public endpoint is rate-limited. No extra request on success.
        ticker=yf.Ticker(symbol)
        h=ticker.history(period="10y",interval="1wk",auto_adjust=False,actions=False,timeout=8)
        if h.empty or ticker.get_history_metadata().get("currency")!=currency:
            raise ValueError("Price history unavailable or currency mismatch")
        series=h["Close"].copy()
        series.index=pd.to_datetime(series.index).tz_localize(None).normalize()
        return series[series.gt(0)&series.lt(float("inf"))].sort_index().loc[lambda x:~x.index.duplicated(keep="last")]
    meta=result["meta"]
    if meta.get("currency")!=currency:
        raise ValueError("Currency mismatch")
    tz=meta.get("exchangeTimezoneName") or ("Asia/Seoul" if currency=="KRW" else "America/New_York")
    index=pd.to_datetime(result["timestamp"],unit="s",utc=True).tz_convert(tz).tz_localize(None).normalize()
    series=pd.Series(result["indicators"]["quote"][0]["close"],index=index,dtype=float)
    return series[series.gt(0)&series.lt(float("inf"))].sort_index().loc[lambda x:~x.index.duplicated(keep="last")]


def yahoo_symbol(code, default):
    # Listed units, warrants and rights have different suffixes from share classes.
    root, _, suffix = code.rpartition(".")
    if suffix in ("U", "W", "R"):
        return root + {"U":"-UN", "W":"-WT", "R":"-RT"}[suffix]
    return default


@st.cache_data(ttl=300, max_entries=512, show_spinner=False)
def supplement(code, currency):
    from universe import FIELDS, KEYS
    region = "korea" if currency == "KRW" else "america"
    exchanges = ["KRX"] if region == "korea" else ["NASDAQ","NYSE","AMEX","CBOE","NYSEARCA"]
    ids = [f"{exchange}:{code}" for exchange in exchanges]
    url=f"https://scanner.tradingview.com/{region}/scan"
    response = requests.post(url,json={"columns":FIELDS, "symbols":{"tickers":ids}}, timeout=8)
    if response.status_code in (400,422):
        response=requests.post(url,json={"columns":FIELDS[:-1],"symbols":{"tickers":ids}},timeout=8)
    response.raise_for_status()
    matches = [dict(zip(KEYS, item["d"])) for item in response.json()["data"]
               if item["s"] in ids and item["d"][0] == code]
    if len(matches) != 1 or matches[0]["currency"] != currency:
        raise ValueError("Ambiguous instrument or currency")
    return dict(matches[0], checked=datetime.now(timezone.utc).isoformat(timespec="seconds"))



@st.cache_data(ttl=21600,max_entries=1,show_spinner=False)
def usdkrw():
    """USD/KRW quote for the Korean-won minimum cap; no invented fallback rate."""
    try:
        meta=fetch("https://query1.finance.yahoo.com/v8/finance/chart/KRW=X",interval="1d",range="5d")["chart"]["result"][0]["meta"]
        rate=float(meta["regularMarketPrice"])
        age=time.time()-float(meta["regularMarketTime"])
        if meta["currency"]!="KRW" or not 100<rate<10000 or not -3600<=age<=7*86400:
            return None
        return rate
    except (OSError,LookupError,ValueError,TypeError):
        return None
