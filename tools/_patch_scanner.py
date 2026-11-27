from pathlib import Path
p = Path(r'C:\Users\Manjunath\Desktop\hackers\src\prediction\opportunity_scanner.py')
s = p.read_text(encoding='utf-8')

def rep(old, new):
    global s
    assert old in s, 'NOT FOUND: ' + old[:100]
    s = s.replace(old, new, 1)

rep('''        tick_size: Optional[float] = None,
        model_confirmation: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:''',
'''        tick_size: Optional[float] = None,
        model_confirmation: Optional[Dict[str, Any]] = None,
        feed_payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:''')

rep('''        last_ts = str(candles[-1].get("timestamp")) if candles else None
        now_iso = datetime.now(timezone.utc).isoformat()
        persisted = []
        for setup in result.get("setups", []):
            setup["model_confirmation"] = ml if (ml and ml.get("available")) else None
            setup["candle_close_time"] = last_ts
            setup["signal_generated_at"] = now_iso
            setup["current_price"] = float(closes[-1])
            setup["last_market_update_at"] = now_iso
            setup["data_freshness"] = "LIVE"''',
'''        from src.market_data.feed_health import normalize_feed, candle_close_time
        health = normalize_feed(
            feed_payload, "indian" if "indian" in str(market_type).lower() else "crypto"
        )
        last_ts = str(candles[-1].get("timestamp")) if candles else None
        close_time = candle_close_time(candles[-1]) if candles else None
        now_iso = datetime.now(timezone.utc).isoformat()
        source_at = health.get("source_timestamp_utc") or now_iso
        feed_state = health.get("state") or "LIVE"
        persisted = []
        for setup in result.get("setups", []):
            setup["model_confirmation"] = ml if (ml and ml.get("available")) else None
            # candle close time (exchange-provided) is distinct from signal generation time
            setup["candle_close_time"] = close_time or last_ts
            setup["signal_generated_at"] = now_iso
            setup["current_price"] = float(closes[-1])
            setup["last_market_update_at"] = source_at
            setup["data_freshness"] = feed_state
            setup["data_provider"] = health.get("provider")
            result.setdefault("feed_health", health)''')

p.write_text(s, encoding='utf-8')
print('scanner patch ok')
