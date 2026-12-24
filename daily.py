"""Read the independently scheduled market feed and apply the shared model."""
import gzip
import json

import pandas as pd
import requests
import streamlit as st

from accounts import API
from ranking import features
from universe import directory

COLUMNS = "code price ev operating revenue profit equity liabilities roe sales_growth profit_growth kind bar fy".split()
COLUMNS_V3 = COLUMNS + ["cap","sector"]


@st.cache_data(ttl=900, max_entries=1, show_spinner=False)
def daily_frames():
    response = requests.get(API+"/daily", timeout=(5,15), allow_redirects=False)
    response.raise_for_status()
    payload = json.loads(gzip.decompress(response.content))
    stamp = pd.Timestamp(payload["stamp"])
    if not pd.Timedelta(0) <= pd.Timestamp.now(tz="UTC")-stamp <= pd.Timedelta(hours=48):
        raise ValueError("Expired daily data")
    base = directory()
    result = {}
    for market in ("KR","US"):
        rows=payload.get(market+"v3")
        frame = pd.DataFrame(rows,columns=COLUMNS_V3) if rows is not None else pd.DataFrame(payload[market],columns=COLUMNS)
        names = base[base.market.eq(market)]
        if set(frame.code) != set(names.code):
            raise ValueError("Incompatible directory")
        data = names.merge(frame,on="code",validate="1:1")
        data["currency"] = "KRW" if market=="KR" else "USD"
        data["halted"] = False
        from markets import usdkrw
        d = features(data,stamp,usdkrw() if market=="US" and rows is not None else None)
        d["asof"] = stamp.strftime("%Y-%m-%d %H:%M")
        result[market] = names.merge(d,on="code",validate="1:1")
    return result

