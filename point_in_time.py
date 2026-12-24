"""Historical eligibility gate: never assume today's listing or fundamentals in the past.

Inputs are dated extracts supplied by the data owner. This validates timing/schema, not
the authenticity, completeness, redistribution rights or revision provenance of vendor data.
"""
from pathlib import Path
import numpy as np
import pandas as pd
from eligibility import MIN_CAP_KRW

UNIVERSE_COLUMNS=("market","code","session","decision_at","known_at","market_cap_krw","listed","halted","managed","is_financial","instrument","source")
FILING_COLUMNS=("market","code","fiscal_end","known_at","roe_pct","debt_pct","operating_profit","filing_id","source")
KEY=["market","code"]
MAX_FUNDAMENTAL_AGE=550  # conservatively flag stale annual filings separately

def _required(frame,columns):
    absent=set(columns)-set(frame.columns)
    if absent:raise ValueError("Missing columns: "+", ".join(sorted(absent)))
    return frame.loc[:,columns].copy()

def _timestamp(series,name):
    # Require explicit UTC/local offset. Naive dates cannot establish information availability.
    v=series.astype("string").str.strip()
    aware=v.str.contains(r"(?:Z|[+-]\d{2}:?\d{2})$",regex=True,na=False)
    out=pd.to_datetime(v.where(aware),format="mixed",utc=True,errors="coerce")
    if out.isna().any():raise ValueError("Invalid or timezone-naive timestamp: "+name)
    return out

def _date(series,name):
    raw=series.astype("string").str.strip()
    out=pd.to_datetime(raw.where(raw.str.fullmatch(r"\d{4}-\d{2}-\d{2}",na=False)),format="%Y-%m-%d",errors="coerce")
    if out.isna().any():raise ValueError("Invalid YYYY-MM-DD: "+name)
    return out

def _flags(series):
    return series.astype("string").str.lower().str.strip().map({"true":True,"1":True,"1.0":True,"false":False,"0":False,"0.0":False}).astype("boolean")

def _identity(d):
    for k in KEY+["source"]:
        d[k]=d[k].astype("string").str.strip()
        if d[k].isna().any() or d[k].eq("").any():raise ValueError("Missing identity/source: "+k)
    if not d.market.isin(["KR","US"]).all():raise ValueError("market must be KR or US")
    # Korean codes are identifiers, not integers; avoid losing leading zeros.
    if not d.loc[d.market.eq("KR"),"code"].str.fullmatch(r"\d{6}").all():raise ValueError("KR code must contain six digits")
    return d

def _universe(frame):
    u=_identity(_required(frame,UNIVERSE_COLUMNS))
    u["session"]=_date(u.session,"session")
    u["decision_at"]=_timestamp(u.decision_at,"decision_at")
    u["known_at"]=_timestamp(u.known_at,"universe known_at")
    # decision_at must correspond to the stated local-market session.
    for market,tz in (("KR","Asia/Seoul"),("US","America/New_York")):
        a=u.market.eq(market)
        local=u.loc[a,"decision_at"].dt.tz_convert(tz).dt.tz_localize(None).dt.normalize()
        if not local.eq(u.loc[a,"session"]).all():raise ValueError("Decision timestamp does not match local session")
    u["market_cap_krw"]=pd.to_numeric(u.market_cap_krw,errors="coerce").replace([np.inf,-np.inf],np.nan)
    for c in ("listed","halted","managed","is_financial"):u[c]=_flags(u[c])
    u["instrument"]=u.instrument.astype("string").str.strip().str.upper()
    groups=KEY+["session"]
    if u.groupby(groups).decision_at.nunique().gt(1).any():raise ValueError("Conflicting decision time for one security/session")
    u=u.drop_duplicates()
    if u.duplicated(groups+["known_at"]).any():raise ValueError("Conflicting universe revisions at the same timestamp")
    return u

def _filings(frame):
    f=_identity(_required(frame,FILING_COLUMNS))
    f["fiscal_end"]=_date(f.fiscal_end,"fiscal_end")
    f["known_at"]=_timestamp(f.known_at,"filing known_at")
    # Reject impossible end-before-information ordering, using local fiscal date.
    for market,tz in (("KR","Asia/Seoul"),("US","America/New_York")):
        a=f.market.eq(market)
        local=f.loc[a,"known_at"].dt.tz_convert(tz).dt.tz_localize(None).dt.normalize()
        if local.lt(f.loc[a,"fiscal_end"]).any():raise ValueError("Financial information dated before fiscal period end")
    for c in ("roe_pct","debt_pct","operating_profit"):f[c]=pd.to_numeric(f[c],errors="coerce").replace([np.inf,-np.inf],np.nan)
    f["filing_id"]=f.filing_id.astype("string").str.strip()
    if f.filing_id.isna().any() or f.filing_id.eq("").any():raise ValueError("Missing filing identifier")
    f=f.drop_duplicates()
    if f.duplicated(KEY+["fiscal_end","known_at"]).any():raise ValueError("Conflicting filing revisions at same timestamp")
    # A late revision of an older year must not displace the newer available fiscal period.
    f=f.sort_values(KEY+["known_at","fiscal_end"])
    latest=f.groupby(KEY).fiscal_end.cummax()
    f=f[f.fiscal_end.eq(latest)].drop_duplicates(KEY+["known_at"],keep="last")
    return f.rename(columns={"known_at":"filing_known_at","source":"filing_source"})

def historical_gate(universe,filings):
    """Exact daily listing snapshot plus newest fiscal period actually available at decision."""
    u=_universe(universe);f=_filings(filings)
    keys=KEY+["session"]
    original=u[keys+["decision_at"]].drop_duplicates(keys)
    timely=u[u.known_at.le(u.decision_at)].sort_values("known_at").drop_duplicates(keys,keep="last")
    snap=original.merge(timely.drop(columns="decision_at"),on=keys,how="left",validate="one_to_one")
    # merge_asof requires globally time-sorted keys even when using identity groups.
    left=snap.sort_values("decision_at")
    right=f.sort_values("filing_known_at")
    if right.empty:
        joined=left.copy()
        for c in ("roe_pct","debt_pct","operating_profit"):joined[c]=np.nan
        for c in ("filing_known_at","fiscal_end"):joined[c]=pd.NaT
        joined["filing_id"]=pd.NA;joined["filing_source"]=pd.NA
    else:
        joined=pd.merge_asof(left,right,left_on="decision_at",right_on="filing_known_at",by=KEY,direction="backward")
    z=joined
    state=pd.Series("pass",index=z.index,dtype="string")
    reason=pd.Series("qualified",index=z.index,dtype="string")
    def mark(mask,category,why):
        mask=mask.fillna(False)&state.eq("pass")
        state.loc[mask]=category;reason.loc[mask]=why
    mark(z.known_at.isna(),"missing","snapshot_unavailable_at_decision")
    mark(z[["listed","halted","managed","is_financial"]].isna().any(axis=1)|z.instrument.isna()|z.instrument.eq(""),"missing","listing_status_missing")
    mark(~z.listed,"excluded","not_listed")
    mark(z.halted,"excluded","halted")
    mark(z.managed,"excluded","managed")
    mark(~z.instrument.eq("COMMON"),"excluded","non_common_instrument")
    mark(z.is_financial,"finance","finance_separate")
    mark(z.market_cap_krw.isna()|z.market_cap_krw.le(0),"missing","historical_market_cap_missing")
    mark(z.market_cap_krw.lt(MIN_CAP_KRW),"fail","market_cap_below_50bn")
    mark(z.filing_known_at.isna(),"missing","filing_not_available")
    mark((z.session-z.fiscal_end).dt.days.gt(MAX_FUNDAMENTAL_AGE),"missing","stale_fundamentals")
    mark(z[["roe_pct","debt_pct","operating_profit"]].isna().any(axis=1),"missing","financial_metric_missing")
    mark(z.roe_pct.lt(5),"fail","roe_below_5")
    mark(z.debt_pct.gt(200)|z.debt_pct.lt(0),"fail","debt_outside_0_200")
    mark(z.operating_profit.le(0),"fail","operating_loss")
    return z.assign(gate=state,reason=reason).sort_values(keys).reset_index(drop=True)

def eligible_signals(signal,gate,market,code):
    """Fail closed: a missing exact-date universe row never becomes an eligible trade."""
    d=gate[(gate.market==market)&(gate.code==str(code))]
    if d.session.duplicated().any():raise ValueError("Duplicate gate session")
    qualified=d.set_index("session").gate.eq("pass")
    idx=pd.DatetimeIndex(signal.index)
    if idx.tz is not None:idx=idx.tz_convert("Asia/Seoul" if market=="KR" else "America/New_York").tz_localize(None)
    allowed=qualified.reindex(idx.normalize(),fill_value=False).to_numpy(dtype=bool)
    return signal.fillna(False).astype(bool)&pd.Series(allowed,index=signal.index)

def dart_readiness(directory=None):
    """Existing DART receipt-date audit. It cannot create missing status/cap history."""
    directory=Path(directory or Path(__file__).with_name("financial_data"))
    rows=[]
    for p in sorted(directory.glob("*.csv")):
        try:
            d=pd.read_csv(p,dtype={"receipt":str})
            receipt=d.receipt.astype("string")
            dates=pd.to_datetime(receipt.str.slice(0,8).where(receipt.str.fullmatch(r"\d{14}",na=False)),format="%Y%m%d",errors="coerce")
            fiscal=pd.to_numeric(d.year,errors="coerce")
            valid=dates.notna()&fiscal.notna()&dates.dt.year.gt(fiscal)
            rows.append(dict(code=p.stem,annual_rows=len(d),valid_receipts=int(valid.sum()),first_year=int(fiscal.min()) if fiscal.notna().any() else None,
                             last_year=int(fiscal.max()) if fiscal.notna().any() else None,historical_cap=False,historical_listing=False,
                             original_revision_verified=False))
        except (OSError,ValueError,AttributeError,KeyError):continue
    return pd.DataFrame(rows)

def render_pit_lab(t):
    import streamlit as st
    with st.expander(t("과거 재무·상장 데이터 검증","Historical data integrity","Kiểm tra dữ liệu lịch sử")):
        d=dart_readiness()
        if not d.empty:
            st.caption(t("현재 저장된 연간 DART 재무 자료의 공시 접수번호 확인 결과. 과거 시가총액·상장 상태·원본 수정 이력은 아직 검증되지 않았습니다.",
                         "Audit of filing receipts in locally saved annual DART data. Historical cap/listing state and original revisions are not yet verified.",
                         "Kiểm tra số tiếp nhận hồ sơ DART lưu trữ. Chưa xác minh vốn hóa, trạng thái niêm yết và bản gốc lịch sử."))
            st.dataframe(d.rename(columns={"code":t("종목","Stock","Mã"),"annual_rows":t("연간 행","Annual rows","Dòng năm"),"valid_receipts":t("접수일 확인","Dated receipts","Ngày nhận"),"first_year":t("첫 연도","First year","Năm đầu"),"last_year":t("마지막 연도","Last year","Năm cuối"),"historical_cap":t("시총 이력","Cap history","Lịch sử vốn hóa"),"historical_listing":t("상장 이력","Listing history","Lịch sử niêm yết"),"original_revision_verified":t("원본 검증","Original revision","Bản gốc")}),hide_index=True,width="stretch")
        st.caption(t("파일당 최대 25만 행의 파일 검증용입니다. market은 KR/US, 보통주 instrument는 COMMON, 상태 플래그는 0/1, 시각은 UTC 오프셋 포함. 역사적 일별 종목 스냅샷과 공시 시각이 기록된 재무 CSV를 업로드하면 당시 이용 가능했던 조건만 판별합니다. 검증되지 않은 값은 통과시키지 않으며 데이터 제공자의 원본·상장폐지 포함 여부는 별도 확인이 필요합니다.",
                     "Upload up to 250,000 rows per CSV; KR/US, COMMON for ordinary equity, 0/1 status flags, explicit UTC offset. Upload point-in-time daily listing snapshots and timestamped financial CSVs. Only information available at each decision is used; vendor provenance and delisted coverage still require verification.",
                     "Tải tối đa 250.000 dòng mỗi CSV; KR/US, COMMON, cờ 0/1, thời gian có múi giờ. Tải ảnh chụp niêm yết theo ngày và CSV tài chính có thời gian. Chỉ dùng thông tin đã có khi quyết định; cần xác minh nguồn và mã hủy niêm yết."))
        st.download_button(t("일별 종목 CSV 양식","Daily universe CSV template","Mẫu CSV danh sách ngày"),(",".join(UNIVERSE_COLUMNS)+"\n").encode(),"pit_universe_template.csv",key="pit_ut")
        st.download_button(t("재무 공시 CSV 양식","Financial filing CSV template","Mẫu CSV hồ sơ tài chính"),(",".join(FILING_COLUMNS)+"\n").encode(),"pit_filings_template.csv",key="pit_ft")
        u=st.file_uploader(t("일별 종목·시총·상태 CSV","Daily universe, cap and status CSV","CSV danh sách, vốn hóa, trạng thái"),type="csv",key="pit_u")
        f=st.file_uploader(t("재무·공시 시각 CSV","Financials and filing times CSV","CSV tài chính và thời điểm hồ sơ"),type="csv",key="pit_f")
        import hashlib
        signature=tuple(hashlib.sha256(x.getvalue()).hexdigest() for x in (u,f)) if u is not None and f is not None else None
        if st.button(t("과거 조건 검증","Validate historical eligibility","Kiểm định điều kiện lịch sử"),key="pit_run",disabled=u is None or f is None):
            try:
                universe=pd.read_csv(u,dtype={"code":str},nrows=250001)
                filings=pd.read_csv(f,dtype={"code":str},nrows=250001)
                if len(universe)>250000 or len(filings)>250000:raise ValueError(t("CSV당 25만 행 이하로 분할하세요.","Split each CSV to ≤250,000 rows.","Chia mỗi CSV ≤250.000 dòng."))
                result=historical_gate(universe,filings)
                st.session_state["_pit_result"]=(signature,result)
            except (ValueError,TypeError,pd.errors.ParserError) as e:
                st.session_state.pop("_pit_result",None)
                st.error(str(e))
        saved=st.session_state.get("_pit_result")
        if saved is not None and saved[0]==signature:
            result=saved[1]
            counts=result.groupby(["gate","reason"]).size().rename(t("행 수","Rows","Dòng")).reset_index()
            st.dataframe(counts,hide_index=True,width="stretch")
            st.download_button(t("검증 결과 CSV","Historical eligibility result CSV","CSV kết quả điều kiện"),result.to_csv(index=False).encode("utf-8-sig"),"pit_eligibility.csv",key="pit_dl")
            st.caption(t("데이터 조건 검증 결과이며 수익률 검증이 아닙니다. 전체 거래소 이력·상장폐지·조정 가격을 확보해야 역사적 포트폴리오 백테스트가 가능합니다.",
                         "Data eligibility audit, not return validation. A historical portfolio requires full exchange membership/delistings and adjusted prices.",
                         "Kiểm tra điều kiện dữ liệu, không phải lợi nhuận. Cần lịch sử niêm yết/hủy niêm yết và giá điều chỉnh đầy đủ."))
