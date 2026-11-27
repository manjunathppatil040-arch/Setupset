"""
CryptoPilot AI - Real-Time WebSocket Engine.
High-throughput, event-driven streaming manager for cryptocurrency market data.
Features:
1. Persistent connection to Binance WebSocket stream with auto-reconnect and exponential backoff.
2. Low-latency live trade prices and candle updates.
3. Thread-safe in-memory candle aggregation and indicator computation (RSI, MACD, EMA9/21/50, ATR).
4. Heartbeat and connection state monitoring:
   CONNECTED, CONNECTING, STALE DATA, DISCONNECTED, ERROR.
5. Pub/Sub queue support for Server-Sent Events (SSE) streaming to the dashboard.
"""

import asyncio
import json
import math
import queue
import sys
import threading
import time
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple, Set

# Try importing websockets (available in environment)
try:
    import websockets
except ImportError:
    websockets = None

SUPPORTED_SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT"]
SUPPORTED_INTERVALS = ["1m", "5m", "15m", "1h"]

PRIMARY_WS_URL = "wss://data-stream.binance.vision/stream"
FALLBACK_WS_URL = "wss://stream.binance.com:9443/stream"


def calculate_ema(values: List[float], period: int) -> Optional[float]:
    """Computes Exponential Moving Average over close prices."""
    if len(values) < period:
        return None
    multiplier = 2.0 / (period + 1)
    ema = sum(values[:period]) / period
    for val in values[period:]:
        ema = (val - ema) * multiplier + ema
    return ema


def calculate_rsi(closes: List[float], period: int = 14) -> Optional[float]:
    """Computes standard Relative Strength Index (RSI)."""
    if len(closes) <= period:
        return None
    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(d, 0.0) for d in deltas]
    losses = [max(-d, 0.0) for d in deltas]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(deltas)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def calculate_macd(closes: List[float]) -> Dict[str, Optional[float]]:
    """Computes MACD (12, 26, 9) line, signal, and histogram."""
    if len(closes) < 35:
        return {"macd": None, "signal": None, "hist": None}

    # Calculate EMA 12 and EMA 26 across all points to build MACD series
    ema12_mult = 2.0 / 13.0
    ema26_mult = 2.0 / 27.0
    ema12 = sum(closes[:12]) / 12.0
    ema26 = sum(closes[:26]) / 26.0

    macd_series = []
    # Warm up EMA12
    for val in closes[12:26]:
        ema12 = (val - ema12) * ema12_mult + ema12

    macd_series.append(ema12 - ema26)
    for val in closes[26:]:
        ema12 = (val - ema12) * ema12_mult + ema12
        ema26 = (val - ema26) * ema26_mult + ema26
        macd_series.append(ema12 - ema26)

    curr_macd = macd_series[-1]
    if len(macd_series) < 9:
        return {"macd": round(curr_macd, 4), "signal": None, "hist": None}

    # Signal is EMA 9 of MACD series
    sig_mult = 2.0 / 10.0
    signal = sum(macd_series[:9]) / 9.0
    for val in macd_series[9:]:
        signal = (val - signal) * sig_mult + signal

    hist = curr_macd - signal
    return {"macd": round(curr_macd, 4), "signal": round(signal, 4), "hist": round(hist, 4)}


def calculate_atr(candles: List[Dict[str, Any]], period: int = 14) -> Optional[float]:
    """Computes Average True Range."""
    if len(candles) < period + 1:
        return None
    trs = []
    for i in range(1, len(candles)):
        h = float(candles[i]["high"])
        l = float(candles[i]["low"])
        prev_c = float(candles[i - 1]["close"])
        tr = max(h - l, abs(h - prev_c), abs(l - prev_c))
        trs.append(tr)

    atr = sum(trs[:period]) / period
    for tr in trs[period:]:
        atr = (atr * (period - 1) + tr) / period
    return round(atr, 4)


class BinanceWebSocketEngine:
    """Institutional-grade WebSocket streaming engine for live cryptocurrency data."""

    def __init__(self, symbols: Optional[List[str]] = None, intervals: Optional[List[str]] = None):
        self.symbols = [s.upper() for s in (symbols or SUPPORTED_SYMBOLS)]
        self.intervals = intervals or SUPPORTED_INTERVALS
        self.status: str = "CONNECTING"
        self.status_detail: str = "Initializing stream worker..."
        self.last_heartbeat: float = 0.0
        self.latency_ms: float = 0.0
        self.running: bool = False

        # In-memory fast stores (Thread-Safe with Lock)
        self._lock = threading.Lock()
        self.prices: Dict[str, Dict[str, Any]] = {}
        self.active_candles: Dict[Tuple[str, str], Dict[str, Any]] = {}
        self.candle_history: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        self.indicators: Dict[Tuple[str, str], Dict[str, Any]] = {}

        # SSE subscriber queues
        self.subscribers: List[queue.Queue] = []

        self._thread: Optional[threading.Thread] = None
        self._watchdog_thread: Optional[threading.Thread] = None

    def start(self):
        """Starts the WebSocket worker and watchdog threads."""
        if self.running:
            return
        self.running = True
        self._thread = threading.Thread(target=self._run_async_loop, daemon=True, name="CryptoPilot-WS")
        self._thread.start()

        self._watchdog_thread = threading.Thread(target=self._run_watchdog, daemon=True, name="CryptoPilot-Watchdog")
        self._watchdog_thread.start()

    def stop(self):
        """Gracefully terminates streams."""
        self.running = False

    def _build_stream_param(self) -> str:
        """Constructs combined stream parameter string."""
        streams = []
        for s in self.symbols:
            s_lower = s.lower()
            streams.append(f"{s_lower}@trade")
            streams.append(f"{s_lower}@ticker")
            for iv in self.intervals:
                streams.append(f"{s_lower}@kline_{iv}")
        return "/".join(streams)

    def _run_async_loop(self):
        """Main asyncio event loop in background thread."""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._connect_and_stream())
        finally:
            loop.close()

    async def _connect_and_stream(self):
        """Connects to Binance WebSocket with auto-reconnect."""
        stream_param = self._build_stream_param()
        urls = [
            f"{PRIMARY_WS_URL}?streams={stream_param}",
            f"{FALLBACK_WS_URL}?streams={stream_param}",
        ]

        url_index = 0
        backoff = 1.0

        while self.running:
            current_url = urls[url_index % len(urls)]
            with self._lock:
                self.status = "CONNECTING"
                self.status_detail = f"Connecting to {current_url.split('?')[0]}..."

            try:
                # Connect with 5-second timeout and 20-second ping interval
                async with websockets.connect(
                    current_url,
                    ping_interval=20,
                    ping_timeout=10,
                    close_timeout=5,
                    max_size=2**22
                ) as ws:
                    with self._lock:
                        self.status = "CONNECTED"
                        self.status_detail = "Live data streaming"
                        self.last_heartbeat = time.time()
                    backoff = 1.0  # Reset backoff on successful connect

                    while self.running:
                        try:
                            raw_msg = await asyncio.wait_for(ws.recv(), timeout=15)
                            self._handle_message(raw_msg)
                        except asyncio.TimeoutError:
                            # Send ping or check connection
                            pong_waiter = await ws.ping()
                            await asyncio.wait_for(pong_waiter, timeout=5)
                            with self._lock:
                                self.last_heartbeat = time.time()
            except Exception as exc:
                with self._lock:
                    self.status = "DISCONNECTED"
                    self.status_detail = f"Connection error: {str(exc)}"
                url_index += 1
                await asyncio.sleep(backoff)
                backoff = min(backoff * 1.5, 10.0)

    def _handle_message(self, raw_msg: str):
        """Dispatches incoming combined stream message."""
        try:
            payload = json.loads(raw_msg)
        except Exception:
            return

        stream = payload.get("stream", "")
        data = payload.get("data", {})
        now = time.time()

        # Update heartbeat and calculate latency
        event_time_ms = data.get("E", 0)
        latency = (now * 1000.0) - event_time_ms if event_time_ms else 0.0
        latency = max(0.0, latency)

        symbol = data.get("s", "").upper()

        with self._lock:
            self.last_heartbeat = now
            self.latency_ms = latency

            if "@trade" in stream and symbol:
                price = float(data.get("p", 0.0))
                qty = float(data.get("q", 0.0))
                is_buyer_maker = bool(data.get("m", False))
                prev = self.prices.get(symbol, {}).get("price", price)
                self.prices[symbol] = {
                    "price": price,
                    "prev_price": prev,
                    "direction": "UP" if price > prev else ("DOWN" if price < prev else "FLAT"),
                    "last_qty": qty,
                    "is_buyer_maker": is_buyer_maker,
                    "timestamp": now,
                    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                    "exchange_time_ms": event_time_ms,
                    "latency_ms": round(latency, 1)
                }

                # Update active candle close price if exists
                for iv in self.intervals:
                    key = (symbol, iv)
                    if key in self.active_candles:
                        c = self.active_candles[key]
                        c["close"] = price
                        c["high"] = max(c["high"], price)
                        c["low"] = min(c["low"], price)

            elif "@ticker" in stream and symbol:
                if symbol in self.prices:
                    self.prices[symbol]["change_24h"] = float(data.get("P", 0.0))
                    self.prices[symbol]["volume_24h"] = float(data.get("v", 0.0))

            elif "@kline" in stream and symbol:
                k = data.get("k", {})
                iv = k.get("i", "")
                key = (symbol, iv)

                start_ms = int(k.get("t", 0))
                close_ms = int(k.get("T", 0))
                c_open = float(k.get("o", 0.0))
                c_high = float(k.get("h", 0.0))
                c_low = float(k.get("l", 0.0))
                c_close = float(k.get("c", 0.0))
                c_vol = float(k.get("v", 0.0))
                is_closed = bool(k.get("x", False))

                candle_dict = {
                    "timestamp": datetime.fromtimestamp(start_ms / 1000.0, tz=timezone.utc).isoformat(),
                    "open": c_open,
                    "high": c_high,
                    "low": c_low,
                    "close": c_close,
                    "volume": c_vol,
                    "start_time_ms": start_ms,
                    "close_time_ms": close_ms,
                    "is_closed": is_closed
                }

                self.active_candles[key] = candle_dict

                if is_closed:
                    if key not in self.candle_history:
                        self.candle_history[key] = []
                    hist = self.candle_history[key]
                    # Deduplicate by start timestamp
                    if not hist or hist[-1].get("start_time_ms") != start_ms:
                        hist.append(candle_dict)
                        if len(hist) > 200:
                            self.candle_history[key] = hist[-200:]

                # Update indicators
                self._update_indicators(symbol, iv)

        # Notify subscribers
        self._notify_subscribers(symbol, stream, data)

    def _update_indicators(self, symbol: str, interval: str):
        """Computes technical indicators on the fly for symbol and interval."""
        key = (symbol, interval)
        hist = list(self.candle_history.get(key, []))
        active = self.active_candles.get(key)
        all_candles = hist + ([active] if active and not active.get("is_closed") else [])
        if len(all_candles) < 20:
            return

        closes = [float(c["close"]) for c in all_candles]
        rsi = calculate_rsi(closes, 14)
        macd = calculate_macd(closes)
        ema9 = calculate_ema(closes, 9)
        ema21 = calculate_ema(closes, 21)
        ema50 = calculate_ema(closes, 50)
        atr = calculate_atr(all_candles, 14)

        # Determine Market Trend
        trend = "NEUTRAL"
        if ema9 and ema21 and ema50:
            if ema9 > ema21 > ema50:
                trend = "STRONG BULLISH"
            elif ema9 > ema21:
                trend = "BULLISH"
            elif ema9 < ema21 < ema50:
                trend = "STRONG BEARISH"
            elif ema9 < ema21:
                trend = "BEARISH"

        # Pivot Support and Resistance from last 20 candles
        high_20 = max(float(c["high"]) for c in all_candles[-20:])
        low_20 = min(float(c["low"]) for c in all_candles[-20:])

        self.indicators[key] = {
            "rsi": rsi,
            "macd": macd,
            "ema9": round(ema9, 2) if ema9 else None,
            "ema21": round(ema21, 2) if ema21 else None,
            "ema50": round(ema50, 2) if ema50 else None,
            "atr": atr,
            "trend": trend,
            "support": round(low_20, 2),
            "resistance": round(high_20, 2),
            "updated_at": datetime.now(timezone.utc).isoformat()
        }

    def _run_watchdog(self):
        """Monitors heartbeat and flags stale connection."""
        while self.running:
            time.sleep(2.0)
            now = time.time()
            with self._lock:
                if self.status == "CONNECTED":
                    elapsed = now - self.last_heartbeat
                    if elapsed > 25.0:
                        self.status = "DISCONNECTED"
                        self.status_detail = f"No data received for {round(elapsed)}s. Reconnecting..."
                    elif elapsed > 10.0:
                        self.status = "STALE DATA"
                        self.status_detail = f"Data delayed ({round(elapsed)}s without update)"

    def subscribe(self) -> queue.Queue:
        """Registers a queue for SSE streaming."""
        q = queue.Queue(maxsize=100)
        with self._lock:
            self.subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue):
        """Removes a subscriber queue."""
        with self._lock:
            if q in self.subscribers:
                self.subscribers.remove(q)

    def _notify_subscribers(self, symbol: str, stream: str, data: Dict[str, Any]):
        """Pushes events to active SSE subscriber queues."""
        if not self.subscribers:
            return
        dead = []
        msg = {"symbol": symbol, "stream": stream, "data": data}
        with self._lock:
            for q in self.subscribers:
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                if q in self.subscribers:
                    self.subscribers.remove(q)

    def seed_candles(self, symbol: str, interval: str, candles: List[Dict[str, Any]]):
        """Seeds in-memory history from REST initial load to guarantee zero delay."""
        key = (symbol.upper(), interval.lower())
        with self._lock:
            if candles:
                self.candle_history[key] = candles[-150:]
                self._update_indicators(symbol.upper(), interval.lower())

    def get_snapshot(self, symbol: str, interval: str) -> Dict[str, Any]:
        """Returns thread-safe snapshot of prices, active candle, and indicators."""
        symbol_clean = symbol.upper()
        iv = interval.lower()
        key = (symbol_clean, iv)
        with self._lock:
            price_info = self.prices.get(symbol_clean, {})
            active_c = self.active_candles.get(key)
            hist = list(self.candle_history.get(key, []))
            ind = self.indicators.get(key, {})
            status = self.status
            status_detail = self.status_detail
            latency = self.latency_ms

        return {
            "symbol": symbol_clean,
            "interval": iv,
            "status": status,
            "status_detail": status_detail,
            "latency_ms": latency,
            "price": price_info.get("price"),
            "price_direction": price_info.get("direction", "FLAT"),
            "change_24h": price_info.get("change_24h"),
            "volume_24h": price_info.get("volume_24h"),
            "last_tick_time": price_info.get("timestamp_utc"),
            "active_candle": active_c,
            "candles_count": len(hist),
            "candles": hist + ([active_c] if active_c and not active_c.get("is_closed") else []),
            "indicators": ind
        }


# Global singleton instance
ws_engine = BinanceWebSocketEngine()
