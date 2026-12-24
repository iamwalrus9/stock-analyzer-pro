import {get, put} from '@vercel/blob';
import {retry,scheduled} from '../retry.js';
import {gzipSync,gunzipSync} from 'node:zlib';
import codes from '../codes.js';

const path = 'markets/daily-v2.json.gz';

const fields = 'name close currency enterprise_value_current oper_income_fy total_revenue_fy net_income_fy total_equity_fq total_liabilities_fq return_on_equity_fq total_revenue_yoy_growth_fy net_income_yoy_growth_fy type time fiscal_period_fy market_cap_basic sector'.split(' ');

async function scan(market) {
  const kr = market === 'KR';
  const region = kr ? 'korea' : 'america';
  const exchanges = kr ? ['KRX'] : ['NASDAQ','NYSE','AMEX','CBOE','NYSEARCA','BATS'];
  const request = columns => fetch('https://scanner.tradingview.com/'+region+'/scan', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body:JSON.stringify({columns,range:[0,30000]}),signal:AbortSignal.timeout(24000)
  });
  let resp=await request(fields);
  if ([400,422].includes(resp.status)) resp=await request(fields.slice(0,15));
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
  const v3=rows.map(row=>{const original=found.get(row[0]);return [...row,...Array(Math.max(0,14-row.length)).fill(null),original?.[15]??null,original?.[16]??null]});
  return {rows,v3,raw:codes[market].map(code=>found.get(code) || [code])};
}

const statusPath='markets/run-status.json';
const now=()=>new Date().toISOString();
const privateOptions={access:'private',allowOverwrite:true,addRandomSuffix:false};
async function status() {
  const item=await get(statusPath,{access:'private',useCache:false});
  if (item) return new Response(item.stream).json();
  const old=await get(path,{access:'private',useCache:false});
  const stamp=old?JSON.parse(gunzipSync(await new Response(old.stream).arrayBuffer()).toString()).stamp:null;
  return {lastSuccess:stamp,lastScheduledSuccess:null,state:'pending'};
}
async function record(run) {
  await retry(()=>put(statusPath,JSON.stringify(run),{...privateOptions,contentType:'application/json'}));
}

export default async function handler(req,res) {
  if (req.method!=='GET') return res.status(405).end();
  const authorized=Boolean(process.env.CRON_SECRET &&
    req.headers.authorization==='Bearer '+process.env.CRON_SECRET);
  if (!authorized) {
    try {
      if (req.query.status==='1') {
        res.setHeader('Cache-Control','public, s-maxage=60');
        return res.json(await status());
      }
      const old=await get(path,{access:'private',useCache:false});
      if (!old) return res.status(503).end();
      res.setHeader('Cache-Control','public, s-maxage=300');
      res.setHeader('Content-Type','application/gzip');
      return res.send(Buffer.from(await new Response(old.stream).arrayBuffer()));
    } catch {return res.status(503).end();}
  }
  res.setHeader('Cache-Control','no-store');
  const cron=scheduled(req,process.env.CRON_SECRET);
  let run;
  try {
    const previous=await retry(status);
    run={...previous,state:'running',started:now(),finished:null,attempts:0,source:cron?'cron':'manual'};
    await record(run);
    await retry(async attempt=>{
      run.attempts=attempt;
      const [kr,us]=await Promise.all([scan('KR'),scan('US')]);
      const stamp=now();
      const raw=gzipSync(JSON.stringify({stamp,fields,KR:kr.raw,US:us.raw}));
      const zipped=gzipSync(JSON.stringify({stamp,KR:kr.rows,US:us.rows,KRv3:kr.v3,USv3:us.v3}));
      const opts={...privateOptions,contentType:'application/gzip'};
      await put('markets/inputs.json.gz',raw,opts);
      await put(path,zipped,opts);
      run.lastSuccess=stamp;
      if (cron) run.lastScheduledSuccess=stamp;
      run.counts={KR:kr.rows.length,US:us.rows.length};
    });
    run.state='success';
    run.finished=now();
    await record(run);
    console.info('MSQ refresh',JSON.stringify(run));
    return res.json(run);
  } catch {
    if(run) {
      run.state='failed';
      run.finished=now();
      await record(run).catch(()=>{});
    }
    console.error('MSQ refresh failed',run?.attempts);
    return res.status(503).end();
  }
}

