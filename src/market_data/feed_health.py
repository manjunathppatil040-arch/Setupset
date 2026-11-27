"""
Feed-health normalization for all market data providers.

Every adapter (Binance REST/WS, Yahoo/NSE public, optional brokers) speaks its own
status vocabulary.  This module converts an adapter payload into ONE explicit
state and ties it to the *exchange* timestamp, never the local clock alone.

States: CONNECTING | LIVE | DELAYED | STALE | DISCONNECTED | ERROR | MARKET_CLOSED
MARKET_CLOSED is only ever emitted for markets with real trading sessions
(Indian NSE/BSE).  Crypto is 24/7 and can never be MARKET_CLOSED.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

CONNECTING = "CONNECTING"
LIVE = "LIVE"
DELAYED = "DELAYED"
STALE = "STALE"
DISCONNECTED = "DISCONNECTED"
ERROR = "ERROR"
MARKET_CLOSED = "MARKET_CLOSED"
VALID_STATES = {CONNECTING, LIVE, DELAYED, STALE, DISCONNECTED, ERROR, MARKET_CLOSED}

# Age (seconds) after which data must no longer be presented as LIVE/DELAYED.
DEFAULT_STALE_AFTER_SECONDS = 300

_CLOSED_TOKENS = ("MARKET CLOSED", "CLOSED / STALE", "PRE-MARKET", "POST-MARKET")
_STALE_TOKENS = ("STALE",)
_DELAYED_TOKENS = ("DELAYED",)
_DISCONNECTED_TOKENS = ("DISCONNECTED", "NO DATA", "NOT REQUESTED")
_ERROR_TOKENS = ("ERROR", "FAILED", "INVALID", "UNSUPPORTED")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_ts(value: Any) -> Optional[datetime]:
    if value is None or value == "":
        return None
    try:
        if isinstance(value, (int, float)):
            # milliseconds if too large for seconds
            seconds = value / 1000.0 if abs(value) > 1e11 else float(value)
            return datetime.fromtimestamp(seconds, tz=timezone.utc)
        text = str(value).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _contains(text: str, tokens) -> bool:
    up = text.upper()
    return any(tok in up for tok in tokens)


def candle_close_time(candle: Dict[str, Any]) -> Optional[str]:
    """Return the exchange close timestamp of a candle, never its open time."""
    if not isinstance(candle, dict):
        return None
    ms = candle.get("close_time_ms")
    if ms:
        dt = _parse_ts(ms)
        if dt:
            return dt.isoformat()
    return candle.get("close_timestamp") or candle.get("close_time") or None


def normalize_feed(
    payload: Optional[Dict[str, Any]],
    market: str = "crypto",
    stale_after_seconds: float = DEFAULT_STALE_AFTER_SECONDS,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Normalize any adapter payload into a single verified feed-health record.

    Returns keys: state, provider, source_timestamp_utc, last_successful_update_utc,
    data_age_seconds, market_status, instrument, market_type, currency.
    """
    market = (market or "crypto").lower()
    now = now or _utcnow()
    out: Dict[str, Any] = {
        "state": CONNECTING,
        "provider": None,
        "source_timestamp_utc": None,
        "last_successful_update_utc": None,
        "data_age_seconds": None,
        "market_status": "OPEN 24/7" if market == "crypto" else "UNKNOWN",
        "instrument": None,
        "market_type": None,
        "currency": None,
    }
    if not payload or not isinstance(payload, dict):
        out["state"] = DISCONNECTED
        return out

    out["provider"] = payload.get("provider")
    out["instrument"] = payload.get("symbol") or payload.get("instrument")
    out["market_type"] = payload.get("market_type") or ("indian" if market == "indian" else "spot")
    out["currency"] = payload.get("currency") or ("INR" if market == "indian" else "USDT")
    out["market_status"] = payload.get("market_status") or (
        "OPEN 24/7" if market == "crypto" else payload.get("session_status") or "UNKNOWN"
    )

    status_text = " ".join(
        str(payload.get(k) or "") for k in ("status", "data_status", "connection_status")
    ).strip()
    has_data = bool(payload.get("candles") or payload.get("last_price") is not None)

    # --- state from adapter vocabulary -------------------------------------
    if _contains(status_text, _ERROR_TOKENS):
        state = ERROR
    elif _contains(status_text, _DISCONNECTED_TOKENS) or not has_data:
        state = DISCONNECTED
    elif _contains(status_text, _CLOSED_TOKENS):
        state = MARKET_CLOSED if market == "indian" else STALE
    elif _contains(status_text, _STALE_TOKENS):
        state = STALE
    elif _contains(status_text, _DELAYED_TOKENS):
        state = DELAYED
    elif _contains(status_text, ("LIVE", "CONNECTED")):
        state = LIVE
    else:
        state = CONNECTING

    # crypto is never MARKET_CLOSED (Binance is 24/7)
    if market == "crypto" and state == MARKET_CLOSED:
        state = STALE

    # --- freshness from EXCHANGE timestamp ---------------------------------
    src = payload.get("source_timestamp_utc") or payload.get("exchange_timestamp_utc")
    if not src:
        candles = payload.get("candles") or []
        if candles:
            src = candle_close_time(candles[-1]) or candles[-1].get("timestamp")
    src_dt = _parse_ts(src)
    if src_dt:
        out["source_timestamp_utc"] = src_dt.isoformat()
        out["data_age_seconds"] = max(0.0, (now - src_dt).total_seconds())

    last_ok = _parse_ts(payload.get("last_successful_update_utc"))
    out["last_successful_update_utc"] = (last_ok or src_dt).isoformat() if (last_ok or src_dt) else None

    # An old payload cannot be LIVE even if the adapter said so.
    age = out["data_age_seconds"]
    if age is not None and age > stale_after_seconds and state in (LIVE, DELAYED, CONNECTING):
        state = STALE
    # Indian public feed is explicitly delayed even while the session is open.
    if market == "indian" and state == LIVE:
        state = DELAYED

    out["state"] = state
    return out


def instrument_health(
    payload: Optional[Dict[str, Any]],
    market: str = "crypto",
    stale_after_seconds: float = DEFAULT_STALE_AFTER_SECONDS,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Feed health + price + identity for one displayed instrument."""
    health = normalize_feed(payload, market, stale_after_seconds, now)
    payload = payload or {}
    # expose both names so every consumer uses one stable field
    health["feed_state"] = health["state"]
    health.update({
        "price": payload.get("last_price") or payload.get("price"),
        "change_pct": payload.get("change_pct"),
        "symbol": payload.get("symbol") or health["instrument"],
        "name": payload.get("name"),
        "error": payload.get("error"),
    })
    return health
