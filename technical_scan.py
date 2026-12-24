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
    ohlc=["Open","High","Low","Close"]
    frame=frame[ohlc+(["Volume"] if "Volume" in frame else [])].apply(pd.to_numeric,errors="coerce").dropna(subset=ohlc)
    frame=frame[(frame[ohlc]>0).all(axis=1)]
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

@st.cache_data(ttl=3600,max_entries=16,show_spinner=False)
def download_research(symbols):
    """Ten years of evaluation plus three years of indicator warm-up."""
    end=pd.Timestamp.today().normalize()+pd.Timedelta(days=1)
    start=end-pd.DateOffset(years=13)
    return yf.download(list(symbols),start=start.date().isoformat(),end=end.date().isoformat(),
                       auto_adjust=True,group_by="ticker",threads=6,progress=False,timeout=15)


def batch_research(candidates,track,fee,fetch=download_research,progress=None,now=None,experiments=False):
    from strategy_backtest import SHORT_METHODS,STRATEGIES,TRACKS,short_signals,summarize
    stamp=pd.Timestamp(now or pd.Timestamp.today()).normalize().tz_localize(None)
    start=stamp-pd.DateOffset(years=10)
    recent=start+pd.DateOffset(years=6)
    items=[(r.code,yahoo_symbol(r.code,r.symbol),r.market,r.name) for r in candidates.itertuples()]
    tracks=tuple(TRACKS) if track=="all" else (track,)
    markets={}
    if experiments:
        from research_lab import MARKET_PROXIES,lab_signals
        try:
            selected={m:MARKET_PROXIES[m] for m in candidates.market.unique() if m in MARKET_PROXIES}
            raw=fetch(tuple(selected.values()))
            for m,symbol in selected.items():
                try: markets[m]=extract(raw,symbol,m,now)
                except Exception: pass
        except Exception: pass
    records={}; failures={}
    def failed_for(code,reason):
        for key in ((tr,code) for tr in tracks):
            if key not in records: failures[key]=reason
    def examine(group,loader):
        try:
            batch=loader(tuple(s for _,s,_,_ in group))
            if len(group)>1 and not isinstance(batch.columns,pd.MultiIndex):
                raise ValueError("no_price")
        except Exception:
            for code,_,_,_ in group: failed_for(code,"download")
            return
        for code,symbol,market,name in group:
            try:
                frame=extract(batch,symbol,market,now)
                if len(frame.loc[frame.index>=start])<2300:
                    raise ValueError("history")
            except ValueError as e:
                failed_for(code,str(e) if str(e) in ("history","stale","no_price") else "calculation")
                continue
            except Exception:
                failed_for(code,"calculation"); continue
            signal_cache={}
            for tr in tracks:
                key=(tr,code)
                if key in records: continue
                try:
                    if tr!="short" and len(frame.loc[frame.index<start])<560:
                        raise ValueError("history")
                    family="short" if tr=="short" else "abc"
                    if family not in signal_cache:
                        signal_cache[family]=lab_signals(frame,tr,markets.get(market)) if experiments else (
                            short_signals(frame) if family=="short" else signals(frame),
                            SHORT_METHODS if tr=="short" else STRATEGIES)
                    sig,methods=signal_cache[family]
                    local=[]
                    periods=(("full",start,None),("recent",recent,None))
                    if experiments: periods+=(("early",start,recent),)
                    for period,cut,stop in periods:
                        summary,_,_=summarize(frame,sig,fee,cut,TRACKS[tr],methods,end=stop,market_prices=markets.get(market))
                        local.append(summary.assign(track=tr,code=code,name=name,market=market,period=period,
                            current_signal=summary.strategy.map(sig.iloc[-1]).astype(bool),
                            end=frame.index[-1].date().isoformat()))
                    records[key]=pd.concat(local,ignore_index=True); failures.pop(key,None)
                except ValueError as e:
                    failures[key]=str(e) if str(e) in ("history","stale","no_price") else "calculation"
                except Exception:
                    failures[key]="calculation"
    for start_idx in range(0,len(items),20):
        examine(items[start_idx:start_idx+20],fetch)
        if progress: progress(min(1,(start_idx+20)/max(1,len(items))),"scan")
    retry=[item for item in items if any(failures.get((tr,item[0])) in ("download","no_price","calculation") for tr in tracks)]
    fresh=download_research.__wrapped__ if fetch is download_research else fetch
    for i in range(0,len(retry),5):
        examine(retry[i:i+5],fresh)
        if progress:progress(min(1,(i+5)/max(1,len(retry))),"retry")
    results=pd.concat(list(records.values()),ignore_index=True) if records else pd.DataFrame()
    failed=pd.DataFrame([{"track":tr,"code":c,"name":n,"market":m,"reason":failures[(tr,c)]}
                         for tr in tracks for c,_,m,n in items if (tr,c) in failures],
                        columns=["track","code","name","market","reason"])
    return results,failed,len(retry)


def aggregate_research(results):
    """Pool completed trades, not arithmetic averages of ticker win rates.
    CAGR is median across symbols; worst MDD is individual, not portfolio MDD.
    """
    rows=[]
    for (strategy,days),g in results.groupby(["strategy","days"],sort=False):
        n=int(g.trades.sum()); wins=int(g.wins.sum())
        weighted=lambda c: (g[c].fillna(0)*g.trades).sum()/n if n else np.nan
        mcount=int(g.market_count.sum()) if "market_count" in g else 0
        mexcess=(g.market_excess.fillna(0)*g.market_count).sum()/mcount if mcount else np.nan
        mwins=int(g.market_wins.sum()) if "market_wins" in g else 0
        rows.append({"strategy":strategy,"days":days,"trades":n,"wins":wins,"winrate":100*wins/n if n else np.nan,
                     "market_count":mcount,"market_excess":mexcess,"market_winrate":100*mwins/mcount if mcount else np.nan,
                     "avg":weighted("avg"),"daily":weighted("daily"),"companies":int(g.code.nunique()),
                     "active_companies":int(g.loc[g.trades.gt(0),"code"].nunique()),"median_cagr":g.cagr.median(),
                     "median_excess":g.excess_cagr.median(),"worst_mdd":g.mdd.min()})
    return pd.DataFrame(rows)


def render_saved_snapshot(t,track):
    """Small derived-result snapshot: show instantly without another price download."""
    from pathlib import Path
    from strategy_backtest import TRACKS,hold_label,method_label,rank_performance
    from display_units import table_unit
    p=Path(__file__).with_name("research_snapshot.csv")
    if not p.is_file():return
    try:
        all_rows=pd.read_csv(p)
        d=all_rows.loc[all_rows.track.eq(track)]
        if d.empty:return
        first=d.iloc[0]
    except (OSError,ValueError,KeyError):
        return
    st.markdown("**"+t("저장된 10년 전략 검증","Saved 10-year research","Kiểm định 10 năm đã lưu")+"**")
    st.caption(f"{first['asof']} · "+t("현재 입력과 별개인 고정 후보·비용 검증","Fixed candidate/cost snapshot, independent of current inputs","Ảnh chụp ứng viên/chi phí cố định, độc lập với đầu vào hiện tại")
               +f" · {int(first.completed)}/{int(first.candidates)} · {int(first.fee_bps)} bp")
    st.caption(t("SPY·KODEX 200 동일 거래일 비교. 현재 후보군으로 과거를 보는 탐색적 연구이며 독립 검증·전체 시장·실제 포트폴리오 결과가 아닙니다.",
                 "Matched trade dates vs SPY/KODEX 200. Exploratory research on today's candidates; not independent validation, the full market, or portfolio returns.",
                 "So cùng ngày giao dịch với SPY/KODEX 200. Nghiên cứu thăm dò ứng viên hiện tại, không phải kiểm định độc lập hay lợi nhuận danh mục."))
    period=st.radio(t("저장 검증 기간","Saved research period","Kỳ đã lưu"),["full","recent","early"],horizontal=True,
                    format_func=lambda k:{"full":t("전체 10년","Full 10 years","10 năm"),"recent":t("최근 4년","Recent 4 years","4 năm gần đây"),"early":t("이전 6년","Earlier 6 years","6 năm trước")}[k],key="snapshot_period_"+track)
    d=d[d.period.eq(period)]
    metric="daily" if track=="short" else "avg"
    metric=st.radio(t("저장 순위 기준","Rank saved results by","Xếp hạng kết quả đã lưu"),[metric,"market_excess"],horizontal=True,
                    format_func=lambda k:{"daily":t("일 환산","Daily equivalent","Quy đổi ngày"),"avg":t("평균 수익률","Mean return","Lợi nhuận TB"),"market_excess":t("ETF 초과수익","ETF excess","Vượt ETF")}[k],key="snapshot_sort_"+track)
    if track=="short":
        h=st.select_slider(t("저장 보유기간","Saved holding sessions","Số phiên giữ đã lưu"),TRACKS[track],value=5,format_func=lambda h:hold_label(t,h),key="snapshot_hold")
        d=rank_performance(d[d.days.eq(h)],sort_field=metric)
    else:
        d=pd.concat([rank_performance(g,sort_field=metric) for _,g in d.groupby("days",sort=True)],ignore_index=True)
    fields={"rank":t("순위","Rank","Hạng"),"strategy":t("전략","Method","Phương pháp"),"days":t("보유","Holding","Giữ"),
            "trades":t("완료 거래","Trades","Giao dịch"),"active_companies":t("거래 종목","Active stocks","Mã giao dịch"),
            "winrate":t("승률 %","Win rate %","Thắng %"),"avg":t("평균 %","Mean %","TB %"),"market_excess":t("ETF 초과 %p","ETF excess pp","Vượt ETF đpt"),
            "market_count":t("ETF 비교 거래","Matched trades","So khớp"),"market_winrate":t("ETF 초과 비율 %","ETF beat %","Vượt ETF %")}
    if track=="short":fields["daily"]=t("일 환산 %","Daily %","Ngày %")
    fields["worst_mdd"]=t("최악 종목 MDD %","Worst stock MDD %","MDD mã tệ nhất %")
    if track!="short":fields["median_excess"]=t("보유 대비 CAGR 차이 중앙값 %p","Median CAGR vs hold pp","Chênh CAGR trung vị đpt")
    d=d.assign(strategy=d.strategy.map(lambda m:method_label(t,m)),days=d.days.map(lambda h:hold_label(t,h)))
    table_unit(t,t("회 · 종목 · % · %p","Trades · stocks · % · pp","Lần · mã · % · đpt"))
    st.dataframe(d[list(fields)].rename(columns=fields).round(3 if track=="short" else 1),hide_index=True,width="stretch")
    st.caption(t("순위 조건: 20회·5종목 이상, ETF 초과수익 기준은 비교 거래 80% 이상.","Rank: ≥20 trades and ≥5 active stocks; ETF excess requires ≥80% coverage.","Xếp hạng: ≥20 giao dịch và ≥5 mã; vượt ETF cần ≥80% so khớp."))
    st.download_button(t("저장 검증 전체 CSV","Saved research CSV","CSV kiểm định đã lưu"),p.read_bytes(),"research_snapshot.csv",key="saved_research_csv")


def render_track_research(t,ranked,window_id):
    from strategy_backtest import TRACKS,MIN_TRADES,track_label,hold_label,method_label,rank_performance
    with st.expander(t("3트랙 일괄 백테스트 · 성과 랭킹","Three-track batch backtest & rankings","Kiểm định hàng loạt · xếp hạng ba nhóm")):
        track=st.radio(t("검증 트랙","Research track","Nhóm kiểm định"),list(TRACKS),format_func=lambda k:track_label(t,k),horizontal=True,key="research_track")
        if ranked.empty:
            st.caption(t("새 검증에는 재무 후보가 필요합니다.","New research requires verified financial candidates.","Kiểm định mới cần ứng viên đã xác minh."))
            render_saved_snapshot(t,track); return
        limits=sorted(set(min(len(ranked),x) for x in (20,50,100,len(ranked))))
        count=st.selectbox(t("검증 종목 수 (랭킹 상위)","Top ranked candidates","Số ứng viên đứng đầu"),limits,key="research_count")
        fee=st.number_input(t("편도 비용 (bp)","Per-side cost (bp)","Chi phí một chiều (bp)"),0,300,15,key="research_fee")
        candidates=ranked.head(count)
        experiments=st.checkbox(t("개선 전략·시장 ETF 비교 포함","Include experimental rules and market ETFs","Gồm chiến lược thử nghiệm và ETF thị trường"),value=True,key="research_experiments")
        signature=(tuple(candidates.code),window_id,fee,experiments)
        st.caption(t("현재 후보를 과거 가격에 적용한 탐색적 연구로 당시 재무정보·상장폐지 종목은 반영하지 않습니다. 전체 시장 투자 성과나 실제 포트폴리오 수익률이 아닙니다.",
                     "Exploratory price study of today's candidates. No point-in-time financials or delisted stocks; not a market-wide or actual portfolio return.",
                     "Nghiên cứu giá của ứng viên hiện tại. Không có dữ liệu tài chính đúng thời điểm hay mã hủy niêm yết; không phải lợi nhuận danh mục thực."))
        if st.button(t("3트랙 한 번에 검증","Run all three tracks","Kiểm định cả ba nhóm"),key="run_batch_research",type="primary"):
            bar=st.progress(0)
            def advance(frac,phase):
                bar.progress(frac,text=t("실패 종목 재시도","Retrying failures","Thử lại lỗi") if phase=="retry" else t("가격 조회 및 검증","Fetching and evaluating","Tải và kiểm định"))
            data,errors,retries=batch_research(candidates,"all",fee,progress=advance,experiments=experiments)
            bar.empty(); st.session_state["_batch_research_lab"]=(signature,data,errors,retries)
        saved=st.session_state.get("_batch_research_lab")
        if not saved:
            render_saved_snapshot(t,track)
            return
        previous,all_data,all_errors,retries=saved
        data=all_data[all_data.track.eq(track)] if not all_data.empty else all_data
        errors=all_errors[all_errors.track.eq(track)]
        if previous!=signature:
            st.warning(t("이전 후보/비용/기준일의 결과입니다. 새 조건으로 다시 실행할 수 있습니다.","Previous candidates/cost/snapshot. Run again for the new settings.","Kết quả ứng viên/chi phí/ngày cũ. Chạy lại với cài đặt mới."))
        total=len(previous[0]); ok=0 if data.empty else int(data.code.nunique())
        st.caption(t("검증 완료","Evaluated","Đã kiểm định")+f" {ok}/{total} · "+t("실패·이력 부족","Failed/short history","Lỗi/thiếu lịch sử")+f" {len(errors)} · "+t("재시도","Retried","Thử lại")+f" {retries} · {previous[2]} bp")
        if not errors.empty:
            st.caption(t("제외·실패 원인","Exclusions & failures","Loại trừ và lỗi"))
            st.dataframe(errors,hide_index=True,width="stretch",height=min(180,40+35*len(errors)))
        if data.empty:
            st.info(t("충분한 가격 이력이 확보되지 않았습니다.","No sufficient price histories.","Không đủ lịch sử giá."));return
        periods=["full","recent","early"] if "early" in set(data.period) else ["full","recent"]
        period=st.radio(t("검증 기간","Evaluation period","Giai đoạn"),periods,index=int(track=="short"),format_func=lambda k:{"full":t("전체 10년","Full 10 years","Toàn bộ 10 năm"),"recent":t("최근 4년","Recent 4 years","4 năm gần đây"),"early":t("이전 6년","Earlier 6 years","6 năm trước")}[k],horizontal=True,key="research_period_"+track)
        if previous[3]:
            missing_proxy=set(data.market.unique())-set(data.loc[data.market_count.gt(0),"market"].unique())
            if missing_proxy: st.caption(t("ETF 비교 가능 거래 없음: ","No matched ETF trades: ","Không có giao dịch so ETF: ")+", ".join(sorted(missing_proxy)))
            st.caption(t("실험 전략은 기존 A/B/C와 별도입니다. RSI·볼린저: 시장 ETF의 이전 종가가 200일선 위, 거래량 필터는 직전 20일 중앙값의 1.2배 이상. 시장 ETF(SPY·KODEX 200) 동일 진입·청산일 수익률 대비 차이를 비교합니다. 과거 분할은 독립 표본 외 검증이 아닙니다.",
                         "Experimental rules are separate from A/B/C. RSI/Bollinger: previous market ETF close above MA200; volume ≥1.2× prior 20-day median. Compare against SPY/KODEX 200 on matching entry/exit dates. Historical split is not an untouched holdout.",
                         "Quy tắc thử nghiệm riêng A/B/C. RSI/Bollinger: ETF trên MA200 ngày trước, khối lượng ≥1.2× trung vị 20 ngày trước. So sánh SPY/KODEX 200 cùng ngày vào/ra. Chia kỳ lịch sử không phải kiểm định độc lập."))
        h=st.select_slider(t("보유기간","Holding period","Thời gian giữ"),options=TRACKS[track],format_func=lambda d:hold_label(t,d),key="research_hold_"+track)
        filtered=data[data.period.eq(period)&data.days.eq(h)]
        # Short comparison is by one chosen horizon. Medium and long show all
        # holding horizons side-by-side, with rank computed within each horizon.
        sort_field="daily" if track=="short" else "avg"
        if previous[3] and data.market_count.gt(0).any():
            sort_field=st.radio(t("순위 기준","Rank by","Xếp hạng theo"),[sort_field,"market_excess"],
                               format_func=lambda k:{"daily":t("일 환산 수익률","Daily return","Lợi nhuận ngày"),"avg":t("평균 수익률","Mean return","Lợi nhuận TB"),"market_excess":t("시장 대비 초과수익","Excess vs market","Vượt thị trường")}[k],horizontal=True,key="research_sort_"+track)
        if track=="short":
            aggregate=rank_performance(aggregate_research(filtered),sort_field=sort_field)
        else:
            whole=aggregate_research(data[data.period.eq(period)])
            aggregate=pd.concat([rank_performance(g,sort_field=sort_field) for _,g in whole.groupby("days",sort=True)],ignore_index=True)
        aggregate["days"]=aggregate.days.map(lambda d:hold_label(t,d))
        aggregate["strategy"]=aggregate.strategy.map(lambda m:method_label(t,m))
        from display_units import table_unit
        table_unit(t,t("회 · 종목 수 · % · %p","Count · companies · % · pp","Số lần · số mã · % · đpt"))
        fields={"rank":t("순위","Rank","Hạng"),"strategy":t("지표/전략","Method","Phương pháp"),"days":t("보유기간","Holding","Thời gian giữ"),"trades":t("완료 거래","Trades","Giao dịch"),"active_companies":t("거래 종목","Active stocks","Mã giao dịch"),"winrate":t("승률 %","Win rate %","Tỷ lệ thắng %"),"avg":t("평균 %","Avg return %","Lợi nhuận TB %"),"daily":t("일 환산 %","Daily equiv. %","% quy đổi/ngày"),"median_cagr":t("종목 CAGR 중앙값 %","Median stock CAGR %","CAGR mã trung vị %"),"median_excess":t("보유 대비 CAGR 차이 중앙값 %p","Median CAGR vs hold pp","Chênh CAGR trung vị đpt"),"worst_mdd":t("최악 종목 MDD %","Worst stock MDD %","MDD mã tệ nhất %")}
        if track!="short":fields.pop("daily")
        if previous[3]:
            fields.update({"companies":t("검증 종목","Evaluated stocks","Mã kiểm định"),"market_count":t("ETF 비교 거래","ETF matched trades","Giao dịch so ETF"),"market_excess":t("ETF 초과 %p","ETF excess pp","Vượt ETF đpt"),"market_winrate":t("ETF 초과 비율 %","ETF beat rate %","Tỷ lệ vượt ETF %")})
        st.dataframe(aggregate[list(fields)].rename(columns=fields).round(3 if track=="short" else 1),hide_index=True,width="stretch")
        if track=="short":
            st.markdown("**"+t("현재 단기 신호 종목 순위","Current short-signal stock ranking","Xếp hạng mã có tín hiệu ngắn hạn")+"**")
            actionable=filtered[filtered.current_signal].copy()
            if actionable.empty:st.info(t("최근 완료 일봉의 신호가 없습니다.","No signals on the latest completed daily bars.","Không có tín hiệu trên nến ngày hoàn tất mới nhất."))
            else:
                actionable=rank_performance(actionable,sort_field=sort_field)
                actionable["strategy"]=actionable.strategy.map(lambda m:method_label(t,m))
                keys={"rank":fields["rank"],"code":t("코드","Code","Mã"),"name":t("기업","Company","Công ty"),"strategy":fields["strategy"],"trades":fields["trades"],"winrate":fields["winrate"],"avg":fields["avg"],"daily":fields["daily"],"mdd":"MDD %","end":t("신호일","Signal date","Ngày tín hiệu")}
                st.dataframe(actionable[list(keys)].rename(columns=keys).round(3),hide_index=True,width="stretch")
        st.caption(t("20회 미만 완료 거래 또는 5종목 미만 거래는 일괄 순위 미부여. ETF 초과수익 순위는 매칭 거래 80% 이상 필요. 선택한 순위 기준으로 정렬. 수익률·승률은 거래 수 가중, CAGR은 종목 중앙값이며 MDD는 최악 종목 기준. 여러 종목의 거래는 중복될 수 있습니다.",
                     "No aggregate rank below 20 completed trades or 5 active stocks. ETF excess ranking requires ≥80% matched trades. Rank by selected metric. Trade-weighted returns/rates; median ticker CAGR; worst ticker drawdown. Trades may overlap across stocks.",
                     "Không xếp hạng tổng hợp dưới 20 giao dịch hoặc 5 mã. Xếp hạng vượt ETF cần ≥80% giao dịch so khớp. Xếp theo tiêu chí đã chọn. Lợi nhuận/tỷ lệ theo số giao dịch; CAGR trung vị mã; MDD mã tệ nhất. Giao dịch có thể trùng."))
        export=pd.concat([all_data.assign(status="ok"),all_errors.assign(status="failed")],ignore_index=True)
        st.download_button(t("전체 성과·실패 CSV","All results & failures CSV","CSV tất cả kết quả và lỗi"),export.to_csv(index=False).encode("utf-8-sig"),"three_track_research.csv")
