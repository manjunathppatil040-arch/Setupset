"""
CryptoPilot AI - Exchange Pair Discovery & Liquidity Filtering.

Automatically retrieves available trading pairs from the configured exchange
(Binance spot/futures) instead of hardcoding a coin list.  Filters out
delisted, inactive, illiquid, suspicious, and unsuitable pairs.  Maintains a
persistent, user-editable watchlist.  Handles rate limits and outages safely.

Real data only: nothing is fabricated.  When the exchange is unreachable the
last good snapshot is used and marked stale; when none exists, an empty list
is returned.
"""

import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.data_collection.live_binance import BinanceLiveAdapter

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DB_PATH = ROOT_DIR / "database" / "cryptopilot.db"
CACHE_PATH = ROOT_DIR / "data" / "metadata" / "exchange_pairs_cache.json"

# Pairs we never scan (stablecoins, fiat, suspicious, leveraged tokens).
QUOTE_ASSET = "USDT"
EXCLUDED_BASES = {
    "USDT", "USDC", "BUSD", "TUSD", "DAI", "FDUSD", "USDP", "PYUSD", "EUR", "GBP",
    "USD", "AEUR", "USDD", "FRAX", "LUSD", "SUSD", "USTC", "UST",
}
LEVERAGED_SUFFIXES = ("UPUSDT", "DOWNUSDT", "BULLUSDT", "BEARUSDT", "3LUSDT", "3SUSDT", "5LUSDT", "5SUSDT")

# Liquidity / quality gates (configurable).
MIN_QUOTE_VOLUME_24H = float(os.environ.get("CRYPTOPILOT_MIN_QUOTE_VOLUME", "1000000"))   # $1M 24h volume
MAX_SPREAD_PCT = float(os.environ.get("CRYPTOPILOT_MAX_SPREAD_PCT", "0.5"))               # 0.5% spread
MIN_CANDLE_HISTORY = int(os.environ.get("CRYPTOPILOT_MIN_CANDLE_HISTORY", "200"))        # need >=200 bars
NEW_LISTING_MIN_DAYS = int(os.environ.get("CRYPTOPILOT_NEW_LISTING_MIN_DAYS", "7"))

# Rate limiting.
_request_lock = threading.Lock()
_last_request_at = 0.0
MIN_REQUEST_GAP = float(os.environ.get("CRYPTOPILOT_RATE_LIMIT_GAP", "0.15"))  # seconds

_cache_lock = threading.Lock()
_cached_pairs: List[Dict[str, Any]] = []
_cached_at: float = 0.0
CACHE_TTL = 300.0  # 5 minutes

# Liquidity tiers (relative quote volume buckets).
def liquidity_tier(quote_volume_24h: float) -> str:
    if quote_volume_24h >= 500_000_000:
        return "MEGA"
    if quote_volume_24h >= 50_000_000:
        return "HIGH"
    if quote_volume_24h >= 5_000_000:
        return "MEDIUM"
    if quote_volume_24h >= MIN_QUOTE_VOLUME_24H:
        return "LOW"
    return "ILLIQUID"


def volatility_tier(change_pct_24h: float, atr_pct: Optional[float] = None) -> str:
    move = abs(change_pct_24h or 0.0)
    if atr_pct is not None:
        move = max(move, atr_pct * 100.0)
    if move >= 8:
        return "HIGH"
    if move >= 3:
        return "MEDIUM"
    return "LOW"


def _rate_limited(adapter: BinanceLiveAdapter, endpoint: str, market: str = "spot") -> Any:
    global _last_request_at
    with _request_lock:
        now = time.time()
        wait = MIN_REQUEST_GAP - (now - _last_request_at)
        if wait > 0:
            time.sleep(wait)
        _last_request_at = time.time()
    return adapter._read_json_from_bases(endpoint, market)


def _is_suspicious(symbol: str, base: str, quote: str) -> bool:
    if quote != QUOTE_ASSET:
        return True
    if base in EXCLUDED_BASES:
        return True
    upper = symbol.upper()
    if any(upper.endswith(s) for s in LEVERAGED_SUFFIXES):
        return True
    if len(base) < 2 or len(base) > 12:
        return True
    # Stable-to-stable or fiat-like
    if base.startswith("USD") or base.endswith("USD"):
        return True
    return False


def discover_pairs(market_type: str = "spot", adapter: Optional[BinanceLiveAdapter] = None) -> Dict[str, Any]:
    """Discover all exchange pairs and split into eligible vs rejected."""
    global _cached_at
    adapter = adapter or BinanceLiveAdapter(timeout=8)
    market = market_type.lower()
    endpoint = "/api/v3/exchangeInfo" if market == "spot" else "/fapi/v1/exchangeInfo"

    # check in-memory cache
    with _cache_lock:
        if _cached_pairs and (time.time() - _cached_at) < CACHE_TTL:
            return {"eligible": list(_cached_pairs), "stale": False, "source": "cache",
                    "total_symbols": len(_cached_pairs), "rejected": []}

    # Fresh on-disk snapshot: use it before any network call so a fresh process
    # can start scanning immediately. It is real exchange data verified earlier.
    disk_pairs, disk_saved = _load_disk_cache_with_ts()
    if disk_pairs and disk_saved:
        fresh = (time.time() - disk_saved) < CACHE_TTL
        with _cache_lock:
            _cached_pairs.clear()
            _cached_pairs.extend(disk_pairs)
            # Keep an old snapshot usable but do not suppress a live refresh.
            _cached_at = disk_saved if fresh else 0.0
        return {"eligible": list(disk_pairs), "stale": not fresh, "source": "disk_cache",
                "total_symbols": len(disk_pairs), "rejected": []}

    try:
        payload = _rate_limited(adapter, endpoint, market)
    except Exception as exc:
        # exchange outage: serve last good snapshot if any
        with _cache_lock:
            if _cached_pairs:
                return {"eligible": list(_cached_pairs), "stale": True, "source": "cache_fallback",
                        "error": str(exc), "rejected": []}
        # disk fallback
        disk = _load_disk_cache()
        if disk:
            return {"eligible": disk, "stale": True, "source": "disk_fallback", "error": str(exc), "rejected": []}
        return {"eligible": [], "stale": True, "source": "unavailable", "error": str(exc), "rejected": []}

    symbols = payload.get("symbols", []) if isinstance(payload, dict) else []
    # 24h tickers for volume/spread/liquidity (single batched call)
    tickers: Dict[str, Dict[str, Any]] = {}
    try:
        ticker_payload = _rate_limited(adapter, "/api/v3/ticker/24hr" if market == "spot" else "/fapi/v1/ticker/24hr", market)
        if isinstance(ticker_payload, list):
            for t in ticker_payload:
                tickers[t.get("symbol", "").upper()] = t
    except Exception:
        pass

    # bookTicker for spread
    book: Dict[str, Dict[str, Any]] = {}
    try:
        book_payload = _rate_limited(adapter, "/api/v3/ticker/bookTicker" if market == "spot" else "/fapi/v1/ticker/bookTicker", market)
        if isinstance(book_payload, list):
            for b in book_payload:
                book[b.get("symbol", "").upper()] = b
    except Exception:
        pass

    eligible: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []

    for sym in symbols:
        symbol = sym.get("symbol", "").upper()
        base = sym.get("baseAsset", "").upper()
        quote = sym.get("quoteAsset", "").upper()
        status = sym.get("status", "TRADING")
        sym_type = sym.get("type", sym.get("contractType", "SPOT"))

        reasons: List[str] = []
        if status != "TRADING":
            reasons.append(f"status={status}")
        if market == "spot" and sym_type not in ("SPOT", "", None):
            reasons.append(f"type={sym_type}")
        if _is_suspicious(symbol, base, quote):
            reasons.append("suspicious/unsuitable asset")
        if not sym.get("isSpotTradingAllowed", True) and market == "spot":
            reasons.append("spot trading not allowed")

        # filters: min quantity, notional, tick
        filters = {f.get("filterType"): f for f in sym.get("filters", [])}
        lot = filters.get("LOT_SIZE", {})
        notional = filters.get("MIN_NOTIONAL", filters.get("NOTIONAL", {}))
        try:
            min_qty = float(lot.get("minQty", 0) or 0)
        except (TypeError, ValueError):
            min_qty = 0.0
        try:
            min_notional = float(notional.get("minNotional", notional.get("notional", 0)) or 0)
        except (TypeError, ValueError):
            min_notional = 0.0

        tk = tickers.get(symbol, {})
        try:
            quote_volume = float(tk.get("quoteVolume", 0) or 0)
        except (TypeError, ValueError):
            quote_volume = 0.0
        try:
            change_pct = float(tk.get("priceChangePercent", 0) or 0)
        except (TypeError, ValueError):
            change_pct = 0.0

        book_t = book.get(symbol, {})
        try:
            bid = float(book_t.get("bidPrice", 0) or 0)
            ask = float(book_t.get("askPrice", 0) or 0)
            spread_pct = ((ask - bid) / bid * 100.0) if bid > 0 else 999.0
        except (TypeError, ValueError):
            spread_pct = 999.0

        if not reasons:
            if quote_volume < MIN_QUOTE_VOLUME_24H:
                reasons.append(f"low volume ${quote_volume:,.0f} < ${MIN_QUOTE_VOLUME_24H:,.0f}")
            if spread_pct > MAX_SPREAD_PCT:
                reasons.append(f"spread {spread_pct:.3f}% > {MAX_SPREAD_PCT}%")

        entry = {
            "symbol": symbol,
            "base": base,
            "quote": quote,
            "status": status,
            "eligible": not reasons,
            "rejected_reasons": reasons,
            "quote_volume_24h": round(quote_volume, 2),
            "change_pct_24h": round(change_pct, 3),
            "spread_pct": round(spread_pct, 4),
            "min_qty": min_qty,
            "min_notional": min_notional,
            "liquidity_tier": liquidity_tier(quote_volume),
            "volatility_tier": volatility_tier(change_pct),
            "price": float(tk.get("lastPrice", 0) or 0) or None,
            "has_candles": True,  # verified lazily by scanner
        }

        if not reasons:
            eligible.append(entry)
        else:
            rejected.append(entry)

    # rank eligible by 24h quote volume descending
    eligible.sort(key=lambda e: e["quote_volume_24h"], reverse=True)

    with _cache_lock:
        _cached_pairs.clear()
        _cached_pairs.extend(eligible)
        _cached_at = time.time()
    _save_disk_cache(eligible)

    return {"eligible": eligible, "rejected": rejected, "stale": False, "source": "live",
            "total_symbols": len(symbols)}


def _save_disk_cache(eligible: List[Dict[str, Any]]) -> None:
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps({"eligible": eligible, "saved_at": time.time()}), encoding="utf-8")
    except OSError:
        pass


def _load_disk_cache_with_ts():
    try:
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        return data.get("eligible", []), float(data.get("saved_at", 0) or 0)
    except (OSError, json.JSONDecodeError, ValueError):
        return [], 0.0


def _load_disk_cache() -> List[Dict[str, Any]]:
    return _load_disk_cache_with_ts()[0]


# --------------------------------------------------------------------------- watchlist
def init_watchlist_table(db_path: Path = DB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("""
    CREATE TABLE IF NOT EXISTS watchlist (
        symbol TEXT PRIMARY KEY,
        market TEXT NOT NULL DEFAULT 'crypto',
        enabled INTEGER NOT NULL DEFAULT 1,
        added_at TEXT NOT NULL,
        note TEXT
    );
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_watchlist_enabled ON watchlist(enabled);")
    conn.commit()
    conn.close()


def get_watchlist(db_path: Path = DB_PATH, only_enabled: bool = False) -> List[Dict[str, Any]]:
    init_watchlist_table(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    q = "SELECT * FROM watchlist"
    if only_enabled:
        q += " WHERE enabled = 1"
    q += " ORDER BY symbol"
    rows = [dict(r) for r in conn.execute(q).fetchall()]
    conn.close()
    return rows


def set_watchlist_entry(symbol: str, enabled: bool = True, market: str = "crypto",
                        note: str = "", db_path: Path = DB_PATH) -> Dict[str, Any]:
    init_watchlist_table(db_path)
    symbol = symbol.upper()
    conn = sqlite3.connect(str(db_path))
    conn.execute("""
    INSERT INTO watchlist (symbol, market, enabled, added_at, note)
    VALUES (?, ?, ?, ?, ?)
    ON CONFLICT(symbol) DO UPDATE SET enabled=excluded.enabled, note=excluded.note
    """, (symbol, market, 1 if enabled else 0, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), note))
    conn.commit()
    conn.close()
    return {"symbol": symbol, "enabled": enabled}


def scannable_symbols(market_type: str = "spot", max_coins: Optional[int] = None,
                      watchlist_only: bool = False, db_path: Path = DB_PATH,
                      adapter: Optional[BinanceLiveAdapter] = None) -> List[Dict[str, Any]]:
    """Eligible pairs ∩ (enabled watchlist if watchlist_only) -> scan list."""
    discovery = discover_pairs(market_type, adapter=adapter)
    eligible = discovery["eligible"]
    enabled = {w["symbol"] for w in get_watchlist(db_path, only_enabled=True)}
    disabled = {w["symbol"] for w in get_watchlist(db_path, only_enabled=False) if not w["enabled"]}

    # disabled symbols always excluded; watchlist_only restricts to enabled∩eligible
    out = [e for e in eligible if e["symbol"] not in disabled]
    if watchlist_only:
        out = [e for e in out if e["symbol"] in enabled]
    if max_coins is not None:
        out = out[:max_coins]
    return out


def search_pairs(query: str, market_type: str = "spot", limit: int = 50,
                 adapter: Optional[BinanceLiveAdapter] = None) -> List[Dict[str, Any]]:
    discovery = discover_pairs(market_type, adapter=adapter)
    q = (query or "").strip().upper()
    matches = [e for e in discovery["eligible"] if q in e["symbol"] or q in e["base"]]
    matches.sort(key=lambda e: e["quote_volume_24h"], reverse=True)
    return matches[:limit]


init_watchlist_table()
