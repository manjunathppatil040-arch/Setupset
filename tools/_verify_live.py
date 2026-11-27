import json, time, urllib.request

BASE = "http://127.0.0.1:8765"

def get(path):
    with urllib.request.urlopen(BASE + path, timeout=45) as r:
        return json.loads(r.read())

for attempt in range(5):
    try:
        get("/api/scan_status")
        break
    except Exception:
        time.sleep(2)

print("=== crypto overview ===")
c = get("/api/market_overview?market=crypto")
print("market:", c["market"], "feed_state:", c["feed_state"], "market_status:", c["market_status"])
print("instruments:", [(i["symbol"], i["price"], i["feed_state"], i["provider"]) for i in c["instruments"]])
print("btc/eth legacy:", c["btc_price"], c["eth_price"])
print("scanner:", c["scanner"])

print("=== indian overview ===")
i = get("/api/market_overview?market=indian")
print("market:", i["market"], "feed_state:", i["feed_state"], "market_status:", i["market_status"])
print("instruments:", [(x["symbol"], x["price"], x["feed_state"], x["provider"]) for x in i["instruments"]])
print("btc/eth legacy (must be None):", i["btc_price"], i["eth_price"])

print("=== scan status ===")
print(get("/api/scan_status"))

print("=== live chart crypto ===")
l = get("/api/live?symbol=BTCUSDT&timeframe=5m&market=crypto")
print("status:", l.get("status"), "data_status:", l.get("data_status"), "candles:", len(l.get("candles", [])), "exchange_ts:", l.get("exchange_timestamp_utc"))

print("=== live chart indian ===")
li = get("/api/live?symbol=NIFTY50&timeframe=5m&market=indian")
print("status:", li.get("status"), "data_status:", li.get("data_status"), "candles:", len(li.get("candles", [])), "source_ts:", li.get("source_timestamp_utc"))

print("=== setup filters ===")
s = get("/api/setups?market=crypto&status=ACTIVE&limit=5&min_quality=60")
print("count:", s["count"], "counts:", s["status_counts"])
s2 = get("/api/setups?market=crypto&min_quality=95&limit=5")
print("min_quality=95 count:", s2["count"])
