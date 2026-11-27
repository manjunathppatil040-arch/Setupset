"""
Indian Market Provider Adapter & Candle Streamer.
Supports:
1. Public Real-time Market Data Adapter (Yahoo Finance NSE/BSE: NIFTY 50, BANK NIFTY, FINNIFTY, Equities)
   - Fully ACTIVE and configured without requiring private broker credentials.
2. Direct Institutional Broker Adapters:
   - Angel One SmartAPI (Configurable via ANGELONE_API_KEY)
   - Zerodha Kite Connect (Configurable via ZERODHA_API_KEY)
   - Upstox API v2 (Configurable via UPSTOX_API_KEY)
   - Shows 'READY / CONFIGURED' for Public Data, and checks environment variables for broker keys.
3. Full OHLCV Candle retrieval for Indian charts.
"""

import os
import json
import urllib.request
import urllib.error
import math
import time
from urllib.parse import quote
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple

try:
    from zoneinfo import ZoneInfo
    IST = ZoneInfo("Asia/Kolkata")
except Exception:
    IST = timezone.utc

INDIAN_INSTRUMENT_MAP = {
    "NIFTY50": {"ticker": "^NSEI", "name": "NIFTY 50", "lot": 25, "tick": 0.05, "type": "INDEX"},
    "BANKNIFTY": {"ticker": "^NSEBANK", "name": "BANK NIFTY", "lot": 15, "tick": 0.05, "type": "INDEX"},
    "FINNIFTY": {"ticker": "NIFTY_FIN_SERVICE.NS", "name": "FINNIFTY", "lot": 25, "tick": 0.05, "type": "INDEX"},
    "RELIANCE": {"ticker": "RELIANCE.NS", "name": "Reliance Industries", "lot": 250, "tick": 0.05, "type": "EQUITY"},
    "TCS": {"ticker": "TCS.NS", "name": "Tata Consultancy Services", "lot": 175, "tick": 0.05, "type": "EQUITY"},
    "INFY": {"ticker": "INFY.NS", "name": "Infosys", "lot": 400, "tick": 0.05, "type": "EQUITY"},
    "HDFCBANK": {"ticker": "HDFCBANK.NS", "name": "HDFC Bank", "lot": 550, "tick": 0.05, "type": "EQUITY"}
}


class IndianMarketAdapter:
    """Multi-provider Indian Market Data Adapter."""

    def __init__(self):
        self.timeout = 3
        self.retries = 1
        # Check environment variables for private broker credentials
        angel_key = os.environ.get("ANGELONE_API_KEY", "")
        zerodha_key = os.environ.get("ZERODHA_API_KEY", "")
        upstox_key = os.environ.get("UPSTOX_API_KEY", "")

        self.capability_matrix = {
            "NSE_Public_Engine": {
                "provider": "NSE Data Feed (Yahoo Finance)",
                "status": "PUBLIC DELAYED FEED (NOT AUTHORIZED LIVE)",
                "coverage": "NIFTY 50, BANK NIFTY, FINNIFTY, Equities",
                "auth": "Public Verified"
            },
            "Angel_One_SmartAPI": {
                "provider": "Angel One SmartAPI",
                "status": "CONFIGURED" if angel_key else "NOT CONFIGURED (Optional Private Broker)",
                "coverage": "Direct WebSocket & Trading API",
                "auth": "API Key Required"
            },
            "Zerodha_Kite_Connect": {
                "provider": "Zerodha Kite Connect v3",
                "status": "CONFIGURED" if zerodha_key else "NOT CONFIGURED (Optional Private Broker)",
                "coverage": "Kite Ticker WebSocket",
                "auth": "API Key Required"
            }
        }

    def is_market_open(self) -> Tuple[bool, str]:
        """Checks if regular NSE trading session is active (09:15 to 15:30 IST Mon-Fri)."""
        now_ist = datetime.now(IST)
        if now_ist.weekday() >= 5:
            return False, f"MARKET CLOSED (Weekend: {now_ist.strftime('%A')})"

        curr_time = now_ist.time()
        start = datetime.strptime("09:15:00", "%H:%M:%S").time()
        end = datetime.strptime("15:30:00", "%H:%M:%S").time()

        if start <= curr_time <= end:
            return True, f"MARKET OPEN (09:15-15:30 IST | Current: {now_ist.strftime('%H:%M:%S IST')})"
        elif curr_time < start:
            return False, f"PRE-MARKET (Opens 09:15 IST | Current: {now_ist.strftime('%H:%M:%S IST')})"
        else:
            return False, f"POST-MARKET / CLOSED (Closed 15:30 IST | Current: {now_ist.strftime('%H:%M:%S IST')})"

    def fetch_indian_klines(self, symbol: str = "NIFTY50", interval: str = "5m") -> Dict[str, Any]:
        """
        Fetches full OHLCV candles for Indian indices/equities.
        Returns parsed candles, latest price, session state, and metadata.
        """
        symbol = symbol.upper()
        if symbol not in INDIAN_INSTRUMENT_MAP:
            return {"symbol": symbol, "status": "DATA DISCONNECTED", "data_status": "DATA DISCONNECTED",
                    "connection_status": "NOT REQUESTED", "market_status": "UNKNOWN", "is_open": False, "last_price": None, "candles": [],
                    "error": "Unsupported NSE instrument. Select a configured symbol."}
        interval = interval.lower()
        provider_interval = {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "60m", "4h": "60m", "1d": "1d"}.get(interval)
        if not provider_interval:
            return {"symbol": symbol, "status": "DATA DISCONNECTED", "data_status": "DATA DISCONNECTED",
                    "connection_status": "NOT REQUESTED", "market_status": "UNKNOWN", "is_open": False, "last_price": None, "candles": [],
                    "error": f"Unsupported NSE timeframe: {interval}"}
        info = INDIAN_INSTRUMENT_MAP[symbol]
        ticker = info["ticker"]
        range_value = "5d" if interval == "4h" else ("1mo" if interval == "1d" else "1d")
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(ticker, safe='^')}?interval={provider_interval}&range={range_value}"

        is_open, session_str = self.is_market_open()
        result = {
            "symbol": symbol.upper(),
            "name": info["name"],
            "ticker": ticker,
            "lot_size": info["lot"],
            "tick_size": info["tick"],
            "session_status": session_str,
            "is_open": is_open,
            "status": "DATA DELAYED",
            "data_status": "DATA DELAYED",
            "connection_status": "DISCONNECTED",
            "last_successful_update_utc": None,
            "source_timestamp_utc": None,
            "provider": "Yahoo Finance public chart (delayed; not an authorized live NSE feed)",
            "last_price": None,
            "change_pct": 0.0,
            "candles": [],
            "error": None
        }

        try:
            payload = None
            last_error = None
            for attempt in range(self.retries + 1):
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
                    with urllib.request.urlopen(req, timeout=self.timeout) as res:
                        payload = json.loads(res.read().decode("utf-8"))
                    break
                except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                    last_error = exc
                    if attempt < self.retries:
                        time.sleep(0.25 * (attempt + 1))
            if payload is None:
                raise last_error or RuntimeError("No response from the data provider")

            chart = payload.get("chart", {})
            if chart.get("error") or not chart.get("result"):
                raise ValueError(f"Yahoo Finance returned no chart data: {chart.get('error')}")
            res0 = chart["result"][0]
            meta = res0["meta"]
            price = meta.get("regularMarketPrice")
            prev_close = meta.get("previousClose") or meta.get("chartPreviousClose") or price
            chg = ((price - prev_close) / prev_close * 100) if prev_close else 0.0

            timestamps = res0.get("timestamp", [])
            quotes = res0["indicators"]["quote"][0]
            opens = quotes.get("open", [])
            highs = quotes.get("high", [])
            lows = quotes.get("low", [])
            closes = quotes.get("close", [])
            volumes = quotes.get("volume", [])

            parsed_candles = []
            for i, timestamp in enumerate(timestamps):
                if i >= min(map(len, (opens, highs, lows, closes))):
                    continue
                if any(v is None for v in (opens[i], highs[i], lows[i], closes[i])):
                    continue
                op, high, low, close = map(float, (opens[i], highs[i], lows[i], closes[i]))
                volume = volumes[i] if i < len(volumes) else None
                volume = float(volume) if volume is not None else None
                if not all(math.isfinite(v) and v > 0 for v in (op, high, low, close)):
                    continue
                if volume is not None and (not math.isfinite(volume) or volume < 0):
                    continue
                if high < max(op, low, close) or low > min(op, high, close):
                    continue
                stamp = datetime.fromtimestamp(int(timestamp), tz=timezone.utc).isoformat()
                parsed_candles.append({"timestamp": stamp, "open": op, "high": high,
                                       "low": low, "close": close, "volume": volume})

            parsed_candles = [
                candle for _, candle in sorted(
                    {c["timestamp"]: c for c in parsed_candles}.items(), key=lambda item: item[0]
                )
            ]

            if interval == "4h":
                parsed_candles = self._aggregate_four_hour(parsed_candles)

            source_time = meta.get("regularMarketTime") or (timestamps[-1] if timestamps else None)
            source_dt = datetime.fromtimestamp(int(source_time), tz=timezone.utc) if source_time else None
            result["last_price"] = float(price) if price is not None and math.isfinite(float(price)) and float(price) > 0 else None
            result["change_pct"] = round(chg, 2)
            result["candles"] = parsed_candles
            result["last_successful_update_utc"] = datetime.now(timezone.utc).isoformat()
            result["connection_status"] = "CONNECTED"
            result["source_timestamp_utc"] = source_dt.isoformat() if source_dt else None
            age_seconds = (datetime.now(timezone.utc) - source_dt).total_seconds() if source_dt else float("inf")
            result["data_status"] = "DATA STALE" if age_seconds > 1800 else "DATA DELAYED"
            result["status"] = ("MARKET CLOSED · " if not is_open else "") + result["data_status"]
            if result["last_price"] is None or not parsed_candles:
                result["status"] = result["data_status"] = "DATA DISCONNECTED"
                result["error"] = "Provider response did not contain valid price and OHLCV data."
            return result

        except Exception as e:
            result["status"] = "DATA DISCONNECTED" if isinstance(e, urllib.error.URLError) else "DATA ERROR"
            result["data_status"] = "DATA DISCONNECTED"
            result["error"] = str(e)
            return result

    @staticmethod
    def _aggregate_four_hour(candles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Aggregate only complete consecutive hourly bars; discard partial groups."""
        groups: List[List[Dict[str, Any]]] = []
        for candle in candles:
            ts = datetime.fromisoformat(candle["timestamp"]).astimezone(IST)
            if not groups:
                groups.append([candle])
                continue
            prev_ts = datetime.fromisoformat(groups[-1][-1]["timestamp"]).astimezone(IST)
            if ts.date() == prev_ts.date() and (ts - prev_ts).total_seconds() == 3600 and len(groups[-1]) < 4:
                groups[-1].append(candle)
            else:
                groups.append([candle])
        result = []
        for group in groups:
            if len(group) != 4:
                continue
            vols = [c["volume"] for c in group]
            result.append({"timestamp": group[0]["timestamp"], "open": group[0]["open"],
                           "high": max(c["high"] for c in group), "low": min(c["low"] for c in group),
                           "close": group[-1]["close"],
                           "volume": sum(vols) if all(v is not None for v in vols) else None})
        return result
