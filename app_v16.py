from html import escape
import markets
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from quality_engine import DEFAULT_WEIGHTS
from ranking import FACTORS, evaluate
from refresh import current, pulse, public_refresh_notice
from screen_ui import snapshot, render, render_research
from watchlist import favorites
from company_search import search_label
from search_history import history_panel, mark_visit
from strategy_backtest import render_backtest
from display_units import financial_display, money_scale, table_unit
from eligibility import FINANCE, gate_frame
from accounts import account_panel, cloud_favorites, save_weights, signed_in
from value_line import render_value_line, recent_quote, positive
from home_ui import intro, home_content

ROOT = Path(__file__).resolve().parent / "financial_data"
NAMES = {"005930": ("삼성전자", "Samsung Electronics"),
         "035420": ("네이버", "NAVER"), "120030": ("조선선재", "Chosun Welding")}
UNIT = 1e8


@st.cache_data(max_entries=64, show_spinner=False)
def load_company(path, modified_ns):
    data = pd.read_csv(path, dtype={"receipt": str, "shares_status": str})
    for col in ["year", "revenue", "operating", "profit", "equity", "total_equity", "liabilities"]:
        data[col] = pd.to_numeric(data[col], errors="coerce")
    data = data.replace([np.inf, -np.inf], np.nan).dropna(subset=["year"])
    data = data.drop_duplicates("year", keep="last").sort_values("year")
    if data.empty:
        raise ValueError("No annual records")
    return data


def estimates(operating, multiple):
    return operating.where(operating > 0) / UNIT * multiple


def reset_weights():
    st.session_state.update(DEFAULT_WEIGHTS)
    save_weights()


def main():
    st.set_page_config(page_title="MyStockQuant", layout="wide")
    st.markdown("""<style>
    .block-container{max-width:1180px;padding-top:4rem;padding-bottom:7rem}
    .brand{color:#087d70;font:bold clamp(16px,3.5vw,21px) system-ui;letter-spacing:-.6px;line-height:1.3;white-space:nowrap}
    .st-key-msq_topbar [data-testid="stHorizontalBlock"]{flex-wrap:nowrap!important;align-items:center;gap:8px}
    .st-key-msq_topbar [data-testid="stColumn"]{min-width:0!important}
    .st-key-msq_topbar [data-testid="stColumn"]:first-child{flex:1 1 auto!important;width:auto!important}
    .st-key-msq_topbar [data-testid="stColumn"]:last-child{flex:0 0 clamp(92px,31vw,155px)!important;width:auto!important}
    .hero{background:#0b303b;color:white;border-radius:18px;padding:24px;
    display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}
    .hero small{color:#9fe4d2;letter-spacing:1px}
    .hero strong{display:block;font:650 clamp(23px,3vw,34px) system-ui}
    .track{background:#97a9af33;border-radius:8px;margin:5px 0 16px}
    .track div{height:7px;border-radius:8px;background:#11a68b}
    /* This chart is presentation-only: allow page scrolling through it. */
    .st-key-ev_scenario_chart,.st-key-msq_value_chart{touch-action:pan-y}
    .st-key-ev_scenario_chart [data-testid="stPlotlyChart"],
    .st-key-msq_value_chart [data-testid="stPlotlyChart"]{
        pointer-events:none;user-select:none;-webkit-user-select:none;
    }
    .msq-home-title{text-align:center;padding:30px 8px 7px}
    .msq-home-title h1{font:750 clamp(34px,6vw,56px) system-ui;letter-spacing:-2px;color:#087d70;margin:0 0 8px}
    .msq-home-title p{font-size:clamp(15px,2vw,20px);opacity:.85;margin:0}
    .st-key-home_search{max-width:720px;margin:0 auto 12px}
    .st-key-home_search [data-baseweb="select"]{border-radius:26px;min-height:52px}
    .msq-return-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
    .msq-return-card{border:1px solid #829fae44;border-radius:14px;padding:15px;text-align:center;min-width:0}
    .msq-return-card b,.msq-return-card small{display:block}
    .msq-return-card strong{display:block;font:750 clamp(23px,4vw,38px) system-ui;letter-spacing:-1px;line-height:1.4}
    .msq-return-card strong.positive{color:#0a8273}
    .msq-return-card strong.negative{color:#bf4850}
    .msq-return-card small{opacity:.8;overflow-wrap:anywhere;font-size:.78rem}
    /* Fixed, accessible native navigation, separated from page content. */
    .st-key-bottom_nav{position:fixed!important;bottom:0;left:0;right:0;width:100%!important;
      z-index:1000;background:var(--background-color,#fff);border-top:1px solid #829fae55;
      box-shadow:0 -4px 20px #102b3620;padding:6px 12px calc(8px + env(safe-area-inset-bottom));
      margin:0!important}
    .st-key-bottom_nav [data-testid="stButtonGroup"]{max-width:820px;margin:0 auto;width:100%}
    .st-key-bottom_nav [data-testid="stButtonGroup"] [role="group"]{
      display:flex!important;flex-wrap:nowrap!important;gap:3px;width:100%;overflow:visible}
    .st-key-bottom_nav button[data-variant="segmented_control"]{
      flex:1 1 0!important;min-width:0!important;min-height:44px;
      padding:6px 3px!important;border:0!important;border-radius:9px!important;
      background:transparent;white-space:normal;text-align:center;font-weight:600}
    .st-key-bottom_nav button[data-variant="segmented_control"][aria-pressed="true"]{
      background:#0da78a22!important;color:#087d70!important}
    .st-key-bottom_nav button[data-variant="segmented_control"]:focus-visible{outline:2px solid #0da78a;outline-offset:1px}
    @media(max-width:640px){.block-container{padding:4.1rem 1rem 7rem}
    .hero{padding:16px}.hero section{width:100%}
    .msq-home-title{padding-top:18px}
    .msq-return-grid{gap:5px}
    .msq-return-card{padding:9px 4px}
    .msq-return-card strong{font-size:clamp(17px,5vw,25px)}
    .msq-return-card small{font-size:.68rem}
    .st-key-bottom_nav{padding-inline:4px}
    .st-key-bottom_nav button[data-variant="segmented_control"] p{font-size:11px;line-height:1.2}
    }
    </style>""", unsafe_allow_html=True)
    languages=["한국어","English","Tiếng Việt"]
    with st.container(key="msq_topbar"):
        brand_col,lang_col=st.columns([3,1],vertical_alignment="center")
        brand_col.markdown('<div class="brand">◩ &nbsp;MyStockQuant <span style="font-size:.7em;font-weight:500;opacity:.75">v17.6</span></div>',unsafe_allow_html=True)
        lang=languages.index(lang_col.selectbox("Language",languages,key="language",label_visibility="collapsed"))

    def t(ko,en,vi):
        return (ko,en,vi)[lang]

    if st.query_params.get("ops")=="1":
        from ops_ui import render_ops
        render_ops(t)
        return

    account_panel(t)
    member=signed_in()
    directory=markets.listings()
    codes=list(directory)
    def name(code):
        if not code or code not in directory:
            return ""
        if code in NAMES:
            return NAMES[code][int(lang!=0)]
        return directory[code][0]

    pages={4:t("홈","Home","Trang chủ"),0:t("가치평가","Valuation","Định giá"),
           1:t("랭킹","Ranking","Xếp hạng"),3:t("스크리너","Screener","Bộ lọc"),
           2:t("백테스트","Backtest","Kiểm định")}
    st.session_state.setdefault("view",4)
    with st.container(key="bottom_nav"):
        mode=st.segmented_control(t("페이지","Page","Trang"),[4,0,1,3,2],required=True,
                      label_visibility="collapsed",format_func=pages.get,key="view",width="stretch",wrap=False)

    def pick_company():
        if st.session_state.get("company") in directory:
            mark_visit()
            if st.session_state.get("view")!=2:
                st.session_state.view=0
    def open_from_home():
        if st.session_state.get("company") in directory:
            mark_visit()
            st.session_state.view=0
    if mode==4:
        intro(t)
    if mode in (1,3):
        # Ranking/screening do not need a duplicate stock search. Preserve the
        # selected stock explicitly while its widget is not rendered.
        code=st.session_state.get("company")
        if code not in directory:
            code=None
        st.session_state.company=code
    else:
        with st.container(key="home_search" if mode==4 else "company_search"):
            if mode==4:
                search_col,button_col=st.columns([5,1])
            else:
                search_col=st.container()
            code=search_col.selectbox(t("종목 검색","Search stocks","Tìm cổ phiếu"),codes,index=None,key="company",
                format_func=lambda k:search_label(k,directory),on_change=pick_company,
                label_visibility="collapsed" if mode==4 else "visible",
                placeholder=t("기업명 · 한글/영문 · 티커 검색","Search a company name or ticker","Tìm tên công ty hoặc mã"))
            if mode==4:
                button_col.button(t("분석","Analyze","Phân tích"),key="home_analyze",type="primary",
                                  disabled=code is None,on_click=open_from_home,width="stretch")
    if mode==4:
        st.caption(t("한국 · 미국 종목 검색","Search South Korean and US securities","Tìm cổ phiếu Hàn Quốc và Hoa Kỳ")+f" · {len(codes):,}")
    labels = [t("수익성","Profitability","Khả năng sinh lời"),
              t("성장성","Growth","Tăng trưởng"),
              t("재무 건전성","Financial strength","Sức khỏe tài chính"),
              t("안정성","Stability","Ổn định"),
              t("가치 여유율","EV discount","Chiết khấu EV")]
    if mode in (1,3) and not member:
        # Detach widget state so guest preferences survive navigation.
        for key,default in DEFAULT_WEIGHTS.items():
            st.session_state[key]=st.session_state.get(key,default)
        st.session_state["target_multiple"]=st.session_state.get("target_multiple",10)
        multiple=10
        weights=DEFAULT_WEIGHTS.copy()
    else:
        with st.expander(t("평가 설정 · 가중치", "Model & weights", "Mô hình và trọng số")):
            st.session_state.setdefault("target_multiple",10)
            multiple = st.slider(t("목표 영업이익 배수","Target EV / operating profit","EV / lợi nhuận hoạt động mục tiêu"),
                                 1, 30, key="target_multiple", on_change=save_weights)
            st.button(t("기본 가중치 복원","Reset weights","Đặt lại trọng số"), on_click=reset_weights)
            weights = {}
            for key, label in zip(DEFAULT_WEIGHTS, labels):
                st.session_state.setdefault(key, DEFAULT_WEIGHTS[key])
                weights[key] = st.slider(label, 0, 100, key=key,on_change=save_weights)

    def saved_panels():
        selected=code or ""
        if "_token" in st.session_state:
            cloud_favorites(t,selected,mode==0 and bool(code),lambda k:name(k) if k in directory else k)
        else:
            favorites(t,selected,name(code),mode==0 and bool(code))
        history_panel(t,selected,name(code),expanded=mode==4)
    if mode==4:
        saved_panels()
        home_content(t,weights,multiple)
        return
    if mode==2:
        bt_mode=st.radio(t("검증 방식","Research view","Loại kiểm định"),["single","batch"],horizontal=True,
                          format_func=lambda k:t("개별 종목","Single stock","Một cổ phiếu") if k=="single" else t("전체 전략 연구","Portfolio research","Nghiên cứu danh mục"),
                          key="backtest_view")
        if bt_mode=="single":
            if code is None:
                st.info(t("검색창에서 검증할 종목을 선택하세요.","Choose a stock in the search field.","Chọn cổ phiếu cần kiểm định."))
            else:
                render_backtest(t,code,name(code),markets.yahoo_symbol(code,directory[code][1]))
            saved_panels()
            return
    if mode==0 and code is None:
        st.info(t("검색창에서 기업을 선택하면 10년 가치평가가 표시됩니다.",
                  "Select a company to view its 10-year valuation.",
                  "Chọn doanh nghiệp để xem định giá 10 năm."))
        saved_panels()
        return
    if not member and mode in (2,3):
        if mode==2:
            render_research(t,weights,multiple,pd.DataFrame(),member=False)
        else:
            render(t,labels,weights,multiple,pd.DataFrame(),page="screen",member=False)
        saved_panels()
        return
    universe, failures, window = current(snapshot())
    pulse(window)
    if mode!=0:
        public_refresh_notice(universe,failures,t)
        if mode==2:
            render_research(t,weights,multiple,universe,member=member)
        else:
            render(t,labels,weights,multiple,universe,page="screen" if mode==3 else "ranking",member=member)
        saved_panels()
        return
    selected_data=gate_frame(universe[universe.code == code])
    gate=selected_data.gate.iloc[0] if not selected_data.empty else "missing"
    if not sum(weights[k] for k in FACTORS):
        st.warning(t("품질 가중치를 설정하세요","Set a quality weight","Chọn trọng số chất lượng"))
        reviewed = pd.DataFrame()
    elif gate in ("finance","halted","instrument"):
        reviewed = pd.DataFrame()
    else:
        reviewed = evaluate(selected_data, weights, multiple)
    row = None if reviewed.empty else reviewed.iloc[0]
    def score_summary():
        def fmt(field, suffix=""):
            return "—" if row is None or pd.isna(row[field]) else f"{row[field]:.2f}{suffix}"
        st.markdown(f"""<div class="hero"><section><small>{code}</small>
        <strong>{escape(name(code))}</strong></section>
        <div><small>{t("종합 점수","Score","Điểm")}</small><strong>{fmt("score")}</strong></div>
        <div><small>{t("품질","Quality","Chất lượng")}</small><strong>{fmt("quality")}</strong></div>
        <div><small>{t("할인율","Discount","Chiết khấu")}</small><strong>{fmt("discount","%")}</strong></div></div>""",
                    unsafe_allow_html=True)
        if row is None or pd.isna(row.score):
            st.caption(t("평가 조건 또는 데이터 충족률 미달", "Insufficient coverage or ineligible instrument",
                         "Thiếu dữ liệu hoặc không đủ điều kiện"))
        else:
            st.caption(f"FY {int(row.fy)} · EV / {t('영업이익','operating income','LN hoạt động')} "
                       + fmt("multiple","×") + " · " + t("랭킹과 동일 기준", "Same basis as ranking",
                                                       "Cùng cơ sở với bảng xếp hạng"))
        gate_labels={
            "pass":t("재무 기준 통과","Financial screen passed","Đạt tiêu chí tài chính"),
            "missing":t("재무 검증 자료 부족","Financial verification incomplete","Thiếu dữ liệu xác minh"),
            "finance":t("금융주 별도 평가 대상","Separate financial-sector assessment","Đánh giá riêng ngành tài chính"),
            "market_cap":t("시가총액 미달","Market cap below minimum","Vốn hóa dưới ngưỡng"),
            "roe":t("ROE 미달","ROE below minimum","ROE dưới ngưỡng"),
            "debt":t("부채비율 기준 미달","Debt/equity above limit","Nợ/vốn vượt giới hạn"),
            "operating_loss":t("영업이익 적자 또는 0","Nonpositive operating income","Lợi nhuận hoạt động không dương"),
            "instrument":t("비대상 증권","Excluded instrument","Công cụ bị loại"),
            "halted":t("거래정지","Halted","Tạm ngừng"),
            "earnings":t("수익성 요건 미달","Earnings requirements not met","Không đạt yêu cầu lợi nhuận"),
        }
        st.caption(gate_labels.get(gate,gate_labels["missing"]))
    scores = {k: np.nan if row is None else row[k] for k in DEFAULT_WEIGHTS}
    dashboard(code, scores, markets.yahoo_symbol(code, directory[code][1]), t,
              labels, weights, multiple, name(code), gate, score_summary)
    saved_panels()
    public_refresh_notice(universe,failures,t)


@st.fragment(run_every=60)
def dashboard(code, scores, symbol, t, labels, weights, multiple, company_name, gate, score_summary):
    kr = "." in symbol
    currency = "KRW" if kr else "USD"
    divisor = UNIT if kr else 1e6
    unit = t("억 원", "100M KRW", "100 triệu KRW") if kr else t("백만 달러", "M USD", "triệu USD")
    from ranking import NON_EQUITY
    import re
    other = not kr and re.search(NON_EQUITY, markets.listings()[code][0], re.I)
    value_slot=st.container()
    score_summary()
    price_col, ev_col = st.columns(2)
    price=traded=None
    anchor=None
    source=None
    try:
        try:
            price, traded, source = markets.quote(symbol, currency)
        except Exception:
            alt = markets.supplement(code, currency)
            price = float(alt["price"])
            traded = pd.Timestamp(alt["bar"], unit="s", tz="UTC").isoformat()
            source = "TradingView"
        if not np.isfinite(price) or price <= 0:
            raise ValueError("Invalid price")
        price_col.metric(t("최근 시세", "Last price", "Giá mới nhất"), f"{price:,.0f} KRW" if kr else f"{price:,.2f} USD")
        price_col.caption(f"{source} · {traded}")
        if source == "NAVER HALTED":
            price_col.warning(t("거래정지", "Trading halted", "Tạm ngừng giao dịch"))
    except Exception:
        price_col.warning(t("시세 없음", "Quote unavailable", "Không có giá"))
    if other:
        with value_slot:
            render_value_line(t,company_name,pd.DataFrame(),multiple,None,None,None,
                              pd.Series(dtype=float),currency,"—","instrument")
        st.info(t("권리증권 등에는 발행사 EV와 점수를 적용하지 않습니다.",
                  "Issuer EV and scores are not applied to this instrument.",
                  "Không áp dụng EV và điểm của tổ chức phát hành cho mã này."))
        return
    automatic = 0
    try:
        raw, fetched, anchor = markets.enterprise(symbol, currency, include_anchor=True)
        display_scale, display_unit = money_scale(abs(raw), kr, t)
        ev_col.metric(f"EV · {display_unit}", f"{raw/display_scale:,.2f}")
        ev_col.caption("Yahoo Finance · " + t("조회", "Fetched", "Truy xuất") + " " + fetched)
        automatic = max(raw/divisor, 0)
    except Exception:
        try:
            alt = markets.supplement(code, currency)
            raw = float(alt["ev"])
            if not np.isfinite(raw):
                raise ValueError()
            automatic = max(raw/divisor, 0)
            anchor=dict(ev=raw,cap=alt.get("cap"),price=alt.get("price"),
                        traded=pd.Timestamp(alt["bar"],unit="s",tz="UTC").isoformat(),
                        source="TradingView",sector=alt.get("sector"))
            display_scale, display_unit = money_scale(abs(raw), kr, t)
            ev_col.metric(f"EV · {display_unit}", f"{raw/display_scale:,.2f}")
            ev_col.caption("TradingView · " + alt["checked"])
        except Exception:
            ev_col.warning(t("시장 EV 없음", "EV unavailable", "Không có EV"))
    st.caption(t("시세 1분 · EV 5분마다 재조회. 지연 또는 전일 값일 수 있습니다.",
                 "Quotes refresh every minute, EV every 5 min. Delays or prior closes possible.",
                 "Giá cập nhật mỗi phút, EV mỗi 5 phút. Dữ liệu có thể trễ hoặc là giá phiên trước."))
    path = ROOT / (code + ".csv")
    local = path.is_file()
    source_fy = "OpenDART" if local else "Yahoo Finance"
    def show_line(annual):
        now=pd.Timestamp.now(tz="UTC")
        reference=anchor
        # If market-cap data lack a timestamp, do not manufacture freshness.
        # A separately verified identical quote may establish the reference date.
        if reference and not reference.get("traded") and recent_quote(price,traded,now):
            try:
                if abs(float(reference["price"])/price-1)<1e-6:
                    reference=dict(reference,traded=traded)
            except (TypeError,ValueError,KeyError,ZeroDivisionError):
                pass
        # Prefer one internally consistent market-cap / EV / quote tuple.
        # If Yahoo lacks a field, try the already-cached alternate source.
        if reference and (not positive(reference.get("cap")) or
                          not recent_quote(reference.get("price"),reference.get("traded"),now)):
            try:
                alt=markets.supplement(code,currency)
                candidate=dict(ev=float(alt["ev"]),cap=alt.get("cap"),price=alt.get("price"),
                    traded=pd.Timestamp(alt["bar"],unit="s",tz="UTC").isoformat(),
                    source="TradingView",sector=alt.get("sector"))
                if np.isfinite(candidate["ev"]) and positive(candidate["cap"]) and recent_quote(candidate["price"],candidate["traded"],now):
                    reference=candidate
            except Exception:
                pass
        line_price, line_traded=price,traded
        if reference and not recent_quote(line_price,line_traded,now):
            line_price,line_traded=reference.get("price"),reference.get("traded")
        line_gate="halted" if source=="NAVER HALTED" else gate
        if reference and str(reference.get("sector","")).strip().casefold() in FINANCE:
            line_gate="finance"
        history=pd.Series(dtype=float)
        if line_gate not in ("finance","instrument") and (line_price is not None or reference):
            try:
                history=markets.value_price_history(symbol,currency)
            except Exception:
                pass
        with value_slot:
            render_value_line(t,company_name,annual,multiple,reference,line_price,line_traded,
                              history,currency,source_fy,line_gate,now)

    try:
        if local:
            data = load_company(path, path.stat().st_mtime_ns)
        else:
            try:
                data = markets.annual(symbol, currency)
            except Exception:
                alt = markets.supplement(code, currency)
                fields = ["revenue", "operating", "profit"]
                if any(pd.isna(alt[k]) for k in fields):
                    raise ValueError()
                data = pd.DataFrame([{**{k: alt[k] for k in fields}, "year": int(alt["fy"]),
                                      "equity": np.nan, "total_equity": np.nan, "liabilities": np.nan}])
                source_fy = "TradingView"
    except Exception:
        show_line(pd.DataFrame())
        st.warning(t("동일 통화의 연간 재무자료를 불러올 수 없습니다.",
                     "Annual data unavailable in this currency.",
                     "Không có dữ liệu năm cùng đơn vị tiền tệ."))
        return
    show_line(data)
    manual = st.number_input(t("비교 EV 직접 입력 (0 = 자동)",
                                   "Override EV (0 = auto)",
                                   "Nhập EV (0 = tự động)") + f" · {unit}",
                                 min_value=0.0, key="market_"+code)
    market = manual or automatic
    ev = estimates(data.operating, multiple) * (UNIT / divisor)
    latest = ev.iloc[-1]
    year = int(data.year.iloc[-1])
    st.caption(f"{source_fy} · " + t("아래 시나리오와 실시간 참고값은 공통 점수에 반영되지 않습니다.",
                  "Separate scenario and live reference values do not change the shared score.",
                  "Kịch bản và dữ liệu tham khảo không làm thay đổi điểm chung."))
    maximum=max(float(ev.abs().max()) if ev.notna().any() else 0,abs(market))*divisor
    chart_scale,chart_unit=money_scale(maximum,kr,t)
    ev_chart=ev*divisor/chart_scale
    market_chart=market*divisor/chart_scale
    if np.isfinite(latest):
        st.write(t("시나리오 추정 EV","Scenario EV","EV kịch bản") + f" · {latest*divisor/chart_scale:,.2f} {chart_unit}")
        if market:
            st.metric(t("시나리오 할인율","Scenario discount","Chiết khấu kịch bản"),
                      f"{1-market/latest:.1%}")

    chart, factors = st.columns([2, 1], gap="large")
    with chart:
        st.subheader(t("기업가치 시나리오","EV scenarios","Kịch bản EV"))
        st.caption(t("연간 영업이익 × 가정 배수 · 시장 가격 아님",
                     "Annual operating profit × assumed multiple · modeled values",
                     "Lợi nhuận hoạt động năm × hệ số giả định · giá trị mô phỏng")
                   + f" · {chart_unit}")
        fig = go.Figure()
        for scale, color in [(0.8,"#829fae"), (1.2,"#829fae"), (1,"#0da78a")]:
            base = scale == 1
            fig.add_scatter(x=data.year, y=ev_chart*scale, name=f"{multiple*scale:g}×",
                            mode="lines+markers" if base else "lines",
                            line=dict(color=color, width=3 if base else 1),
                            fill="tonexty" if scale == 1.2 else None,
                            fillcolor="rgba(16,180,154,.14)",
                            hovertemplate="%{y:,.2f}")
        fig.update_layout(height=320, margin=dict(l=0,r=10,t=0,b=0), hovermode=False, dragmode=False,
                          legend=dict(orientation="h"), xaxis=dict(tickformat="d", dtick=2, fixedrange=True),
                          yaxis=dict(rangemode="tozero", automargin=True, fixedrange=True))
        if market:
            fig.add_scatter(x=[year], y=[market_chart], mode="markers", marker=dict(size=12, color="#e88a39"),
                            name=t("직접 입력","Manual","Thủ công") if manual else t("참고 EV","Reference EV","EV tham chiếu"))
        if ev.notna().any():
            with st.container(key="ev_scenario_chart"):
                st.plotly_chart(fig, width="stretch", config={
                    "staticPlot": True, "displayModeBar": False,
                    "scrollZoom": False, "doubleClick": False,
                })
        st.caption(t("영업이익이 없거나 0 이하인 연도는 제외합니다.",
                     "Missing or nonpositive operating profit is excluded.",
                     "Bỏ qua năm thiếu lợi nhuận hoạt động hoặc lợi nhuận không dương."))
    with factors:
        st.subheader(t("평가 항목","Score breakdown","Điểm thành phần"))
        for key, label in zip(weights, labels):
            raw = scores[key]
            valid = np.isfinite(raw)
            points = f"{raw:.2f}" if valid else "—"
            share = weights[key]/max(1,sum(weights.values()))
            st.markdown(f"""<b>{label}</b> · {share:.0%}<b style="float:right">{points}</b>
            <div class="track"><div style="width:{raw if valid else 0}%"></div></div>""",
                        unsafe_allow_html=True)
    st.subheader(t("연간 실적","Annual results","Kết quả năm"))
    table, table_units, decimals = financial_display(data.set_index("year")[["revenue","operating","profit"]], kr, t)
    table.columns = [t("매출","Revenue","Doanh thu"), t("영업이익","Operating profit","Lợi nhuận hoạt động"),
                     t("순이익","Net income","Lợi nhuận ròng")]
    table.index.name = t("연도","Year","Năm")
    table_unit(t, table_units)
    st.dataframe(table.iloc[::-1], width="stretch", column_config={c:st.column_config.NumberColumn(format=f"%.{decimals}f") for c in table.columns})
    st.download_button(t("원본 CSV","Source CSV","CSV gốc"), path.read_bytes() if local else data.to_csv(index=False).encode("utf-8-sig"), path.name)


if __name__ == "__main__":
    main()

