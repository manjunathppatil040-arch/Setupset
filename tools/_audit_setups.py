import sqlite3, json
db=r'C:\Users\Manjunath\Desktop\hackers\database\cryptopilot.db'
conn=sqlite3.connect(db); conn.row_factory=sqlite3.Row
rows=conn.execute("SELECT setup_id,symbol,direction,strategy,timeframe,status,quality_score,source_bar,signal_generated_at,created_at,data_freshness FROM strategy_setups WHERE status NOT IN ('TARGET_3_HIT','STOP_LOSS_HIT','EXPIRED','INVALIDATED','CANCELLED') ORDER BY created_at DESC LIMIT 70").fetchall()
print('open rows',len(rows))
from collections import Counter
print('by symbol',Counter(r['symbol'] for r in rows).most_common(12))
print('by strategy',Counter(r['strategy'] for r in rows).most_common())
print('by freshness',Counter(r['data_freshness'] for r in rows).most_common())
keys=[(r['symbol'],r['direction'],r['strategy'],r['timeframe'],r['source_bar']) for r in rows]
print('exact duplicate keys',len(keys)-len(set(keys)))
for r in rows[:12]:
    print(r['symbol'],r['direction'],r['strategy'],r['timeframe'],r['quality_score'],r['data_freshness'],r['source_bar'],r['signal_generated_at'])
conn.close()
