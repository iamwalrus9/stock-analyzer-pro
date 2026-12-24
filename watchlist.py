"""Browser-local watchlist. The server only receives a selected ticker."""
import streamlit as st

from markets import listings


def open_company(code):
    if isinstance(code, str) and code in listings():
        st.session_state.company = code
        st.session_state.view = 0
        from search_history import mark_visit
        mark_visit()


def selected():
    open_company(st.session_state["watchlist"].get("open"))


def favorites(t, code, name, detail):
    watch = st.components.v2.component(
        "msq_watchlist",
        html='<section id="watch"></section>',
        css="""
        #watch {display:flex; align-items:center; gap:7px; flex-wrap:wrap; font:14px system-ui}
        button {background:transparent;color:inherit;border:1px solid #829fae77;
                border-radius:9px;padding:7px 10px;cursor:pointer;font:inherit}
        button:hover {border-color:#0da78a}
        button.main {background:#0b6459;color:white}
        small {opacity:.8}
        """,
        js="""
        export default function({data, parentElement, setTriggerValue}) {
          const root = parentElement.querySelector('#watch');
          const key = 'mystockquant.v16.watchlist.1';
          const node = (type,text) => {
            const el = document.createElement(type);
            el.textContent = text;
            root.appendChild(el);
            return el;
          };
          function read() {
            const saved = JSON.parse(localStorage.getItem(key) || '[]');
            if (!Array.isArray(saved)) throw Error('Invalid list');
            return saved.filter(x => typeof x?.code==='string' && typeof x.name==='string');
          }
          function render() {
            root.replaceChildren();
            try {
              const items = read();
              const saved = items.some(x => x.code===data.code);
              if (data.detail) {
                const btn=node('button',saved ? '★ '+data.remove : '☆ '+data.add);
                btn.className='main';
                btn.onclick=()=>{
                  try {
                    const next=read().filter(x=>x.code!==data.code);
                    if (!saved) next.unshift({code:data.code,name:data.name});
                    localStorage.setItem(key,JSON.stringify(next));
                    render();
                  } catch {node('small',data.error)}
                };
              }
              node('small',data.label+' · '+items.length);
              for (const item of items) {
                const btn=node('button',item.code+' · '+item.name.slice(0,22));
                btn.title=item.name;
                btn.onclick=()=>setTriggerValue('open',item.code);
              }
            } catch {node('small',data.error)}
          }
          render();
          const sync=e=>{if(e.key===key)render()};
          window.addEventListener('storage',sync);
          return ()=>window.removeEventListener('storage',sync);
        }
        """,
    )

    watch(key="watchlist", on_open_change=selected, data=dict(
        code=code, name=name, detail=detail,
        add=t("관심종목 추가","Save stock","Thêm theo dõi"),
        remove=t("관심종목 삭제","Remove stock","Bỏ theo dõi"),
        label=t("이 브라우저의 관심종목","Saved in this browser","Đã lưu trong trình duyệt"),
        error=t("브라우저 저장소를 확인하세요.","Browser storage unavailable.","Không thể lưu trên trình duyệt.")))

