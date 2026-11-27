from pathlib import Path
p = Path(r'C:\Users\Manjunath\Desktop\hackers\dashboard\app.py')
s = p.read_text(encoding='utf-8')

def rep(old, new):
    global s
    assert old in s, 'NOT FOUND: ' + old[:100]
    s = s.replace(old, new, 1)

# 1) scan entry / state
rep('''def _scan_once():
    with _scan_lock:
        if _scan_cache["scanning"]:
            return
        _scan_cache["scanning"] = True
    try:
        disc = discover_pairs("spot", adapter=binance_adapter)''',
'''def _scan_once():
    if not _SCAN_ENABLED:
        with _scan_lock:
            _scan_cache["scanner_state"] = "DISABLED"
            _scan_cache["scanning"] = False
        return
    with _scan_lock:
        if _scan_cache["scanning"]:
            return
        _scan_cache["scanning"] = True
        _scan_cache["scan_requested"] = False
        _scan_cache["scanner_state"] = "RUNNING"
    started = time.time()
    try:
        disc = discover_pairs("spot", adapter=binance_adapter)''')

# 2) waiting-for-data state + feed state collection
rep('''        if not scan_list:
            scan_list = eligible[:_MAX_SCAN_COINS]
        regimes = {"BULLISH": 0, "BEARISH": 0, "NEUTRAL": 0}
        all_setups = []
        all_watch = []
        scanned = 0
        feed_ok = True
        last_err = None
''',
'''        if not scan_list:
            scan_list = eligible[:_MAX_SCAN_COINS]
        if not scan_list:
            with _scan_lock:
                _scan_cache["scanner_state"] = "WAITING_FOR_DATA"
        regimes = {"BULLISH": 0, "BEARISH": 0, "NEUTRAL": 0}
        all_setups = []
        all_watch = []
        scanned = 0
        feed_ok = True
        last_err = None
        feed_states = []
''')

rep('''                    feed = binance_adapter.fetch_live_klines(sym, tf, 250, "spot")
                    candles = [c for c in feed.get("candles", []) if c.get("is_closed", True)]''',
'''                    feed = binance_adapter.fetch_live_klines(sym, tf, 250, "spot")
                    feed_states.append(normalize_feed(feed, "crypto").get("state"))
                    candles = [c for c in feed.get("candles", []) if c.get("is_closed", True)]''')

# 3) cache update with truthful scanner state
rep('''        with _scan_lock:
            _scan_cache.update({
                "setups": all_setups[:100],
                "watchlist": all_watch[:60],
                "scanned": scanned,
                "eligible": len(eligible),
                "bullish": regimes["BULLISH"],
                "bearish": regimes["BEARISH"],
                "neutral": regimes["NEUTRAL"],
                "last_scan_at": datetime.now(timezone.utc).isoformat(),
                "last_error": last_err,
                "scanning": False,
                "feed_status": "CONNECTED" if feed_ok else "DEGRADED",
                "correlation_warnings": corr_warnings,
                "source": disc.get("source", "unknown"),
            })
    except Exception as e:
        with _scan_lock:
            _scan_cache["scanning"] = False
            _scan_cache["last_error"] = str(e)
            _scan_cache["feed_status"] = "ERROR"''',
'''        feed_state = _worst_state(feed_states) if feed_states else (LIVE if feed_ok else DELAYED)
        with _scan_lock:
            next_at = datetime.fromtimestamp(time.time() + _SCAN_INTERVAL, tz=timezone.utc).isoformat()
            _scan_cache.update({
                "setups": all_setups[:100],
                "watchlist": all_watch[:60],
                "scanned": scanned,
                "eligible": len(eligible),
                "bullish": regimes["BULLISH"],
                "bearish": regimes["BEARISH"],
                "neutral": regimes["NEUTRAL"],
                "last_scan_at": datetime.now(timezone.utc).isoformat(),
                "next_scan_at": next_at,
                "last_error": last_err,
                "scanning": False,
                "scanner_state": "WAITING_FOR_DATA" if not scan_list else "RUNNING",
                "instruments_evaluated": scanned,
                "scan_duration_seconds": round(time.time() - started, 2),
                "feed_status": feed_state,
                "correlation_warnings": corr_warnings,
                "source": disc.get("source", "unknown"),
            })
    except Exception as e:
        with _scan_lock:
            _scan_cache["scanning"] = False
            _scan_cache["scanner_state"] = "ERROR"
            _scan_cache["last_error"] = str(e)
            _scan_cache["feed_status"] = ERROR
            _scan_cache["next_scan_at"] = datetime.fromtimestamp(
                time.time() + _SCAN_INTERVAL, tz=timezone.utc).isoformat()''')

# 4) single controlled loop
rep('''def _scan_loop():
    while True:
        try:
            _scan_once()
        except Exception:
            pass
        time.sleep(_SCAN_INTERVAL)


_scan_thread = threading.Thread(target=_scan_loop, daemon=True, name="cryptopilot-scan")
_scan_thread.start()
threading.Thread(target=_scan_once, daemon=True).start()''',
'''def _scan_loop():
    # Exactly one controlled scanner loop. Scan-now wakes this loop instead of
    # spawning extra threads, so work can never overlap.
    while True:
        try:
            _scan_once()
        except Exception:
            pass
        _SCAN_WAKE.wait(_SCAN_INTERVAL)
        _SCAN_WAKE.clear()


_scan_thread = threading.Thread(target=_scan_loop, daemon=True, name="cryptopilot-scan")
_scan_thread.start()''')

# 5) price lookup with normalized feed health
rep('''def _price_lookup(symbol: str, market_type: str = "spot", exchange: str = ""):
    try:
        if "indian" in str(market_type).lower() or exchange.upper() in ("NSE","BSE"):
            from src.data_collection.indian_adapter import IndianMarketAdapter
            r = IndianMarketAdapter().fetch_indian_klines(symbol, "5m")
            c = (r.get("candles") or [{}])[-1]
            return {"price": r.get("last_price") or c.get("close"), "high": c.get("high"), "low": c.get("low"), "timestamp": c.get("timestamp"), "data_freshness": r.get("data_status","UNKNOWN")}
        r = binance_adapter.fetch_live_klines(symbol, "1m", 2, "spot")
        c = (r.get("candles") or [{}])[-1]
        return {"price": r.get("last_price") or c.get("close"), "high": c.get("high"), "low": c.get("low"), "timestamp": c.get("timestamp"), "data_freshness": "LIVE" if r.get("status")=="LIVE" else r.get("status","UNKNOWN")}
    except Exception:
        return None''',
'''def _price_lookup(symbol: str, market_type: str = "spot", exchange: str = ""):
    """Live price with verified feed state and EXCHANGE timestamp."""
    try:
        is_indian = ("indian" in str(market_type).lower() or exchange.upper() in ("NSE", "BSE"))
        if is_indian:
            from src.data_collection.indian_adapter import IndianMarketAdapter
            r = IndianMarketAdapter().fetch_indian_klines(symbol, "5m")
            market = "indian"
        else:
            r = binance_adapter.fetch_live_klines(symbol, "1m", 3, "spot")
            market = "crypto"
        if not r:
            return None
        health = normalize_feed(r, market)
        c = (r.get("candles") or [{}])[-1]
        price = r.get("last_price") or c.get("close")
        if price is None:
            return None
        return {
            "price": float(price),
            "high": float(c.get("high") or price),
            "low": float(c.get("low") or price),
            "timestamp": health.get("source_timestamp_utc") or c.get("timestamp"),
            "data_freshness": health.get("state"),
            "provider": health.get("provider"),
            "market": market,
        }
    except Exception:
        return None''')

# 6) honest scan status endpoint
rep('''            if path == "/api/scan_status":
                with _scan_lock: cache = dict(_scan_cache)
                return _json(self, {"scanning": cache["scanning"], "last_scan_at": cache["last_scan_at"], "eligible": cache["eligible"], "scanned": cache["scanned"], "feed_status": cache["feed_status"]})''',
'''            if path == "/api/scan_status":
                return _json(self, _scanner_status())''')

# 7) scan-now wakes single loop
rep('''            if path == "/api/scan_now":
                threading.Thread(target=_scan_once, daemon=True).start()
                return _json(self, {"ok": True, "started": True})''',
'''            if path == "/api/scan_now":
                with _scan_lock:
                    already = bool(_scan_cache.get("scanning"))
                    _scan_cache["scan_requested"] = True
                if not already:
                    _SCAN_WAKE.set()
                return _json(self, {"ok": True, "started": not already, "state": _scanner_status()["state"]})''')

p.write_text(s, encoding='utf-8')
print('stage2 ok')
