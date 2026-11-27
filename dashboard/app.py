"""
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

try:
    from config.settings import DASHBOARD_HOST, DASHBOARD_PORT
except Exception:
    DASHBOARD_HOST = os.environ.get("CRYPTOPILOT_DASHBOARD_HOST", "127.0.0.1")
    DASHBOARD_PORT = int(os.environ.get("CRYPTOPILOT_DASHBOARD_PORT", "8501"))
try:
    from src.utils.env import load_env
    load_env(ROOT / ".env")
except Exception:
    pass

from src.data_collection.live_binance import BinanceLiveAdapter
# live websocket manager available if needed; dashboard uses REST polling + SSE
from src.data_collection.exchange_pairs import discover_pairs, get_watchlist, set_watchlist_entry, scannable_symbols
from src.prediction.opportunity_scanner import MarketOpportunityScanner, ensure_extended_schema
from src.prediction.market_regime import detect_regime
from src.prediction.unusual_activity import detect_unusual_activity
from src.prediction.correlation import clustered_exposure
from src.prediction.lifecycle_monitor import lifecycle_monitor
from src.learning.performance import full_performance
from src.notifications.notification_service import notification_service
from src.risk_management.risk_manager import risk_manager
from src.market_data.feed_health import (
    instrument_health, normalize_feed, candle_close_time,
    LIVE, DELAYED, STALE, DISCONNECTED, ERROR, MARKET_CLOSED, CONNECTING,
)

binance_adapter = BinanceLiveAdapter(timeout=2)
binance_adapter.retries = 0  # bounded latency: one attempt per exchange base
# Short-timeout adapter for latency-sensitive overview requests. Never blocks
# the UI for more than a few seconds if an endpoint is unreachable.
_overview_adapter = BinanceLiveAdapter(timeout=1)
_overview_adapter.retries = 0
from src.data_collection.indian_adapter import IndianMarketAdapter as _IndianMarketAdapter
_overview_indian = _IndianMarketAdapter()
_overview_indian.timeout = 1
_overview_indian.retries = 0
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
    "feed_status": CONNECTING, "correlation_warnings": [], "source": "unknown",
    "scanner_state": "INITIALIZING", "next_scan_at": None,
    "instruments_evaluated": 0, "scan_duration_seconds": None,
    "scan_requested": False, "scan_progress": None,
}
_SCAN_INTERVAL = int(os.environ.get("CRYPTOPILOT_SCAN_INTERVAL", "60"))
_SCAN_ENABLED = os.environ.get("CRYPTOPILOT_SCANNER_ENABLED", "1") != "0"
_MAX_SCAN_COINS = int(os.environ.get("CRYPTOPILOT_MAX_SCAN_COINS", "30"))
_SCAN_WAKE = threading.Event()
_OVERVIEW_TTL = 20  # seconds; overview is served from a bounded cache
_overview_cache: dict = {}
_overview_lock = threading.Lock()


def _state_rank(state: str) -> int:
    """Higher rank = worse state; used to aggregate several instruments."""
    return {
        ERROR: 6, DISCONNECTED: 5, STALE: 4, MARKET_CLOSED: 3,
        DELAYED: 2, CONNECTING: 1, LIVE: 0,
    }.get(str(state).upper(), 1)


def _worst_state(states) -> str:
    states = [str(s).upper() for s in states if s]
    return max(states, key=_state_rank) if states else CONNECTING


def _scanner_status() -> Dict[str, Any]:
    with _scan_lock:
        c = dict(_scan_cache)
    return {
        "state": c.get("scanner_state", "INITIALIZING"),
        "scanning": bool(c.get("scanning")),
        "enabled": _SCAN_ENABLED,
        "last_scan_at": c.get("last_scan_at"),
        "next_scan_at": c.get("next_scan_at"),
        "interval_seconds": _SCAN_INTERVAL,
        "instruments_evaluated": c.get("instruments_evaluated", 0),
        "eligible": c.get("eligible", 0),
        "scanned": c.get("scanned", 0),
        "duration_seconds": c.get("scan_duration_seconds"),
        "progress": c.get("scan_progress"),
        "last_error": c.get("last_error"),
        "feed_state": c.get("feed_status", CONNECTING),
    }

_SCAN_TIMEFRAMES = [tf.strip() for tf in os.environ.get("CRYPTOPILOT_SCAN_TIMEFRAMES", "5m,15m,1h").split(",") if tf.strip()]
_MTF_MAP = {"1m": ["5m", "15m"], "5m": ["15m", "1h"], "15m": ["1h", "4h"], "1h": ["4h", "1d"], "4h": ["1d"], "1d": []}


def _safe_float(v, d=0.0):
    try:
        f = float(v)
        return f if math.isfinite(f) else d
    except Exception:
        return d


def _scan_once():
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
    # Hard deadline keeps the terminal responsive on slow/limited networks.
    deadline = started + 240
    try:
        disc = discover_pairs("spot", adapter=binance_adapter)
        eligible = disc.get("eligible", [])
        scan_list = scannable_symbols("spot", max_coins=_MAX_SCAN_COINS, adapter=binance_adapter)
        if not scan_list:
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
        price_snapshot = {}
        volatility = "UNKNOWN"

        for pair in scan_list:
            if time.time() > deadline:
                last_err = "scan deadline reached; remaining instruments deferred"
                break
            sym = pair["symbol"]
            with _scan_lock:
                _scan_cache["scan_progress"] = sym
            try:
                for tf in _SCAN_TIMEFRAMES:
                    feed = binance_adapter.fetch_live_klines(sym, tf, 250, "spot")
                    fh = normalize_feed(feed, "crypto")
                    feed_states.append(fh.get("state"))
                    with _scan_lock:
                        _scan_cache["scan_progress"] = f"{sym} {tf}"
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
                        volatility = "HIGH" if spread > 0.02 else "MEDIUM" if spread > 0.008 else "LOW"
                    if feed.get("error"):
                        last_err = feed["error"]
                    if len(candles) < 60:
                        continue
                    scanned += 1
                    with _scan_lock:
                        _scan_cache["instruments_evaluated"] = scanned
                        _scan_cache["scanned"] = scanned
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
                        feed_payload=feed,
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

        feed_state = _worst_state(feed_states) if feed_states else (LIVE if feed_ok else DELAYED)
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
                "scan_progress": None,
                "feed_status": feed_state,
                "prices": price_snapshot,
                "volatility": volatility,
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
                time.time() + _SCAN_INTERVAL, tz=timezone.utc).isoformat()


def _scan_loop():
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
_scan_thread.start()


def _price_lookup(symbol: str, market_type: str = "spot", exchange: str = ""):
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
        return None


def _monitor_loop():
    while True:
        try:
            lifecycle_monitor.monitor_open_setups(_price_lookup)
        except Exception:
            pass
        time.sleep(20)


threading.Thread(target=_monitor_loop, daemon=True, name="cryptopilot-monitor").start()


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


# ---------------------------------------------------------------------------
# API handlers
# ---------------------------------------------------------------------------

def api_market_overview(market="crypto"):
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
    market = (market or "crypto").lower()
    with _scan_lock:
        cache = dict(_scan_cache)
    scanner = _scanner_status()

    if market == "indian":
        try:
            ia = _overview_indian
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
    # Reuse prices already gathered by the scanner (one network trip per coin),
    # fall back to a direct fetch only when the scan snapshot is missing.
    snap = dict(cache.get("prices", {}))
    # Always try a short-timeout direct fetch so displayed prices are genuinely
    # current; fall back to the scanner snapshot only if the exchange is down.
    for sym in ("BTCUSDT", "ETHUSDT"):
        try:
            feed = _overview_adapter.fetch_live_klines(sym, "5m", 3, "spot")
            h = normalize_feed(feed, "crypto")
            if feed.get("last_price") is not None:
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
    bi["state"] = bi["feed_state"]
    ei["state"] = ei["feed_state"]
    instruments = [bi, ei]
    # Overview health reflects the instruments actually displayed. Scanner-wide
    # health is reported separately so one bad coin cannot mislabel BTC/ETH.
    state = _worst_state([bi.get("feed_state") or bi.get("state"),
                          ei.get("feed_state") or ei.get("state")])
    last_update = max(
        [x for x in [bi.get("source_timestamp_utc"), ei.get("source_timestamp_utc"), cache.get("last_scan_at")] if x],
        default=None,
    )
    age = max(
        [x for x in [bi.get("data_age_seconds"), ei.get("data_age_seconds")] if x is not None],
        default=None,
    )
    # Never run pair discovery inside a UI request - the scanner owns that work.
    eligible = cache.get("eligible", 0)
    vol = cache.get("volatility", "UNKNOWN")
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
        "scan_feed_state": cache.get("feed_status", CONNECTING),
        "last_update": last_update, "data_age_seconds": age,
        "last_error": cache.get("last_error") or bi.get("error") or ei.get("error"),
        "scanning": scanner["scanning"], "scanner": scanner,
        "source": cache.get("source"),
        "correlation_warnings": cache.get("correlation_warnings", []),
    }


def api_setups(qs):
    sort_by = qs.get("sort", ["strongest"])[0]
    direction = qs.get("direction", [None])[0]
    symbol = qs.get("symbol", [None])[0]
    strategy = qs.get("strategy", [None])[0]
    timeframe = qs.get("timeframe", [None])[0]
    status = qs.get("status", [None])[0]
    market = qs.get("market", ["crypto"])[0]
    exchange = qs.get("exchange", [None])[0]
    search = (qs.get("q", [""])[0] or "").strip().upper()
    try:
        min_quality = float(qs.get("min_quality", [0])[0] or 0)
    except Exception:
        min_quality = 0.0
    limit = int(qs.get("limit", ["100"])[0])
    rows = scanner_engine.get_all_strategy_setups(
        sort_by=sort_by, symbol=symbol, direction=direction,
        strategy=strategy, timeframe=timeframe, status=status, limit=limit,
    )
    if market == "indian":
        rows = [r for r in rows if "indian" in str(r.get("market_type","")).lower() or r.get("exchange","").upper() in ("NSE","BSE")]
    elif market == "crypto":
        rows = [r for r in rows if "indian" not in str(r.get("market_type","")).lower()]
    if exchange:
        rows = [r for r in rows if str(r.get("exchange", "")).upper() == exchange.upper()]
    if search:
        rows = [r for r in rows if search in str(r.get("symbol", "")).upper()]
    if min_quality:
        rows = [r for r in rows if float(r.get("quality_score") or 0) >= min_quality]
    now = datetime.now(timezone.utc)
    for r in rows:
        try:
            created = datetime.fromisoformat(str(r.get("signal_generated_at") or r.get("created_at")).replace("Z", "+00:00"))
            r["setup_age_minutes"] = round((now - created).total_seconds() / 60, 1)
        except Exception:
            r["setup_age_minutes"] = None
        entry = float(r.get("entry_price") or 0)
        cur_px = r.get("last_market_price") or r.get("current_price")
        try: cur_px = float(cur_px) if cur_px is not None else None
        except Exception: cur_px = None
        r["current_market_price"] = cur_px
        if cur_px and entry:
            r["distance_from_entry_pct"] = round(((cur_px - entry) / entry) * 100.0, 4)
            if str(r.get("direction","")).upper() == "LONG":
                r["unrealized_pnl_pct"] = round(((cur_px - entry) / entry) * 100.0, 4)
            else:
                r["unrealized_pnl_pct"] = round(((entry - cur_px) / entry) * 100.0, 4)
        else:
            r["distance_from_entry_pct"] = None
            r["unrealized_pnl_pct"] = None
        # for closed setups, show realized
        if r.get("status") in ("TARGET_1_HIT","TARGET_2_HIT","TARGET_3_HIT","STOP_LOSS_HIT","EXPIRED","INVALIDATED","CANCELLED"):
            if r.get("realized_pnl_pct") is not None:
                r["unrealized_pnl_pct"] = r.get("realized_pnl_pct")
        r["setup_generated_time"] = r.get("signal_generated_at") or r.get("created_at")
        r["last_updated"] = r.get("last_market_update_at") or r.get("updated_at")
        r["data_freshness"] = r.get("data_freshness") or "UNKNOWN"
        # only expose calibrated probability if present and validated flag; never fabricate
        if not r.get("calibrated_probability"):
            r["estimated_probability"] = None
            r["probability_note"] = "Not displayed: probability not calibrated/validated."
        else:
            r["estimated_probability"] = r["calibrated_probability"]
    # status counts for the current market (lightweight)
    all_rows = scanner_engine.get_all_strategy_setups(sort_by="newest", symbol=symbol, direction=direction, strategy=strategy, timeframe=timeframe, status=None, limit=500)
    if market == "indian":
        all_rows = [r for r in all_rows if "indian" in str(r.get("market_type","")).lower() or r.get("exchange","").upper() in ("NSE","BSE")]
    elif market == "crypto":
        all_rows = [r for r in all_rows if "indian" not in str(r.get("market_type","")).lower()]
    counts = {"ACTIVE":0,"TP1":0,"TP2":0,"TP3":0,"SL_HIT":0,"EXPIRED_CANCELLED":0}
    for r in all_rows:
        st = str(r.get("status","")).upper()
        if st in ("WAITING_FOR_ENTRY","ACTIVE","TRIGGERED","DETECTED"): counts["ACTIVE"] += 1
        elif st == "TARGET_1_HIT": counts["TP1"] += 1
        elif st == "TARGET_2_HIT": counts["TP2"] += 1
        elif st == "TARGET_3_HIT": counts["TP3"] += 1
        elif st == "STOP_LOSS_HIT": counts["SL_HIT"] += 1
        elif st in ("EXPIRED","INVALIDATED","CANCELLED"): counts["EXPIRED_CANCELLED"] += 1
    return {"setups": rows, "count": len(rows), "status_counts": counts}


def api_setup_detail(setup_id: str):
    import sqlite3
    conn = sqlite3.connect(str(scanner_engine.db_path))
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM strategy_setups WHERE setup_id=?", (setup_id,)).fetchone()
    conn.close()
    if not row:
        return {"error": "not_found"}
    s = dict(row)
    for k in ("explanation", "invalidation", "risks", "conflicts"):
        try: s[k] = json.loads(s.get(k) or "[]")
        except Exception: pass
    sym, tf = s["symbol"], s["timeframe"]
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
        s["chart_meta"] = {"market": "indian" if is_indian else "crypto", "error": str(exc)}
    s["events"] = lifecycle_monitor.get_events(setup_id)
    try:
        import pandas as pd
        from src.features import technical as ta
        df = pd.DataFrame([c for c in s.get("chart_candles", []) if c.get("is_closed", True)])
        if len(df) >= 50:
            close = df["close"].astype(float); high = df["high"].astype(float); low = df["low"].astype(float)
            macd_line, sig, hist = ta.macd(close)
            s["indicators"] = {
                "rsi": round(float(ta.rsi(close, 14).iloc[-1]), 2),
                "ema9": round(float(ta.ema(close, 9).iloc[-1]), 6),
                "ema21": round(float(ta.ema(close, 21).iloc[-1]), 6),
                "ema50": round(float(ta.ema(close, 50).iloc[-1]), 6),
                "atr": round(float(ta.atr(high, low, close, 14).iloc[-1]), 6),
                "macd_hist": round(float(hist.iloc[-1]), 6),
            }
            avg20 = float(df["volume"].astype(float).rolling(20).mean().iloc[-1])
            s["volume_analysis"] = {"last_volume": float(df["volume"].iloc[-1]), "avg_volume_20": avg20,
                                    "volume_ratio": round(float(df["volume"].iloc[-1]) / avg20, 2) if avg20 else None}
            s["trend_confirmation"] = "BULLISH" if close.iloc[-1] > ta.ema(close,21).iloc[-1] > ta.ema(close,50).iloc[-1] else (
                "BEARISH" if close.iloc[-1] < ta.ema(close,21).iloc[-1] < ta.ema(close,50).iloc[-1] else "NEUTRAL")
            s["market_structure"] = {"recent_high": float(high.iloc[-20:].max()), "recent_low": float(low.iloc[-20:].min())}
    except Exception:
        pass
    try:
        s["risk_sizing"] = risk_manager.size_position(s["entry_price"], s["stop_loss"], s["direction"], atr=s.get("atr_at_creation"))
    except Exception:
        pass
    s["unusual_activity"] = detect_unusual_activity(s.get("chart_candles", []))
    s["performance_class"] = "PAPER"
    return s


def api_coin_scanner(qs):
    query = qs.get("q", [""])[0].strip().upper()
    limit = int(qs.get("limit", ["100"])[0])
    market = qs.get("market", ["crypto"])[0]
    if market == "indian":
        # Simple NSE universe from adapter/scanner; real-time where available
        try:
            from src.prediction.indian_scanner import DEFAULT_INDIAN_UNIVERSE
            symbols = DEFAULT_INDIAN_UNIVERSE
        except Exception:
            symbols = ["NIFTY50","BANKNIFTY","FINNIFTY","RELIANCE","TCS","INFY","HDFCBANK"]
        if query:
            symbols = [s for s in symbols if query in s.upper()]
        pairs = []
        try:
            from src.data_collection.indian_adapter import IndianMarketAdapter
            ia = IndianMarketAdapter()
            for sym in symbols[:limit]:
                r = ia.fetch_indian_klines(sym, "5m")
                pairs.append({"symbol": sym, "price": r.get("last_price"), "change_pct_24h": 0, "quote_volume_24h": 0, "liquidity_tier": "NSE", "strongest_setup": None, "watchlist_enabled": False})
        except Exception:
            pairs = [{"symbol": s, "price": None, "change_pct_24h": 0, "quote_volume_24h": 0, "liquidity_tier": "NSE", "strongest_setup": None, "watchlist_enabled": False} for s in symbols[:limit]]
        return {"pairs": pairs, "total_eligible": len(symbols), "stale": True, "source": "nse/yahoo"}
    disc = discover_pairs("spot", adapter=binance_adapter)
    eligible = disc.get("eligible", [])
    if query:
        eligible = [e for e in eligible if query in e["symbol"] or query in e["base"]]
    eligible = eligible[:limit]
    wl = {w["symbol"]: w for w in get_watchlist()}
    for e in eligible:
        w = wl.get(e["symbol"])
        e["watchlist_enabled"] = bool(w["enabled"]) if w else False
        e["in_watchlist"] = w is not None
    with _scan_lock:
        cache = dict(_scan_cache)
    best = {}
    for s in cache.get("setups", []):
        sym = s.get("symbol")
        if sym not in best or float(s.get("quality_score", 0)) > float(best[sym].get("quality_score", 0)):
            best[sym] = s
    for e in eligible:
        b = best.get(e["symbol"])
        e["strongest_setup"] = {"quality_score": b.get("quality_score"), "direction": b.get("direction"), "strategy": b.get("strategy")} if b else None
    return {"pairs": eligible, "total_eligible": len(disc.get("eligible", [])), "total_rejected": len(disc.get("rejected", [])),
            "stale": disc.get("stale", False), "source": disc.get("source"), "last_scan_at": cache.get("last_scan_at"), "scanning": cache.get("scanning", False)}


def api_performance():
    return full_performance(scanner_engine.db_path)


def api_notifications(qs):
    limit = int(qs.get("limit", ["50"])[0])
    return {"notifications": notification_service.list_notifications(limit=limit), "config": notification_service.config()}


def api_watchlist():
    wl = get_watchlist()
    return {"watchlist": wl}


# ---------------------------------------------------------------------------
# HTML (clean trading terminal - no dataset/model/testing panels)
# ---------------------------------------------------------------------------
HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>CryptoPilot AI — Quant Terminal</title>
<script src="/lightweight-charts.js"></script>
<style>
:root{--bg:#0b1220;--bg2:#101a2e;--panel:#131f35;--panel2:#18263f;--line:#243754;--text:#e6efff;--muted:#90a4c2;--green:#22c55e;--red:#ef4444;--blue:#38bdf8;--amber:#f59e0b;--cyan:#22d3ee}
[data-theme="light"]{--bg:#f3f7fb;--bg2:#e8eef7;--panel:#ffffff;--panel2:#f8fbff;--line:#d7e3f3;--text:#142033;--muted:#5a6d85;--green:#059669;--red:#dc2626;--blue:#0284c7;--amber:#d97706;--cyan:#0891b2}
*{box-sizing:border-box;margin:0;padding:0;font-family:Inter,Segoe UI,system-ui,sans-serif}
body{background:radial-gradient(1200px 500px at 20% -10%,rgba(56,189,248,.08) 0%,transparent 60%),linear-gradient(180deg,var(--bg),var(--bg2));color:var(--text);padding:14px;transition:background .2s,color .2s}
.wrap{max-width:1600px;margin:0 auto}
.header{display:flex;justify-content:space-between;gap:12px;align-items:center;padding:16px 18px;background:var(--panel);border:1px solid var(--line);border-radius:14px;margin-bottom:12px;backdrop-filter:blur(6px)}
h1{font-size:1.4rem;color:var(--blue);letter-spacing:.2px}.sub{color:var(--muted);font-size:.8rem;margin-top:2px}
.badge{padding:5px 12px;border-radius:999px;font-size:.73rem;font-weight:700;border:1px solid var(--line);background:var(--bg)}
.ok{color:var(--green)}.bad{color:var(--red)}.warn{color:var(--amber)}.blue{color:var(--blue)}
.toolbar{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px;align-items:center}
.btn{background:var(--panel);color:var(--text);border:1px solid var(--line);padding:8px 12px;border-radius:10px;cursor:pointer;font-weight:600;font-size:.82rem}
.btn:hover{border-color:var(--blue)}.btn.active{background:#1d4ed8;border-color:#3b82f6;color:#fff}
[data-theme="light"] .btn.active{background:#2563eb;color:#fff}
select,input{background:var(--bg);color:var(--text);border:1px solid var(--line);padding:8px 10px;border-radius:10px;font-size:.82rem}
.cards{display:grid;grid-template-columns:repeat(8,1fr);gap:10px;margin-bottom:12px}
@media(max-width:1400px){.cards{grid-template-columns:repeat(4,1fr)}}@media(max-width:700px){.cards{grid-template-columns:repeat(2,1fr)}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px}
.lbl{font-size:.7rem;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}.val{font-size:1.15rem;font-weight:700;margin-top:4px}
.grid{display:grid;grid-template-columns:1.6fr 1fr;gap:12px;margin-bottom:12px}
@media(max-width:1200px){.grid{grid-template-columns:1fr}}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px}
.panel h2{font-size:.92rem;color:var(--blue);margin-bottom:10px;display:flex;justify-content:space-between;align-items:center;gap:8px}
.chart-box{position:relative;border:1px solid var(--line);border-radius:10px;overflow:hidden;background:var(--bg)}
#chart{height:420px} #rsi-chart{height:110px;border-top:1px solid var(--line)} #macd-chart{height:120px;border-top:1px solid var(--line)}
.legend{position:absolute;top:8px;left:10px;z-index:10;font-size:.74rem;color:var(--text);background:rgba(0,0,0,.15);padding:6px 8px;border-radius:8px;pointer-events:none;line-height:1.5}
table{width:100%;border-collapse:collapse;font-size:.82rem} th,td{padding:9px 7px;border-bottom:1px solid var(--line);text-align:left}
th{font-size:.7rem;color:var(--muted);text-transform:uppercase;letter-spacing:.03em} tr:hover td{background:rgba(56,189,248,.04);cursor:pointer}
.pill{padding:2px 8px;border-radius:999px;font-size:.7rem;font-weight:700}.long{background:rgba(34,197,94,.14);color:var(--green)} .short{background:rgba(239,68,68,.14);color:var(--red)}
.muted{color:var(--muted)} .small{font-size:.74rem}
.controls{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px}
#detail{display:none;margin-top:12px}.dgrid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}@media(max-width:1000px){.dgrid{grid-template-columns:repeat(2,1fr)}}
.box{background:var(--panel2);border:1px solid var(--line);border-radius:10px;padding:10px}.k{font-size:.71rem;color:var(--muted);text-transform:uppercase}.v{margin-top:3px;font-size:.86rem;white-space:pre-wrap}
.note{color:var(--muted);font-size:.73rem;margin-top:8px}
.split{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:10px}@media(max-width:900px){.split{grid-template-columns:1fr}}
.nav{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}
.banner{padding:9px 12px;border-radius:10px;font-size:.8rem;margin-bottom:10px;border:1px solid var(--line);background:var(--panel)}
.banner.warn{border-color:var(--amber);color:var(--amber)}
.banner.bad{border-color:var(--red);color:var(--red)}
.banner.ok{border-color:var(--green);color:var(--green)}
.toggles{display:flex;gap:10px;flex-wrap:wrap;font-size:.75rem;color:var(--muted)}
</style>
</head>
<body><div class="wrap">
  <div class="header">
    <div><h1>CryptoPilot AI</h1><div class="sub">Institutional Quantitative Terminal • Real OHLCV • Automated Scanning</div></div>
    <div style="text-align:right;display:flex;gap:8px;align-items:center;flex-wrap:wrap;justify-content:flex-end">
      <div id="feed" class="badge warn">CONNECTING</div>
      <div class="badge" id="feed-health">Feed: —</div>
      <div class="sub" id="updated">Last updated: —</div>
      <button class="btn" onclick="refreshNow()">Refresh Now</button>
      <button class="btn active" id="auto-btn" onclick="toggleAutoRefresh()">Auto Refresh: ON</button>
      <select id="refresh-interval" onchange="setRefreshInterval()" title="Refresh interval"><option value="15000">15s</option><option value="30000">30s</option><option value="45000" selected>45s</option><option value="60000">60s</option><option value="120000">120s</option></select>
      <button class="btn" id="theme-btn" onclick="toggleTheme()">Light Mode</button>
    </div>
  </div>

  <div class="nav" id="main-nav">
    <button class="btn active" data-nav="overview" onclick="navTo('overview')">Overview</button>
    <button class="btn" data-nav="live" onclick="navTo('live')">Live Setups</button>
    <button class="btn" data-nav="strongest" onclick="navTo('strongest')">Strongest Setups</button>
    <button class="btn" data-nav="active" onclick="navTo('active')">Active &amp; Completed</button>
    <button class="btn" data-nav="scanner" onclick="navTo('scanner')">Market Scanner</button>
    <button class="btn" data-nav="analytics" onclick="navTo('analytics')">Strategy Analytics</button>
    <button class="btn" data-nav="settings" onclick="navTo('settings')">Settings</button>
  </div>

  <div class="toolbar">
    <button class="btn active" id="m-crypto" onclick="setMarket('crypto')">Crypto</button>
    <button class="btn" id="m-indian" onclick="setMarket('indian')">Indian</button>
    <span style="width:1px;height:28px;background:var(--line)"></span>
    <select id="symbol" onchange="onSymbolChange()"></select>
    <div id="tf-btns" style="display:flex;gap:6px;flex-wrap:wrap"></div>
    <span style="flex:1"></span>
    <span class="small muted" id="scan-status">Scanner: —</span>
  </div>

  <div id="banner" class="banner" style="display:none"></div>
  <div class="cards" id="instrument-cards"></div>
  <div class="cards">
    <div class="card"><div class="lbl">Direction</div><div class="val" id="dir">—</div></div>
    <div class="card"><div class="lbl">Volatility</div><div class="val" id="vol">—</div></div>
    <div class="card"><div class="lbl">Bull / Bear</div><div class="val small" id="bbn">—</div></div>
    <div class="card"><div class="lbl">Active Setups</div><div class="val" id="active-count">—</div></div>
    <div class="card"><div class="lbl">Strongest</div><div class="val small" id="strongest">—</div></div>
  </div>

  <div id="tab-overview">
    <div class="grid">
      <div class="panel">
        <h2><span>Professional Chart</span><span class="small muted" id="chart-info">—</span></h2>
        <div class="toggles" style="margin-bottom:8px">
          <label><input type="checkbox" id="ind-ema" checked onchange="toggleIndicator('ema')"> EMA</label>
          <label><input type="checkbox" id="ind-vwap" checked onchange="toggleIndicator('vwap')"> VWAP</label>
          <label><input type="checkbox" id="ind-rsi" checked onchange="toggleIndicator('rsi')"> RSI</label>
          <label><input type="checkbox" id="ind-macd" checked onchange="toggleIndicator('macd')"> MACD</label>
          <label><input type="checkbox" id="ind-sr" checked onchange="toggleIndicator('sr')"> S/R</label>
        </div>
        <div class="chart-box">
          <div class="legend" id="legend">Loading chart...</div>
          <div id="chart"></div>
          <div id="rsi-chart"></div>
          <div id="macd-chart"></div>
        </div>
        <div class="note">Real exchange OHLCV only. No fake/random candles. Indicators: EMA 9/20/50/200, VWAP, RSI, MACD, Volume, S/R, Entry/SL/TP.</div>
      </div>
      <div class="panel">
        <h2><span>Top Opportunities</span><span class="small muted">strongest first</span></h2>
        <div style="overflow:auto;max-height:660px">
          <table><thead><tr><th>Pair</th><th>Dir</th><th>Strategy</th><th>Entry</th><th>R:R</th><th>Score</th><th>TF</th><th></th></tr></thead>
          <tbody id="top-body"><tr><td colspan="8" class="muted">Loading...</td></tr></tbody></table>
        </div>
      </div>
    </div>
  </div>

  <div id="tab-setups" style="display:none">
    <div class="panel">
      <h2>All Setups Explorer <span class="small muted">real strategy conditions only</span></h2>
      <div class="controls" id="status-chips" style="margin-bottom:8px"></div>
      <div class="controls">
        <select id="f-sort"><option value="strongest">Strongest confidence</option><option value="highest_rr">Best risk/reward</option><option value="newest">Newest setups</option><option value="lowest_age">Lowest signal age</option></select>
        <select id="f-dir"><option value="">Long & Short</option><option value="LONG">Long</option><option value="SHORT">Short</option></select>
        <select id="f-status"><option value="">All Status</option><option value="ACTIVE">Active</option><option value="TP1">TP1 Hit</option><option value="TP2">TP2 Hit</option><option value="TP3">TP3 Hit</option><option value="SL_HIT">SL Hit</option><option value="EXPIRED_CANCELLED">Expired/Cancelled</option><option value="COMPLETED">All Completed</option></select>
        <select id="f-tf"><option value="">All Timeframes</option><option>1m</option><option>5m</option><option>15m</option><option>1h</option><option>4h</option><option>1d</option></select>
        <input id="f-sym" placeholder="Symbol">
        <input id="f-q" placeholder="Search pairs">
        <input id="f-strat" placeholder="Strategy">
        <select id="f-exchange"><option value="">All Exchanges</option><option value="BINANCE">Binance</option><option value="NSE">NSE</option><option value="BSE">BSE</option></select>
        <input id="f-minq" type="number" min="0" max="100" placeholder="Min score" style="width:100px">
        <button class="btn" onclick="loadSetups()">Apply</button>
      </div>
      <div style="overflow:auto"><table><thead><tr><th>#</th><th>Pair</th><th>Dir</th><th>Strategy</th><th>Current</th><th>Entry</th><th>SL</th><th>TP1</th><th>R:R</th><th>Conf</th><th>TF</th><th>Status</th><th>P&L%</th><th>Age</th><th>Updated</th><th></th></tr></thead>
      <tbody id="setups-body"><tr><td colspan="16" class="muted">Loading...</td></tr></tbody></table></div>
      <div id="detail" class="panel" style="margin-top:12px;display:none">
        <h2 id="d-title">Setup Detail</h2>
        <div class="split">
          <div class="chart-box"><div class="legend" id="d-legend">—</div><div id="d-chart" style="height:320px"></div></div>
          <div>
            <div class="dgrid" id="d-grid"></div>
            <div class="box" style="margin-top:10px"><div class="k">Why generated</div><div class="v small" id="d-why">—</div></div>
            <div class="box" style="margin-top:10px"><div class="k">Invalidation / Risk</div><div class="v small" id="d-risk">—</div></div>
          </div>
        </div>
        <div class="note" id="d-note">—</div>
      </div>
    </div>
  </div>

  <div id="tab-extra" style="display:none">
    <div id="extra-scanner" class="panel" style="display:none">
      <h2>Market Scanner <span class="small muted" id="scanner-meta">—</span></h2>
      <div style="overflow:auto"><table><thead><tr><th>Symbol</th><th>Price</th><th>24h%</th><th>Quote Vol</th><th>Liquidity</th><th>Strongest Setup</th></tr></thead><tbody id="scanner-body"><tr><td colspan="6" class="muted">Loading...</td></tr></tbody></table></div>
    </div>
    <div id="extra-analytics" class="panel" style="display:none">
      <h2>Strategy Analytics</h2>
      <div id="analytics-box" class="muted">Loading...</div>
    </div>
    <div id="extra-settings" class="panel" style="display:none">
      <h2>Settings</h2>
      <div id="settings-box" class="muted">Loading...</div>
    </div>
  </div>
</div>
<script>
const $=id=>document.getElementById(id);
let market='crypto', tf='5m', symbol='BTCUSDT', chart=null, candle=null, volume=null, ema9=null, ema20=null, ema50=null, ema200=null, vwap=null;
let rsiChart=null,rsiSeries=null,macdChart=null,macdHist=null,macdLine=null,macdSig=null;
let dChart=null,dCandle=null,dLines=[];
let lastCandles=[], srLines=[], priceLine=null, chartMeta=null;
let indicatorState={ema:true,vwap:true,rsi:true,macd:true,sr:true};

const TFs=['1m','3m','5m','15m','30m','1h','4h','1d'];
const CRYPTO=['BTCUSDT','ETHUSDT','SOLUSDT','BNBUSDT','XRPUSDT','ADAUSDT','DOGEUSDT','AVAXUSDT'];
const INDIAN=['NIFTY50','BANKNIFTY','RELIANCE','TCS','INFY','HDFCBANK'];

function initTf(){ $('tf-btns').innerHTML=TFs.map(t=>`<button class="btn ${t===tf?'active':''}" data-tf="${t}" onclick="setTf('${t}')">${t}</button>`).join(''); }
function initSymbols(){ const list=market==='crypto'?CRYPTO:INDIAN; $('symbol').innerHTML=list.map(s=>`<option value="${s}" ${s===symbol?'selected':''}>${s}</option>`).join(''); }
function setMarket(m){ market=m; symbol=m==='crypto'?'BTCUSDT':'NIFTY50'; $('m-crypto').classList.toggle('active',m==='crypto'); $('m-indian').classList.toggle('active',m==='indian'); initSymbols(); $('instrument-cards').innerHTML=''; clearChartLines(); lastCandles=[]; loadAll(); }
function setTf(t){ tf=t; document.querySelectorAll('#tf-btns .btn').forEach(b=>b.classList.toggle('active',b.dataset.tf===t)); loadChart(); loadOverview(); }
function onSymbolChange(){ symbol=$('symbol').value; loadChart(); }
function showTab(t){ ['overview','setups'].forEach(x=>{ $('tab-'+x).style.display=x===t?'block':'none'; $('t-'+x).classList.toggle('active',x===t); }); if(t==='setups') loadSetups(); if(t==='overview'){ loadChart(); setTimeout(()=>resizeCharts(),50); } }
function fmt(n,d=2){ if(n===null||n===undefined||Number.isNaN(+n)) return '—'; return (+n).toLocaleString(undefined,{maximumFractionDigits:d}); }
function pill(d){ d=(d||'').toUpperCase(); return `<span class="pill ${d==='LONG'?'long':'short'}">${d}</span>`; }
async function api(path,opts){ const r=await fetch(path,opts); return r.json(); }
function toSec(ts){ const t=new Date(ts).getTime(); return Math.floor(t/1000); }

function emaCalc(vals,p){ let k=2/(p+1), out=[], prev=vals[0]; for(let i=0;i<vals.length;i++){ prev = i===0?vals[0] : vals[i]*k + prev*(1-k); out.push(prev);} return out; }
function sma(vals,p){ return vals.map((_,i)=> i<p-1?null: vals.slice(i-p+1,i+1).reduce((a,b)=>a+b,0)/p); }
function rsiCalc(vals,p=14){ let out=Array(vals.length).fill(null), gains=0,losses=0; for(let i=1;i<=p && i<vals.length;i++){ let d=vals[i]-vals[i-1]; gains+=Math.max(d,0); losses+=Math.max(-d,0);} let ag=gains/p, al=losses/p; out[p]=al===0?100:100-100/(1+ag/al);
 for(let i=p+1;i<vals.length;i++){ let d=vals[i]-vals[i-1]; ag=(ag*(p-1)+Math.max(d,0))/p; al=(al*(p-1)+Math.max(-d,0))/p; out[i]=al===0?100:100-100/(1+ag/al);} return out; }
function macdCalc(vals){ const e12=emaCalc(vals,12), e26=emaCalc(vals,26); const macd=e12.map((v,i)=>v-e26[i]); const sig=emaCalc(macd,9); const hist=macd.map((v,i)=>v-sig[i]); return {macd,sig,hist}; }
function vwapCalc(candles){ let pv=0,vv=0; return candles.map(c=>{ const tp=(+c.high + +c.low + +c.close)/3; const v=+c.volume||0; pv+=tp*v; vv+=v; return vv?pv/vv:+c.close; }); }
function srLevels(candles){ if(candles.length<20) return []; const highs=candles.map(c=>+c.high), lows=candles.map(c=>+c.low), last=+candles[candles.length-1].close;
 const recentHigh=Math.max(...highs.slice(-60)); const recentLow=Math.min(...lows.slice(-60)); return [{p:recentHigh,c:'#ef444480',t:'Resistance'},{p:recentLow,c:'#22c55e80',t:'Support'}]; }

function ensureCharts(){
  if(chart) return;
  const opts={layout:{background:{color:'#0f172a'},textColor:'#90a4c2'},grid:{vertLines:{color:'#1d2b42'},horzLines:{color:'#1d2b42'}},crosshair:{mode:1},rightPriceScale:{borderColor:'#243754'},timeScale:{borderColor:'#243754',timeVisible:true,secondsVisible:false}};
  chart=LightweightCharts.createChart($('chart'),{...opts,height:420});
  candle=chart.addCandlestickSeries({upColor:'#22c55e',downColor:'#ef4444',borderVisible:false,wickUpColor:'#22c55e',wickDownColor:'#ef4444'});
  volume=chart.addHistogramSeries({priceFormat:{type:'volume'},priceScaleId:'vol'});
  chart.priceScale('vol').applyOptions({scaleMargins:{top:0.82,bottom:0}});
  ema9=chart.addLineSeries({color:'#38bdf8',lineWidth:1,title:'EMA9'});
  ema20=chart.addLineSeries({color:'#f59e0b',lineWidth:1,title:'EMA20'});
  ema50=chart.addLineSeries({color:'#a78bfa',lineWidth:1,title:'EMA50'});
  ema200=chart.addLineSeries({color:'#e879f9',lineWidth:1,title:'EMA200'});
  vwap=chart.addLineSeries({color:'#22d3ee',lineWidth:1,lineStyle:2,title:'VWAP'});
  rsiChart=LightweightCharts.createChart($('rsi-chart'),{...opts,height:110}); rsiSeries=rsiChart.addLineSeries({color:'#f59e0b',lineWidth:1.5});
  rsiSeries.createPriceLine({price:70,color:'#ef444466',lineWidth:1,lineStyle:2}); rsiSeries.createPriceLine({price:30,color:'#22c55e66',lineWidth:1,lineStyle:2});
  macdChart=LightweightCharts.createChart($('macd-chart'),{...opts,height:120}); macdHist=macdChart.addHistogramSeries({}); macdLine=macdChart.addLineSeries({color:'#38bdf8',lineWidth:1}); macdSig=macdChart.addLineSeries({color:'#f59e0b',lineWidth:1});

  const sync = (src, dst)=> src.timeScale().subscribeVisibleLogicalRangeChange(r=>{ if(r) try{dst.timeScale().setVisibleLogicalRange(r)}catch(e){} });
  sync(chart,rsiChart); sync(chart,macdChart); sync(rsiChart,chart); sync(macdChart,chart);
  chart.subscribeCrosshairMove(param=>updateLegend(param));
  window.addEventListener('resize', resizeCharts);
}
function resizeCharts(){ if(!chart) return; const w=$('chart').parentElement.clientWidth; chart.applyOptions({width:w}); rsiChart.applyOptions({width:w}); macdChart.applyOptions({width:w}); }
function updateLegend(param){ if(!param || !param.time || !lastCandles.length){ $('legend').innerHTML=`${symbol} ${tf} • Real OHLCV`; return; }
  const c=param.seriesData.get(candle); if(!c) return; const i=lastCandles.findIndex(x=>x.time===param.time); const cls=lastCandles[i]?.close;
  const e9=i>=0?emaCalc(lastCandles.map(x=>x.close),9)[i]:null; const e20=i>=0?emaCalc(lastCandles.map(x=>x.close),20)[i]:null; const e50=i>=0?emaCalc(lastCandles.map(x=>x.close),50)[i]:null;
  $('legend').innerHTML=`<strong>${symbol}</strong> ${tf} <span class="muted">O</span> ${fmt(c.open,4)} <span class="muted">H</span> ${fmt(c.high,4)} <span class="muted">L</span> ${fmt(c.low,4)} <span class="muted">C</span> ${fmt(c.close,4)} <span style="color:#38bdf8">EMA9 ${fmt(e9,2)}</span> <span style="color:#f59e0b">EMA20 ${fmt(e20,2)}</span> <span style="color:#a78bfa">EMA50 ${fmt(e50,2)}</span>`;
}

async function loadChart(){
  ensureCharts(); resizeCharts();
  $('chart-info').textContent=`${symbol} • ${tf} • real data`;
  const d=await api(`/api/live?symbol=${encodeURIComponent(symbol)}&timeframe=${tf}&market=${market}`);
  const raw=(d.candles||[]).filter(c=>c && c.timestamp && c.is_closed!==false);
  const candles=raw.map(c=>({time:toSec(c.timestamp),open:+c.open,high:+c.high,low:+c.low,close:+c.close,volume:+c.volume||0})).filter(c=>[c.time,c.open,c.high,c.low,c.close].every(Number.isFinite));
  // dedupe by time
  const seen=new Set(); const uniq=[]; for(const c of candles){ if(seen.has(c.time)) continue; seen.add(c.time); uniq.push(c); }
  lastCandles=uniq;
  if(!uniq.length){ $('legend').innerHTML=`No real OHLCV data for ${symbol} ${tf}. ${d.error||d.data_status||''}`; return; }
  candle.setData(uniq.map(c=>({time:c.time,open:c.open,high:c.high,low:c.low,close:c.close})));
  volume.setData(uniq.map(c=>({time:c.time,value:c.volume,color:c.close>=c.open?'rgba(34,197,94,.45)':'rgba(239,68,68,.45)'})));
  const closes=uniq.map(c=>c.close);
  const setLine=(s,arr)=>s.setData(uniq.map((c,i)=>arr[i]==null?null:{time:c.time,value:+arr[i]}).filter(Boolean));
  setLine(ema9,emaCalc(closes,9)); setLine(ema20,emaCalc(closes,20)); setLine(ema50,emaCalc(closes,50)); setLine(ema200,emaCalc(closes,200)); setLine(vwap,vwapCalc(uniq));
  const r=rsiCalc(closes,14); rsiSeries.setData(uniq.map((c,i)=>r[i]==null?null:{time:c.time,value:+r[i]}).filter(Boolean));
  const m=macdCalc(closes); macdHist.setData(uniq.map((c,i)=>({time:c.time,value:+m.hist[i],color:m.hist[i]>=0?'rgba(34,197,94,.6)':'rgba(239,68,68,.6)'})));
  macdLine.setData(uniq.map((c,i)=>({time:c.time,value:+m.macd[i]}))); macdSig.setData(uniq.map((c,i)=>({time:c.time,value:+m.sig[i]})));
  // S/R + current price lines: remove old handles first to prevent repeated labels
  clearChartLines();
  try{
    if(indicatorState.sr){
      srLines.push(candle.createPriceLine({price:Math.max(...uniq.slice(-60).map(c=>c.high)),color:'#ef444480',lineWidth:1,lineStyle:2,title:'R'}));
      srLines.push(candle.createPriceLine({price:Math.min(...uniq.slice(-60).map(c=>c.low)),color:'#22c55e80',lineWidth:1,lineStyle:2,title:'S'}));
    }
    priceLine=candle.createPriceLine({price:uniq[uniq.length-1].close,color:'#38bdf8',lineWidth:1,lineStyle:3,title:'Last'});
  }catch(e){}
  applyIndicatorVisibility();
  chart.timeScale().fitContent();
  const src=d.source_timestamp_utc||d.exchange_timestamp_utc||uniq[uniq.length-1].timestamp;
  chartMeta={symbol,market,timeframe:tf,source:src,feed:d.status||d.data_status||'—',provider:d.provider||'—'};
  $('chart-info').textContent=`${symbol} • ${tf} • ${d.provider||'exchange'} • ${src?new Date(src).toLocaleTimeString():'—'}`;
  $('legend').innerHTML=`${symbol} ${tf} • Real OHLCV • ${uniq.length} candles`;
}

function feedClass(st){ st=String(st||'').toUpperCase(); if(st==='LIVE') return 'ok'; if(st==='DELAYED'||st==='MARKET_CLOSED') return 'warn'; if(st==='STALE'||st==='DISCONNECTED'||st==='ERROR') return 'bad'; return 'warn'; }
function setBanner(msg,kind){ const b=$('banner'); if(!msg){b.style.display='none';return;} b.style.display='block'; b.className='banner '+(kind||''); b.textContent=msg; }
async function loadOverview(){
  try{
    const d=await api('/api/market_overview?market='+market);
    const instruments=d.instruments||[];
    $('instrument-cards').innerHTML=instruments.map(i=>{
      const src=i.source_timestamp_utc? new Date(i.source_timestamp_utc).toLocaleTimeString():'—';
      const age=i.data_age_seconds!=null? ` • ${Math.round(i.data_age_seconds)}s age`:'';
      return `<div class="card"><div class="lbl">${i.symbol||i.instrument||'—'} <span class="small muted">${i.provider||''}</span></div><div class="val ${feedClass(i.feed_state)}">${fmt(i.price,4)}</div><div class="small muted">${i.feed_state||'—'}${age} • ${src}</div></div>`;
    }).join('') || '<div class="card muted">No market data for this instrument.</div>';
    $('dir').textContent=d.overall_direction||'—'; $('dir').className='val '+(d.overall_direction==='BULLISH'?'ok':d.overall_direction==='BEARISH'?'bad':'');
    $('vol').textContent=d.market_volatility||'—';
    $('bbn').innerHTML=`<span class="ok">${d.bullish||0}</span> / <span class="bad">${d.bearish||0}</span> / <span class="muted">${d.neutral||0}</span>`;
    const st=d.feed_state||d.feed_status||'CONNECTING';
    $('feed').textContent=st; $('feed').className='badge '+feedClass(st);
    const lu=d.last_update? new Date(d.last_update).toLocaleTimeString():'—';
    $('updated').textContent='Last update: '+lu+' • Market: '+(d.market_status||'—');
    $('feed-health').textContent='Feed: '+st+' • '+(d.provider||'—'); $('feed-health').className='badge '+feedClass(st);
    const sc=d.scanner||{};
    $('scan-status').textContent='Scanner: '+(sc.state||'UNKNOWN')+' • Evaluated: '+(sc.instruments_evaluated||0)+' • Next: '+(sc.next_scan_at?new Date(sc.next_scan_at).toLocaleTimeString():'—');
    if(!autoRefresh) setBanner('Auto Refresh is OFF — live updates are paused. Use Refresh Now for a manual update.','bad');
    else if(st==='DISCONNECTED'||st==='ERROR') setBanner('Data feed disconnected/error. Showing last received values only; no new signals until the feed recovers.','bad');
    else if(st==='STALE') setBanner('Market data is stale ('+(d.data_age_seconds!=null?Math.round(d.data_age_seconds)+'s':'unknown age')+'). Waiting for fresh candles.','warn');
    else if(st==='MARKET_CLOSED') setBanner('NSE session closed. Displaying last-session data, not a live opportunity.','warn');
    else setBanner('');
    const s=await api('/api/setups?sort=strongest&limit=12&market='+market);
    const rows=s.setups||[]; $('active-count').textContent=rows.filter(r=>['WAITING_FOR_ENTRY','ACTIVE','TRIGGERED','DETECTED','TARGET_1_HIT','TARGET_2_HIT'].includes(r.status)).length;
    $('strongest').textContent=rows[0]? `${rows[0].symbol} ${fmt(rows[0].quality_score,1)}`:'—';
    $('top-body').innerHTML=rows.map(r=>`<tr onclick="openDetail('${r.setup_id}')"><td><strong>${r.symbol}</strong></td><td>${pill(r.direction)}</td><td class="small">${r.strategy||''}</td><td>${fmt(r.entry_price,4)}</td><td>${fmt(r.risk_reward,2)}</td><td><strong>${fmt(r.quality_score,1)}</strong></td><td>${r.timeframe||''}</td><td><button class="btn" style="padding:4px 8px;font-size:.72rem">View</button></td></tr>`).join('')||'<tr><td colspan="8" class="muted">NO VALID SETUP — WAITING FOR CONFIRMATION.</td></tr>';
  }catch(e){ $('feed').textContent='DISCONNECTED'; $('feed').className='badge bad'; $('feed-health').textContent='Feed: ERROR'; $('feed-health').className='badge bad'; setBanner('Overview API request failed. Live data may be unavailable.','bad'); }
}
function setStatusFilter(v){ $('f-status').value=v; loadSetups(); }
async function loadSetups(){
  const sortVal = $('f-sort')?$('f-sort').value:'strongest';
  const qs=new URLSearchParams({sort:sortVal,limit:'100',market,direction:$('f-dir').value,status:$('f-status').value,timeframe:$('f-tf').value,symbol:$('f-sym').value,strategy:$('f-strat').value,q:$('f-q').value,exchange:$('f-exchange').value,min_quality:$('f-minq').value||'0'});
  const d=await api('/api/setups?'+qs); const rows=d.setups||[];
  const counts=d.status_counts||{}; const cur=$('f-status').value||'';
  const chips=[['','All', (counts.ACTIVE||0)+(counts.TP1||0)+(counts.TP2||0)+(counts.TP3||0)+(counts.SL_HIT||0)+(counts.EXPIRED_CANCELLED||0)],['ACTIVE','Active',counts.ACTIVE||0],['TP1','TP1 Hit',counts.TP1||0],['TP2','TP2 Hit',counts.TP2||0],['TP3','TP3 Hit',counts.TP3||0],['SL_HIT','SL Hit',counts.SL_HIT||0],['EXPIRED_CANCELLED','Expired/Cancelled',counts.EXPIRED_CANCELLED||0]];
  $('status-chips').innerHTML=chips.map(([v,l,c])=>`<button class="btn ${cur===v?'active':''}" onclick="setStatusFilter('${v}')">${l} <span class="muted">(${c})</span></button>`).join('');
  $('setups-body').innerHTML=rows.map((s,i)=>{ const pnl=s.unrealized_pnl_pct; const pnlCls=pnl==null?'muted':(+pnl>=0?'ok':'bad'); const age=s.setup_age_minutes!=null?fmt(s.setup_age_minutes,0)+'m':'—';
    const upd=s.last_market_update_at? new Date(s.last_market_update_at).toLocaleTimeString():(s.last_updated?new Date(s.last_updated).toLocaleTimeString():'—');
    return `<tr onclick="openDetail('${s.setup_id}')"><td>${i+1}</td><td><strong>${s.symbol}</strong><div class="small muted">${s.exchange||''}</div></td><td>${pill(s.direction)}</td><td class="small">${s.strategy||''}</td><td>${fmt(s.current_market_price??s.last_market_price,4)}</td><td>${fmt(s.entry_price,4)}</td><td>${fmt(s.stop_loss,4)}</td><td>${fmt(s.target_1,4)}</td><td>${fmt(s.risk_reward,2)}</td><td><strong>${fmt(s.quality_score,1)}</strong></td><td>${s.timeframe||''}</td><td class="small">${s.status||''}</td><td class="${pnlCls}">${pnl==null?'—':fmt(pnl,2)+'%'}</td><td class="small muted">${age}</td><td class="small muted">${upd}</td><td><button class="btn" style="padding:4px 8px;font-size:.72rem">View</button></td></tr>`; }).join('')||'<tr><td colspan="16" class="muted">NO VALID SETUPS CURRENTLY.</td></tr>';
}
async function openDetail(id){
  showTab('setups'); $('detail').style.display='block'; $('d-grid').innerHTML='<div class="muted">Loading...</div>';
  const s=await api('/api/setup?id='+encodeURIComponent(id)); if(s.error){$('d-grid').innerHTML='<div class="muted">Not found</div>'; return;}
  $('d-title').textContent=`${s.symbol} ${s.direction} • ${s.strategy} • ${s.timeframe} • Score ${fmt(s.quality_score,1)}`;
  const ind=s.indicators||{}, va=s.volume_analysis||{};
  $('d-grid').innerHTML=`
    <div class="box"><div class="k">Entry</div><div class="v">${fmt(s.entry_price,6)}</div></div>
    <div class="box"><div class="k">Stop Loss</div><div class="v bad">${fmt(s.stop_loss,6)}</div></div>
    <div class="box"><div class="k">TP1 / TP2 / TP3</div><div class="v ok">${fmt(s.target_1,4)} / ${fmt(s.target_2,4)} / ${fmt(s.target_3,4)}</div></div>
    <div class="box"><div class="k">R:R / Status</div><div class="v">${fmt(s.risk_reward,2)} • ${s.status}</div></div>
    <div class="box"><div class="k">Confidence / Probability</div><div class="v">${fmt((s.confidence||0)*100,1)}% ${s.calibrated_probability? '/ '+fmt(s.calibrated_probability*100,1)+'% cal.':'/ N/A (not calibrated)'}</div></div>
    <div class="box"><div class="k">Trend / MTF</div><div class="v">${s.trend_confirmation||'—'} • MTF ${s.mtf_confirmed?'confirmed':'not confirmed'}</div></div>
    <div class="box"><div class="k">RSI / MACD</div><div class="v">${fmt(ind.rsi,1)} / ${fmt(ind.macd_hist,6)}</div></div>
    <div class="box"><div class="k">Volume Ratio</div><div class="v">${fmt(va.volume_ratio,2)}x ${s.unusual_activity?.unusual?'• Unusual':''}</div></div>`;
  $('d-why').textContent=(s.explanation||[]).join('\n')||'—';
  $('d-risk').textContent=[...(s.invalidation||[]).map(x=>'Invalidation: '+x), ...(s.conflicts||[]).map(x=>'Conflict: '+x), ...(s.risks||[]).map(x=>'Risk: '+x)].join('\n')||'—';
  $('d-note').textContent=`Model: ${s.model_version||'best trained specialists'} • Created ${s.created_at||'—'} • Paper mode, no guaranteed profit.`;
  renderDetailChart(s);
}
async function renderDetailChart(s){
  try{
    const d=await api(`/api/live?symbol=${encodeURIComponent(s.symbol)}&timeframe=${s.timeframe||tf}&market=${market}`);
    const raw=(d.candles||[]).filter(c=>c && c.is_closed!==false).map(c=>({time:toSec(c.timestamp),open:+c.open,high:+c.high,low:+c.low,close:+c.close})).filter(c=>Number.isFinite(c.time));
    const seen=new Set(), uniq=[]; for(const c of raw){ if(seen.has(c.time)) continue; seen.add(c.time); uniq.push(c); }
    if(!uniq.length) return;
    if(dChart){ dChart.remove(); dChart=null; }
    dChart=LightweightCharts.createChart($('d-chart'),{height:320,layout:{background:{color:'#0f172a'},textColor:'#90a4c2'},grid:{vertLines:{color:'#1d2b42'},horzLines:{color:'#1d2b42'}},timeScale:{timeVisible:true}});
    dCandle=dChart.addCandlestickSeries({upColor:'#22c55e',downColor:'#ef4444',borderVisible:false,wickUpColor:'#22c55e',wickDownColor:'#ef4444'});
    dCandle.setData(uniq);
    [{p:s.entry_price,c:'#38bdf8',t:'Entry'},{p:s.stop_loss,c:'#ef4444',t:'SL'},{p:s.target_1,c:'#22c55e',t:'TP1'},{p:s.target_2,c:'#22c55e',t:'TP2'},{p:s.target_3,c:'#22c55e',t:'TP3'}].forEach(l=>{ if(Number.isFinite(+l.p)) try{dCandle.createPriceLine({price:+l.p,color:l.c,lineWidth:1,lineStyle:2,axisLabelVisible:true,title:l.t});}catch(e){} });
    dChart.timeScale().fitContent();
    $('d-legend').textContent=`${s.symbol} ${s.timeframe} • live real OHLCV`;
  }catch(e){}
}

initTf(); initSymbols(); loadAll();
let autoRefresh=true, refreshMs=45000, refreshTimer=null;
function applyTheme(t){ document.documentElement.setAttribute('data-theme',t); localStorage.setItem('cp_theme',t); $('theme-btn').textContent=t==='light'?'Dark Mode':'Light Mode'; applyChartTheme(); }
function applyChartTheme(){ if(!chart) return; const dark=(localStorage.getItem('cp_theme')||'dark')!=='light'; const bg=dark?'#0f172a':'#ffffff', grid=dark?'#1d2b42':'#e2e8f0', text=dark?'#90a4c2':'#475569'; const opts={layout:{background:{color:bg},textColor:text},grid:{vertLines:{color:grid},horzLines:{color:grid}}}; chart.applyOptions(opts); rsiChart.applyOptions(opts); macdChart.applyOptions(opts); }
function toggleIndicator(k){ indicatorState[k]=$('ind-'+k).checked; localStorage.setItem('cp_indicators',JSON.stringify(indicatorState)); applyIndicatorVisibility(); }
function applyIndicatorVisibility(){ if(!chart) return; try{ ema9.applyOptions({visible:indicatorState.ema}); ema20.applyOptions({visible:indicatorState.ema}); ema50.applyOptions({visible:indicatorState.ema}); ema200.applyOptions({visible:indicatorState.ema}); vwap.applyOptions({visible:indicatorState.vwap}); rsiChart.applyOptions({visible:indicatorState.rsi}); macdChart.applyOptions({visible:indicatorState.macd}); }catch(e){} $('rsi-chart').style.display=indicatorState.rsi?'block':'none'; $('macd-chart').style.display=indicatorState.macd?'block':'none'; if(!indicatorState.sr) clearSRLines(); }
function clearSRLines(){ if(!candle) return; srLines.forEach(l=>{try{candle.removePriceLine(l)}catch(e){}}); srLines=[]; }
function clearChartLines(){ clearSRLines(); if(candle&&priceLine){try{candle.removePriceLine(priceLine)}catch(e){}} priceLine=null; }
function toggleTheme(){ applyTheme((localStorage.getItem('cp_theme')||'dark')==='dark'?'light':'dark'); }
function refreshNow(){ loadOverview(); loadChart(); loadSetups(); }
function setRefreshInterval(){ refreshMs=parseInt($('refresh-interval').value||'45000',10); localStorage.setItem('cp_refresh_ms',String(refreshMs)); if(autoRefresh) startAutoRefresh(); }
function startAutoRefresh(){ if(refreshTimer) clearInterval(refreshTimer); if(!autoRefresh) return; refreshTimer=setInterval(()=>{ loadOverview(); if($('tab-overview').style.display!=='none') loadChart(); }, refreshMs); }
function toggleAutoRefresh(){ autoRefresh=!autoRefresh; localStorage.setItem('cp_auto',autoRefresh?'1':'0'); $('auto-btn').textContent='Auto Refresh: '+(autoRefresh?'ON':'OFF'); $('auto-btn').classList.toggle('active',autoRefresh); startAutoRefresh(); if(autoRefresh) loadOverview(); else setBanner('Auto Refresh is OFF — live updates are paused. Use Refresh Now for a manual update.','bad'); }
function navTo(name){
  document.querySelectorAll('#main-nav .btn').forEach(b=>b.classList.toggle('active',b.dataset.nav===name));
  const showOverview=['overview','scanner','analytics','settings'].includes(name);
  $('tab-overview').style.display=showOverview?'block':'none';
  $('tab-setups').style.display=(name==='overview'||name==='scanner'||name==='analytics'||name==='settings')?'none':'block';
  $('tab-extra').style.display=(name==='scanner'||name==='analytics'||name==='settings')?'block':'none';
  ['scanner','analytics','settings'].forEach(x=>{ const el=$('extra-'+x); if(el) el.style.display=(name===x)?'block':'none'; });
  if(name==='live'){ $('f-status').value='ACTIVE'; $('f-sort').value='newest'; loadSetups(); }
  if(name==='strongest'){ $('f-status').value='ACTIVE'; $('f-sort').value='strongest'; loadSetups(); }
  if(name==='active'){ $('f-status').value=''; $('f-sort').value='newest'; loadSetups(); }
  if(name==='overview'){ loadChart(); loadOverview(); }
  if(name==='scanner'){ loadScannerPanel(); }
  if(name==='analytics'){ loadAnalyticsPanel(); }
  if(name==='settings'){ loadSettingsPanel(); }
}
async function loadScannerPanel(){ try{ const d=await api('/api/coin_scanner?market='+market+'&limit=50'); const rows=d.pairs||[]; $('scanner-body').innerHTML=rows.map(p=>`<tr><td><strong>${p.symbol}</strong></td><td>${fmt(p.price,4)}</td><td>${fmt(p.change_pct_24h,2)}%</td><td>${fmt(p.quote_volume_24h,0)}</td><td>${p.liquidity_tier||''}</td><td class="small">${p.strongest_setup? (p.strongest_setup.direction+' '+p.strongest_setup.strategy+' '+fmt(p.strongest_setup.quality_score,1)):'—'}</td></tr>`).join('')||'<tr><td colspan="6" class="muted">No pairs.</td></tr>'; $('scanner-meta').textContent=`Eligible: ${d.total_eligible||0} • Source: ${d.source||''} • Stale: ${d.stale?'yes':'no'}`; }catch(e){ $('scanner-body').innerHTML='<tr><td colspan="6" class="muted">Scanner unavailable.</td></tr>'; } }
async function loadAnalyticsPanel(){ try{ const d=await api('/api/performance'); $('analytics-box').innerHTML=`<div class="dgrid"><div class="box"><div class="k">Total setups</div><div class="v">${d.total||0}</div></div><div class="box"><div class="k">Active</div><div class="v">${d.active||0}</div></div><div class="box"><div class="k">Win rate</div><div class="v">${d.win_rate!=null?fmt(d.win_rate,1)+'%':'—'}</div></div><div class="box"><div class="k">Net P&L %</div><div class="v">${d.net_pnl_pct!=null?fmt(d.net_pnl_pct,2)+'%':'—'}</div></div></div><div class="note">Performance is based on verified stored records (PAPER/BACKTESTED separation where available). Active trades are not counted as wins.</div>`; }catch(e){ $('analytics-box').innerHTML='<div class="muted">Analytics unavailable.</div>'; } }
function loadSettingsPanel(){ $('settings-box').innerHTML=`<div class="dgrid"><div class="box"><div class="k">Auto Refresh</div><div class="v">${autoRefresh?'ON':'OFF'}</div></div><div class="box"><div class="k">Refresh Interval</div><div class="v">${Math.round(refreshMs/1000)}s</div></div><div class="box"><div class="k">Theme</div><div class="v">${localStorage.getItem('cp_theme')||'dark'}</div></div><div class="box"><div class="k">Data Mode</div><div class="v">Real market data only (no simulated values)</div></div></div><div class="note">Model training, raw datasets, and technical diagnostics are kept in backend/admin scope, not the main trading UI. API keys must remain in environment variables.</div>`; }
function loadAll(){ loadOverview(); loadChart(); loadSetups(); }
(function init(){ try{ const savedInd=JSON.parse(localStorage.getItem('cp_indicators')||'null'); if(savedInd) indicatorState={...indicatorState,...savedInd}; Object.keys(indicatorState).forEach(k=>{ if($('ind-'+k)) $('ind-'+k).checked=indicatorState[k]; }); }catch(e){}
 applyTheme(localStorage.getItem('cp_theme')||'dark'); const savedMs=parseInt(localStorage.getItem('cp_refresh_ms')||'45000',10); refreshMs=savedMs; $('refresh-interval').value=String(savedMs); autoRefresh=(localStorage.getItem('cp_auto')||'1')==='1'; $('auto-btn').textContent='Auto Refresh: '+(autoRefresh?'ON':'OFF'); $('auto-btn').classList.toggle('active',autoRefresh); initTf(); initSymbols(); loadAll(); startAutoRefresh(); })();
</script></body></html>"""


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------
class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        return  # quiet

    def _send_security(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")

    def do_GET(self):
        ip = self.client_address[0]
        if not _rate_ok(ip):
            return _json(self, {"error": "rate_limited"}, 429)
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        try:
            if path == "/" or path == "/index.html":
                payload = HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self._send_security()
                self.end_headers()
                self.wfile.write(payload)
                return
            if path == "/lightweight-charts.js":
                js_path = ROOT / "dashboard" / "lightweight-charts.js"
                if js_path.exists():
                    payload = js_path.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/javascript; charset=utf-8")
                    self.send_header("Cache-Control", "public, max-age=86400")
                    self._send_security()
                    self.end_headers()
                    self.wfile.write(payload)
                    return
            if path == "/api/market_overview": return _json(self, api_market_overview(qs.get("market", ["crypto"])[0]))
            if path == "/api/setups": return _json(self, api_setups(qs))
            if path == "/api/setup": return _json(self, api_setup_detail(qs.get("id", [""])[0]))
            if path == "/api/coin_scanner": return _json(self, api_coin_scanner(qs))
            if path == "/api/performance": return _json(self, api_performance())
            if path == "/api/notifications": return _json(self, api_notifications(qs))
            if path == "/api/watchlist": return _json(self, api_watchlist())
            if path == "/api/watchlist_opportunities":
                with _scan_lock: cache = dict(_scan_cache)
                return _json(self, {"items": cache.get("watchlist", [])[:30]})
            if path == "/api/scan_status":
                return _json(self, _scanner_status())
            if path == "/api/stream":
                # SSE - lightweight status push
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self._send_security()
                self.end_headers()
                for _ in range(30):  # 30 ticks max per connection
                    with _scan_lock: cache = dict(_scan_cache)
                    msg = json.dumps({"type":"status","last_scan_at":cache["last_scan_at"],"scanning":cache["scanning"],"feed_status":cache["feed_status"]})
                    self.wfile.write(f"data: {msg}\n\n".encode())
                    self.wfile.flush()
                    time.sleep(2)
                return
            # keep /api/live for chart compat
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
                return _json(self, feed)

            return _json(self, {"error": "not_found"}, 404)
        except Exception as e:
            return _json(self, {"error": str(e)}, 500)

    def do_POST(self):
        ip = self.client_address[0]
        if not _rate_ok(ip):
            return _json(self, {"error": "rate_limited"}, 429)
        parsed = urlparse(self.path)
        path = parsed.path
        body = _read_json(self)
        try:
            if path == "/api/watchlist/toggle":
                sym = str(body.get("symbol", "")).upper()
                enabled = bool(body.get("enabled", True))
                if not sym:
                    return _json(self, {"error": "symbol required"}, 400)
                res = set_watchlist_entry(sym, enabled=enabled)
                return _json(self, {"ok": True, **res})
            if path == "/api/notifications/read":
                notification_service.mark_read(body.get("ids"))
                return _json(self, {"ok": True})
            if path == "/api/scan_now":
                with _scan_lock:
                    already = bool(_scan_cache.get("scanning"))
                    _scan_cache["scan_requested"] = True
                if not already:
                    _SCAN_WAKE.set()
                return _json(self, {"ok": True, "started": not already, "state": _scanner_status()["state"]})
            return _json(self, {"error": "not_found"}, 404)
        except Exception as e:
            return _json(self, {"error": str(e)}, 500)


class QuietServer(ThreadingHTTPServer):
    daemon_threads = True


def run(host=DASHBOARD_HOST, port=DASHBOARD_PORT):
    server = QuietServer((host, port), Handler)
    print(f"CryptoPilot dashboard running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    run()
