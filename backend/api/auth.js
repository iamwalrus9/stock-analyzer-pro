import {config,issue} from '../identity.js';

export default async function handler(req,res) {
  res.setHeader('Cache-Control','private, no-store');
  if (req.method==='GET') return res.json({firebase:config()});
  if (!config()) return res.status(503).end();
  if (req.method!=='POST' || !req.headers['content-type']?.startsWith('application/json'))
    return res.status(405).end();
  try {
    const code=await issue(req.body.idToken);
    return res.json({code});
  } catch {return res.status(401).end();}
}
