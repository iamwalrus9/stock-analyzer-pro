import {setTimeout as sleep} from 'node:timers/promises';

export async function retry(fn, wait=sleep) {
  for (let i=0; i<3; i++) {
    try { return await fn(i+1); }
    catch (error) {
      if (i===2) throw error;
      await wait([2000,8000][i]);
    }
  }
}

export function scheduled(req,secret) {
  return Boolean(secret && req.headers.authorization==='Bearer '+secret &&
    /^vercel-cron\/1\.0(?:\s|$)/.test(req.headers['user-agent'] || ''));
}
