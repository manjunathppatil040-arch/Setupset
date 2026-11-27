import sqlite3
db=r'C:\Users\Manjunath\Desktop\hackers\database\cryptopilot.db'
conn=sqlite3.connect(db)
tables=conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
for t in tables:
    n=conn.execute(f'SELECT COUNT(*) FROM [{t[0]}]').fetchone()[0]
    print(t[0],n)
conn.close()
