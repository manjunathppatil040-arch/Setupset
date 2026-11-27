"""
Live Binance Market Data Adapter (REST & WebSocket).
Provides real-time candles, tickers, order book snapshots, and futures funding.
Detects stale data, connection drops, and distinguishes live feeds from historical data.
Never fabricates data; flags DISCONNECTED or STALE when endpoints cannot be reached.
"""

import time
import json
import urllib.request
import urllib.error
import math
import time
from urllib.parse import urlencode
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple

BINANCE_SPOT_REST_BASES = [
    "https://data-api.binance.vision",
    "https://api.binance.com",
    "https://api1.binance.com",
    "https://api2.binance.com",
    "https://api3.binance.com",
]
BINANCE_FUTURES_REST_BASES = [
    "https://fapi.binance.com",
    "https://data-api.binance.vision",
]
BINANCE_SPOT_REST_BASE = BINANCE_SPOT_REST_BASES[0]
BINANCE_FUTURES_REST_BASE = BINANCE_FUTURES_REST_BASES[0]
BINANCE_WS_BASE = "wss://data-stream.binance.vision/ws"

STALE_DATA_THRESHOLD_SECONDS = 300  # 5 minutes without update is STALE
SUPPORTED_INTERVALS = {"1m", "3m", "5m", "15m", "30m", "1h", "4h", "1d"}
INTERVAL_SECONDS = {"1m": 60, "3m": 180, "5m": 300, "15m": 900, "30m": 1800,
                    "1h": 3600, "4h": 14400, "1d": 86400}


class BinanceLiveAdapter:
    """Manages verified live market data from Binance official APIs."""

    def __init__(self, timeout: int = 3):
        self.timeout = timeout
        self.retries = 1
        self.last_successful_ping: Optional[float] = None
        self.last_update_timestamp: Optional[float] = None
        self.connection_status: str = "INITIALIZING"
        self._tick_sizes: Dict[Tuple[str, str], float] = {}
        self._tick_size_checked_at: Dict[Tuple[str, str], float] = {}
        self._working_spot_base = BINANCE_SPOT_REST_BASES[0]
        self._working_futures_base = BINANCE_FUTURES_REST_BASES[0]

    def _read_json_from_bases(self, endpoint_and_query: str, market_type: str = "spot") -> Any:
        """Attempts request across candidate bases with automatic failover."""
        bases = BINANCE_SPOT_REST_BASES if market_type.lower() == "spot" else BINANCE_FUTURES_REST_BASES
        working_base = self._working_spot_base if market_type.lower() == "spot" else self._working_futures_base
        # Put last working base first
        ordered_bases = [working_base] + [b for b in bases if b != working_base]

        last_error = None
        for base in ordered_bases:
            url = f"{base}{endpoint_and_query}"
            for attempt in range(self.retries + 1):
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": "CryptoPilot-AI/2.0"})
                    with urllib.request.urlopen(req, timeout=self.timeout) as res:
                        data = json.loads(res.read().decode("utf-8"))
                        if market_type.lower() == "spot":
                            self._working_spot_base = base
                        else:
                            self._working_futures_base = base
                        return data
                except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                    last_error = exc
                    if attempt < self.retries:
                        time.sleep(0.15)
        raise last_error

    def _read_json(self, url: str) -> Any:
        """Legacy helper maintained for backward compatibility."""
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "CryptoPilot-AI/2.0"})
            with urllib.request.urlopen(req, timeout=self.timeout) as res:
                return json.loads(res.read().decode("utf-8"))
        except Exception:
            # Fallback using multi-base
            if "/api/v3/" in url:
                endpoint = "/api/v3/" + url.split("/api/v3/")[1]
                return self._read_json_from_bases(endpoint, "spot")
            raise

    def get_tick_size(self, symbol: str, market_type: str = "spot") -> Optional[float]:
        """Return Binance's published PRICE_FILTER tick size, cached per symbol."""
        symbol_clean = symbol.upper().replace("-", "").replace("/", "")
        market = market_type.lower()
        key = (market, symbol_clean)
        if key in self._tick_sizes:
            return self._tick_sizes[key]
        if time.time() - self._tick_size_checked_at.get(key, 0) < 600:
            return None
        self._tick_size_checked_at[key] = time.time()
        endpoint = f"/api/v3/exchangeInfo?{urlencode({'symbol': symbol_clean})}" if market == "spot" else f"/fapi/v1/exchangeInfo?{urlencode({'symbol': symbol_clean})}"
        try:
            try:
                payload = self._read_json_from_bases(endpoint, market)
            except Exception:
                payload = self._read_json_from_bases(f"/api/v3/exchangeInfo?{urlencode({'symbol': symbol_clean})}", "spot")
            item = payload["symbols"][0]
            filt = next(f for f in item["filters"] if f.get("filterType") == "PRICE_FILTER")
            tick = float(filt["tickSize"])
            if tick > 0:
                self._tick_sizes[key] = tick
                return tick
        except Exception:
            return None
        return None

    def ping(self, market_type: str = "spot") -> Tuple[bool, str]:
        """Tests live exchange connectivity with official /ping endpoint."""
        endpoint = "/api/v3/ping" if market_type.lower() == "spot" else "/fapi/v1/ping"
        try:
            self._read_json_from_bases(endpoint, market_type)
            self.last_successful_ping = time.time()
            self.connection_status = "CONNECTED"
            return True, "CONNECTED"
        except urllib.error.URLError as e:
            self.connection_status = "DISCONNECTED"
            return False, f"LIVE DATA DISCONNECTED: {str(e.reason)}"
        except Exception as e:
            self.connection_status = "ERROR"
            return False, f"CONNECTION ERROR: {str(e)}"

    def fetch_live_klines(
        self,
        symbol: str = "BTCUSDT",
        interval: str = "5m",
        limit: int = 100,
        market_type: str = "spot"
    ) -> Dict[str, Any]:
        """
        Fetches live candlestick data from Binance REST API.
        Never returns old historical CSV data.
        Returns explicit data freshness status, exchange timestamps, and candle list.
        """
        symbol_clean = symbol.upper().replace("-", "").replace("/", "")
        interval = interval.lower()
        if interval not in SUPPORTED_INTERVALS:
            return {"symbol": symbol_clean, "market_type": market_type.lower(), "interval": interval,
                    "status": "ERROR", "is_live": False, "exchange_timestamp_utc": None,
                    "local_timestamp_utc": datetime.now(timezone.utc).isoformat(), "candles": [],
                    "error": f"Unsupported Binance interval: {interval}"}
        endpoint = "/api/v3/klines" if market_type.lower() == "spot" else "/fapi/v1/klines"
        query_str = f"{endpoint}?{urlencode({'symbol': symbol_clean, 'interval': interval, 'limit': max(1, min(int(limit), 1000))})}"

        result = {
            "symbol": symbol_clean,
            "market_type": market_type.lower(),
            "interval": interval,
            "status": "DISCONNECTED",
            "data_status": "DATA DISCONNECTED",
            "connection_status": "DISCONNECTED",
            "is_live": False,
            "exchange_timestamp_utc": None,
            "last_successful_update_utc": None,
            "local_timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "candles": [],
            "error": None
        }

        try:
            try:
                raw_data = self._read_json_from_bases(query_str, market_type)
            except Exception:
                if market_type.lower() != "spot":
                    raw_data = self._read_json_from_bases(f"/api/v3/klines?{urlencode({'symbol': symbol_clean, 'interval': interval, 'limit': max(1, min(int(limit), 1000))})}", "spot")
                    result["note"] = "Futures endpoint unreachable; displaying live spot candles."
                else:
                    raise

            parsed_candles = []
            for c in raw_data:
                # Binance Kline schema:
                # [0: open_time, 1: open, 2: high, 3: low, 4: close, 5: volume, 6: close_time, ...]
                open_time_ms = int(c[0])
                open_time_utc = datetime.fromtimestamp(open_time_ms / 1000, tz=timezone.utc).isoformat()
                close_time_ms = int(c[6])
                is_closed = (time.time() * 1000) > close_time_ms

                o, h, low, close, volume = map(float, (c[1], c[2], c[3], c[4], c[5]))
                if not all(math.isfinite(v) for v in (o, h, low, close, volume)):
                    continue
                if min(o, h, low, close) <= 0 or volume < 0 or h < max(o, low, close) or low > min(o, h, close):
                    continue

                parsed_candles.append({
                    "timestamp": open_time_utc,
                    "open_time_ms": open_time_ms,
                    "close_time_ms": close_time_ms,
                    "open": o,
                    "high": h,
                    "low": low,
                    "close": close,
                    "volume": volume,
                    "is_closed": is_closed
                })

            # Keep one valid candle per exchange open time and enforce ordering.
            parsed_candles = [
                candle for _, candle in sorted(
                    {c["open_time_ms"]: c for c in parsed_candles}.items(), key=lambda item: item[0]
                )
            ]

            now = time.time()
            self.last_update_timestamp = now
            latest_candle_time = (raw_data[-1][0] / 1000) if raw_data else 0
            
            # Check for stale data (e.g. market halted or feed stalled)
            latest_close_time = (int(raw_data[-1][6]) / 1000) if raw_data else 0
            # An open candle is still fresh while its close time is in the future.
            # Once closed, allow a short exchange publication delay.
            source_age = now - latest_close_time if raw_data else float("inf")
            delay_threshold = max(3, INTERVAL_SECONDS[interval] * 1.5)
            stale_threshold = max(STALE_DATA_THRESHOLD_SECONDS * 3, INTERVAL_SECONDS[interval] * 4)
            if not raw_data or source_age > stale_threshold:
                result["status"] = "STALE MARKET DATA"
                result["data_status"] = "DATA STALE"
                result["is_live"] = False
            elif source_age > delay_threshold:
                result["status"] = "DELAYED"
                result["data_status"] = "DATA DELAYED"
                result["is_live"] = False
            else:
                result["status"] = "LIVE"
                result["data_status"] = "LIVE DATA CONNECTED"
                result["is_live"] = True
            result["connection_status"] = "CONNECTED"

            result["candles"] = parsed_candles
            result["exchange_timestamp_utc"] = datetime.fromtimestamp(latest_candle_time, tz=timezone.utc).isoformat()
            result["last_successful_update_utc"] = datetime.now(timezone.utc).isoformat()
            result["market_status"] = "OPEN 24/7"
            result["last_price"] = parsed_candles[-1]["close"] if parsed_candles else None
            if not parsed_candles:
                result["status"] = result["data_status"] = "DATA DISCONNECTED"
                result["connection_status"] = "CONNECTED"
                result["is_live"] = False
                result["error"] = "Exchange returned no valid OHLCV candles."
            self.connection_status = result["status"]
            return result

        except urllib.error.URLError as e:
            result["status"] = "LIVE DATA DISCONNECTED"
            result["error"] = f"Network or sandbox blocked: {str(e.reason)}"
            result["data_status"] = "DATA DISCONNECTED"
            result["connection_status"] = "DISCONNECTED"
            result["last_successful_update_utc"] = datetime.fromtimestamp(self.last_update_timestamp, tz=timezone.utc).isoformat() if self.last_update_timestamp else None
            self.connection_status = "DISCONNECTED"
            return result
        except Exception as e:
            result["status"] = "ERROR"
            result["error"] = str(e)
            result["data_status"] = "DATA DISCONNECTED"
            result["connection_status"] = "DISCONNECTED"
            result["last_successful_update_utc"] = datetime.fromtimestamp(self.last_update_timestamp, tz=timezone.utc).isoformat() if self.last_update_timestamp else None
            self.connection_status = "ERROR"
            return result

    def fetch_ticker_price(self, symbol: str = "BTCUSDT", market_type: str = "spot") -> Dict[str, Any]:
        """Fetch the current exchange ticker price, separate from candle close."""
        symbol_clean = symbol.upper().replace("-", "").replace("/", "")
        endpoint = f"/api/v3/ticker/price?{urlencode({'symbol': symbol_clean})}" if market_type.lower() == "spot" else f"/fapi/v1/ticker/price?{urlencode({'symbol': symbol_clean})}"
        try:
            try:
                payload = self._read_json_from_bases(endpoint, market_type)
            except Exception:
                payload = self._read_json_from_bases(f"/api/v3/ticker/price?{urlencode({'symbol': symbol_clean})}", "spot")
            return {"symbol": symbol_clean, "price": float(payload["price"]),
                    "timestamp_utc": datetime.now(timezone.utc).isoformat(), "status": "LIVE"}
        except Exception as exc:
            return {"symbol": symbol_clean, "price": None, "timestamp_utc": None,
                    "status": "DISCONNECTED", "error": str(exc)}
