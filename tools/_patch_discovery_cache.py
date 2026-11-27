from pathlib import Path
p = Path(r'C:\Users\Manjunath\Desktop\hackers\src\data_collection\exchange_pairs.py')
s = p.read_text(encoding='utf-8')

def rep(old, new):
    global s
    assert old in s, 'NOT FOUND: ' + old[:120]
    s = s.replace(old, new, 1)

rep('''    # check cache
    with _cache_lock:
        if _cached_pairs and (time.time() - _cached_at) < CACHE_TTL:
            return {"eligible": list(_cached_pairs), "stale": False, "source": "cache",
                    "total_symbols": len(_cached_pairs), "rejected": []}

    try:''',
'''    # check in-memory cache
    with _cache_lock:
        if _cached_pairs and (time.time() - _cached_at) < CACHE_TTL:
            return {"eligible": list(_cached_pairs), "stale": False, "source": "cache",
                    "total_symbols": len(_cached_pairs), "rejected": []}

    # Fresh on-disk snapshot: use it before any network call so a fresh process
    # can start scanning immediately. It is real exchange data verified earlier.
    disk_pairs, disk_saved = _load_disk_cache_with_ts()
    if disk_pairs and disk_saved and (time.time() - disk_saved) < CACHE_TTL:
        with _cache_lock:
            _cached_pairs.clear()
            _cached_pairs.extend(disk_pairs)
            _cached_at = disk_saved
        return {"eligible": list(disk_pairs), "stale": False, "source": "disk_cache",
                "total_symbols": len(disk_pairs), "rejected": []}

    try:''')

rep('''def _load_disk_cache() -> List[Dict[str, Any]]:
    try:
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        return data.get("eligible", [])
    except (OSError, json.JSONDecodeError):
        return []''',
'''def _load_disk_cache_with_ts():
    try:
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        return data.get("eligible", []), float(data.get("saved_at", 0) or 0)
    except (OSError, json.JSONDecodeError, ValueError):
        return [], 0.0


def _load_disk_cache() -> List[Dict[str, Any]]:
    return _load_disk_cache_with_ts()[0]''')

p.write_text(s, encoding='utf-8')
print('discovery cache ok')
