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
    for delay in (0,1,3):
        if delay:
            time.sleep(delay)
        try:
            return fetch_market(market,region)
        except (OSError, ValueError, KeyError, TypeError):
            if delay == 3:
                raise


def fetch_market(market, region):
    base = directory()
    joined = match(base[base.market == market], download(region))
    if min(joined.price.notna().mean(), joined.operating.notna().mean(),
           joined.ev.notna().mean()) < .75:
        raise ValueError("Incomplete market")
    joined["halted"] = False
    stamp = pd.Timestamp.now(tz="UTC")
    from markets import usdkrw
    data = features(joined, stamp, usdkrw() if market=="US" else None)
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
            latest.loc[stopped, "reason"] = "halted"
            if "gate" in latest:
                latest.loc[stopped,"gate"]="halted"
            merged = base[["code","name","symbol","market"]].merge(latest, on="code",validate="1:1")
            st.session_state[key] = merged
        except Exception:
            failures.append(market)
            merged = st.session_state.get(key, base)
            try:
                daily = daily_frames()[market]
                if daily["asof"].iloc[0] > merged["asof"].iloc[0]:
                    merged = daily.copy()
                    stopped = merged.code.isin(base.loc[base.reason.eq("halted"), "code"])
                    merged.loc[stopped,"reason"]="halted"
                    if "gate" in merged:
                        merged.loc[stopped,"gate"]="halted"
                    st.session_state[key] = merged
            except (ValueError, KeyError, OSError, TypeError):
                pass
        frames.append(merged)
    return pd.concat(frames, ignore_index=True), failures, window


@st.fragment(run_every=60)
def pulse(window):
    if int(time.time() // INTERVAL) != window:
        st.rerun()


@st.cache_data(ttl=90, show_spinner=False)
def job_status():
    import requests
    from accounts import API
    try:
        res = requests.get(API + "/daily", params={"status":1}, timeout=5)
        res.raise_for_status()
        return res.json()
    except (OSError,ValueError):
        return {}


def kst(value):
    if not value:
        return "—"
    if len(value)==10:
        return value+" UTC"
    return pd.to_datetime(value,utc=True).tz_convert("Asia/Seoul").strftime("%Y-%m-%d %H:%M")


def show_updates(universe,t):
    labels = {"success":t("성공","Success","Thành công"),"pending":t("첫 예약 대기","Pending","Đang chờ"),
              "running":t("갱신 중","Running","Đang chạy"),"failed":t("실패","Failed","Thất bại")}
    status = job_status()
    stamps = " · ".join(f"{m} {kst(rows['asof'].iloc[0])}" for m,rows in universe.groupby("market"))
    st.caption(t("화면 데이터 · 15분 갱신","Displayed data · 15 min","Dữ liệu hiển thị · 15 phút") +
               f" · {stamps} KST")
    if not status:
        st.caption(t("예약 상태 조회 불가","Schedule status unavailable","Không thể kiểm tra lịch"))
        return
    stamp = kst(status.get("lastScheduledSuccess"))
    label = labels.get(status.get("state"),"—")
    if stamp=="—" and status.get("state")=="pending" and status.get("lastSuccess"):
        if pd.Timestamp.now(tz="UTC")-pd.Timestamp(status["lastSuccess"])>pd.Timedelta(hours=25):
            label = t("예약 기록 없음","No scheduled run recorded","Không có bản ghi")
    st.caption(t("마지막 예약 성공","Last scheduled success","Lần chạy thành công")+
               f" · {stamp} KST · {label} · "+
               t("시도","Attempts","Lần thử")+f" {status.get('attempts',0)}/3")
    st.caption(t("무접속 데이터 최종 저장","Last background save","Lưu nền gần nhất")+
               f" · {kst(status.get('lastSuccess'))} KST")



def public_refresh_notice(universe,failures,t,now=None):
    """Only warn about stale data relevant to analysis, not internal job status."""
    if not failures:
        return
    now=pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    stale=False
    for market in failures:
        rows=universe.loc[universe.market.eq(market),"asof"]
        dates=pd.to_datetime(rows,utc=True,errors="coerce",format="mixed")
        if dates.empty or dates.isna().any() or (now-dates.min())>pd.Timedelta(seconds=2*INTERVAL):
            stale=True
            break
    if stale:
        st.warning(t("일부 데이터가 최신 상태가 아닙니다. 저장된 자료를 표시합니다.",
                     "Some data are not current. Showing the last available records.",
                     "Một số dữ liệu chưa cập nhật. Hiển thị dữ liệu gần nhất đã lưu."))
