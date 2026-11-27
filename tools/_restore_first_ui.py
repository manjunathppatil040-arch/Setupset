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
<title>CryptoPilot AI</title>
<script src="/lightweight-charts.js"></script>
<style>
:root{--bg:#0a101c;--panel:#111827;--panel2:#182235;--line:#24324b;--text:#e8f1ff;--muted:#93a6c2;--green:#22c55e;--red:#ef4444;--blue:#38bdf8;--amber:#f59e0b}
*{box-sizing:border-box;margin:0;padding:0;font-family:Inter,Segoe UI,system-ui,sans-serif}
body{background:linear-gradient(180deg,#09101b,#0d1524);color:var(--text);padding:14px}
.container{max-width:1500px;margin:0 auto}
.header{display:flex;justify-content:space-between;align-items:center;padding:16px 18px;background:rgba(17,24,39,.95);border:1px solid var(--line);border-radius:14px;margin-bottom:12px;box-shadow:0 8px 30px rgba(0,0,0,.25)}
h1{font-size:1.45rem;color:#7dd3fc;letter-spacing:.3px}.sub{color:var(--muted);font-size:.82rem;margin-top:2px}
.badge{padding:5px 12px;border-radius:999px;font-size:.74rem;font-weight:700;border:1px solid var(--line);background:#0b1220}
.ok{color:var(--green)} .bad{color:var(--red)} .warn{color:var(--amber)}
.toolbar{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}
.btn{background:var(--panel);color:var(--text);border:1px solid var(--line);padding:9px 13px;border-radius:10px;cursor:pointer;font-weight:600;transition:.15s}
.btn:hover{border-color:#3b82f6}.btn.active{background:#1d4ed8;border-color:#3b82f6}
.cards{display:grid;grid-template-columns:repeat(6,1fr);gap:10px;margin-bottom:12px}
@media(max-width:1100px){.cards{grid-template-columns:repeat(3,1fr)}}@media(max-width:640px){.cards{grid-template-columns:repeat(2,1fr)}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:13px}
.lbl{font-size:.72rem;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}.val{font-size:1.3rem;font-weight:700;margin-top:5px}
.main{display:grid;grid-template-columns:1.45fr 1fr;gap:12px;margin-bottom:12px}
@media(max-width:1100px){.main{grid-template-columns:1fr}}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px}
.panel h2{font-size:.95rem;color:#bae6fd;margin-bottom:10px;display:flex;justify-content:space-between;align-items:center}
#chart{height:360px;border-radius:10px;overflow:hidden}
table{width:100%;border-collapse:collapse;font-size:.83rem}
th,td{padding:9px 8px;border-bottom:1px solid #1e2c42;text-align:left}
th{font-size:.72rem;color:var(--muted);text-transform:uppercase;letter-spacing:.03em}
tr:hover td{background:rgba(56,189,248,.05)}
.pill{padding:2px 8px;border-radius:999px;font-size:.7rem;font-weight:700}
.long{background:rgba(34,197,94,.14);color:var(--green)} .short{background:rgba(239,68,68,.14);color:var(--red)}
.muted{color:var(--muted)} .small{font-size:.75rem}
.controls{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px}
select,input{background:#0b1220;color:var(--text);border:1px solid var(--line);padding:8px 10px;border-radius:8px}
.detail{display:none;margin-top:12px}.dgrid{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}@media(max-width:900px){.dgrid{grid-template-columns:1fr 1fr}}
.box{background:var(--panel2);border:1px solid var(--line);border-radius:10px;padding:10px}.k{font-size:.72rem;color:var(--muted)}.v{margin-top:3px;font-size:.86rem;white-space:pre-wrap}
.note{color:var(--muted);font-size:.75rem;margin-top:8px}
</style>
</head>
<body><div class="container">
  <div class="header">
    <div><h1>CryptoPilot AI</h1><div class="sub">Multi-Market Quantitative Terminal • Best Trained Models • Real Data</div></div>
    <div style="text-align:right"><div id="feed" class="badge warn">CONNECTING</div><div class="sub" id="updated">—</div></div>
  </div>

  <div class="toolbar">
    <button class="btn active" id="m-crypto" onclick="setMarket('crypto')">Crypto</button>
    <button class="btn" id="m-indian" onclick="setMarket('indian')">Indian</button>
    <span style="width:1px;background:var(--line);margin:0 4px"></span>
    <button class="btn active" id="t-overview" onclick="showTab('overview')">Dashboard</button>
    <button class="btn" id="t-setups" onclick="showTab('setups')">All Setups</button>
    <button class="btn" id="t-scanner" onclick="showTab('scanner')">Scanner</button>
  </div>

  <div class="cards">
    <div class="card"><div class="lbl" id="l1">BTC / USDT</div><div class="val" id="p1">—</div></div>
    <div class="card"><div class="lbl" id="l2">ETH / USDT</div><div class="val" id="p2">—</div></div>
    <div class="card"><div class="lbl">Market Direction</div><div class="val" id="dir">—</div></div>
    <div class="card"><div class="lbl">Scanned / Eligible</div><div class="val" id="scan">—</div></div>
    <div class="card"><div class="lbl">Bull / Bear / Neutral</div><div class="val small" id="bbn">—</div></div>
    <div class="card"><div class="lbl">Volatility</div><div class="val" id="vol">—</div></div>
  </div>

  <div id="tab-overview">
    <div class="main">
      <div class="panel"><h2>Live Chart <span class="small muted" id="chart-sym">BTCUSDT 5m</span></h2><div id="chart"></div></div>
      <div class="panel"><h2>Top Active Setups <span class="small muted">best trained model signals</span></h2>
        <div style="overflow:auto;max-height:360px"><table><thead><tr><th>Pair</th><th>Dir</th><th>Strategy</th><th>Entry</th><th>R:R</th><th>Score</th><th></th></tr></thead><tbody id="top-body"><tr><td colspan="7" class="muted">Loading...</td></tr></tbody></table></div>
      </div>
    </div>
  </div>

  <div id="tab-setups" style="display:none">
    <div class="panel">
      <h2>All Setups</h2>
      <div class="controls">
        <select id="f-dir"><option value="">All Directions</option><option>LONG</option><option>SHORT</option></select>
        <select id="f-status"><option value="">All Status</option><option value="ACTIVE">Active</option><option value="COMPLETED">Completed</option></select>
        <input id="f-sym" placeholder="Symbol (e.g. BTCUSDT)">
        <select id="f-tf"><option value="">All TF</option><option>5m</option><option>15m</option><option>1h</option><option>1d</option></select>
        <button class="btn" onclick="loadSetups()">Filter</button>
      </div>
      <div style="overflow:auto"><table><thead><tr><th>#</th><th>Pair</th><th>Dir</th><th>Strategy</th><th>Entry</th><th>SL</th><th>TP1</th><th>R:R</th><th>Score</th><th>TF</th><th>Status</th><th></th></tr></thead>
      <tbody id="setups-body"><tr><td colspan="12" class="muted">Loading...</td></tr></tbody></table></div>
      <div id="detail" class="detail panel" style="padding:0;border:none;background:transparent">
        <h2 id="d-title" style="margin-top:12px">Setup Detail</h2>
        <div class="dgrid" id="d-body"></div>
        <div class="note">Paper mode. ML probabilities shown only when calibrated. No guaranteed profit.</div>
      </div>
    </div>
  </div>

  <div id="tab-scanner" style="display:none">
    <div class="panel">
      <h2>Market Scanner</h2>
      <div class="controls"><input id="q" placeholder="Search symbol..." oninput="debounceScan()"><button class="btn" onclick="loadScanner()">Refresh</button><span class="muted small" id="scan-meta"></span></div>
      <div style="overflow:auto"><table><thead><tr><th>Symbol</th><th>Price</th><th>24h %</th><th>Volume</th><th>Liquidity</th><th>Best Setup</th></tr></thead>
      <tbody id="scan-body"><tr><td colspan="6" class="muted">Loading...</td></tr></tbody></table></div>
    </div>
  </div>
</div>
<script>
const $=id=>document.getElementById(id); let market='crypto', scanTimer=null, chart=null, candleSeries=null;
function setMarket(m){market=m; $('m-crypto').classList.toggle('active',m==='crypto'); $('m-indian').classList.toggle('active',m==='indian');
  $('l1').textContent=m==='crypto'?'BTC / USDT':'NIFTY 50'; $('l2').textContent=m==='crypto'?'ETH / USDT':'BANKNIFTY';
  $('chart-sym').textContent=m==='crypto'?'BTCUSDT 5m':'NIFTY50 5m'; loadOverview(); loadSetups(); loadScanner(); loadChart();}
function showTab(t){['overview','setups','scanner'].forEach(x=>{ $('tab-'+x).style.display=x===t?'block':'none'; $('t-'+x).classList.toggle('active',x===t); });
  if(t==='setups') loadSetups(); if(t==='scanner') loadScanner(); if(t==='overview') loadChart();}
function fmt(n,d=2){if(n===null||n===undefined||Number.isNaN(+n)) return '—'; return (+n).toLocaleString(undefined,{maximumFractionDigits:d});}
function pill(d){d=(d||'').toUpperCase(); return `<span class="pill ${d==='LONG'?'long':'short'}">${d}</span>`;}
async function api(path,opts){const r=await fetch(path,opts); return r.json();}
async function loadOverview(){
  const d=await api('/api/market_overview?market='+market);
  $('p1').textContent=d.p1!=null?fmt(d.p1,2):'—'; $('p2').textContent=d.p2!=null?fmt(d.p2,2):'—';
  $('dir').textContent=d.overall_direction||'—'; $('dir').className='val '+(d.overall_direction==='BULLISH'?'ok':d.overall_direction==='BEARISH'?'bad':'');
  $('scan').textContent=`${fmt(d.coins_scanned,0)} / ${fmt(d.total_eligible_coins,0)}`;
  $('bbn').innerHTML=`<span class="ok">${d.bullish||0}</span> / <span class="bad">${d.bearish||0}</span> / <span class="muted">${d.neutral||0}</span>`;
  $('vol').textContent=d.market_volatility||'—';
  $('feed').textContent=d.feed_status||'—'; $('feed').className='badge '+(d.feed_status==='CONNECTED'?'ok':(String(d.feed_status||'').includes('STALE')||d.feed_status==='DEGRADED')?'warn':'bad');
  $('updated').textContent=d.last_update? 'Updated '+new Date(d.last_update).toLocaleTimeString():'—';
  const s=await api('/api/setups?sort=strongest&limit=10&market='+market);
  $('top-body').innerHTML=(s.setups||[]).map(r=>`<tr><td><strong>${r.symbol}</strong></td><td>${pill(r.direction)}</td><td class="small">${r.strategy||''}</td><td>${fmt(r.entry_price,4)}</td><td>${fmt(r.risk_reward,2)}</td><td><strong>${fmt(r.quality_score,1)}</strong></td><td><button class="btn" style="padding:4px 8px;font-size:.72rem" onclick="openDetail('${r.setup_id}')">View</button></td></tr>`).join('')||'<tr><td colspan="7" class="muted">No active setups yet. Scanner is running.</td></tr>';
}
async function loadChart(){
  const sym = market==='crypto'?'BTCUSDT':'NIFTY50';
  const tf = '5m';
  try{
    const d = await api(`/api/live?symbol=${encodeURIComponent(sym)}&timeframe=${tf}&market=${market}`);
    const candles = (d.candles||[]).filter(c=>c.is_closed!==false).map(c=>({time:Math.floor(new Date(c.timestamp).getTime()/1000),open:+c.open,high:+c.high,low:+c.low,close:+c.close})).filter(c=>Number.isFinite(c.time));
    if(!window.LightweightCharts || !candles.length) return;
    if(!chart){ chart=LightweightCharts.createChart($('chart'),{height:360,layout:{background:{color:'#111827'},textColor:'#93a6c2'},grid:{vertLines:{color:'#1e2c42'},horzLines:{color:'#1e2c42'}},timeScale:{timeVisible:true}});
      candleSeries=chart.addCandlestickSeries({upColor:'#22c55e',downColor:'#ef4444',borderVisible:false,wickUpColor:'#22c55e',wickDownColor:'#ef4444'}); }
    candleSeries.setData(candles); chart.timeScale().fitContent();
  }catch(e){}
}
async function loadSetups(){
  const qs=new URLSearchParams({sort:'strongest',limit:'50',market,direction:$('f-dir').value,status:$('f-status').value,symbol:$('f-sym').value,timeframe:$('f-tf').value});
  const d=await api('/api/setups?'+qs); const rows=d.setups||[];
  $('setups-body').innerHTML=rows.map((s,i)=>`<tr><td>${i+1}</td><td><strong>${s.symbol}</strong></td><td>${pill(s.direction)}</td><td class="small">${s.strategy||''}</td><td>${fmt(s.entry_price,4)}</td><td>${fmt(s.stop_loss,4)}</td><td>${fmt(s.target_1,4)}</td><td>${fmt(s.risk_reward,2)}</td><td><strong>${fmt(s.quality_score,1)}</strong></td><td>${s.timeframe||''}</td><td class="small">${s.status||''}</td><td><button class="btn" style="padding:4px 8px;font-size:.72rem" onclick="openDetail('${s.setup_id}')">View</button></td></tr>`).join('')||'<tr><td colspan="12" class="muted">No setups found.</td></tr>';
}
async function openDetail(id){
  showTab('setups'); $('detail').style.display='block'; $('d-body').innerHTML='<div class="muted">Loading...</div>';
  const s=await api('/api/setup?id='+encodeURIComponent(id)); if(s.error){$('d-body').innerHTML='<div class="muted">Not found</div>'; return;}
  $('d-title').textContent=`${s.symbol} ${s.direction} • ${s.strategy} • ${s.timeframe}`;
  const ind=s.indicators||{}, va=s.volume_analysis||{};
  $('d-body').innerHTML=`
    <div class="box"><div class="k">Entry</div><div class="v">${fmt(s.entry_price,4)}</div></div>
    <div class="box"><div class="k">Stop Loss</div><div class="v bad">${fmt(s.stop_loss,4)}</div></div>
    <div class="box"><div class="k">Targets</div><div class="v ok">TP1 ${fmt(s.target_1,4)} / TP2 ${fmt(s.target_2,4)}</div></div>
    <div class="box"><div class="k">R:R / Score</div><div class="v">${fmt(s.risk_reward,2)} • ${fmt(s.quality_score,1)} (${s.rank_label||''})</div></div>
    <div class="box"><div class="k">Status / Confidence</div><div class="v">${s.status||'—'} • ${s.confidence!=null?fmt(s.confidence*100,1)+'%':'N/A'}</div></div>
    <div class="box"><div class="k">Model</div><div class="v small">${s.model_version||'best trained specialists'} ${s.mtf_confirmed?'• MTF confirmed':''}</div></div>
    <div class="box" style="grid-column:span 3"><div class="k">Why this setup</div><div class="v small">${(s.explanation||[]).slice(0,5).join(' • ')||'—'}</div></div>
    <div class="box" style="grid-column:span 3"><div class="k">Invalidation / Risk</div><div class="v small">${(s.invalidation||[]).slice(0,2).join(' • ')||'—'} ${(s.conflicts&&s.conflicts.length)?' • Conflict: '+s.conflicts[0]:''}</div></div>
    <div class="box"><div class="k">RSI</div><div class="v">${fmt(ind.rsi,1)}</div></div>
    <div class="box"><div class="k">Trend</div><div class="v">${s.trend_confirmation||'—'}</div></div>
    <div class="box"><div class="k">Volume Ratio</div><div class="v">${fmt(va.volume_ratio,2)}x</div></div>`;
}
function debounceScan(){clearTimeout(scanTimer); scanTimer=setTimeout(loadScanner,350);}
async function loadScanner(){
  const q=$('q').value.trim(); const d=await api('/api/coin_scanner?q='+encodeURIComponent(q)+'&limit=60&market='+market);
  $('scan-meta').textContent=`${d.total_eligible||0} eligible • ${d.source||''}`;
  $('scan-body').innerHTML=(d.pairs||[]).map(p=>`<tr><td><strong>${p.symbol}</strong></td><td>${fmt(p.price,4)}</td><td class="${(p.change_pct_24h||0)>=0?'ok':'bad'}">${fmt(p.change_pct_24h,2)}%</td><td>${fmt(p.quote_volume_24h,0)}</td><td>${p.liquidity_tier||'—'}</td><td class="small">${p.strongest_setup? p.strongest_setup.direction+' '+p.strongest_setup.strategy+' ('+fmt(p.strongest_setup.quality_score,1)+')':'—'}</td></tr>`).join('')||'<tr><td colspan="6" class="muted">No pairs found.</td></tr>';
}
loadOverview(); loadChart();
setInterval(()=>{loadOverview(); if($('tab-overview').style.display!=='none') loadChart();}, 45000);
</script></body></html>"""
'''
p.write_text(''.join(lines[:start]) + new_html + '\n\n' + ''.join(lines[end:]), encoding='utf-8')
print('ok')
