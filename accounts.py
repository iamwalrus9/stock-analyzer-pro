"""Private, key-based accounts. Never cache or log credentials or user responses."""
import re
import time

import requests
import streamlit as st

from quality_engine import DEFAULT_WEIGHTS
from watchlist import open_company

API = "https://mystockquant-v16-sync.vercel.app/api"
KEY = re.compile(r"[A-Za-z0-9_-]{43}")


class SyncError(Exception):
    pass


def call(action, token="", **fields):
    if action not in ("create","exchange") and not (KEY.fullmatch(token) or
            re.fullmatch(r"v1\.[A-Za-z0-9_.-]{40,1000}",token)):
        raise SyncError(401)
    try:
        result = requests.post(API + "/account", json=dict(action=action, **fields),
                               headers={"Authorization":"Bearer "+token} if token else {},
                               allow_redirects=False, timeout=(4,10))
        if result.status_code != 200:
            raise SyncError(result.status_code)
        return result.json()
    except (ValueError, requests.RequestException):
        raise SyncError(503) from None


def apply(profile):
    s = st.session_state
    s["_profile"] = profile
    s.update(profile["state"]["weights"])
    s.target_multiple = profile["state"]["target"]
    s["_synced"] = time.monotonic()
    s.pop("_problem", None)
    s.pop("_login_prompt", None)


def signed_in():
    """Only a server-verified account profile and credential unlock member UI."""
    s=st.session_state
    profile=s.get("_profile")
    token=s.get("_token")
    return bool(isinstance(token,str) and token and isinstance(profile,dict)
                and "state" in profile and "etag" in profile and s.get("_problem")!=401)


def request_login():
    st.session_state["_login_prompt"]=True


def login_prompt(t,key):
    st.info(t("전체 목록과 상세 기능은 로그인 후 이용할 수 있습니다.",
              "Sign in to access the full list and advanced features.",
              "Đăng nhập để xem toàn bộ danh sách và các tính năng nâng cao."))
    st.button(t("로그인 · 전체 보기","Sign in · view all","Đăng nhập · xem tất cả"),
              key=key,type="primary",on_click=request_login)


def disconnect():
    s = st.session_state
    for k in ("_profile","_token","_show_once","_synced","_problem","_pending","_remote","_login_prompt","_risk_live"):
        s.pop(k,None)
    s.update(DEFAULT_WEIGHTS)
    s.target_multiple = 10
    s.company = None
    s.view = 4


def submit(action, **params):
    s = st.session_state
    try:
        profile = call(action,s["_token"],etag=s["_profile"]["etag"],**params)
        apply(profile)
    except SyncError as err:
        status = err.args[0]
        if status == 401:
            disconnect()
        s["_problem"] = status


def save_weights():
    s = st.session_state
    if "_token" in s:
        submit("weights",weights={k:s[k] for k in DEFAULT_WEIGHTS},target=s.target_multiple)


def check_updates():
    s = st.session_state
    try:
        p = call("get", s["_token"])
        if p["etag"] != s["_profile"]["etag"]:
            s["_remote"] = p
        s["_synced"] = time.monotonic()
    except SyncError as err:
        s["_problem"] = err.args[0]


@st.fragment(run_every=60)
def poll():
    s = st.session_state
    if "_token" in s and "_problem" not in s and time.monotonic()-s["_synced"] >= 55:
        check_updates()
        if "_remote" in s or "_problem" in s:
            st.rerun()


@st.cache_data(ttl=120, show_spinner=False)
def provider_ready():
    try:
        return bool(requests.get(API+"/auth",timeout=4,allow_redirects=False).json()["firebase"])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def identity_panel(t, link=False):
    if not provider_ready():
        st.caption(t("Google 로그인 · 이메일 복구 연결 대기 중",
                     "Google login and email recovery pending setup",
                     "Đang chờ thiết lập Google và khôi phục qua email"))
        return
    st.link_button(t("Google 인증 · 이메일 복구","Google verification · email recovery",
                     "Xác minh Google · khôi phục email"),API.removesuffix("/api")+"/login.html")
    st.caption(t("인증 창에서 발급받은 본인의 5분 코드를 입력하세요. 기존 키 계정은 키로 로그인한 뒤 연결해야 복구할 수 있습니다.",
                 "Enter your own five-minute code. Link a key account while signed in before using recovery.",
                 "Nhập mã 5 phút của bạn. Liên kết tài khoản khóa trước khi cần khôi phục."))
    with st.form("link_identity" if link else "login_identity", clear_on_submit=True):
        email = st.text_input(t("인증한 이메일","Verified email","Email đã xác minh"))
        ticket = st.text_input(t("일회용 코드","One-time code","Mã một lần"),type="password")
        sent = st.form_submit_button(t("현재 계정에 연결","Link this account","Liên kết tài khoản")
                                     if link else t("인증 완료","Complete login","Hoàn tất đăng nhập"))
    if sent:
        try:
            profile = call("exchange",st.session_state["_token"] if link else "",
                           email=email.strip(),ticket=ticket.strip())
            if link:
                st.success(t("계정 연결 완료","Account linked","Đã liên kết"))
            else:
                st.session_state["_token"] = profile.pop("key")
                apply(profile)
                st.rerun()
        except SyncError:
            st.error(t("인증 정보, 연결 상태 또는 코드 만료를 확인하세요.",
                       "Check your identity, link and code expiry.",
                       "Kiểm tra thông tin, liên kết và thời hạn mã."))


def account_panel(t):
    s = st.session_state
    if s.get("_problem")==401 and "_token" in s:
        disconnect()
    if "_remote" in s:
        apply(s.pop("_remote"))
    if "_token" in s:
        with st.expander(t("내 계정 · 기기 동기화","Account · device sync","Tài khoản · đồng bộ"),
                         expanded=bool(s.get("_show_once") or s.get("_problem"))):
            if s.get("_show_once"):
                st.warning(t("이 키를 비밀번호 관리자에 보관하세요. 닫으면 다시 표시되지 않으며 사전에 이메일을 연결하지 않으면 복구할 수 없습니다.",
                             "Save this key in a password manager. Link your email before losing the key.",
                             "Lưu khóa trong trình quản lý mật khẩu. Liên kết email trước khi mất khóa."))
                st.code(s["_token"],language=None)
                if st.button(t("보관 완료 · 키 숨기기","Saved · hide key","Đã lưu · ẩn khóa")):
                    s.pop("_show_once")
                    st.rerun()
            st.caption(t("관심종목·가중치·배수 자동 저장 · 다른 기기 변경은 1분마다 확인",
                         "Favorites, weights and multiple autosave. Other devices refresh every minute.",
                         "Tự lưu danh sách, trọng số và hệ số. Đồng bộ mỗi phút."))
            if s.get("_problem"):
                st.warning(t("동기화 실패 또는 다른 기기에서 변경됨. 새로 불러오면 저장하지 못한 변경을 버립니다.",
                             "Sync failed or a newer version exists. Reload discards unsaved edits.",
                             "Lỗi đồng bộ hoặc có bản mới. Tải lại sẽ bỏ thay đổi chưa lưu."))
            if KEY.fullmatch(s["_token"]):
                identity_panel(t,link=True)
            import_button(t)
            a,b = st.columns(2)
            a.button(t("서버에서 다시 불러오기","Reload from cloud","Tải lại"),on_click=submit,args=("get",))
            b.button(t("로그아웃","Sign out","Đăng xuất"),on_click=disconnect)
        poll()
        return
    with st.expander(t("로그인 · 계정 만들기","Sign in · create account","Đăng nhập · tạo tài khoản"),expanded=bool(s.get("_login_prompt"))):
        st.caption(t("새 계정은 개인 로그인 키를 발급합니다. 다른 기기에도 같은 키를 입력하세요. 다른 사람과 공유하지 마세요.",
                     "New accounts use a private login key. Enter the same key on other devices. Never share it.",
                     "Tạo tài khoản để nhận khóa riêng. Dùng cùng khóa trên thiết bị khác. Không chia sẻ khóa."))
        identity_panel(t)
        with st.form("login",clear_on_submit=True):
            token = st.text_input(t("개인 로그인 키","Private login key","Khóa đăng nhập"),type="password").strip()
            login = st.form_submit_button(t("로그인","Sign in","Đăng nhập"))
        create = st.button(t("새 계정 만들기","Create account","Tạo tài khoản"))
        if create or login:
            try:
                profile = call("create") if create else call("get",token)
                if create:
                    token = profile.pop("key")
                    s["_show_once"] = True
                s["_token"] = token
                initial = {k:s.get(k,v) for k,v in DEFAULT_WEIGHTS.items()}
                target = s.get("target_multiple",10)
                apply(profile)
                if create and (initial!=DEFAULT_WEIGHTS or target!=10):
                    submit("weights",weights=initial,target=target)
                st.rerun()
            except SyncError as err:
                st.error(t("키를 확인하세요.","Check your key.","Kiểm tra khóa.") if err.args[0]==401 else
                         t("계정 서버 연결 실패","Account service unavailable","Lỗi kết nối tài khoản"))


def import_local():
    from markets import listings
    codes = st.session_state["import_local"].get("codes")
    if isinstance(codes, list) and "_token" in st.session_state:
        valid = [c for c in codes if isinstance(c,str) and c in listings()]
        if valid:
            submit("import",codes=valid)


def import_button(t):
    widget = st.components.v2.component(
        "msq_import", html="<div></div>",
        js="""
        export default function({parentElement,data,setTriggerValue}) {
          const root=parentElement.querySelector('div');
          root.replaceChildren();
          try {
            const items=JSON.parse(localStorage.getItem('mystockquant.v16.watchlist.1')||'[]');
            const codes=items.map(x=>x.code).filter(c=>!data.saved.includes(c));
            if (codes.length) {
              const b=document.createElement('button');
              b.textContent=data.label+' ('+codes.length+')';
              b.onclick=()=>setTriggerValue('codes',codes);
              root.appendChild(b);
            }
          } catch {}
        }
        """)
    widget(key="import_local",on_codes_change=import_local,data={
        "saved":st.session_state["_profile"]["state"]["favorites"],
        "label":t("브라우저 관심종목 가져오기","Import browser favorites","Nhập danh sách trình duyệt")})


def cloud_favorites(t, code, detail, names):
    items = st.session_state["_profile"]["state"]["favorites"]
    if detail:
        saved = code in items
        label = (t("★ 관심종목 삭제","★ Remove stock","★ Bỏ theo dõi") if saved else
                 t("☆ 관심종목 추가","☆ Save stock","☆ Thêm theo dõi"))
        st.button(label,on_click=submit,args=("remove" if saved else "add",),kwargs={"code":code})
    with st.expander(t("내 관심종목","Saved stocks","Đang theo dõi")+f" · {len(items)}",expanded=len(items) in range(1,6)):
        for item in items:
            st.button(f"{item} · {names(item)}",key="fav_"+item,on_click=open_company,args=(item,))

