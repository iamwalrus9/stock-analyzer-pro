"""On-demand technical search over financially qualified ranking candidates only."""
import numpy as np
import pandas as pd
import streamlit as st
import yfinance as yf
from markets import yahoo_symbol
from strategy_backtest import signals

@st.cache_data(ttl=3600,max_entries=32,show_spinner=False)
def download_batch(symbols):
    return yf.download(list(symbols),period="5y",auto_adjust=True,group_by="ticker",
                       threads=6,progress=False,timeout=12)

def extract(batch,symbol,market,now=None):
    if batch.empty:
        raise ValueError("no_price")
    if isinstance(batch.columns,pd.MultiIndex):
        if symbol in batch.columns.get_level_values(0):
            frame=batch[symbol]
        elif symbol in batch.columns.get_level_values(1):
            frame=batch.xs(symbol,level=1,axis=1)
        else:
            raise ValueError("no_price")
    else:
        frame=batch
    if not {"Open","High","Low","Close"}.issubset(frame.columns):
        raise ValueError("no_price")
    frame=frame[["Open","High","Low","Close"]].apply(pd.to_numeric,errors="coerce").dropna()
    frame=frame[(frame>0).all(axis=1)]
    frame.index=pd.to_datetime(frame.index).tz_localize(None).normalize()
    frame=frame[~frame.index.duplicated(keep="last")].sort_index()
    local_now=now if now is not None else pd.Timestamp.now(tz="Asia/Seoul" if market=="KR" else "America/New_York")
    today=pd.Timestamp(local_now.date())
    frame=frame[frame.index<today] # conservatively exclude the current calendar day's bar
    if frame.empty:
        raise ValueError("no_price")
    if today-frame.index[-1]>pd.Timedelta(days=7):
        raise ValueError("stale")
    if len(frame)<650 or (frame.index[-1]-frame.index[0]).days<1000:
        raise ValueError("history")
    return frame

def scan(candidates,fetch=download_batch,progress=None,now=None):
    items=[(r.code,yahoo_symbol(r.code,r.symbol),r.market,r.name) for r in candidates.itertuples()]
    rows=[]; failures={}
    def examine(group):
        try:
            batch=fetch(tuple(s for _,s,_,_ in group))
        except Exception:
            for code,_,_,_ in group: failures[code]="download"
            return
        if len(group)>1 and not isinstance(batch.columns,pd.MultiIndex):
            for code,_,_,_ in group: failures[code]="no_price"
            return
        for code,symbol,market,name in group:
            try:
                frame=extract(batch,symbol,market,now)
                sig=signals(frame).iloc[-1]
                rows.append({"code":code,"name":name,"market":market,"signal":",".join(m for m in "ABC" if sig[m]),
                             "conditions":int(sig["count"]),"weekly":int(sig["week_count"]),"monthly":int(sig["month_count"]),
                             "date":frame.index[-1].date().isoformat()})
                failures.pop(code,None)
            except ValueError as err:
                failures[code]=str(err) if str(err) in ("history","stale","no_price") else "calculation"
            except Exception:
                failures[code]="calculation"
    for start in range(0,len(items),25):
        examine(items[start:start+25])
        if progress:progress(min(1,(start+25)/max(1,len(items))),"scan")
    retry=[item for item in items if failures.get(item[0]) in ("download","no_price","calculation")]
    # Bypass cached failed chunks through individual or smaller fresh groups. One retry only.
    for start in range(0,len(retry),5):
        group=retry[start:start+5]
        # Cached failed success/empty frames should not block the retry. Unwrapped cached function is deliberate.
        original=fetch
        if original is download_batch:
            fetch=download_batch.__wrapped__
        examine(group)
        fetch=original
        if progress:progress(min(1,(start+5)/max(1,len(retry))),"retry")
    records=pd.DataFrame(rows,columns=["code","name","market","signal","conditions","weekly","monthly","date"])
    error=pd.DataFrame([{"code":c,"name":n,"market":m,"reason":failures[c]} for c,_,m,n in items if c in failures],
                       columns=["code","name","market","reason"])
    return records,error,len(retry)

def render_technical_scan(t,ranked,window_id):
    with st.expander(t("A/B/C 기술적 신호 검색","A/B/C technical signals","Tín hiệu kỹ thuật A/B/C")):
        if ranked.empty:
            st.caption(t("재무 기준 검증을 통과한 랭킹 후보가 필요합니다.","Requires financially verified ranking candidates.","Cần ứng viên đã xác minh tài chính."))
            return
        codes=tuple(ranked.code)
        signature=(codes,window_id)
        st.caption(t("검증된 랭킹 후보만 대상. 버튼을 눌렀을 때 가격을 묶음 조회하고 실패 종목만 재시도합니다.",
                     "Verified ranked candidates only. Prices download in batches on demand; failed symbols retry once.",
                     "Chỉ ứng viên đã xác minh. Tải giá theo lô khi yêu cầu và thử lại mã lỗi một lần.")+f" · {len(codes):,}")
        if st.button(t("A/B/C 신호 검색","Scan A/B/C signals","Quét tín hiệu A/B/C"),key="tech_scan"):
            bar=st.progress(0)
            def advance(frac,phase):
                bar.progress(frac,text=t("실패 종목 재시도","Retrying failures","Thử lại lỗi") if phase=="retry" else t("가격 조회 및 계산","Fetching and calculating","Tải và tính toán"))
            result,errors,retried=scan(ranked,progress=advance)
            bar.empty()
            st.session_state["_tech_scan"]=(signature,result,errors,retried)
        saved=st.session_state.get("_tech_scan")
        if not saved:
            return
        past_signature,data,errors,retried=saved
        past_codes,past_window=past_signature
        if past_signature!=signature:
            st.warning(t("이전 검색 결과입니다. 현재 재무 데이터 또는 후보가 변경되었습니다. 새 결과를 보려면 다시 검색하세요.",
                         "Previous scan: financial data or candidates have changed. Run again for current results.",
                         "Kết quả quét trước: dữ liệu tài chính hoặc ứng viên đã thay đổi. Quét lại để xem kết quả mới."))
        st.caption(t("검색 당시 데이터","Scan snapshot","Dữ liệu lúc quét")+" · "+" · ".join(f"{m} {stamp} UTC" for m,stamp in past_window))
        matched=data[data.signal.ne("")]
        st.write(t("신호 종목","Matches","Có tín hiệu")+f" {len(matched)} / {len(past_codes)} · "+
                 t("재시도","Retried","Thử lại")+f" {retried} · "+t("데이터 부족/실패","Missing/failed","Thiếu/lỗi")+f" {len(errors)}")
        cols=st.columns(3)
        for col,mode,label in zip(cols,"ABC",(t("장기 바닥","Long-term base","Đáy dài hạn"),t("상승 눌림목","Uptrend pullback","Điều chỉnh tăng"),t("추세 전환","Trend reversal","Đảo chiều"))):
            col.metric(f"{mode} · {label}",int(data.signal.str.split(",").apply(lambda parts:mode in parts).sum()))
        st.caption(t("전략 중복 신호 포함","Strategies may overlap","Tín hiệu có thể trùng lặp"))
        if not matched.empty:
            from display_units import table_unit
            table_unit(t,t("조건 충족 개수","Condition counts","Số điều kiện"))
            st.dataframe(matched.rename(columns={"code":t("코드","Code","Mã"),"name":t("종목명","Company","Công ty"),"market":t("시장","Market","Thị trường"),"signal":t("신호","Signal","Tín hiệu"),"conditions":t("전체","Total","Tổng"),"weekly":t("주봉","Weekly","Tuần"),"monthly":t("월봉","Monthly","Tháng"),"date":t("기준일","As of","Ngày")}),hide_index=True,width="stretch")
        else:
            st.info(t("조건에 맞는 신호가 없습니다.","No matching signals.","Không có tín hiệu phù hợp."))
        if not errors.empty:
            reasons={"history":t("가격 이력 부족","Insufficient price history","Thiếu lịch sử giá"),
                     "stale":t("최근 가격 없음","Stale prices","Giá không cập nhật"),
                     "no_price":t("가격 자료 없음","No price data","Không có dữ liệu giá"),
                     "download":t("다운로드 실패","Download failed","Tải thất bại"),
                     "calculation":t("계산 오류","Calculation error","Lỗi tính toán")}
            st.dataframe(errors.assign(reason=errors.reason.map(reasons).fillna(errors.reason)).rename(columns={"code":t("코드","Code","Mã"),"name":t("종목명","Company","Công ty"),"market":t("시장","Market","Thị trường"),"reason":t("실패 사유","Failure reason","Lý do lỗi")}),hide_index=True,width="stretch")
        joined=pd.concat([data.assign(status="ok"),errors.assign(status="failed")],ignore_index=True)
        st.download_button(t("전체 신호·실패 CSV","All signals and failures CSV","CSV tín hiệu và lỗi"),
                           joined.to_csv(index=False).encode("utf-8-sig"),"technical_scan.csv")
        st.caption(t("현재 기준의 후보 검색이며 모든 시장 종목의 역사적 재무 백테스트가 아닙니다.",
                     "Current candidate scan, not a historical financial backtest of all listed stocks.",
                     "Lọc ứng viên hiện tại, không phải kiểm định tài chính lịch sử toàn thị trường."))
