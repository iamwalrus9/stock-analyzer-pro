export const LIMIT = 100;
export function clean(items) {
  if (!Array.isArray(items)) return [];
  const seen = new Set();
  return items.filter(x => {
    if (!x || typeof x.code !== 'string' || !/^[A-Z0-9.]{1,15}$/.test(x.code)
        || typeof x.name !== 'string' || seen.has(x.code)) return false;
    seen.add(x.code); return true;
  }).slice(0,LIMIT).map(({code,name})=>({code,name:name.slice(0,180)}));
}
export function remember(items, item) {
  return clean([item,...clean(items)]);
}
export default function({data, parentElement, setTriggerValue}) {
  const root=parentElement.querySelector('section');
  const key='mystockquant.v16.history.1', seenKey=key+'.event';
  const node=(tag,text,parent=root)=>{
    const el=document.createElement(tag); el.textContent=text; parent.append(el); return el;
  };
  const read=()=>clean(JSON.parse(localStorage.getItem(key)||'[]'));
  const save=items=>localStorage.setItem(key,JSON.stringify(items));
  function render() {
    const wasOpen=root.querySelector('details')?.open ?? Boolean(data.expanded);
    root.replaceChildren();
    try {
      const items=read();
      const details=node('details',''); details.open=wasOpen;
      node('summary',data.title+' · '+items.length+'/'+LIMIT,details);
      if (!items.length) {node('small',data.empty,details); return;}
      const recent=node('div','',details); recent.className='recent';
      for (const item of items.slice(0,5)) {
        const chip=node('button',item.name.slice(0,32),recent);
        chip.title=item.code+' · '+item.name;
        chip.onclick=()=>setTriggerValue('open',item.code);
      }
      const actions=node('div','',details); actions.className='actions';
      const select=node('select','',actions); select.setAttribute('aria-label',data.title);
      for (const item of items) {const option=node('option',item.code+' · '+item.name,select); option.value=item.code;}
      const open=node('button',data.open,actions);
      open.onclick=()=>setTriggerValue('open',select.value);
      const clear=node('button',data.clear,actions);
      clear.onclick=()=>{try{localStorage.removeItem(key);render();}catch{node('small',data.error,details);}};
      node('small',data.local,details);
    } catch {node('small',data.error);}
  }
  try {
    // Only explicit navigation generates a new event. Ordinary reruns don't add entries.
    if (data.event && sessionStorage.getItem(seenKey)!==data.event) {
      save(remember(read(),{code:data.code,name:data.name}));
      sessionStorage.setItem(seenKey,data.event);
    }
  } catch {root.textContent=data.error; return;}
  render();
  const sync=e=>{if(e.key===key)render();};
  window.addEventListener('storage',sync);
  return ()=>window.removeEventListener('storage',sync);
}
