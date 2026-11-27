import os, sys, sqlite3, tempfile
from pathlib import Path
sys.path.insert(0, r'C:\Users\Manjunath\Desktop\hackers')
os.chdir(r'C:\Users\Manjunath\Desktop\hackers')

from src.prediction.lifecycle_monitor import SetupLifecycleMonitor, WAITING_FOR_ENTRY, ACTIVE, STOP_LOSS_HIT, TARGET_1_HIT

tmp = Path(tempfile.mkdtemp()) / "t.db"
m = SetupLifecycleMonitor(db_path=tmp)

# LONG SL
s = m.register({"symbol":"BTCUSDT","exchange":"Binance","market_type":"spot","timeframe":"5m","direction":"LONG","strategy":"TEST","entry_price":100.0,"stop_loss":95.0,"target_1":110.0,"target_2":115.0,"target_3":120.0,"risk_reward":2.0,"atr":1.0,"quality_score":80.0,"source_bar":"2026-01-01T00:00:00Z","candle_close_time":"2026-01-01T00:00:00Z","signal_generated_at":"2026-01-01T00:00:01Z","status":"WAITING_FOR_ENTRY"})
assert s and s["status"] == "WAITING_FOR_ENTRY"
# entry
st = m.update(s["setup_id"], 101, 99, 100.5)
print("after entry", st)
# SL hit
st = m.update(s["setup_id"], 99, 94.0, 94.5)
print("after sl", st)
row = m.get_history(10)[0]
print("status", row["status"], "exit", row["exit_price"], row["exit_time"], "pnl", row["realized_pnl_pct"])
assert row["status"] == "STOP_LOSS_HIT"
assert row["exit_price"] == 95.0
assert row["realized_pnl_pct"] is not None

# SHORT SL
s2 = m.register({"symbol":"ETHUSDT","exchange":"Binance","market_type":"spot","timeframe":"5m","direction":"SHORT","strategy":"TEST","entry_price":100.0,"stop_loss":105.0,"target_1":90.0,"target_2":85.0,"target_3":80.0,"risk_reward":2.0,"atr":1.0,"quality_score":80.0,"source_bar":"2026-01-01T00:05:00Z","candle_close_time":"2026-01-01T00:05:00Z","signal_generated_at":"2026-01-01T00:05:01Z","status":"WAITING_FOR_ENTRY"})
m.update(s2["setup_id"], 101, 99, 100)
st = m.update(s2["setup_id"], 106, 100, 105.5)
row2 = [r for r in m.get_history(10) if r["setup_id"]==s2["setup_id"]][0]
print("short status", row2["status"], "exit", row2["exit_price"], "pnl", row2["realized_pnl_pct"])
assert row2["status"] == "STOP_LOSS_HIT"
assert row2["exit_price"] == 105.0

# duplicate prevention
s3 = m.register({"symbol":"BTCUSDT","exchange":"Binance","market_type":"spot","timeframe":"5m","direction":"LONG","strategy":"TEST","entry_price":100.0,"stop_loss":95.0,"target_1":110.0,"target_2":115.0,"target_3":120.0,"risk_reward":2.0,"atr":1.0,"quality_score":80.0,"source_bar":"2026-01-01T00:10:00Z"})
s3dup = m.register({"symbol":"BTCUSDT","exchange":"Binance","market_type":"spot","timeframe":"5m","direction":"LONG","strategy":"TEST","entry_price":100.0,"stop_loss":95.0,"target_1":110.0,"target_2":115.0,"target_3":120.0,"risk_reward":2.0,"atr":1.0,"quality_score":80.0,"source_bar":"2026-01-01T00:10:00Z"})
print("dup", s3 is not None, s3dup is None)
assert s3dup is None

# different strategy same coin allowed
s4 = m.register({"symbol":"BTCUSDT","exchange":"Binance","market_type":"spot","timeframe":"5m","direction":"LONG","strategy":"OTHER","entry_price":100.0,"stop_loss":95.0,"target_1":110.0,"target_2":115.0,"target_3":120.0,"risk_reward":2.0,"atr":1.0,"quality_score":80.0,"source_bar":"2026-01-01T00:10:00Z"})
print("diff strategy allowed", s4 is not None)
assert s4 is not None

print("OK")
