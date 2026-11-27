import sqlite3
db=r'C:\Users\Manjunath\Desktop\hackers\database\cryptopilot.db'
conn=sqlite3.connect(db); conn.row_factory=sqlite3.Row
rows=conn.execute("SELECT setup_id,symbol,status,realized_pnl_pct,created_at,exit_price,exit_time FROM strategy_setups WHERE created_at < '2026-11-26' ORDER BY created_at DESC LIMIT 20").fetchall()
print('yesterday_or_earlier',len(rows))
for r in rows[:10]: print(dict(r))
bad=conn.execute("SELECT setup_id,symbol,direction,status,entry_price,exit_price,realized_pnl_pct,created_at FROM strategy_setups WHERE status LIKE 'TARGET_%' AND realized_pnl_pct < 0").fetchall()
print('TP_hit_but_negative_pnl',len(bad))
for r in bad[:10]: print(dict(r))
bad2=conn.execute("SELECT setup_id,symbol,direction,status,entry_price,exit_price,realized_pnl_pct,created_at FROM strategy_setups WHERE status='STOP_LOSS_HIT' AND realized_pnl_pct > 0").fetchall()
print('SL_hit_but_positive_pnl',len(bad2))
for r in bad2[:10]: print(dict(r))
conn.close()
