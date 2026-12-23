import {redeem,profilePath} from '../identity.js';
import { get, put, del } from '@vercel/blob';
import { randomBytes, createHash } from 'node:crypto';

const fields = ['profitability', 'growth', 'strength', 'stability', 'valuation'];
const pathFor = key => 'users/' + createHash('sha256').update(key).digest('hex') + '.json';
const validCode = code => typeof code === 'string' && /^[A-Z0-9.]{1,15}$/.test(code);
const validNumber = (n, min, max) => Number.isInteger(n) && n >= min && n <= max;
const response = (res, state, etag, key) => res.json({state, etag, key});

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'private, no-store');
  if (req.method !== 'POST') return res.status(405).end();
  if (!req.headers['content-type']?.startsWith('application/json')) return res.status(415).end();
  const {action, etag, code, weights, target} = req.body || {};
  const options = {access:'private', addRandomSuffix:false, contentType:'application/json'};
  try {
    const defaults = {favorites:[], weights:Object.fromEntries(fields.map((f,i)=>[f,[25,20,20,15,20][i]])), target:10};
    if (action === 'create') {
      const key = randomBytes(32).toString('base64url');
      const state = defaults;
      const saved = await put(pathFor(key), JSON.stringify(state), options);
      return response(res, state, saved.etag, key);
    }
    let key=req.headers.authorization?.match(/^Bearer ([A-Za-z0-9_.-]{43,1024})$/)?.[1];
    if (action==='exchange') {
      if (req.headers.authorization && !key) return res.status(401).end();
      key=await redeem(req.body.ticket,req.body.email,key,defaults);
    }
    const path=key && await profilePath(key);
    if (!path) return res.status(401).end();
    const result = await get(path, {access:'private', useCache:false});
    if (!result || result.statusCode !== 200) return res.status(401).end();
    const state = await new Response(result.stream).json();
    if (action==='exchange') return response(res,state,result.blob.etag,key);
    if (action === 'get') return response(res, state, result.blob.etag);
    if (!etag || etag !== result.blob.etag) return res.status(409).end();
    if (action === 'delete') {
      await del(path,{ifMatch:etag});
      return res.json({deleted:true});
    }
    if (action === 'weights') {
      if (!validNumber(target,1,30) || !fields.every(f=>validNumber(weights?.[f],0,100)))
        return res.status(400).end();
      state.weights = Object.fromEntries(fields.map(f=>[f,weights[f]]));
      state.target = target;
    } else if (action === 'import') {
      const codes = req.body.codes;
      if (!Array.isArray(codes) || codes.length > 1000 || !codes.every(validCode))
        return res.status(400).end();
      state.favorites = [...new Set([...state.favorites, ...codes])];
      if (state.favorites.length > 1000) return res.status(400).end();
    } else if (['add','remove'].includes(action) && validCode(code)) {
      state.favorites = state.favorites.filter(c=>c!==code);
      if (action==='add') state.favorites.unshift(code);
      if (state.favorites.length>1000) return res.status(400).end();
    } else return res.status(400).end();
    const saved = await put(path, JSON.stringify(state), {...options, allowOverwrite:true, ifMatch:etag});
    return response(res,state,saved.etag);
  } catch (err) {
    return res.status(err.name==='BlobPreconditionFailedError'?409:503).end();
  }
}
