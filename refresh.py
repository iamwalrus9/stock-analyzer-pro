"""Shared market refresh, with a last-good session fallback."""
import time

import pandas as pd
import streamlit as st

from ranking import features
from daily import daily_frames
from universe import directory, download, match

INTERVAL = 900


@st.cache_data(ttl=INTERVAL, max_entries=4, show_spinner=False)
def market_frame(market, region, window):
    base = directory()
    joined = match(base[base.market == market], download(region))
    if min(joined.price.notna().mean(), joined.operating.notna().mean(),
           joined.ev.notna().mean()) < .75:
        raise ValueError("Incomplete market")
    joined["halted"] = False
    stamp = pd.Timestamp.now(tz="UTC")
    data = features(joined, stamp)
    data["asof"] = stamp.strftime("%Y-%m-%d %H:%M")
    return data


def current(snapshot):
    window = int(time.time() // INTERVAL)
    frames, failures = [], []
    for market, region in (("KR","korea"),("US","america")):
        base = snapshot[snapshot.market == market]
        key = "_good_" + market
        try:
            latest = market_frame(market, region, window)
            if set(latest.code) != set(base.code):
                raise ValueError("Listing mismatch")
            # Keep known suspensions out of the ranking until trading is observed again.
            stopped = latest.code.isin(base.loc[base.reason.eq("halted"), "code"])
            latest.loc[stopped & ~latest.quote_ok, "reason"] = "halted"
            merged = base[["code","name","symbol","market"]].merge(latest, on="code",validate="1:1")
            st.session_state[key] = merged
        except Exception:
            failures.append(market)
            merged = st.session_state.get(key, base)
            try:
                daily = daily_frames()[market]
                if daily["asof"].iloc[0] > merged["asof"].iloc[0]:
                    merged = daily
                    st.session_state[key] = merged
            except (ValueError, KeyError, OSError, TypeError):
                pass
        frames.append(merged)
    return pd.concat(frames, ignore_index=True), failures, window


@st.fragment(run_every=60)
def pulse(window):
    if int(time.time() // INTERVAL) != window:
        st.rerun()
