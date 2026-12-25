"""Read-only, explicitly opened operator UI. No operational diagnostics in public pages."""
import hashlib
import hmac
import os
import time

import streamlit as st

from refresh import current, show_updates
from screen_ui import snapshot

AUTH_SECONDS=30*60


def get_ops_secret():
    """Secrets must be configured server-side; no default password."""
    value=os.environ.get("MSQ_OPS_PASSWORD")
    if not value:
        try:
            value=st.secrets.get("MSQ_OPS_PASSWORD")
        except (FileNotFoundError,KeyError):
            return None
    return value if isinstance(value,str) and len(value)>=20 else None


def fingerprint(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


def is_authorized(secret, state, now=None):
    if not secret:
        return False
    now=time.time() if now is None else now
    auth=state.get("_ops_auth")
    return (isinstance(auth,tuple) and len(auth)==2 and
            auth[0]==fingerprint(secret) and isinstance(auth[1],(int,float)) and now<auth[1])


def leave_ops():
    st.session_state.pop("_ops_auth",None)
    if "ops" in st.query_params:
        del st.query_params["ops"]


def render_ops(t):
    st.subheader(t("개발 · 운영자 전용","Developer & operator","Dành cho phát triển và quản trị"))
    st.button(t("일반 화면으로","Return to app","Về ứng dụng"),key="ops_exit",on_click=leave_ops)
    secret=get_ops_secret()
    if not secret:
        st.session_state.pop("_ops_auth",None)
        st.info(t("운영자 접근 설정이 필요합니다.","Operator access is not configured.","Chưa thiết lập quyền quản trị."))
        return
    if not is_authorized(secret,st.session_state):
        st.session_state.pop("_ops_auth",None)
        with st.form("ops_login",clear_on_submit=True):
            entered=st.text_input(t("운영자 비밀번호","Operator password","Mật khẩu quản trị"),type="password",key="ops_password")
            login=st.form_submit_button(t("확인","Unlock","Mở khóa"))
        if login:
            if hmac.compare_digest(entered.encode(),secret.encode()):
                st.session_state["_ops_auth"]=(fingerprint(secret),time.time()+AUTH_SECONDS)
                st.rerun()
            else:
                st.error(t("접근할 수 없습니다.","Access denied.","Không có quyền truy cập."))
        return
    st.caption("MyStockQuant v18.0")
    st.subheader(t("저장 및 동기화","Storage & sync","Lưu trữ và đồng bộ"))
    st.write(t("게스트 관심종목과 최근 분석 100개는 브라우저 로컬에 저장됩니다. 로그인 관심종목·가중치·배수는 계정 저장소에 동기화됩니다(1분마다 변경 확인). 최근 분석은 로그인 후에도 로컬 저장입니다.",
               "Guest favorites and 100 recent analyses are browser-local. Signed-in favorites, weights and multiple sync to the account (checked every minute). History remains local.",
               "Danh sách khách và 100 phân tích gần đây lưu cục bộ. Danh sách, trọng số và hệ số của tài khoản đồng bộ mỗi phút. Lịch sử vẫn lưu cục bộ."))
    from us_pit_ui import render_us_pit
    render_us_pit(t,full=True,details=True)
    from research_sample import render_sample
    render_sample(t,full=True)
    st.subheader(t("데이터 상태","Data status","Trạng thái dữ liệu"))
    st.caption(t("조회 전에는 예약·데이터 저장 정보를 호출하지 않습니다. 30분 후 다시 인증합니다.",
                 "Diagnostics are fetched only on request. Re-authentication after 30 minutes.",
                 "Chỉ tải thông tin khi yêu cầu. Xác thực lại sau 30 phút."))
    if st.button(t("운영 상태 조회","Check operating status","Kiểm tra trạng thái"),type="primary",key="ops_check"):
        with st.spinner(t("상태 확인 중","Checking status","Đang kiểm tra")):
            data,failures,_=current(snapshot())
            show_updates(data,t)
            if failures:
                st.warning(t("갱신 실패 · 저장 자료 표시","Refresh failure · saved data in use","Cập nhật lỗi · đang dùng dữ liệu lưu")+": "+", ".join(failures))
