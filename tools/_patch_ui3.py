from pathlib import Path
p=Path(r'C:\Users\Manjunath\Desktop\hackers\dashboard\app.py')
s=p.read_text(encoding='utf-8')

old_over = r'''async function loadOverview(){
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
}'''

new_over = r'''async function loadOverview(){
  try{
    const d=await api('/api/market_overview?market='+market);
    $('btc').textContent=d.btc_price!=null?fmt(d.btc_price,2):'—'; $('eth').textContent=d.eth_price!=null?fmt(d.eth_price,2):'—';
    $('nifty').textContent=(d.market==='indian'?fmt(d.p1,2):fmt((await api('/api/market_overview?market=indian')).p1,2));
    $('dir').textContent=d.overall_direction||'—'; $('dir').className='val '+(d.overall_direction==='BULLISH'?'ok':d.overall_direction==='BEARISH'?'bad':'');
    $('vol').textContent=d.market_volatility||'—';
    $('bbn').innerHTML=`<span class="ok">${d.bullish||0}</span> / <span class="bad">${d.bearish||0}</span> / <span class="muted">${d.neutral||0}</span>`;
    const st=d.feed_status||'—'; $('feed').textContent=st; $('feed').className='badge '+(st==='CONNECTED'?'ok':(String(st).includes('STALE')||st==='DEGRADED')?'warn':'bad');
    const lu=d.last_update? new Date(d.last_update).toLocaleTimeString():'—';
    $('updated').textContent='Last updated: '+lu;
    $('feed-health').textContent='Feed: '+st; $('feed-health').className='badge '+(st==='CONNECTED'?'ok':(String(st).includes('STALE')||st==='DEGRADED')?'warn':'bad');
    $('scan-status').textContent='Scanner: '+(d.scanning?'Running':'Idle')+' • Setups: '+(d.total_setups||0);
    const s=await api('/api/setups?sort=strongest&limit=12&market='+market);
    const rows=s.setups||[]; $('active-count').textContent=rows.filter(r=>['WAITING_FOR_ENTRY','ACTIVE','TRIGGERED','DETECTED'].includes(r.status)).length;
    $('strongest').textContent=rows[0]? `${rows[0].symbol} ${fmt(rows[0].quality_score,1)}`:'—';
    $('top-body').innerHTML=rows.map(r=>`<tr onclick="openDetail('${r.setup_id}')"><td><strong>${r.symbol}</strong></td><td>${pill(r.direction)}</td><td class="small">${r.strategy||''}</td><td>${fmt(r.entry_price,4)}</td><td>${fmt(r.risk_reward,2)}</td><td><strong>${fmt(r.quality_score,1)}</strong></td><td>${r.timeframe||''}</td><td><button class="btn" style="padding:4px 8px;font-size:.72rem">View</button></td></tr>`).join('')||'<tr><td colspan="8" class="muted">NO VALID SETUP — WAITING FOR CONFIRMATION.</td></tr>';
  }catch(e){ $('feed').textContent='DISCONNECTED'; $('feed').className='badge bad'; $('feed-health').textContent='Feed: ERROR'; $('feed-health').className='badge bad'; }
}'''

if old_over not in s:
    print('overview not found')
else:
    s=s.replace(old_over,new_over)

old_bottom = '''function loadAll(){ loadOverview(); loadChart(); loadSetups(); }
setInterval(()=>{ loadOverview(); if($('tab-overview').style.display!=='none') loadChart(); }, 45000);
</script></body></html>"""'''
new_bottom = '''let autoRefresh=true, refreshMs=45000, refreshTimer=null;
function applyTheme(t){ document.documentElement.setAttribute('data-theme',t); localStorage.setItem('cp_theme',t); $('theme-btn').textContent=t==='light'?'Dark Mode':'Light Mode'; }
function toggleTheme(){ applyTheme((localStorage.getItem('cp_theme')||'dark')==='dark'?'light':'dark'); }
function refreshNow(){ loadOverview(); loadChart(); loadSetups(); }
function setRefreshInterval(){ refreshMs=parseInt($('refresh-interval').value||'45000',10); localStorage.setItem('cp_refresh_ms',String(refreshMs)); if(autoRefresh) startAutoRefresh(); }
function startAutoRefresh(){ if(refreshTimer) clearInterval(refreshTimer); if(!autoRefresh) return; refreshTimer=setInterval(()=>{ loadOverview(); if($('tab-overview').style.display!=='none') loadChart(); }, refreshMs); }
function toggleAutoRefresh(){ autoRefresh=!autoRefresh; localStorage.setItem('cp_auto',autoRefresh?'1':'0'); $('auto-btn').textContent='Auto Refresh: '+(autoRefresh?'ON':'OFF'); $('auto-btn').classList.toggle('active',autoRefresh); startAutoRefresh(); }
function navTo(name){
  document.querySelectorAll('#main-nav .btn').forEach(b=>b.classList.toggle('active',b.dataset.nav===name));
  const showOverview=['overview','scanner','analytics','settings'].includes(name);
  $('tab-overview').style.display=showOverview?'block':'none';
  $('tab-setups').style.display=(name==='overview'||name==='scanner'||name==='analytics'||name==='settings')?'none':'block';
  $('tab-extra').style.display=(name==='scanner'||name==='analytics'||name==='settings')?'block':'none';
  ['scanner','analytics','settings'].forEach(x=>{ const el=$('extra-'+x); if(el) el.style.display=(name===x)?'block':'none'; });
  if(name==='live'){ $('f-status').value='ACTIVE'; $('f-sort').value='newest'; loadSetups(); }
  if(name==='strongest'){ $('f-status').value='ACTIVE'; $('f-sort').value='strongest'; loadSetups(); }
  if(name==='active'){ $('f-status').value='ACTIVE'; $('f-sort').value='strongest'; loadSetups(); }
  if(name==='completed'){ $('f-status').value='COMPLETED'; $('f-sort').value='newest'; loadSetups(); }
  if(name==='overview'){ loadChart(); loadOverview(); }
  if(name==='scanner'){ loadScannerPanel(); }
  if(name==='analytics'){ loadAnalyticsPanel(); }
  if(name==='settings'){ loadSettingsPanel(); }
}
async function loadScannerPanel(){ try{ const d=await api('/api/coin_scanner?market='+market+'&limit=50'); const rows=d.pairs||[]; $('scanner-body').innerHTML=rows.map(p=>`<tr><td><strong>${p.symbol}</strong></td><td>${fmt(p.price,4)}</td><td>${fmt(p.change_pct_24h,2)}%</td><td>${fmt(p.quote_volume_24h,0)}</td><td>${p.liquidity_tier||''}</td><td class="small">${p.strongest_setup? (p.strongest_setup.direction+' '+p.strongest_setup.strategy+' '+fmt(p.strongest_setup.quality_score,1)):'—'}</td></tr>`).join('')||'<tr><td colspan="6" class="muted">No pairs.</td></tr>'; $('scanner-meta').textContent=`Eligible: ${d.total_eligible||0} • Source: ${d.source||''} • Stale: ${d.stale?'yes':'no'}`; }catch(e){ $('scanner-body').innerHTML='<tr><td colspan="6" class="muted">Scanner unavailable.</td></tr>'; } }
async function loadAnalyticsPanel(){ try{ const d=await api('/api/performance'); $('analytics-box').innerHTML=`<div class="dgrid"><div class="box"><div class="k">Total setups</div><div class="v">${d.total||0}</div></div><div class="box"><div class="k">Active</div><div class="v">${d.active||0}</div></div><div class="box"><div class="k">Win rate</div><div class="v">${d.win_rate!=null?fmt(d.win_rate,1)+'%':'—'}</div></div><div class="box"><div class="k">Net P&L %</div><div class="v">${d.net_pnl_pct!=null?fmt(d.net_pnl_pct,2)+'%':'—'}</div></div></div><div class="note">Performance is based on verified stored records (PAPER/BACKTESTED separation where available). Active trades are not counted as wins.</div>`; }catch(e){ $('analytics-box').innerHTML='<div class="muted">Analytics unavailable.</div>'; } }
function loadSettingsPanel(){ $('settings-box').innerHTML=`<div class="dgrid"><div class="box"><div class="k">Auto Refresh</div><div class="v">${autoRefresh?'ON':'OFF'}</div></div><div class="box"><div class="k">Refresh Interval</div><div class="v">${Math.round(refreshMs/1000)}s</div></div><div class="box"><div class="k">Theme</div><div class="v">${localStorage.getItem('cp_theme')||'dark'}</div></div><div class="box"><div class="k">Data Mode</div><div class="v">Real market data only (no simulated values)</div></div></div><div class="note">Model training, raw datasets, and technical diagnostics are kept in backend/admin scope, not the main trading UI. API keys must remain in environment variables.</div>`; }
function loadAll(){ loadOverview(); loadChart(); loadSetups(); }
(function init(){ applyTheme(localStorage.getItem('cp_theme')||'dark'); const savedMs=parseInt(localStorage.getItem('cp_refresh_ms')||'45000',10); refreshMs=savedMs; $('refresh-interval').value=String(savedMs); autoRefresh=(localStorage.getItem('cp_auto')||'1')==='1'; $('auto-btn').textContent='Auto Refresh: '+(autoRefresh?'ON':'OFF'); $('auto-btn').classList.toggle('active',autoRefresh); initTf(); initSymbols(); loadAll(); startAutoRefresh(); })();
</script></body></html>"""'''
if old_bottom not in s:
    print('bottom not found')
else:
    s=s.replace(old_bottom,new_bottom)

p.write_text(s,encoding='utf-8')
print('ok' if 'bottom not found' not in [''] else 'ok')
