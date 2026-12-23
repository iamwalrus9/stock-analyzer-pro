import {createHash, randomBytes} from 'node:crypto';
import {get, put} from '@vercel/blob';
import {createRemoteJWKSet, jwtVerify, SignJWT} from 'jose';

const jwks=createRemoteJWKSet(new URL('https://www.googleapis.com/service_accounts/v1/jwk/securetoken@system.gserviceaccount.com'));
const opts={access:'private',addRandomSuffix:false,contentType:'application/json'};
const digest=s=>createHash('sha256').update(s).digest('hex');
const store=(p,data,extra={})=>put(p,JSON.stringify(data),{...opts,...extra});
const sessionOptions={issuer:'mystockquant-v16',audience:'msq-account',algorithms:['HS256']};
const secret=()=>Buffer.from(process.env.SESSION_SECRET,'hex');

export function config(){
  const {FIREBASE_PROJECT_ID:projectId,FIREBASE_API_KEY:apiKey,SESSION_SECRET}=process.env;
  if (!projectId || !apiKey || !SESSION_SECRET) return null;
  return {projectId,apiKey,authDomain:projectId+'.firebaseapp.com'};
}

async function read(p) {
  const blob=await get(p,{access:'private',useCache:false});
  if (!blob || blob.statusCode!==200) return null;
  return {value:await new Response(blob.stream).json(),etag:blob.blob.etag};
}

export async function profilePath(token) {
  if (/^[A-Za-z0-9_-]{43}$/.test(token)) return 'users/'+digest(token)+'.json';
  if (!token.startsWith('v1.')) return null;
  try {
    const {payload}=await jwtVerify(token.slice(3),secret(),sessionOptions);
    return /^[a-f0-9]{64}$/.test(payload.sub)?'users/'+payload.sub+'.json':null;
  } catch { return null; }
}

export async function issue(idToken) {
  const {projectId}=config();
  const {payload:p}=await jwtVerify(idToken,jwks,{algorithms:['RS256'],audience:projectId,
    issuer:'https://securetoken.google.com/'+projectId,requiredClaims:['exp','iat','sub','auth_time']});
  const method=p.firebase?.sign_in_provider;
  const age=Date.now()/1000-p.auth_time;
  if (!p.sub || !Number.isFinite(age) || age>300 || age< -30 || p.email_verified!==true ||
      typeof p.email!=='string' || !['google.com','password'].includes(method)) throw Error('Unverified');
  const code=randomBytes(18).toString('base64url');
  await store('tickets/'+digest(code)+'.json',{id:digest(projectId+':'+p.sub),
    email:digest(p.email.trim().toLowerCase()),method,expires:Date.now()+300000});
  return code;
}

export async function redeem(code,email,token,defaults) {
  if (!config() || !/^[a-zA-Z0-9_-]{24}$/.test(code) || typeof email!=='string') return null;
  const ticket='tickets/'+digest(code)+'.json';
  const entry=await read(ticket);
  if (!entry || !(entry.value.expires>Date.now()) ||
      entry.value.email!==digest(email.trim().toLowerCase())) return null;
  const {id,method}=entry.value;
  const identity='identities/'+id+'.json';
  const mapping=await read(identity);
  let path=mapping?.value.path;
  if (token) {
    // Only the original personal key can authorize linking a legacy profile.
    if (!/^[a-zA-Z0-9_-]{43}$/.test(token)) return null;
    const owned=await profilePath(token);
    if (!await read(owned) || (path && path!==owned)) return null;
    path=owned;
  }
  if (!path && method!=='google.com') return null;
  await store(ticket,{used:true},{ifMatch:entry.etag,allowOverwrite:true});
  if (!path) {
    path='users/'+randomBytes(32).toString('hex')+'.json';
    await store(path,defaults);
  }
  if (!mapping) await store(identity,{path});
  const jwt=await new SignJWT({}).setProtectedHeader({alg:'HS256'})
    .setIssuer(sessionOptions.issuer).setAudience(sessionOptions.audience)
    .setSubject(path.slice(6,-5)).setIssuedAt().setExpirationTime('12h').sign(secret());
  return 'v1.'+jwt;
}
