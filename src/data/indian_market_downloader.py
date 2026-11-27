"""
Indian Market Historical and Intraday Data Ingestion Module.
Downloads or ingests historical data for Indian benchmarks (NIFTY50, BANKNIFTY)
and major equities (e.g. RELIANCE, TCS, INFY).
Supports live fetching via Yahoo Finance (with graceful offline fallback)
and ingestion of local CSV / Bhavcopy formats.
"""

import os
import urllib.request
import json
import pandas as pd
from typing import Optional, Dict, Any, List

INDIAN_INDICES = {
    "NIFTY50": "^NSEI",
    "BANKNIFTY": "^NSEBANK"
}

INDIAN_EQUITIES = {
    "RELIANCE": "RELIANCE.NS",
    "TCS": "TCS.NS",
    "INFY": "INFY.NS",
    "HDFCBANK": "HDFCBANK.NS",
    "ICICIBANK": "ICICIBANK.NS"
}

STANDARD_COLUMNS = ["timestamp", "open", "high", "low", "close", "volume"]


class IndianMarketDownloader:
    """Manages Indian market historical datasets."""

    def __init__(self, raw_dir: str = os.path.join("data", "raw", "indian_market")):
        self.raw_dir = raw_dir
        os.makedirs(self.raw_dir, exist_ok=True)

    def fetch_yahoo_history(
        self,
        symbol: str,
        interval: str = "1d",
        period: str = "1y"
    ) -> Dict[str, Any]:
        """
        Attempts to fetch data from Yahoo Finance API for Indian instruments.
        Returns detailed report and handles sandboxed/offline environments gracefully.
        """
        ticker = INDIAN_INDICES.get(symbol.upper(), INDIAN_EQUITIES.get(symbol.upper(), symbol))
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval={interval}&range={period}"
        
        result = {
            "symbol": symbol,
            "ticker": ticker,
            "interval": interval,
            "period": period,
            "network_status": "PENDING",
            "downloaded": False,
            "file_path": None,
            "rows": 0,
            "error": None
        }

        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
            with urllib.request.urlopen(req, timeout=10) as response:
                payload = json.loads(response.read().decode("utf-8"))
                
            chart_data = payload["chart"]["result"][0]
            timestamps = chart_data["timestamp"]
            quote = chart_data["indicators"]["quote"][0]
            
            df = pd.DataFrame({
                "timestamp": [pd.to_datetime(ts, unit='s') for ts in timestamps],
                "open": quote["open"],
                "high": quote["high"],
                "low": quote["low"],
                "close": quote["close"],
                "volume": quote["volume"]
            }).dropna()

            out_csv = os.path.join(self.raw_dir, f"{symbol.upper()}-{interval}-{period}.csv")
            df.to_csv(out_csv, index=False)

            result["downloaded"] = True
            result["network_status"] = "SUCCESS"
            result["file_path"] = out_csv
            result["rows"] = len(df)
            return result

        except urllib.error.URLError as e:
            result["downloaded"] = False
            result["network_status"] = "OFFLINE_OR_RESTRICTED"
            result["error"] = f"Network access restricted: {str(e.reason)}"
            return result
        except Exception as e:
            result["downloaded"] = False
            result["network_status"] = "FAILED"
            result["error"] = str(e)
            return result

    def generate_synthetic_benchmark(
        self,
        symbol: str = "NIFTY50",
        interval: str = "5m",
        days: int = 15,
        start_price: float = 21000.0
    ) -> str:
        """
        Generates realistic statistical sample data for testing when network is restricted.
        Simulates geometric Brownian motion with intraday volatility and Indian market trading hours (09:15 to 15:30 IST).
        """
        import numpy as np
        from datetime import datetime, timedelta

        dates = []
        opens, highs, lows, closes, volumes = [], [], [], [], []
        
        base_date = datetime(2023, 12, 1)
        curr_price = start_price

        for day in range(days):
            current_day = base_date + timedelta(days=day)
            # Skip weekends
            if current_day.weekday() >= 5:
                continue
            
            # 09:15 to 15:30 in 5m intervals = 75 bars per day
            start_time = current_day.replace(hour=9, minute=15)
            for bar in range(75):
                bar_time = start_time + timedelta(minutes=5 * bar)
                ret = np.random.normal(0.0001, 0.0018)
                o = curr_price
                c = round(o * (1 + ret), 2)
                h = round(max(o, c) * (1 + abs(np.random.normal(0, 0.0008))), 2)
                l = round(min(o, c) * (1 - abs(np.random.normal(0, 0.0008))), 2)
                vol = int(np.random.exponential(150000))
                
                dates.append(bar_time)
                opens.append(o)
                highs.append(h)
                lows.append(l)
                closes.append(c)
                volumes.append(vol)
                curr_price = c

        df = pd.DataFrame({
            "timestamp": dates,
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": volumes
        })

        out_csv = os.path.join(self.raw_dir, f"{symbol.upper()}-{interval}-2023-12-sample.csv")
        df.to_csv(out_csv, index=False)
        return out_csv
