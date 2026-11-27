from pathlib import Path
root = Path(__file__).resolve().parent.parent
part1 = r'''"""
CryptoPilot AI - Multi-Market Quantitative Terminal (Clean Trading UI).
User-facing dashboard: Market Overview, Live Trading Setups, Setup Analysis,
Coin Scanner, Trade Performance.  ML/dataset/testing internals remain in backend
modules but are not exposed in this UI.

Production mode: real market data only.  No mock data, no fabricated signals.
"""

import os
import sys
import json
import math
import queue
import threading
import time
from pathlib import Path
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import DASHBOARD_HOST, DASHBOARD_PORT
from src.utils.env import load_project_env

load_project_env(ROOT)

from src.data_collection.live_binance import BinanceLiveAdapter
from src.data_collection.live_websocket import binance_ws_manager
from src.data_collection.exchange_pairs import discover_pairs, get_watchlist, set_watchlist_entry, scannable_symbols
from src.prediction.opportunity_scanner import MarketOpportunityScanner, ensure_extended_schema
from src.prediction.market_regime import detect_regime
from src.prediction.unusual_activity import detect_unusual_activity
from src.prediction.correlation import clustered_exposure
from src.prediction.lifecycle_monitor import lifecycle_monitor
from src.learning.performance import full_performance
from src.notifications.notification_service import notification_service
from src.risk_management.risk_manager import risk_manager

binance_adapter = BinanceLiveAdapter()
ensure_extended_schema()
scanner_engine = MarketOpportunityScanner()

# ---------------------------------------------------------------------------
# Background scan cache (never blocks frontend)
# ---------------------------------------------------------------------------
_scan_lock = threading.Lock()
_scan_cache: dict = {
    "setups": [], "watchlist": [], "regime": {}, "scanned": 0,
    "eligible": 0, "bullish": 0, "bearish": 0, "neutral": 0,
    "last_scan_at": None, "last_error": None, "scanning": False,
    "feed_status": "UNKNOWN", "correlation_warnings": [], "source": "unknown",
}
_SCAN_INTERVAL = int(os.environ.get("CRYPTOPILOT_SCAN_INTERVAL", "60"))
_MAX_SCAN_COINS = int(os.environ.get("CRYPTOPILOT_MAX_SCAN_COINS", "30"))
_SCAN_TIMEFRAMES = [tf.strip() for tf in os.environ.get("CRYPTOPILOT_SCAN_TIMEFRAMES", "5m,15m,1h").split(",") if tf.strip()]
_MTF_MAP = {"1m": ["5m", "15m"], "5m": ["15m", "1h"], "15m": ["1h", "4h"], "1h": ["4h", "1d"], "4h": ["1d"], "1d": []}


def _safe_float(v, d=0.0):
    try:
        f = float(v)
        return f if math.isfinite(f) else d
    except Exception:
        return d


def _scan_once():
    with _scan_lock:
        if _scan_cache["scanning"]:
            return
        _scan_cache["scanning"] = True
    try:
        disc = discover_pairs("spot", adapter=binance_adapter)
        eligible = disc.get("eligible", [])
        scan_list = scannable_symbols("spot", max_coins=_MAX_SCAN_COINS, adapter=binance_adapter)
        if not scan_list:
            scan_list = eligible[:_MAX_SCAN_COINS]
        regimes = {"BULLISH": 0, "BEARISH": 0, "NEUTRAL": 0}
        all_setups = []
        all_watch = []
        scanned = 0
        feed_ok = True
        last_err = None

        for pair in scan_list:
            sym = pair["symbol"]
            try:
                for tf in _SCAN_TIMEFRAMES:
                    feed = binance_adapter.fetch_live_klines(sym, tf, 250, "spot")
                    candles = [c for c in feed.get("candles", []) if c.get("is_closed", True)]
                    if feed.get("error"):
                        last_err = feed["error"]
                    if len(candles) < 60:
                        continue
                    scanned += 1
                    mtf = {}
                    for htf in _MTF_MAP.get(tf, []):
                        try:
                            hfeed = binance_adapter.fetch_live_klines(sym, htf, 120, "spot")
                            mtf[htf] = [c for c in hfeed.get("candles", []) if c.get("is_closed", True)]
                        except Exception:
                            pass
                    res = scanner_engine.scan_multi_strategy(
                        sym, "Binance", "spot", tf, candles, mtf_candles=mtf,
                        tick_size=binance_adapter.get_tick_size(sym, "spot") or 1e-8,
                    )
                    reg = res.get("regime", {})
                    d = reg.get("direction", "NEUTRAL")
                    if d == "BULLISH": regimes["BULLISH"] += 1
                    elif d == "BEARISH": regimes["BEARISH"] += 1
                    else: regimes["NEUTRAL"] += 1
                    ua = detect_unusual_activity(candles)
                    for s in res.get("setups", []):
                        s["unusual_activity"] = ua
                        s["regime"] = reg.get("regime")
                        s["regime_direction"] = d
                        all_setups.append(s)
                    for w in res.get("watchlist", []):
                        w["regime"] = reg.get("regime")
                        all_watch.append(w)
            except Exception as e:
                last_err = str(e)
                feed_ok = False

        dedup = {}
        for s in all_setups:
            key = (s.get("symbol"), s.get("direction"), s.get("strategy"), s.get("timeframe"))
            prev = dedup.get(key)
            if not prev or float(s.get("quality_score", 0)) > float(prev.get("quality_score", 0)):
                dedup[key] = s
        all_setups = sorted(dedup.values(), key=lambda x: float(x.get("quality_score", 0)), reverse=True)

        corr_warnings = []
        try:
            top_syms = list({s["symbol"] for s in all_setups[:12]})
            series = {}
            for sym in top_syms[:8]:
                f = binance_adapter.fetch_live_klines(sym, "1h", 80, "spot")
                series[sym] = [float(c["close"]) for c in f.get("candles", []) if c.get("is_closed", True)]
            corr_warnings = clustered_exposure(all_setups[:12], series)
        except Exception:
            pass
        try:
            lifecycle_monitor.sweep_expired()
        except Exception:
            pass

        with _scan_lock:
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
            _scan_cache["feed_status"] = "ERROR"


def _scan_loop():
    while True:
        try:
            _scan_once()
        except Exception:
            pass
        time.sleep(_SCAN_INTERVAL)


_scan_thread = threading.Thread(target=_scan_loop, daemon=True, name="cryptopilot-scan")
_scan_thread.start()
threading.Thread(target=_scan_once, daemon=True).start()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
_rate = {}
_RATE_LIMIT = 180


def _rate_ok(ip: str) -> bool:
    now = time.time()
    bucket = _rate.setdefault(ip, [])
    cutoff = now - 60
    while bucket and bucket[0] < cutoff:
        bucket.pop(0)
    if len(bucket) >= _RATE_LIMIT:
        return False
    bucket.append(now)
    return True


def _json(handler, data, status=200):
    payload = json.dumps(data, default=str).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("X-Frame-Options", "DENY")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.end_headers()
    handler.wfile.write(payload)


def _read_json(handler):
    try:
        length = int(handler.headers.get("Content-Length", 0))
        raw = handler.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return {}
'''
(root / 'tools' / '_dash_part1.txt').write_text(part1, encoding='utf-8')
print('ok')
