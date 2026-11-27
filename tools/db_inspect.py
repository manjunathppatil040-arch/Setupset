"""Small read-only inspection helper for the CryptoPilot SQLite stores."""
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for db in ["database/cryptopilot.db", "data/metadata/catalog.db"]:
    p = ROOT / db
    print("==", db, "exists" if p.exists() else "MISSING")
    if not p.exists():
        continue
    c = sqlite3.connect(str(p))
    for (n,) in c.execute("select name from sqlite_master where type='table'"):
        try:
            cnt = c.execute('select count(*) from "%s"' % n).fetchone()[0]
        except Exception as exc:  # pragma: no cover - inspection only
            cnt = "?%s" % exc
        cols = [r[1] for r in c.execute('PRAGMA table_info("%s")' % n)]
        print("  %-28s rows=%-6s cols=%s" % (n, cnt, ",".join(cols)))
    c.close()
