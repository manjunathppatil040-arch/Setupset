from pathlib import Path
p = Path(r'C:\Users\Manjunath\Desktop\hackers\dashboard\app.py')
s = p.read_text(encoding='utf-8')

start = s.index('async function loadOverview(){')
end = s.index('function setStatusFilter(v)')
new = '''function feedClass(st){ st=String(st||'').toUpperCase(); if(st==='LIVE') return 'ok'; if(st==='DELAYED'||st==='MARKET_CLOSED') return 'warn'; if(st==='STALE'||st==='DISCONNECTED'||st==='ERROR') return 'bad'; return 'warn'; }
function setBanner(msg,kind){ const b=$('banner'); if(!msg){b.style.display='none';return;} b.style.display='block'; b.className='banner '+(kind||''); b.textContent=msg; }
async function loadOverview(){
  try{
    const d=await api('/api/market_overview?market='+market);
    const instruments=d.instruments||[];
    $('instrument-cards').innerHTML=instruments.map(i=>{
      const src=i.source_timestamp_utc? new Date(i.source_timestamp_utc).toLocaleTimeString():'—';
      const age=i.data_age_seconds!=null? ` • ${Math.round(i.data_age_seconds)}s age`:'';
      return `<div class="card"><div class="lbl">${i.symbol||i.instrument||'—'} <span class="small muted">${i.provider||''}</span></div><div class="val ${feedClass(i.feed_state)}">${fmt(i.price,4)}</div><div class="small muted">${i.feed_state||'—'}${age} • ${src}</div></div>`;
    }).join('') || '<div class="card muted">No market data for this instrument.</div>';
    $('dir').textContent=d.overall_direction||'—'; $('dir').className='val '+(d.overall_direction==='BULLISH'?'ok':d.overall_direction==='BEARISH'?'bad':'');
    $('vol').textContent=d.market_volatility||'—';
    $('bbn').innerHTML=`<span class="ok">${d.bullish||0}</span> / <span class="bad">${d.bearish||0}</span> / <span class="muted">${d.neutral||0}</span>`;
    const st=d.feed_state||d.feed_status||'CONNECTING';
    $('feed').textContent=st; $('feed').className='badge '+feedClass(st);
    const lu=d.last_update? new Date(d.last_update).toLocaleTimeString():'—';
    $('updated').textContent='Last update: '+lu+' • Market: '+(d.market_status||'—');
    $('feed-health').textContent='Feed: '+st+' • '+(d.provider||'—'); $('feed-health').className='badge '+feedClass(st);
    const sc=d.scanner||{};
    $('scan-status').textContent='Scanner: '+(sc.state||'UNKNOWN')+' • Evaluated: '+(sc.instruments_evaluated||0)+' • Next: '+(sc.next_scan_at?new Date(sc.next_scan_at).toLocaleTimeString():'—');
    if(!autoRefresh) setBanner('Auto Refresh is OFF — live updates are paused. Use Refresh Now for a manual update.','bad');
    else if(st==='DISCONNECTED'||st==='ERROR') setBanner('Data feed disconnected/error. Showing last received values only; no new signals until the feed recovers.','bad');
    else if(st==='STALE') setBanner('Market data is stale ('+(d.data_age_seconds!=null?Math.round(d.data_age_seconds)+'s':'unknown age')+'). Waiting for fresh candles.','warn');
    else if(st==='MARKET_CLOSED') setBanner('NSE session closed. Displaying last-session data, not a live opportunity.','warn');
    else setBanner('');
    const s=await api('/api/setups?sort=strongest&limit=12&market='+market);
    const rows=s.setups||[]; $('active-count').textContent=rows.filter(r=>['WAITING_FOR_ENTRY','ACTIVE','TRIGGERED','DETECTED','TARGET_1_HIT','TARGET_2_HIT'].includes(r.status)).length;
    $('strongest').textContent=rows[0]? `${rows[0].symbol} ${fmt(rows[0].quality_score,1)}`:'—';
    $('top-body').innerHTML=rows.map(r=>`<tr onclick="openDetail('${r.setup_id}')"><td><strong>${r.symbol}</strong></td><td>${pill(r.direction)}</td><td class="small">${r.strategy||''}</td><td>${fmt(r.entry_price,4)}</td><td>${fmt(r.risk_reward,2)}</td><td><strong>${fmt(r.quality_score,1)}</strong></td><td>${r.timeframe||''}</td><td><button class="btn" style="padding:4px 8px;font-size:.72rem">View</button></td></tr>`).join('')||'<tr><td colspan="8" class="muted">NO VALID SETUP — WAITING FOR CONFIRMATION.</td></tr>';
  }catch(e){ $('feed').textContent='DISCONNECTED'; $('feed').className='badge bad'; $('feed-health').textContent='Feed: ERROR'; $('feed-health').className='badge bad'; setBanner('Overview API request failed. Live data may be unavailable.','bad'); }
}
'''
s = s[:start] + new + s[end:]

# Auto refresh toggle -> banner immediately
old = '''function toggleAutoRefresh(){ autoRefresh=!autoRefresh; localStorage.setItem('cp_auto',autoRefresh?'1':'0'); $('auto-btn').textContent='Auto Refresh: '+(autoRefresh?'ON':'OFF'); $('auto-btn').classList.toggle('active',autoRefresh); startAutoRefresh(); }'''
new2 = '''function toggleAutoRefresh(){ autoRefresh=!autoRefresh; localStorage.setItem('cp_auto',autoRefresh?'1':'0'); $('auto-btn').textContent='Auto Refresh: '+(autoRefresh?'ON':'OFF'); $('auto-btn').classList.toggle('active',autoRefresh); startAutoRefresh(); if(autoRefresh) loadOverview(); else setBanner('Auto Refresh is OFF — live updates are paused. Use Refresh Now for a manual update.','bad'); }'''
assert old in s
s = s.replace(old, new2, 1)

# init: restore indicator prefs
old3 = '''(function init(){ applyTheme(localStorage.getItem('cp_theme')||'dark'); const savedMs=parseInt(localStorage.getItem('cp_refresh_ms')||'45000',10);'''
new3 = '''(function init(){ try{ const savedInd=JSON.parse(localStorage.getItem('cp_indicators')||'null'); if(savedInd) indicatorState={...indicatorState,...savedInd}; Object.keys(indicatorState).forEach(k=>{ if($('ind-'+k)) $('ind-'+k).checked=indicatorState[k]; }); }catch(e){}
 applyTheme(localStorage.getItem('cp_theme')||'dark'); const savedMs=parseInt(localStorage.getItem('cp_refresh_ms')||'45000',10);'''
assert old3 in s
s = s.replace(old3, new3, 1)

p.write_text(s, encoding='utf-8')
print('ui6 ok')
