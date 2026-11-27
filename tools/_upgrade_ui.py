from pathlib import Path
root = Path(r'C:\Users\Manjunath\Desktop\hackers')
p = root / 'dashboard' / 'app.py'
text = p.read_text(encoding='utf-8')
lines = text.splitlines(keepends=True)
for i,l in enumerate(lines):
    if 'HTML = r"""<!DOCTYPE html>' in l:
        start = i
    if l.strip().startswith('# ---------------------------------------------------------------------------') and i+1 < len(lines) and 'HTTP handler' in lines[i+1]:
        end = i
        break

new_html = r'''HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>CryptoPilot AI — Quant Terminal</title>
<script src="/lightweight-charts.js"></script>
<style>
:root{--bg:#0b1220;--bg2:#101a2e;--panel:#131f35;--panel2:#18263f;--line:#243754;--text:#e6efff;--muted:#90a4c2;--green:#22c55e;--red:#ef4444;--blue:#38bdf8;--amber:#f59e0b;--cyan:#22d3ee}
*{box-sizing:border-box;margin:0;padding:0;font-family:Inter,Segoe UI,system-ui,sans-serif}
body{background:radial-gradient(1200px 500px at 20% -10%,#162847 0%,transparent 60%),linear-gradient(180deg,#0b1220,#0a111d);color:var(--text);padding:14px}
.wrap{max-width:1600px;margin:0 auto}
.header{display:flex;justify-content:space-between;gap:12px;align-items:center;padding:16px 18px;background:rgba(19,31,53,.92);border:1px solid var(--line);border-radius:14px;margin-bottom:12px;backdrop-filter:blur(6px)}
h1{font-size:1.4rem;color:#7dd3fc;letter-spacing:.2px}.sub{color:var(--muted);font-size:.8rem;margin-top:2px}
.badge{padding:5px 12px;border-radius:999px;font-size:.73rem;font-weight:700;border:1px solid var(--line);background:#0b1220}
.ok{color:var(--green)}.bad{color:var(--red)}.warn{color:var(--amber)}.blue{color:var(--blue)}
.toolbar{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px;align-items:center}
.btn{background:var(--panel);color:var(--text);border:1px solid var(--line);padding:8px 12px;border-radius:10px;cursor:pointer;font-weight:600;font-size:.82rem}
.btn:hover{border-color:#3b82f6}.btn.active{background:#1d4ed8;border-color:#3b82f6}
select,input{background:#0b1220;color:var(--text);border:1px solid var(--line);padding:8px 10px;border-radius:10px;font-size:.82rem}
.cards{display:grid;grid-template-columns:repeat(8,1fr);gap:10px;margin-bottom:12px}
@media(max-width:1400px){.cards{grid-template-columns:repeat(4,1fr)}}@media(max-width:700px){.cards{grid-template-columns:repeat(2,1fr)}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px}
.lbl{font-size:.7rem;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}.val{font-size:1.15rem;font-weight:700;margin-top:4px}
.grid{display:grid;grid-template-columns:1.6fr 1fr;gap:12px;margin-bottom:12px}
@media(max-width:1200px){.grid{grid-template-columns:1fr}}
.panel{background:rgba(19,31,53,.95);border:1px solid var(--line);border-radius:12px;padding:14px}
.panel h2{font-size:.92rem;color:#bae6fd;margin-bottom:10px;display:flex;justify-content:space-between;align-items:center;gap:8px}
.chart-box{position:relative;border:1px solid var(--line);border-radius:10px;overflow:hidden;background:#0f172a}
#chart{height:420px} #rsi-chart{height:110px;border-top:1px solid var(--line)} #macd-chart{height:120px;border-top:1px solid var(--line)}
.legend{position:absolute;top:8px;left:10px;z-index:10;font-size:.74rem;color:#cbd5e1;background:rgba(11,18,32,.72);padding:6px 8px;border-radius:8px;pointer-events:none;line-height:1.5}
table{width:100%;border-collapse:collapse;font-size:.82rem} th,td{padding:9px 7px;border-bottom:1px solid #1d2b42;text-align:left}
th{font-size:.7rem;color:var(--muted);text-transform:uppercase;letter-spacing:.03em} tr:hover td{background:rgba(56,189,248,.04);cursor:pointer}
.pill{padding:2px 8px;border-radius:999px;font-size:.7rem;font-weight:700}.long{background:rgba(34,197,94,.14);color:var(--green)} .short{background:rgba(239,68,68,.14);color:var(--red)}
.muted{color:var(--muted)} .small{font-size:.74rem}
.controls{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px}
#detail{display:none;margin-top:12px}.dgrid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}@media(max-width:1000px){.dgrid{grid-template-columns:repeat(2,1fr)}}
.box{background:var(--panel2);border:1px solid var(--line);border-radius:10px;padding:10px}.k{font-size:.71rem;color:var(--muted);text-transform:uppercase}.v{margin-top:3px;font-size:.86rem;white-space:pre-wrap}
.note{color:var(--muted);font-size:.73rem;margin-top:8px}
.split{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:10px}@media(max-width:900px){.split{grid-template-columns:1fr}}
</style>
</head>
<body><div class="wrap">
  <div class="header">
    <div><h1>CryptoPilot AI</h1><div class="sub">Institutional Quantitative Terminal • Real OHLCV • Best Trained Models</div></div>
    <div style="text-align:right"><div id="feed" class="badge warn">CONNECTING</div><div class="sub" id="updated">—</div></div>
  </div>

  <div class="toolbar">
    <button class="btn active" id="m-crypto" onclick="setMarket('crypto')">Crypto</button>
    <button class="btn" id="m-indian" onclick="setMarket('indian')">Indian</button>
    <span style="width:1px;height:28px;background:var(--line)"></span>
    <select id="symbol" onchange="onSymbolChange()"></select>
    <div id="tf-btns" style="display:flex;gap:6px;flex-wrap:wrap"></div>
    <span style="flex:1"></span>
    <button class="btn active" id="t-overview" onclick="showTab('overview')">Dashboard</button>
    <button class="btn" id="t-setups" onclick="showTab('setups')">All Setups</button>
  </div>

  <div class="cards">
    <div class="card"><div class="lbl">BTC / USDT</div><div class="val" id="btc">—</div></div>
    <div class="card"><div class="lbl">ETH / USDT</div><div class="val" id="eth">—</div></div>
    <div class="card"><div class="lbl">NIFTY 50</div><div class="val" id="nifty">—</div></div>
    <div class="card"><div class="lbl">Direction</div><div class="val" id="dir">—</div></div>
    <div class="card"><div class="lbl">Volatility</div><div class="val" id="vol">—</div></div>
    <div class="card"><div class="lbl">Bull / Bear</div><div class="val small" id="bbn">—</div></div>
    <div class="card"><div class="lbl">Active Setups</div><div class="val" id="active-count">—</div></div>
    <div class="card"><div class="lbl">Strongest</div><div class="val small" id="strongest">—</div></div>
  </div>

  <div id="tab-overview">
    <div class="grid">
      <div class="panel">
        <h2><span>Professional Chart</span><span class="small muted" id="chart-info">—</span></h2>
        <div class="chart-box">
          <div class="legend" id="legend">Loading chart...</div>
          <div id="chart"></div>
          <div id="rsi-chart"></div>
          <div id="macd-chart"></div>
        </div>
        <div class="note">Real exchange OHLCV only. No fake/random candles. Indicators: EMA 9/20/50/200, VWAP, RSI, MACD, Volume, S/R, Entry/SL/TP.</div>
      </div>
      <div class="panel">
        <h2><span>Top Opportunities</span><span class="small muted">strongest first</span></h2>
        <div style="overflow:auto;max-height:660px">
          <table><thead><tr><th>Pair</th><th>Dir</th><th>Strategy</th><th>Entry</th><th>R:R</th><th>Score</th><th>TF</th><th></th></tr></thead>
          <tbody id="top-body"><tr><td colspan="8" class="muted">Loading...</td></tr></tbody></table>
        </div>
      </div>
    </div>
  </div>

  <div id="tab-setups" style="display:none">
    <div class="panel">
      <h2>All Setups Explorer <span class="small muted">real strategy conditions only</span></h2>
      <div class="controls">
        <select id="f-dir"><option value="">Long & Short</option><option value="LONG">Long</option><option value="SHORT">Short</option></select>
        <select id="f-status"><option value="">All Status</option><option value="ACTIVE">Active</option><option value="COMPLETED">Completed</option></select>
        <select id="f-tf"><option value="">All Timeframes</option><option>1m</option><option>5m</option><option>15m</option><option>1h</option><option>4h</option><option>1d</option></select>
        <input id="f-sym" placeholder="Symbol">
        <input id="f-strat" placeholder="Strategy">
        <button class="btn" onclick="loadSetups()">Apply</button>
      </div>
      <div style="overflow:auto"><table><thead><tr><th>#</th><th>Pair</th><th>Dir</th><th>Strategy</th><th>Entry</th><th>SL</th><th>TP1/2/3</th><th>R:R</th><th>Score</th><th>TF</th><th>Age</th><th>Status</th><th></th></tr></thead>
      <tbody id="setups-body"><tr><td colspan="13" class="muted">Loading...</td></tr></tbody></table></div>
      <div id="detail" class="panel" style="margin-top:12px;display:none">
        <h2 id="d-title">Setup Detail</h2>
        <div class="split">
          <div class="chart-box"><div class="legend" id="d-legend">—</div><div id="d-chart" style="height:320px"></div></div>
          <div>
            <div class="dgrid" id="d-grid"></div>
            <div class="box" style="margin-top:10px"><div class="k">Why generated</div><div class="v small" id="d-why">—</div></div>
            <div class="box" style="margin-top:10px"><div class="k">Invalidation / Risk</div><div class="v small" id="d-risk">—</div></div>
          </div>
        </div>
        <div class="note" id="d-note">—</div>
      </div>
    </div>
  </div>
</div>
<script>
const $=id=>document.getElementById(id);
let market='crypto', tf='5m', symbol='BTCUSDT', chart=null, candle=null, volume=null, ema9=null, ema20=null, ema50=null, ema200=null, vwap=null;
let rsiChart=null,rsiSeries=null,macdChart=null,macdHist=null,macdLine=null,macdSig=null;
let dChart=null,dCandle=null,dLines=[];
let lastCandles=[];

const TFs=['1m','3m','5m','15m','30m','1h','4h','1d'];
const CRYPTO=['BTCUSDT','ETHUSDT','SOLUSDT','BNBUSDT','XRPUSDT','ADAUSDT','DOGEUSDT','AVAXUSDT'];
const INDIAN=['NIFTY50','BANKNIFTY','RELIANCE','TCS','INFY','HDFCBANK'];

function initTf(){ $('tf-btns').innerHTML=TFs.map(t=>`<button class="btn ${t===tf?'active':''}" data-tf="${t}" onclick="setTf('${t}')">${t}</button>`).join(''); }
function initSymbols(){ const list=market==='crypto'?CRYPTO:INDIAN; $('symbol').innerHTML=list.map(s=>`<option value="${s}" ${s===symbol?'selected':''}>${s}</option>`).join(''); }
function setMarket(m){ market=m; symbol=m==='crypto'?'BTCUSDT':'NIFTY50'; $('m-crypto').classList.toggle('active',m==='crypto'); $('m-indian').classList.toggle('active',m==='indian'); initSymbols(); loadAll(); }
function setTf(t){ tf=t; document.querySelectorAll('#tf-btns .btn').forEach(b=>b.classList.toggle('active',b.dataset.tf===t)); loadChart(); loadOverview(); }
function onSymbolChange(){ symbol=$('symbol').value; loadChart(); }
function showTab(t){ ['overview','setups'].forEach(x=>{ $('tab-'+x).style.display=x===t?'block':'none'; $('t-'+x).classList.toggle('active',x===t); }); if(t==='setups') loadSetups(); if(t==='overview'){ loadChart(); setTimeout(()=>resizeCharts(),50); } }
function fmt(n,d=2){ if(n===null||n===undefined||Number.isNaN(+n)) return '—'; return (+n).toLocaleString(undefined,{maximumFractionDigits:d}); }
function pill(d){ d=(d||'').toUpperCase(); return `<span class="pill ${d==='LONG'?'long':'short'}">${d}</span>`; }
async function api(path,opts){ const r=await fetch(path,opts); return r.json(); }
function toSec(ts){ const t=new Date(ts).getTime(); return Math.floor(t/1000); }

function emaCalc(vals,p){ let k=2/(p+1), out=[], prev=vals[0]; for(let i=0;i<vals.length;i++){ prev = i===0?vals[0] : vals[i]*k + prev*(1-k); out.push(prev);} return out; }
function sma(vals,p){ return vals.map((_,i)=> i<p-1?null: vals.slice(i-p+1,i+1).reduce((a,b)=>a+b,0)/p); }
function rsiCalc(vals,p=14){ let out=Array(vals.length).fill(null), gains=0,losses=0; for(let i=1;i<=p && i<vals.length;i++){ let d=vals[i]-vals[i-1]; gains+=Math.max(d,0); losses+=Math.max(-d,0);} let ag=gains/p, al=losses/p; out[p]=al===0?100:100-100/(1+ag/al);
 for(let i=p+1;i<vals.length;i++){ let d=vals[i]-vals[i-1]; ag=(ag*(p-1)+Math.max(d,0))/p; al=(al*(p-1)+Math.max(-d,0))/p; out[i]=al===0?100:100-100/(1+ag/al);} return out; }
function macdCalc(vals){ const e12=emaCalc(vals,12), e26=emaCalc(vals,26); const macd=e12.map((v,i)=>v-e26[i]); const sig=emaCalc(macd,9); const hist=macd.map((v,i)=>v-sig[i]); return {macd,sig,hist}; }
function vwapCalc(candles){ let pv=0,vv=0; return candles.map(c=>{ const tp=(+c.high + +c.low + +c.close)/3; const v=+c.volume||0; pv+=tp*v; vv+=v; return vv?pv/vv:+c.close; }); }
function srLevels(candles){ if(candles.length<20) return []; const highs=candles.map(c=>+c.high), lows=candles.map(c=>+c.low), last=+candles[candles.length-1].close;
 const recentHigh=Math.max(...highs.slice(-60)); const recentLow=Math.min(...lows.slice(-60)); return [{p:recentHigh,c:'#ef444480',t:'Resistance'},{p:recentLow,c:'#22c55e80',t:'Support'}]; }

function ensureCharts(){
  if(chart) return;
  const opts={layout:{background:{color:'#0f172a'},textColor:'#90a4c2'},grid:{vertLines:{color:'#1d2b42'},horzLines:{color:'#1d2b42'}},crosshair:{mode:1},rightPriceScale:{borderColor:'#243754'},timeScale:{borderColor:'#243754',timeVisible:true,secondsVisible:false}};
  chart=LightweightCharts.createChart($('chart'),{...opts,height:420});
  candle=chart.addCandlestickSeries({upColor:'#22c55e',downColor:'#ef4444',borderVisible:false,wickUpColor:'#22c55e',wickDownColor:'#ef4444'});
  volume=chart.addHistogramSeries({priceFormat:{type:'volume'},priceScaleId:'vol'});
  chart.priceScale('vol').applyOptions({scaleMargins:{top:0.82,bottom:0}});
  ema9=chart.addLineSeries({color:'#38bdf8',lineWidth:1,title:'EMA9'});
  ema20=chart.addLineSeries({color:'#f59e0b',lineWidth:1,title:'EMA20'});
  ema50=chart.addLineSeries({color:'#a78bfa',lineWidth:1,title:'EMA50'});
  ema200=chart.addLineSeries({color:'#e879f9',lineWidth:1,title:'EMA200'});
  vwap=chart.addLineSeries({color:'#22d3ee',lineWidth:1,lineStyle:2,title:'VWAP'});
  rsiChart=LightweightCharts.createChart($('rsi-chart'),{...opts,height:110}); rsiSeries=rsiChart.addLineSeries({color:'#f59e0b',lineWidth:1.5});
  rsiSeries.createPriceLine({price:70,color:'#ef444466',lineWidth:1,lineStyle:2}); rsiSeries.createPriceLine({price:30,color:'#22c55e66',lineWidth:1,lineStyle:2});
  macdChart=LightweightCharts.createChart($('macd-chart'),{...opts,height:120}); macdHist=macdChart.addHistogramSeries({}); macdLine=macdChart.addLineSeries({color:'#38bdf8',lineWidth:1}); macdSig=macdChart.addLineSeries({color:'#f59e0b',lineWidth:1});

  const sync = (src, dst)=> src.timeScale().subscribeVisibleLogicalRangeChange(r=>{ if(r) try{dst.timeScale().setVisibleLogicalRange(r)}catch(e){} });
  sync(chart,rsiChart); sync(chart,macdChart); sync(rsiChart,chart); sync(macdChart,chart);
  chart.subscribeCrosshairMove(param=>updateLegend(param));
  window.addEventListener('resize', resizeCharts);
}
function resizeCharts(){ if(!chart) return; const w=$('chart').parentElement.clientWidth; chart.applyOptions({width:w}); rsiChart.applyOptions({width:w}); macdChart.applyOptions({width:w}); }
function updateLegend(param){ if(!param || !param.time || !lastCandles.length){ $('legend').innerHTML=`${symbol} ${tf} • Real OHLCV`; return; }
  const c=param.seriesData.get(candle); if(!c) return; const i=lastCandles.findIndex(x=>x.time===param.time); const cls=lastCandles[i]?.close;
  const e9=i>=0?emaCalc(lastCandles.map(x=>x.close),9)[i]:null; const e20=i>=0?emaCalc(lastCandles.map(x=>x.close),20)[i]:null; const e50=i>=0?emaCalc(lastCandles.map(x=>x.close),50)[i]:null;
  $('legend').innerHTML=`<strong>${symbol}</strong> ${tf} <span class="muted">O</span> ${fmt(c.open,4)} <span class="muted">H</span> ${fmt(c.high,4)} <span class="muted">L</span> ${fmt(c.low,4)} <span class="muted">C</span> ${fmt(c.close,4)} <span style="color:#38bdf8">EMA9 ${fmt(e9,2)}</span> <span style="color:#f59e0b">EMA20 ${fmt(e20,2)}</span> <span style="color:#a78bfa">EMA50 ${fmt(e50,2)}</span>`;
}

async function loadChart(){
  ensureCharts(); resizeCharts();
  $('chart-info').textContent=`${symbol} • ${tf} • real data`;
  const d=await api(`/api/live?symbol=${encodeURIComponent(symbol)}&timeframe=${tf}&market=${market}`);
  const raw=(d.candles||[]).filter(c=>c && c.timestamp && c.is_closed!==false);
  const candles=raw.map(c=>({time:toSec(c.timestamp),open:+c.open,high:+c.high,low:+c.low,close:+c.close,volume:+c.volume||0})).filter(c=>[c.time,c.open,c.high,c.low,c.close].every(Number.isFinite));
  // dedupe by time
  const seen=new Set(); const uniq=[]; for(const c of candles){ if(seen.has(c.time)) continue; seen.add(c.time); uniq.push(c); }
  lastCandles=uniq;
  if(!uniq.length){ $('legend').innerHTML=`No real OHLCV data for ${symbol} ${tf}. ${d.error||d.data_status||''}`; return; }
  candle.setData(uniq.map(c=>({time:c.time,open:c.open,high:c.high,low:c.low,close:c.close})));
  volume.setData(uniq.map(c=>({time:c.time,value:c.volume,color:c.close>=c.open?'rgba(34,197,94,.45)':'rgba(239,68,68,.45)'})));
  const closes=uniq.map(c=>c.close);
  const setLine=(s,arr)=>s.setData(uniq.map((c,i)=>arr[i]==null?null:{time:c.time,value:+arr[i]}).filter(Boolean));
  setLine(ema9,emaCalc(closes,9)); setLine(ema20,emaCalc(closes,20)); setLine(ema50,emaCalc(closes,50)); setLine(ema200,emaCalc(closes,200)); setLine(vwap,vwapCalc(uniq));
  const r=rsiCalc(closes,14); rsiSeries.setData(uniq.map((c,i)=>r[i]==null?null:{time:c.time,value:+r[i]}).filter(Boolean));
  const m=macdCalc(closes); macdHist.setData(uniq.map((c,i)=>({time:c.time,value:+m.hist[i],color:m.hist[i]>=0?'rgba(34,197,94,.6)':'rgba(239,68,68,.6)'})));
  macdLine.setData(uniq.map((c,i)=>({time:c.time,value:+m.macd[i]}))); macdSig.setData(uniq.map((c,i)=>({time:c.time,value:+m.sig[i]})));
  // S/R lines
  try{ candle.createPriceLine({price:Math.max(...uniq.slice(-60).map(c=>c.high)),color:'#ef444480',lineWidth:1,lineStyle:2,title:'R'}); candle.createPriceLine({price:Math.min(...uniq.slice(-60).map(c=>c.low)),color:'#22c55e80',lineWidth:1,lineStyle:2,title:'S'});}catch(e){}
  chart.timeScale().fitContent(); $('legend').innerHTML=`${symbol} ${tf} • Real OHLCV • ${uniq.length} candles`;
}

async function loadOverview(){
  const d=await api('/api/market_overview?market='+market);
  $('btc').textContent=d.btc_price!=null?fmt(d.btc_price,2):'—'; $('eth').textContent=d.eth_price!=null?fmt(d.eth_price,2):'—';
  $('nifty').textContent=(d.market==='indian'?fmt(d.p1,2):fmt((await api('/api/market_overview?market=indian')).p1,2));
  $('dir').textContent=d.overall_direction||'—'; $('dir').className='val '+(d.overall_direction==='BULLISH'?'ok':d.overall_direction==='BEARISH'?'bad':'');
  $('vol').textContent=d.market_volatility||'—';
  $('bbn').innerHTML=`<span class="ok">${d.bullish||0}</span> / <span class="bad">${d.bearish||0}</span> / <span class="muted">${d.neutral||0}</span>`;
  $('feed').textContent=d.feed_status||'—'; $('feed').className='badge '+(d.feed_status==='CONNECTED'?'ok':(String(d.feed_status||'').includes('STALE')||d.feed_status==='DEGRADED')?'warn':'bad');
  $('updated').textContent=d.last_update? 'Updated '+new Date(d.last_update).toLocaleTimeString():'—';
  const s=await api('/api/setups?sort=strongest&limit=12&market='+market);
  const rows=s.setups||[]; $('active-count').textContent=rows.filter(r=>['ACTIVE','TRIGGERED','DETECTED'].includes(r.status)).length;
  $('strongest').textContent=rows[0]? `${rows[0].symbol} ${fmt(rows[0].quality_score,1)}`:'—';
  $('top-body').innerHTML=rows.map(r=>`<tr onclick="openDetail('${r.setup_id}')"><td><strong>${r.symbol}</strong></td><td>${pill(r.direction)}</td><td class="small">${r.strategy||''}</td><td>${fmt(r.entry_price,4)}</td><td>${fmt(r.risk_reward,2)}</td><td><strong>${fmt(r.quality_score,1)}</strong></td><td>${r.timeframe||''}</td><td><button class="btn" style="padding:4px 8px;font-size:.72rem">View</button></td></tr>`).join('')||'<tr><td colspan="8" class="muted">No setups yet. Scanner runs on real market data.</td></tr>';
}
async function loadSetups(){
  const qs=new URLSearchParams({sort:'strongest',limit:'100',market,direction:$('f-dir').value,status:$('f-status').value,timeframe:$('f-tf').value,symbol:$('f-sym').value,strategy:$('f-strat').value});
  const d=await api('/api/setups?'+qs); const rows=d.setups||[];
  $('setups-body').innerHTML=rows.map((s,i)=>`<tr onclick="openDetail('${s.setup_id}')"><td>${i+1}</td><td><strong>${s.symbol}</strong></td><td>${pill(s.direction)}</td><td class="small">${s.strategy||''}</td><td>${fmt(s.entry_price,4)}</td><td>${fmt(s.stop_loss,4)}</td><td class="small">${fmt(s.target_1,2)}/${fmt(s.target_2,2)}/${fmt(s.target_3,2)}</td><td>${fmt(s.risk_reward,2)}</td><td><strong>${fmt(s.quality_score,1)}</strong></td><td>${s.timeframe}</td><td class="small muted">${s.setup_age_minutes!=null?fmt(s.setup_age_minutes,0)+'m':'—'}</td><td class="small">${s.status}</td><td><button class="btn" style="padding:4px 8px;font-size:.72rem">View</button></td></tr>`).join('')||'<tr><td colspan="13" class="muted">No setups found.</td></tr>';
}
async function openDetail(id){
  showTab('setups'); $('detail').style.display='block'; $('d-grid').innerHTML='<div class="muted">Loading...</div>';
  const s=await api('/api/setup?id='+encodeURIComponent(id)); if(s.error){$('d-grid').innerHTML='<div class="muted">Not found</div>'; return;}
  $('d-title').textContent=`${s.symbol} ${s.direction} • ${s.strategy} • ${s.timeframe} • Score ${fmt(s.quality_score,1)}`;
  const ind=s.indicators||{}, va=s.volume_analysis||{};
  $('d-grid').innerHTML=`
    <div class="box"><div class="k">Entry</div><div class="v">${fmt(s.entry_price,6)}</div></div>
    <div class="box"><div class="k">Stop Loss</div><div class="v bad">${fmt(s.stop_loss,6)}</div></div>
    <div class="box"><div class="k">TP1 / TP2 / TP3</div><div class="v ok">${fmt(s.target_1,4)} / ${fmt(s.target_2,4)} / ${fmt(s.target_3,4)}</div></div>
    <div class="box"><div class="k">R:R / Status</div><div class="v">${fmt(s.risk_reward,2)} • ${s.status}</div></div>
    <div class="box"><div class="k">Confidence / Probability</div><div class="v">${fmt((s.confidence||0)*100,1)}% ${s.calibrated_probability? '/ '+fmt(s.calibrated_probability*100,1)+'% cal.':'/ N/A (not calibrated)'}</div></div>
    <div class="box"><div class="k">Trend / MTF</div><div class="v">${s.trend_confirmation||'—'} • MTF ${s.mtf_confirmed?'confirmed':'not confirmed'}</div></div>
    <div class="box"><div class="k">RSI / MACD</div><div class="v">${fmt(ind.rsi,1)} / ${fmt(ind.macd_hist,6)}</div></div>
    <div class="box"><div class="k">Volume Ratio</div><div class="v">${fmt(va.volume_ratio,2)}x ${s.unusual_activity?.unusual?'• Unusual':''}</div></div>`;
  $('d-why').textContent=(s.explanation||[]).join('\n')||'—';
  $('d-risk').textContent=[...(s.invalidation||[]).map(x=>'Invalidation: '+x), ...(s.conflicts||[]).map(x=>'Conflict: '+x), ...(s.risks||[]).map(x=>'Risk: '+x)].join('\n')||'—';
  $('d-note').textContent=`Model: ${s.model_version||'best trained specialists'} • Created ${s.created_at||'—'} • Paper mode, no guaranteed profit.`;
  renderDetailChart(s);
}
async function renderDetailChart(s){
  try{
    const d=await api(`/api/live?symbol=${encodeURIComponent(s.symbol)}&timeframe=${s.timeframe||tf}&market=${market}`);
    const raw=(d.candles||[]).filter(c=>c && c.is_closed!==false).map(c=>({time:toSec(c.timestamp),open:+c.open,high:+c.high,low:+c.low,close:+c.close})).filter(c=>Number.isFinite(c.time));
    const seen=new Set(), uniq=[]; for(const c of raw){ if(seen.has(c.time)) continue; seen.add(c.time); uniq.push(c); }
    if(!uniq.length) return;
    if(dChart){ dChart.remove(); dChart=null; }
    dChart=LightweightCharts.createChart($('d-chart'),{height:320,layout:{background:{color:'#0f172a'},textColor:'#90a4c2'},grid:{vertLines:{color:'#1d2b42'},horzLines:{color:'#1d2b42'}},timeScale:{timeVisible:true}});
    dCandle=dChart.addCandlestickSeries({upColor:'#22c55e',downColor:'#ef4444',borderVisible:false,wickUpColor:'#22c55e',wickDownColor:'#ef4444'});
    dCandle.setData(uniq);
    [{p:s.entry_price,c:'#38bdf8',t:'Entry'},{p:s.stop_loss,c:'#ef4444',t:'SL'},{p:s.target_1,c:'#22c55e',t:'TP1'},{p:s.target_2,c:'#22c55e',t:'TP2'},{p:s.target_3,c:'#22c55e',t:'TP3'}].forEach(l=>{ if(Number.isFinite(+l.p)) try{dCandle.createPriceLine({price:+l.p,color:l.c,lineWidth:1,lineStyle:2,axisLabelVisible:true,title:l.t});}catch(e){} });
    dChart.timeScale().fitContent();
    $('d-legend').textContent=`${s.symbol} ${s.timeframe} • live real OHLCV`;
  }catch(e){}
}

initTf(); initSymbols(); loadAll();
function loadAll(){ loadOverview(); loadChart(); loadSetups(); }
setInterval(()=>{ loadOverview(); if($('tab-overview').style.display!=='none') loadChart(); }, 45000);
</script></body></html>"""
'''
p.write_text(''.join(lines[:start]) + new_html + '\n\n' + ''.join(lines[end:]), encoding='utf-8')
print('ok')
