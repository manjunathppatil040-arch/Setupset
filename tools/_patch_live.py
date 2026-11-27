from pathlib import Path
p = Path(r'C:\Users\Manjunath\Desktop\hackers\dashboard\app.py')
s = p.read_text(encoding='utf-8')
old = '''            # keep /api/live for chart compat
            if path == "/api/live":
                symbol = qs.get("symbol", ["BTCUSDT"])[0].upper()
                tf = qs.get("timeframe", ["5m"])[0]
                feed = binance_adapter.fetch_live_klines(symbol, tf, 200, "spot")
                return _json(self, feed)'''
new = '''            # keep /api/live for chart compat
            if path == "/api/live":
                symbol = qs.get("symbol", ["BTCUSDT"])[0].upper()
                tf = qs.get("timeframe", ["5m"])[0]
                market = qs.get("market", ["crypto"])[0].lower()
                if market == "indian":
                    try:
                        from src.data_collection.indian_adapter import IndianMarketAdapter
                        feed = IndianMarketAdapter().fetch_indian_klines(symbol, tf)
                    except Exception as e:
                        feed = {"candles": [], "error": str(e), "status": "ERROR"}
                else:
                    feed = binance_adapter.fetch_live_klines(symbol, tf, 200, "spot")
                return _json(self, feed)'''
assert old in s
p.write_text(s.replace(old, new), encoding='utf-8')
print('ok')
