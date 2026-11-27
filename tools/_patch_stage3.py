from pathlib import Path
p = Path(r'C:\Users\Manjunath\Desktop\hackers\dashboard\app.py')
s = p.read_text(encoding='utf-8')

start = s.index('def api_market_overview(market="crypto"):')
end = s.index('def api_setups(qs):')
new_func = '''def api_market_overview(market="crypto"):
    """Market-scoped overview. Prices are NEVER copied across markets."""
    market = (market or "crypto").lower()
    with _scan_lock:
        cache = dict(_scan_cache)
    scanner = _scanner_status()

    if market == "indian":
        try:
            from src.data_collection.indian_adapter import IndianMarketAdapter
            ia = IndianMarketAdapter()
            n = ia.fetch_indian_klines("NIFTY50", "5m")
            b = ia.fetch_indian_klines("BANKNIFTY", "5m")
        except Exception as exc:
            n = {"error": str(exc), "candles": []}
            b = {"error": str(exc), "candles": []}
        ni = instrument_health(n, "indian")
        bi = instrument_health(b, "indian")
        instruments = [ni, bi]
        state = _worst_state([ni["state"], bi["state"]])
        last_update = max(
            [x for x in [ni.get("source_timestamp_utc"), bi.get("source_timestamp_utc")] if x],
            default=None,
        )
        age = max(
            [x for x in [ni.get("data_age_seconds"), bi.get("data_age_seconds")] if x is not None],
            default=None,
        )
        direction, vol = "NEUTRAL", "UNKNOWN"
        try:
            from src.prediction.market_regime import detect_regime
            reg = detect_regime(n.get("candles", []))
            direction = reg.get("direction", "NEUTRAL")
            vr = reg.get("volatility_ratio", 1.0)
            vol = "HIGH" if vr > 1.5 else "LOW" if vr < 0.7 else "MEDIUM"
        except Exception:
            pass
        return {
            "market": "indian", "provider": n.get("provider") or "yahoo/nse",
            "market_status": n.get("session_status") or ni.get("market_status"),
            "instruments": instruments,
            "nifty_price": ni.get("price"), "banknifty_price": bi.get("price"),
            "p1": ni.get("price"), "p2": bi.get("price"),
            # crypto fields stay empty in Indian mode - no cross-market values
            "btc_price": None, "eth_price": None,
            "overall_direction": direction,
            "total_eligible_coins": 0, "coins_scanned": 0,
            "bullish": 1 if direction == "BULLISH" else 0,
            "bearish": 1 if direction == "BEARISH" else 0,
            "neutral": 1 if direction == "NEUTRAL" else 0,
            "market_volatility": vol,
            "feed_state": state, "feed_status": state,
            "last_update": last_update, "data_age_seconds": age,
            "last_error": n.get("error") or b.get("error"),
            "scanning": scanner["scanning"], "scanner": scanner,
            "source": n.get("provider") or "yahoo/nse",
            "correlation_warnings": [],
        }

    # ---------------- crypto (24/7, never MARKET_CLOSED) -------------------
    try:
        btc = binance_adapter.fetch_live_klines("BTCUSDT", "5m", 3, "spot")
        eth = binance_adapter.fetch_live_klines("ETHUSDT", "5m", 3, "spot")
    except Exception as exc:
        btc = eth = {"error": str(exc), "candles": []}
    bi = instrument_health(btc, "crypto")
    ei = instrument_health(eth, "crypto")
    instruments = [bi, ei]
    state = _worst_state([bi["state"], ei["state"], cache.get("feed_status")])
    last_update = max(
        [x for x in [bi.get("source_timestamp_utc"), ei.get("source_timestamp_utc"), cache.get("last_scan_at")] if x],
        default=None,
    )
    age = max(
        [x for x in [bi.get("data_age_seconds"), ei.get("data_age_seconds")] if x is not None],
        default=None,
    )
    eligible = cache.get("eligible", 0)
    if not eligible:
        try:
            eligible = len(discover_pairs("spot", adapter=binance_adapter).get("eligible", []))
        except Exception:
            pass
    vol = "UNKNOWN"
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
        pass
    overall = "NEUTRAL"
    if cache["bullish"] > cache["bearish"] * 1.2: overall = "BULLISH"
    elif cache["bearish"] > cache["bullish"] * 1.2: overall = "BEARISH"
    return {
        "market": "crypto", "provider": bi.get("provider") or "binance",
        "market_status": "OPEN 24/7",
        "instruments": instruments,
        "btc_price": bi.get("price"), "eth_price": ei.get("price"),
        "p1": bi.get("price"), "p2": ei.get("price"),
        "overall_direction": overall,
        "total_eligible_coins": eligible,
        "coins_scanned": cache.get("scanned", 0),
        "bullish": cache.get("bullish", 0),
        "bearish": cache.get("bearish", 0),
        "neutral": cache.get("neutral", 0),
        "market_volatility": vol,
        "feed_state": state, "feed_status": state,
        "last_update": last_update, "data_age_seconds": age,
        "last_error": cache.get("last_error") or btc.get("error") or eth.get("error"),
        "scanning": scanner["scanning"], "scanner": scanner,
        "source": cache.get("source"),
        "correlation_warnings": cache.get("correlation_warnings", []),
    }


'''
s = s[:start] + new_func + s[end:]

# Setup detail: choose adapter by market
old = '''    sym, tf = s["symbol"], s["timeframe"]
    try:
        feed = binance_adapter.fetch_live_klines(sym, tf, 120, "spot")
        candles = feed.get("candles", [])
        s["live_price"] = feed.get("last_price")
        s["chart_candles"] = candles[-120:]
    except Exception:
        s["live_price"] = None
        s["chart_candles"] = []'''
new = '''    sym, tf = s["symbol"], s["timeframe"]
    is_indian = ("indian" in str(s.get("market_type", "")).lower()
                 or str(s.get("exchange", "")).upper() in ("NSE", "BSE"))
    try:
        if is_indian:
            from src.data_collection.indian_adapter import IndianMarketAdapter
            feed = IndianMarketAdapter().fetch_indian_klines(sym, tf)
            market = "indian"
        else:
            feed = binance_adapter.fetch_live_klines(sym, tf, 160, "spot")
            market = "crypto"
        candles = feed.get("candles", [])
        s["live_price"] = feed.get("last_price")
        s["chart_candles"] = candles[-120:]
        h = normalize_feed(feed, market)
        s["chart_meta"] = {
            "provider": h.get("provider"), "market": market,
            "symbol": sym, "timeframe": tf,
            "source_timestamp_utc": h.get("source_timestamp_utc"),
            "feed_state": h.get("state"), "data_age_seconds": h.get("data_age_seconds"),
        }
    except Exception as exc:
        s["live_price"] = None
        s["chart_candles"] = []
        s["chart_meta"] = {"market": "indian" if is_indian else "crypto", "error": str(exc)}'''
assert old in s
s = s.replace(old, new, 1)

p.write_text(s, encoding='utf-8')
print('stage3 ok')
