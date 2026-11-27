from pathlib import Path
p = Path(r'C:\Users\Manjunath\Desktop\hackers\dashboard\app.py')
s = p.read_text(encoding='utf-8')

def rep(old, new):
    global s
    assert old in s, 'NOT FOUND: ' + old[:120]
    s = s.replace(old, new, 1)

# cache state
rep('''_SCAN_WAKE = threading.Event()
''',
'''_SCAN_WAKE = threading.Event()
_OVERVIEW_TTL = 20  # seconds; overview is served from a bounded cache
_overview_cache: dict = {}
_overview_lock = threading.Lock()
''')

# reuse prices collected during scan
rep('''        last_err = None
        feed_states = []

        for pair in scan_list:''',
'''        last_err = None
        feed_states = []
        price_snapshot = {}
        volatility = "UNKNOWN"

        for pair in scan_list:''')

rep('''                    feed_states.append(normalize_feed(feed, "crypto").get("state"))
                    candles = [c for c in feed.get("candles", []) if c.get("is_closed", True)]''',
'''                    fh = normalize_feed(feed, "crypto")
                    feed_states.append(fh.get("state"))
                    if tf == "5m" and sym in ("BTCUSDT", "ETHUSDT") and feed.get("last_price") is not None:
                        price_snapshot[sym] = {
                            "price": feed.get("last_price"),
                            "provider": fh.get("provider"),
                            "source_timestamp_utc": fh.get("source_timestamp_utc"),
                            "data_age_seconds": fh.get("data_age_seconds"),
                            "feed_state": fh.get("state"),
                        }
                    candles = [c for c in feed.get("candles", []) if c.get("is_closed", True)]
                    if sym == "BTCUSDT" and tf == "5m" and len(candles) >= 60:
                        spread = sum((c["high"] - c["low"]) / c["close"] for c in candles[-60:]) / 60.0
                        volatility = "HIGH" if spread > 0.02 else "MEDIUM" if spread > 0.008 else "LOW"''')

rep('''                "feed_status": feed_state,
                "correlation_warnings": corr_warnings,''',
'''                "feed_status": feed_state,
                "prices": price_snapshot,
                "volatility": volatility,
                "correlation_warnings": corr_warnings,''')

# wrap overview with TTL cache
rep('''def api_market_overview(market="crypto"):
    """Market-scoped overview. Prices are NEVER copied across markets."""
    market = (market or "crypto").lower()''',
'''def api_market_overview(market="crypto"):
    """Cached, market-scoped overview. Prices are NEVER copied across markets."""
    market = (market or "crypto").lower()
    now = time.time()
    with _overview_lock:
        hit = _overview_cache.get(market)
        if hit and now - hit[0] < _OVERVIEW_TTL:
            return dict(hit[1])
    data = _build_market_overview(market)
    with _overview_lock:
        _overview_cache[market] = (now, data)
    return dict(data)


def _build_market_overview(market="crypto"):
    market = (market or "crypto").lower()''')

# crypto overview: reuse scanner snapshot, avoid extra network fetches
rep('''    # ---------------- crypto (24/7, never MARKET_CLOSED) -------------------
    try:
        btc = binance_adapter.fetch_live_klines("BTCUSDT", "5m", 3, "spot")
        eth = binance_adapter.fetch_live_klines("ETHUSDT", "5m", 3, "spot")
    except Exception as exc:
        btc = eth = {"error": str(exc), "candles": []}
    bi = instrument_health(btc, "crypto")
    ei = instrument_health(eth, "crypto")
    instruments = [bi, ei]''',
'''    # ---------------- crypto (24/7, never MARKET_CLOSED) -------------------
    # Reuse prices already gathered by the scanner (one network trip per coin),
    # fall back to a direct fetch only when the scan snapshot is missing.
    snap = cache.get("prices", {})
    missing = [s for s in ("BTCUSDT", "ETHUSDT") if s not in snap]
    if missing:
        try:
            for sym in missing:
                feed = binance_adapter.fetch_live_klines(sym, "5m", 3, "spot")
                h = normalize_feed(feed, "crypto")
                snap[sym] = {
                    "price": feed.get("last_price"),
                    "provider": h.get("provider"),
                    "source_timestamp_utc": h.get("source_timestamp_utc"),
                    "data_age_seconds": h.get("data_age_seconds"),
                    "feed_state": h.get("state"),
                }
        except Exception:
            pass
    bi = dict(snap.get("BTCUSDT") or {})
    ei = dict(snap.get("ETHUSDT") or {})
    bi.update({"symbol": "BTCUSDT", "provider": bi.get("provider") or "Binance Spot REST"})
    ei.update({"symbol": "ETHUSDT", "provider": ei.get("provider") or "Binance Spot REST"})
    bi.setdefault("feed_state", CONNECTING)
    ei.setdefault("feed_state", CONNECTING)
    instruments = [bi, ei]''')

# volatility block: skip if no fresh snapshot (avoids extra network call)
rep('''    vol = "UNKNOWN"
    try:
        from src.features import technical as ta
        import pandas as pd
        btc_candles = binance_adapter.fetch_live_klines("BTCUSDT", "1h", 60, "spot").get("candles", [])
        df = pd.DataFrame([c for c in btc_candles if c.get("is_closed", True)])
        if len(df) > 20:
            atr = ta.atr(df["high"].astype(float), df["low"].astype(float), df["close"].astype(float))
            atr_pct = float(atr.iloc[-1] / df["close"].astype(float).iloc[-1])
            vol = "HIGH" if atr_pct > 0.02 else "MEDIUM" if atr_pct > 0.008 else "LOW"
    except Exception:
        pass''',
'''    vol = cache.get("volatility", "UNKNOWN")''')

p.write_text(s, encoding='utf-8')
print('perf ok')
