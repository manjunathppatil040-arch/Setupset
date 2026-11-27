from pathlib import Path
p = Path(r'C:\Users\Manjunath\Desktop\hackers\dashboard\app.py')
s = p.read_text(encoding='utf-8')

def rep(old, new):
    global s
    assert old in s, 'NOT FOUND: ' + old[:120]
    s = s.replace(old, new, 1)

rep('''    "instruments_evaluated": 0, "scan_duration_seconds": None,
    "scan_requested": False,
}''',
'''    "instruments_evaluated": 0, "scan_duration_seconds": None,
    "scan_requested": False, "scan_progress": None,
}''')

rep('''        "duration_seconds": c.get("scan_duration_seconds"),
        "last_error": c.get("last_error"),''',
'''        "duration_seconds": c.get("scan_duration_seconds"),
        "progress": c.get("scan_progress"),
        "last_error": c.get("last_error"),''')

rep('''binance_adapter = BinanceLiveAdapter()
''',
'''binance_adapter = BinanceLiveAdapter(timeout=2)
binance_adapter.retries = 0  # bounded latency: one attempt per exchange base
''')

rep('''    started = time.time()
    try:
        disc = discover_pairs("spot", adapter=binance_adapter)''',
'''    started = time.time()
    # Hard deadline keeps the terminal responsive on slow/limited networks.
    deadline = started + 150
    try:
        disc = discover_pairs("spot", adapter=binance_adapter)''')

rep('''        for pair in scan_list:
            sym = pair["symbol"]
            try:''',
'''        for pair in scan_list:
            if time.time() > deadline:
                last_err = "scan deadline reached; remaining instruments deferred"
                break
            sym = pair["symbol"]
            with _scan_lock:
                _scan_cache["scan_progress"] = sym
            try:''')

rep('''                    fh = normalize_feed(feed, "crypto")
                    feed_states.append(fh.get("state"))''',
'''                    fh = normalize_feed(feed, "crypto")
                    feed_states.append(fh.get("state"))
                    with _scan_lock:
                        _scan_cache["scan_progress"] = f"{sym} {tf}"''')

rep('''                "scan_duration_seconds": round(time.time() - started, 2),
                "feed_status": feed_state,''',
'''                "scan_duration_seconds": round(time.time() - started, 2),
                "scan_progress": None,
                "feed_status": feed_state,''')

p.write_text(s, encoding='utf-8')
print('scan progress ok')
