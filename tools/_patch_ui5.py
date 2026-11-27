from pathlib import Path
p = Path(r'C:\Users\Manjunath\Desktop\hackers\dashboard\app.py')
s = p.read_text(encoding='utf-8')

def rep(old, new):
    global s
    assert old in s, 'NOT FOUND: ' + old[:120]
    s = s.replace(old, new, 1)

# ---- CSS: banner -----------------------------------------------------------
rep('''.nav{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}
</style>''',
'''.nav{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}
.banner{padding:9px 12px;border-radius:10px;font-size:.8rem;margin-bottom:10px;border:1px solid var(--line);background:var(--panel)}
.banner.warn{border-color:var(--amber);color:var(--amber)}
.banner.bad{border-color:var(--red);color:var(--red)}
.banner.ok{border-color:var(--green);color:var(--green)}
.toggles{display:flex;gap:10px;flex-wrap:wrap;font-size:.75rem;color:var(--muted)}
</style>''')

# ---- HTML: instrument cards become dynamic --------------------------------
rep('''  <div class="cards">
    <div class="card"><div class="lbl">BTC / USDT</div><div class="val" id="btc">—</div></div>
    <div class="card"><div class="lbl">ETH / USDT</div><div class="val" id="eth">—</div></div>
    <div class="card"><div class="lbl">NIFTY 50</div><div class="val" id="nifty">—</div></div>
    <div class="card"><div class="lbl">Direction</div><div class="val" id="dir">—</div></div>
    <div class="card"><div class="lbl">Volatility</div><div class="val" id="vol">—</div></div>
    <div class="card"><div class="lbl">Bull / Bear</div><div class="val small" id="bbn">—</div></div>
    <div class="card"><div class="lbl">Active Setups</div><div class="val" id="active-count">—</div></div>
    <div class="card"><div class="lbl">Strongest</div><div class="val small" id="strongest">—</div></div>
  </div>''',
'''  <div id="banner" class="banner" style="display:none"></div>
  <div class="cards" id="instrument-cards"></div>
  <div class="cards">
    <div class="card"><div class="lbl">Direction</div><div class="val" id="dir">—</div></div>
    <div class="card"><div class="lbl">Volatility</div><div class="val" id="vol">—</div></div>
    <div class="card"><div class="lbl">Bull / Bear</div><div class="val small" id="bbn">—</div></div>
    <div class="card"><div class="lbl">Active Setups</div><div class="val" id="active-count">—</div></div>
    <div class="card"><div class="lbl">Strongest</div><div class="val small" id="strongest">—</div></div>
  </div>''')

# ---- HTML: indicator toggles -----------------------------------------------
rep('''        <h2><span>Professional Chart</span><span class="small muted" id="chart-info">—</span></h2>
        <div class="chart-box">''',
'''        <h2><span>Professional Chart</span><span class="small muted" id="chart-info">—</span></h2>
        <div class="toggles" style="margin-bottom:8px">
          <label><input type="checkbox" id="ind-ema" checked onchange="toggleIndicator('ema')"> EMA</label>
          <label><input type="checkbox" id="ind-vwap" checked onchange="toggleIndicator('vwap')"> VWAP</label>
          <label><input type="checkbox" id="ind-rsi" checked onchange="toggleIndicator('rsi')"> RSI</label>
          <label><input type="checkbox" id="ind-macd" checked onchange="toggleIndicator('macd')"> MACD</label>
          <label><input type="checkbox" id="ind-sr" checked onchange="toggleIndicator('sr')"> S/R</label>
        </div>
        <div class="chart-box">''')

# ---- JS globals: chart price-line handles ---------------------------------
rep('''let dChart=null,dCandle=null,dLines=[];
let lastCandles=[];''',
'''let dChart=null,dCandle=null,dLines=[];
let lastCandles=[], srLines=[], priceLine=null, chartMeta=null;
let indicatorState={ema:true,vwap:true,rsi:true,macd:true,sr:true};''')

# ---- JS: setMarket invalidates incompatible state -------------------------
rep('''function setMarket(m){ market=m; symbol=m==='crypto'?'BTCUSDT':'NIFTY50'; $('m-crypto').classList.toggle('active',m==='crypto'); $('m-indian').classList.toggle('active',m==='indian'); initSymbols(); loadAll(); }''',
'''function setMarket(m){ market=m; symbol=m==='crypto'?'BTCUSDT':'NIFTY50'; $('m-crypto').classList.toggle('active',m==='crypto'); $('m-indian').classList.toggle('active',m==='indian'); initSymbols(); $('instrument-cards').innerHTML=''; clearChartLines(); lastCandles=[]; loadAll(); }''')

# ---- JS: theme also restyles charts ----------------------------------------
rep('''function applyTheme(t){ document.documentElement.setAttribute('data-theme',t); localStorage.setItem('cp_theme',t); $('theme-btn').textContent=t==='light'?'Dark Mode':'Light Mode'; }''',
'''function applyTheme(t){ document.documentElement.setAttribute('data-theme',t); localStorage.setItem('cp_theme',t); $('theme-btn').textContent=t==='light'?'Dark Mode':'Light Mode'; applyChartTheme(); }
function applyChartTheme(){ if(!chart) return; const dark=(localStorage.getItem('cp_theme')||'dark')!=='light'; const bg=dark?'#0f172a':'#ffffff', grid=dark?'#1d2b42':'#e2e8f0', text=dark?'#90a4c2':'#475569'; const opts={layout:{background:{color:bg},textColor:text},grid:{vertLines:{color:grid},horzLines:{color:grid}}}; chart.applyOptions(opts); rsiChart.applyOptions(opts); macdChart.applyOptions(opts); }
function toggleIndicator(k){ indicatorState[k]=$('ind-'+k).checked; localStorage.setItem('cp_indicators',JSON.stringify(indicatorState)); applyIndicatorVisibility(); }
function applyIndicatorVisibility(){ if(!chart) return; try{ ema9.applyOptions({visible:indicatorState.ema}); ema20.applyOptions({visible:indicatorState.ema}); ema50.applyOptions({visible:indicatorState.ema}); ema200.applyOptions({visible:indicatorState.ema}); vwap.applyOptions({visible:indicatorState.vwap}); rsiChart.applyOptions({visible:indicatorState.rsi}); macdChart.applyOptions({visible:indicatorState.macd}); }catch(e){} $('rsi-chart').style.display=indicatorState.rsi?'block':'none'; $('macd-chart').style.display=indicatorState.macd?'block':'none'; if(!indicatorState.sr) clearSRLines(); }
function clearSRLines(){ if(!candle) return; srLines.forEach(l=>{try{candle.removePriceLine(l)}catch(e){}}); srLines=[]; }
function clearChartLines(){ clearSRLines(); if(candle&&priceLine){try{candle.removePriceLine(priceLine)}catch(e){}} priceLine=null; }''')

# ---- JS: S/R lines no longer accumulate ----------------------------------
rep('''  // S/R lines
  try{ candle.createPriceLine({price:Math.max(...uniq.slice(-60).map(c=>c.high)),color:'#ef444480',lineWidth:1,lineStyle:2,title:'R'}); candle.createPriceLine({price:Math.min(...uniq.slice(-60).map(c=>c.low)),color:'#22c55e80',lineWidth:1,lineStyle:2,title:'S'});}catch(e){}
  chart.timeScale().fitContent(); $('legend').innerHTML=`${symbol} ${tf} • Real OHLCV • ${uniq.length} candles`;''',
'''  // S/R + current price lines: remove old handles first to prevent repeated labels
  clearChartLines();
  try{
    if(indicatorState.sr){
      srLines.push(candle.createPriceLine({price:Math.max(...uniq.slice(-60).map(c=>c.high)),color:'#ef444480',lineWidth:1,lineStyle:2,title:'R'}));
      srLines.push(candle.createPriceLine({price:Math.min(...uniq.slice(-60).map(c=>c.low)),color:'#22c55e80',lineWidth:1,lineStyle:2,title:'S'}));
    }
    priceLine=candle.createPriceLine({price:uniq[uniq.length-1].close,color:'#38bdf8',lineWidth:1,lineStyle:3,title:'Last'});
  }catch(e){}
  applyIndicatorVisibility();
  chart.timeScale().fitContent();
  const src=d.source_timestamp_utc||d.exchange_timestamp_utc||uniq[uniq.length-1].timestamp;
  chartMeta={symbol,market,timeframe:tf,source:src,feed:d.status||d.data_status||'—',provider:d.provider||'—'};
  $('chart-info').textContent=`${symbol} • ${tf} • ${d.provider||'exchange'} • ${src?new Date(src).toLocaleTimeString():'—'}`;
  $('legend').innerHTML=`${symbol} ${tf} • Real OHLCV • ${uniq.length} candles`;''')

p.write_text(s, encoding='utf-8')
print('ui5 ok')
