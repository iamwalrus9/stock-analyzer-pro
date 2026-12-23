import {initializeApp} from 'https://www.gstatic.com/firebasejs/13.5.1/firebase-app.js';
import {getAuth,GoogleAuthProvider,signInWithPopup,sendSignInLinkToEmail,
  signInWithEmailLink,isSignInWithEmailLink,inMemoryPersistence,setPersistence,signOut}
  from 'https://www.gstatic.com/firebasejs/13.5.1/firebase-auth.js';
const el=id=>document.getElementById(id);
const note=text=>el('status').textContent=text;
const link=location.href;
history.replaceState({},'',location.pathname);
const fail=()=>note('인증 실패. 이메일과 링크를 확인해 주세요. Authentication failed. Check your email and link.');
async function start() {
  const {firebase}=await (await fetch('/api/auth')).json();
  if (!firebase) return note('인증 제공자 연결 대기 중 · Provider setup pending');
  const auth=getAuth(initializeApp(firebase));
  await setPersistence(auth,inMemoryPersistence);
  const recovery=isSignInWithEmailLink(auth,link);
  el('google').disabled=recovery;
  el('mail').disabled=false;
  if(recovery) el('mail').textContent='이메일 확인 · Verify email';
  note(recovery?'메일을 받은 주소를 입력하세요. Enter the recipient email.':'기존 키 계정은 먼저 로그인한 후 연결하세요. Link existing accounts while signed in.');
  async function finish({user}) {
    try {
      const r=await fetch('/api/auth',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({idToken:await user.getIdToken()})});
      if (!r.ok) throw Error();
      el('code').textContent=(await r.json()).code;
      note('앱으로 돌아가 5분 내에 이메일과 아래 코드를 입력하세요. Do not share this code. Enter it in MyStockQuant within 5 minutes.');
      el('google').disabled=el('mail').disabled=true;
    } finally {await signOut(auth);}
  }
  el('google').onclick=()=>signInWithPopup(auth,new GoogleAuthProvider()).then(finish).catch(fail);
  el('mail').onclick=async()=>{
    const email=el('email').value.trim();
    if (!email || !el('email').reportValidity())return;
    try {
      if(recovery) return await finish(await signInWithEmailLink(auth,email,link));
      await sendSignInLinkToEmail(auth,email,{url:location.origin+'/login.html',handleCodeInApp:true});
      note('메일함에서 링크를 열어 주세요. Check your inbox.');
      el('mail').disabled=true;
    } catch {fail();}
  };
}
start().catch(fail);
