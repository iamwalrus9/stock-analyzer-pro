"""History is private to this browser; never put it into a URL or cloud profile."""
from pathlib import Path
from uuid import uuid4

import streamlit as st

def mark_visit():
    st.session_state["_history_event"] = uuid4().hex

def reopen():
    from watchlist import open_company
    open_company(st.session_state["history"].get("open"))

def history_panel(t, code, name, expanded=False):
    component=st.components.v2.component(
        "msq_history",html="<section></section>",
        css="""details{font:14px system-ui;margin:6px 0}
        summary{cursor:pointer;color:inherit;font-weight:600}
        .recent{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}.recent button{font-size:13px}
        .actions{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}
        select,button{border:1px solid #829fae77;border-radius:8px;padding:7px;background:transparent;color:inherit;font:inherit}
        select{min-width:0;max-width:100%;flex:1} option{color:#17272c;background:white} small{opacity:.8}""",
        js=Path(__file__).with_name("search_history.mjs").read_text(encoding="utf-8"),
    )
    component(key="history",on_open_change=reopen,data=dict(
        code=code,name=name,expanded=expanded,event=st.session_state.get("_history_event",""),
        title=t("최근 분석 기록","Recent analyses","Phân tích gần đây"),
        empty=t("아직 분석 기록이 없습니다.","No recent analyses.","Chưa có lịch sử."),
        open=t("다시 분석","Open","Mở"),clear=t("기록 지우기","Clear history","Xóa lịch sử"),
        local=t("이 브라우저에만 저장됩니다.","Stored in this browser only.","Chỉ lưu trên trình duyệt này."),
        error=t("브라우저 저장소를 사용할 수 없습니다.","Browser storage unavailable.","Không thể lưu trên trình duyệt."),
    ))
