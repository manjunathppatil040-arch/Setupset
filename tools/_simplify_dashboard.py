from pathlib import Path
root = Path(r'C:\Users\Manjunath\Desktop\hackers')
p = root / 'dashboard' / 'app.py'
text = p.read_text(encoding='utf-8')
lines = text.splitlines(keepends=True)
# replace HTML block lines 414-676 (1-indexed) -> 0-indexed 413:676
start = 413
end = 676  # exclusive of HTTP handler line index 676? we want to replace up to line before 677
# find actual indices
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
:root{--bg:#0b1220;--card:#121b2f;--line:#22314d;--text:#eaf2ff;--muted:#8ea3c0;--green:#22c55e;--red:#ef4444;--blue:#38bdf8;--amber:#f59e0b}
*{box-sizing:border-box;margin:0;padding:0;font-family:Segoe UI,system-ui,sans-serif}
body{background:var(--bg);color:var(--text);padding:14px;font-size:14px}
.wrap{max-width:1400px;margin:0 auto}
.top{display:flex;justify-content:space-between;gap:10px;align-items:center;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin-bottom:12px}
h1{font-size:1.25rem;color:#7dd3fc} .sub{color:var(--muted);font-size:.8rem}
.status{font-size:.75rem;padding:5px 10px;border-radius:999px;border:1px solid var(--line);background:#0f172a}
.ok{color:var(--green)} .bad{color:var(--red)} .warn{color:var(--amber)}
.row{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px;flex:1;min-width:140px}
.lbl{color:var(--muted);font-size:.72rem;text-transform:uppercase}.val{font-size:1.2rem;font-weight:700;margin-top:4px}
.btn{background:#1e293b;color:var(--text);border:1px solid var(--line);padding:8px 12px;border-radius:8px;cursor:pointer;font-weight:600}
.btn.active{background:#2563eb;border-color:#3b82f6}.btn:hover{filter:brightness(1.08)}
.panel{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px;margin-bottom:12px}
.panel h2{font-size:.95rem;color:#bae6fd;margin-bottom:10px}
.controls{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px}
select,input{background:#0f172a;color:var(--text);border:1px solid var(--line);padding:7px 9px;border-radius:8px}
table{width:100%;border-collapse:collapse;font-size:.82rem} th,td{padding:8px 6px;border-bottom:1px solid #1e2c44;text-align:left;white-space:nowrap}
th{color:var(--muted);font-size:.72rem;text-transform:uppercase} tr:hover td{background:#18243a}
.pill{padding:2px 8px;border-radius:999px;font-size:.7rem;font-weight:700}.long{background:rgba(34,197,94,.15);color:var(--green)} .short{background:rgba(239,68,68,.15);color:var(--red)}
.muted{color:var(--muted)} .small{font-size:.75rem}
#detail{display:none}.grid2{display:grid;grid-template-columns:1fr 1fr;gap:10px}@media(max-width:900px){.grid2{grid-template-columns:1fr}}
.box{background:#0f172a;border:1px solid var(--line);border-radius:8px;padding:10px}.k{color:var(--muted);font-size:.72rem}.v{margin-top:2px;white-space:pre-wrap}
#chart{height:280px;border:1px solid var(--line);border-radius:8px;margin-bottom:10px;display:none}
.hide{display:none}
</style>
</head>
<body><div class="wrap">
  <div class="top">
    <div><h1>CryptoPilot AI</h1><div class="sub">Simple Quant Terminal • Real Data • Paper Mode</div></div>
    <div style="text-align:right"><div id="feed" class="status warn">CONNECTING</div><div class="sub" id="updated">—</div></div>
  </div>

  <div class="row">
    <button class="btn active" id="m-crypto" onclick="setMarket('crypto')">Crypto</button>
    <button class="btn" id="m-indian" onclick="setMarket('indian')">Indian</button>
    <button class="btn active" id="p-overview" onclick="showPage('overview')">Overview</button>
    <button class="btn" id="p-setups" onclick="showPage('setups')">Setups</button>
    <button class="btn" id="p-scanner" onclick="showPage('scanner')">Scanner</button>
    <button class="btn" id="p-performance" onclick="showPage('performance')">Performance</button>
  </div>

  <div id="page-overview">
    <div class="row">
      <div class="card"><div class="lbl" id="p1lbl">BTC/USDT</div><div class="val" id="p1">—</div></div>
      <div class="card"><div class="lbl" id="p2lbl">ETH/USDT</div><div class="val" id="p2">—</div></div>
      <div class="card"><div class="lbl">Direction</div><div class="val" id="dir">—</div></div>
      <div class="card"><div class="lbl">Scanned</div><div class="val" id="scanned">—</div></div>
      <div class="card"><div class="lbl">Signals</div><div class="val small" id="bbn">—</div></div>
      <div class="card"><div class="lbl">Volatility</div><div class="val" id="vol">—</div></div>
    </div>
    <div class="panel"><h2>Top Setups</h2><div style="overflow:auto"><table><thead><tr><th>Pair</th><th>Dir</th><th>Strategy</th><th>Entry</th><th>SL</th><th>TP1</th><th>R:R</th><th>Score</th><th>Status</th></tr></thead><tbody id="top-body"><tr><td colspan="9" class="muted">Loading...</td></tr></tbody></table></div></div>
  </div>

  <div id="page-setups" class="hide">
    <div class="panel">
      <h2>Trading Setups</h2>
      <div class="controls">
        <select id="f-dir"><option value="">All Dir</option><option>LONG</option><option>SHORT</option></select>
        <select id="f-status"><option value="">All Status</option><option value="ACTIVE">Active</option><option value="COMPLETED">Completed</option></select>
        <input id="f-sym" placeholder="Symbol">
        <select id="f-tf"><option value="">All TF</option><option>5m</option><option>15m</option><option>1h</option><option>1d</option></select>
        <button class="btn" onclick="loadSetups()">Apply</button>
      </div>
      <div style="overflow:auto"><table><thead><tr><th>#</th><th>Pair</th><th>Dir</th><th>Strategy</th><th>Entry</th><th>SL</th><th>TP1</th><th>R:R</th><th>Score</th><th>TF</th><th>Age</th><th>Status</th><th></th></tr></thead>
      <tbody id="setups-body"><tr><td colspan="13" class="muted">Loading...</td></tr></tbody></table></div>
    </div>
    <div id="detail" class="panel">
      <h2 id="d-title">Setup Detail</h2>
      <div id="chart"></div>
      <div id="d-body" class="muted">Select a setup.</div>
    </div>
  </div>

  <div id="page-scanner" class="hide">
    <div class="panel">
      <h2>Coin Scanner</h2>
      <div class="controls"><input id="q" placeholder="Search symbol..." oninput="debounceScan()"><button class="btn" onclick="loadScanner()">Refresh</button><span id="scan-meta" class="muted small"></span></div>
      <div style="overflow:auto"><table><thead><tr><th>Symbol</th><th>Price</th><th>24h %</th><th>Volume</th><th>Liquidity</th><th>Best Setup</th><th>Watchlist</th></tr></thead>
      <tbody id="scan-body"><tr><td colspan="7" class="muted">Loading...</td></tr></tbody></table></div>
    </div>
  </div>

  <div id="page-performance" class="hide">
    <div class="panel">
      <h2>Performance (PAPER)</h2>
      <div class="muted small" style="margin-bottom:8px">Paper trading only. Backtested/live separated. No profit guarantee.</div>
      <div class="row" id="perf-cards"></div>
      <div style="overflow:auto"><table><thead><tr><th>Strategy</th><th>Samples</th><th>Win Rate</th><th>Profit Factor</th><th>Avg R</th></tr></thead><tbody id="perf-body"><tr><td colspan="5" class="muted">No data yet.</td></tr></tbody></table></div>
    </div>
  </div>
</div>
<script>
const $=id=>document.getElementById(id); let market='crypto', scanTimer=null;
function setMarket(m){market=m; $('m-crypto').classList.toggle('active',m==='crypto'); $('m-indian').classList.toggle('active',m==='indian');
  $('p1lbl').textContent=m==='crypto'?'BTC/USDT':'NIFTY 50'; $('p2lbl').textContent=m==='crypto'?'ETH/USDT':'BANKNIFTY'; loadOverview(); loadSetups(); loadScanner();}
function showPage(p){['overview','setups','scanner','performance'].forEach(x=>{$('page-'+x).classList.toggle('hide',x!==p); $('p-'+x).classList.toggle('active',x===p);});
  if(p==='setups') loadSetups(); if(p==='scanner') loadScanner(); if(p==='performance') loadPerformance();}
function fmt(n,d=2){if(n===null||n===undefined||Number.isNaN(+n)) return '—'; return (+n).toLocaleString(undefined,{maximumFractionDigits:d});}
function pill(d){d=(d||'').toUpperCase(); return `<span class="pill ${d==='LONG'?'long':'short'}">${d}</span>`;}
async function api(path,opts){const r=await fetch(path,opts); return r.json();}
async function loadOverview(){
  const d=await api('/api/market_overview?market='+market);
  $('p1').textContent = d.p1!=null? fmt(d.p1,2):'—'; $('p2').textContent = d.p2!=null? fmt(d.p2,2):'—';
  $('dir').textContent=d.overall_direction||'—'; $('dir').className='val '+(d.overall_direction==='BULLISH'?'ok':d.overall_direction==='BEARISH'?'bad':'');
  $('scanned').textContent=fmt(d.coins_scanned,0); $('bbn').innerHTML=`<span class="ok">${d.bullish||0}</span> / <span class="bad">${d.bearish||0}</span> / <span class="muted">${d.neutral||0}</span>`;
  $('vol').textContent=d.market_volatility||'—'; $('feed').textContent=d.feed_status||'—'; $('feed').className='status '+(d.feed_status==='CONNECTED'?'ok':d.feed_status==='DEGRADED'?'warn':'bad');
  $('updated').textContent=d.last_update? new Date(d.last_update).toLocaleTimeString():'—';
  const s=await api('/api/setups?sort=strongest&limit=8&market='+market);
  $('top-body').innerHTML=(s.setups||[]).map(r=>`<tr><td><strong>${r.symbol}</strong></td><td>${pill(r.direction)}</td><td>${r.strategy||''}</td><td>${fmt(r.entry_price,4)}</td><td>${fmt(r.stop_loss,4)}</td><td>${fmt(r.target_1,4)}</td><td>${fmt(r.risk_reward,2)}</td><td>${fmt(r.quality_score,1)}</td><td class="small">${r.status||''}</td></tr>`).join('')||'<tr><td colspan="9" class="muted">No setups yet.</td></tr>';
}
async function loadSetups(){
  const qs=new URLSearchParams({sort:'strongest',limit:'50',direction:$('f-dir').value,status:$('f-status').value,symbol:$('f-sym').value,timeframe:$('f-tf').value,market});
  const d=await api('/api/setups?'+qs); const rows=d.setups||[];
  $('setups-body').innerHTML=rows.map((s,i)=>`<tr><td>${i+1}</td><td><strong>${s.symbol}</strong></td><td>${pill(s.direction)}</td><td>${s.strategy||''}</td><td>${fmt(s.entry_price,4)}</td><td>${fmt(s.stop_loss,4)}</td><td>${fmt(s.target_1,4)}</td><td>${fmt(s.risk_reward,2)}</td><td><strong>${fmt(s.quality_score,1)}</strong></td><td>${s.timeframe||''}</td><td class="small muted">${s.setup_age_minutes!=null?fmt(s.setup_age_minutes,0)+'m':'—'}</td><td class="small">${s.status||''}</td><td><button class="btn" style="padding:4px 8px;font-size:.72rem" onclick="openDetail('${s.setup_id}')">View</button></td></tr>`).join('')||'<tr><td colspan="13" class="muted">No setups found.</td></tr>';
}
async function openDetail(id){
  $('detail').style.display='block'; $('d-body').innerHTML='Loading...'; $('chart').style.display='none';
  const s=await api('/api/setup?id='+encodeURIComponent(id)); if(s.error){$('d-body').textContent='Not found'; return;}
  $('d-title').textContent=`${s.symbol} ${s.direction} • ${s.strategy} • ${s.timeframe}`;
  // chart
  const chartEl=$('chart'); chartEl.innerHTML='';
  try{ if(window.LightweightCharts && (s.chart_candles||[]).length){ chartEl.style.display='block';
    const chart=LightweightCharts.createChart(chartEl,{height:280,layout:{background:{color:'#0f172a'},textColor:'#8ea3c0'},grid:{vertLines:{color:'#1e2c44'},horzLines:{color:'#1e2c44'}},timeScale:{timeVisible:true}});
    const series=chart.addCandlestickSeries({upColor:'#22c55e',downColor:'#ef4444',borderVisible:false,wickUpColor:'#22c55e',wickDownColor:'#ef4444'});
    series.setData((s.chart_candles||[]).map(c=>({time:Math.floor(new Date(c.timestamp).getTime()/1000),open:+c.open,high:+c.high,low:+c.low,close:+c.close})).filter(c=>Number.isFinite(c.time)));
    [{p:s.entry_price,c:'#38bdf8',t:'Entry'},{p:s.stop_loss,c:'#ef4444',t:'SL'},{p:s.target_1,c:'#22c55e',t:'TP1'}].forEach(l=>{if(Number.isFinite(+l.p)) series.createPriceLine({price:+l.p,color:l.c,lineWidth:1,lineStyle:2,axisLabelVisible:true,title:l.t});});
    chart.timeScale().fitContent();
  }}catch(e){}
  const ind=s.indicators||{}, va=s.volume_analysis||{};
  $('d-body').innerHTML=`<div class="grid2">
    <div class="box"><div class="k">Entry / SL / TP1</div><div class="v">${fmt(s.entry_price,4)} / <span class="bad">${fmt(s.stop_loss,4)}</span> / <span class="ok">${fmt(s.target_1,4)}</span></div></div>
    <div class="box"><div class="k">R:R / Score / Status</div><div class="v">${fmt(s.risk_reward,2)} • ${fmt(s.quality_score,1)} • ${s.status}</div></div>
    <div class="box"><div class="k">Why</div><div class="v small">${(s.explanation||[]).slice(0,4).join(' • ')||'—'}</div></div>
    <div class="box"><div class="k">Invalidation / Risk</div><div class="v small">${((s.invalidation||[])[0]||'—')} ${(s.conflicts&&s.conflicts.length)?' | Conflicts: '+s.conflicts[0]:''}</div></div>
    <div class="box"><div class="k">Indicators</div><div class="v small">RSI ${fmt(ind.rsi,1)} • EMA9 ${fmt(ind.ema9,2)} • EMA21 ${fmt(ind.ema21,2)} • EMA50 ${fmt(ind.ema50,2)}</div></div>
    <div class="box"><div class="k">Volume / Trend</div><div class="v small">Vol x${fmt(va.volume_ratio,2)} • Trend ${s.trend_confirmation||'—'} • MTF ${s.mtf_confirmed?'Yes':'No'}</div></div>
  </div><div class="muted small" style="margin-top:8px">Paper mode only. No profit guarantee.</div>`;
}
function debounceScan(){clearTimeout(scanTimer); scanTimer=setTimeout(loadScanner,300);}
async function loadScanner(){
  const q=$('q').value.trim(); const d=await api('/api/coin_scanner?q='+encodeURIComponent(q)+'&limit=50&market='+market);
  $('scan-meta').textContent=`${d.total_eligible||0} eligible`; 
  $('scan-body').innerHTML=(d.pairs||[]).map(p=>`<tr><td><strong>${p.symbol}</strong></td><td>${fmt(p.price,4)}</td><td class="${(p.change_pct_24h||0)>=0?'ok':'bad'}">${fmt(p.change_pct_24h,2)}%</td><td>${fmt(p.quote_volume_24h,0)}</td><td>${p.liquidity_tier||'—'}</td><td class="small">${p.strongest_setup? p.strongest_setup.direction+' '+p.strongest_setup.strategy+' ('+fmt(p.strongest_setup.quality_score,1)+')':'—'}</td><td><button class="btn" style="padding:4px 8px;font-size:.72rem" onclick="toggleWatch('${p.symbol}',${p.watchlist_enabled?'false':'true'})">${p.watchlist_enabled?'Off':'On'}</button></td></tr>`).join('')||'<tr><td colspan="7" class="muted">No pairs.</td></tr>';
}
async function toggleWatch(symbol,enabled){ await api('/api/watchlist/toggle',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({symbol,enabled})}); loadScanner(); }
async function loadPerformance(){
  const d=await api('/api/performance?market='+market); const p=d.paper||{};
  $('perf-cards').innerHTML=[['Detected',p.total_detected_setups],['Triggered',p.total_triggered_setups],['Win Rate',p.win_rate!=null?fmt(p.win_rate*100,1)+'%':'—'],['Profit Factor',fmt(p.profit_factor,2)],['Avg R',fmt(p.avg_realized_r,3)]].map(([k,v])=>`<div class="card"><div class="lbl">${k}</div><div class="val" style="font-size:1.05rem">${v??'—'}</div></div>`).join('');
  $('perf-body').innerHTML=Object.entries(p.by_strategy||{}).map(([k,v])=>`<tr><td>${k}</td><td>${v.samples||0}</td><td>${fmt((v.win_rate||0)*100,1)}%</td><td>${fmt(v.profit_factor,2)}</td><td>${fmt(v.avg_realized_r,3)}</td></tr>`).join('')||'<tr><td colspan="5" class="muted">No data yet.</td></tr>';
}
loadOverview();
setInterval(loadOverview,30000);
</script></body></html>"""
'''
p.write_text(''.join(lines[:start]) + new_html + '\n\n' + ''.join(lines[end:]), encoding='utf-8')
print('ok')
