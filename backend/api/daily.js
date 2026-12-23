import {get, put} from '@vercel/blob';
import {gzipSync} from 'node:zlib';
import codes from '../codes.js';

const path = 'markets/daily-v2.json.gz';

const fields = 'name close currency enterprise_value_current oper_income_fy total_revenue_fy net_income_fy total_equity_fq total_liabilities_fq return_on_equity_fq total_revenue_yoy_growth_fy net_income_yoy_growth_fy type time fiscal_period_fy'.split(' ');

async function scan(market) {
  const kr = market === 'KR';
  const region = kr ? 'korea' : 'america';
  const exchanges = kr ? ['KRX'] : ['NASDAQ','NYSE','AMEX','CBOE','NYSEARCA','BATS'];
  const resp = await fetch('https://scanner.tradingview.com/'+region+'/scan', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body:JSON.stringify({columns:fields,range:[0,30000]}),signal:AbortSignal.timeout(24000)
  });
  if (!resp.ok) throw Error('Provider unavailable');
  const {data,totalCount} = await resp.json();
  if (data.length !== totalCount) throw Error('Incomplete data');
  const found = new Map();
  for (const {s,d} of data) {
    const [exchange, ticker] = s.split(':');
    if (!exchanges.includes(exchange) || ticker!==d[0] || d[2] !== (kr?'KRW':'USD')) continue;
    found.set(ticker, found.has(ticker) ? null : d);
  }
  // Store normalized inputs for the shared Python model, without publishing raw statements.
  const rows = codes[market].map(code=>{
    const row=found.get(code);
    if (!row) return [code];
    const [,price,,ev,op,sales,income,equity,liabilities,roe,sg,pg,kind,bar,fy]=row;
    const scale = Math.abs(sales) || 1;
    const norm = n=>Number.isFinite(n)?n/scale:null;
    return [code,price>0?1:null,norm(ev),norm(op),norm(sales),norm(income),
            norm(equity),norm(liabilities),roe,sg,pg,kind,bar,fy];
  });
  if ([1,2,3].some(i=>rows.filter(r=>r[i]!=null).length < .75*rows.length))
    throw Error('Insufficient coverage');
  return {rows,raw:codes[market].map(code=>found.get(code) || [code])};
}

export default async function handler(req,res) {
  if(req.method!=='GET') return res.status(405).end();
  const authorized = process.env.CRON_SECRET && req.headers.authorization === 'Bearer '+process.env.CRON_SECRET;
  try {
    if (!authorized) {
      // First public read initializes the cache. Later writes are scheduler-only.
      const old = await get(path,{access:'private',useCache:false});
      if (old) {
        res.setHeader('Cache-Control','public, s-maxage=300');
        res.setHeader('Content-Type','application/gzip');
        return res.send(Buffer.from(await new Response(old.stream).arrayBuffer()));
      }
    }
    const [kr,us] = await Promise.all([scan('KR'),scan('US')]);
    const stamp = new Date().toISOString();
    const KR=kr.rows, US=us.rows;
    // Full data remains private. The public model feed only carries ratios.
    const raw=gzipSync(JSON.stringify({stamp,fields,KR:kr.raw,US:us.raw}));
    await put('markets/inputs.json.gz',raw,{access:'private',allowOverwrite:true,
              addRandomSuffix:false,contentType:'application/gzip'});
    const zipped = gzipSync(JSON.stringify({stamp,KR,US}));
    await put(path,zipped,{access:'private',allowOverwrite:Boolean(authorized),addRandomSuffix:false,
                           contentType:'application/gzip'});
    if (authorized) return res.json({stamp,KR:KR.length,US:US.length});
    res.setHeader('Content-Type','application/gzip');
    return res.send(zipped);
  } catch (e) {
    console.error('Daily snapshot failed',e.name);
    return res.status(503).end();
  }
}
