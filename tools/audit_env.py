import sqlite3, pathlib

ROOT = pathlib.Path("C:/Users/Manjunath/Desktop/hackers")
db = ROOT / "database" / "cryptopilot.db"

if db.exists():
    conn = sqlite3.connect(str(db))
    cur = conn.cursor()
    tables = cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    print("Tables:", [t[0] for t in tables])
    for t in tables:
        tname = t[0]
        try:
            rows = cur.execute(f"SELECT COUNT(*) FROM {tname}").fetchone()[0]
            print(f"  {tname}: {rows} rows")
        except Exception as e:
            print(f"  {tname}: ERROR - {e}")
    conn.close()
else:
    print("DB not found")

# Check models
models_dir = ROOT / "models" / "saved_models"
if models_dir.exists():
    print("Model pkl files:", [str(p.relative_to(ROOT)) for p in models_dir.rglob("*.pkl")])
    print("Model json files:", [str(p.relative_to(ROOT)) for p in models_dir.rglob("*.json")])

# Check data
data_dir = ROOT / "data"
if data_dir.exists():
    print("Data dirs:", [str(p.relative_to(ROOT)) for p in data_dir.iterdir() if p.is_dir()])

# Check reports
reports_dir = ROOT / "reports"
if reports_dir.exists():
    print("Reports:", [str(p.relative_to(ROOT)) for p in reports_dir.iterdir()])
else:
    print("Reports: (directory does not exist)")

# Check config
config_dir = ROOT / "config"
if config_dir.exists():
    print("Config files:", [str(p.relative_to(ROOT)) for p in config_dir.iterdir()])