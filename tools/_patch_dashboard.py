from pathlib import Path
p=Path(r'C:\Users\Manjunath\Desktop\hackers\dashboard\app.py')
s=p.read_text(encoding='utf-8')
old='''async function loadSetups(){
  const sortVal = $('f-sort')?$('f-sort').value:'strongest';
  const qs=new URLSearchParams({sort:sortVal,limit:'100',market,direction:$('f-dir').value,status:$('f-status').value,timeframe:$('f-tf').value,symbol:$('f-sym').value,strategy:$('f-strat').value});
  const d=await api('/api/setups?'+qs); const rows=d.setups||[];
  $('setups-body').innerHTML=rows.map((s,i)=>{ const pnl=s.unrealized_pnl_pct; const pnlCls=pnl==null?'muted':(+pnl>=0?'ok':'bad'); const age=s.setup_age_minutes!=null?fmt(s.setup_age_minutes,0)+'m':'—';
    const upd=s.last_market_update_at? new Date(s.last_market_update_at).toLocaleTimeString():(s.last_updated?new Date(s.last_updated).toLocaleTimeString():'—');
    return `<tr onclick="openDetail('${s.setup_id}')"><td>${i+1}</td><td><strong>${s.symbol}</strong><div class="small muted">${s.exchange||''}</div></td><td>${pill(s.direction)}</td><td class="small">${s.strategy||''}</td><td>${fmt(s.current_market_price??s.last_market_price,4)}</td><td>${fmt(s.entry_price,4)}</td><td>${fmt(s.stop_loss,4)}</td><td>${fmt(s.target_1,4)}</td><td>${fmt(s.risk_reward,2)}</td><td><strong>${fmt(s.quality_score,1)}</strong></td><td>${s.timeframe||''}</td><td class="small">${s.status||''}</td><td class="${pnlCls}">${pnl==null?'—':fmt(pnl,2)+'%'}</td><td class="small muted">${age}</td><td class="small muted">${upd}</td><td><button class="btn" style="padding:4px 8px;font-size:.72rem">View</button></td></tr>`; }).join('')||'<tr><td colspan="16" class="muted">No setups found.</td></tr>';
}'''
new='''function setStatusFilter(v){ $('f-status').value=v; loadSetups(); }
async function loadSetups(){
  const sortVal = $('f-sort')?$('f-sort').value:'strongest';
  const qs=new URLSearchParams({sort:sortVal,limit:'100',market,direction:$('f-dir').value,status:$('f-status').value,timeframe:$('f-tf').value,symbol:$('f-sym').value,strategy:$('f-strat').value});
  const d=await api('/api/setups?'+qs); const rows=d.setups||[];
  const counts=d.status_counts||{}; const cur=$('f-status').value||'';
  const chips=[['','All', (counts.ACTIVE||0)+(counts.TP1||0)+(counts.TP2||0)+(counts.TP3||0)+(counts.SL_HIT||0)+(counts.EXPIRED_CANCELLED||0)],['ACTIVE','Active',counts.ACTIVE||0],['TP1','TP1 Hit',counts.TP1||0],['TP2','TP2 Hit',counts.TP2||0],['TP3','TP3 Hit',counts.TP3||0],['SL_HIT','SL Hit',counts.SL_HIT||0],['EXPIRED_CANCELLED','Expired/Cancelled',counts.EXPIRED_CANCELLED||0]];
  $('status-chips').innerHTML=chips.map(([v,l,c])=>`<button class="btn ${cur===v?'active':''}" onclick="setStatusFilter('${v}')">${l} <span class="muted">(${c})</span></button>`).join('');
  $('setups-body').innerHTML=rows.map((s,i)=>{ const pnl=s.unrealized_pnl_pct; const pnlCls=pnl==null?'muted':(+pnl>=0?'ok':'bad'); const age=s.setup_age_minutes!=null?fmt(s.setup_age_minutes,0)+'m':'—';
    const upd=s.last_market_update_at? new Date(s.last_market_update_at).toLocaleTimeString():(s.last_updated?new Date(s.last_updated).toLocaleTimeString():'—');
    return `<tr onclick="openDetail('${s.setup_id}')"><td>${i+1}</td><td><strong>${s.symbol}</strong><div class="small muted">${s.exchange||''}</div></td><td>${pill(s.direction)}</td><td class="small">${s.strategy||''}</td><td>${fmt(s.current_market_price??s.last_market_price,4)}</td><td>${fmt(s.entry_price,4)}</td><td>${fmt(s.stop_loss,4)}</td><td>${fmt(s.target_1,4)}</td><td>${fmt(s.risk_reward,2)}</td><td><strong>${fmt(s.quality_score,1)}</strong></td><td>${s.timeframe||''}</td><td class="small">${s.status||''}</td><td class="${pnlCls}">${pnl==null?'—':fmt(pnl,2)+'%'}</td><td class="small muted">${age}</td><td class="small muted">${upd}</td><td><button class="btn" style="padding:4px 8px;font-size:.72rem">View</button></td></tr>`; }).join('')||'<tr><td colspan="16" class="muted">NO VALID SETUPS CURRENTLY.</td></tr>';
}'''
if old not in s:
    print('not found')
else:
    p.write_text(s.replace(old,new), encoding='utf-8')
    print('ok')
