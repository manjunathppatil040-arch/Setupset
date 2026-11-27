"""
Historical Data Processing & Cleaning Pipeline.
Enforces UTC timestamps, sorts records chronologically, detects gaps, duplicates,
invalid OHLC logic, and outputs canonical clean OHLCV datasets.
"""

import os
import pandas as pd
import numpy as np
from pathlib import Path
from typing import Dict, Any, Tuple, Optional

BINANCE_KLINE_FIELDS = [
    "open_time", "open", "high", "low", "close", "volume",
    "close_time", "quote_volume", "trades_count",
    "taker_buy_base_volume", "taker_buy_quote_volume", "ignore"
]

CANONICAL_COLUMNS = ["timestamp", "open", "high", "low", "close", "volume"]


class HistoricalDataProcessor:
    """Cleans and validates raw Kline market data."""

    def __init__(self, processed_dir: Optional[Path] = None):
        root = Path(__file__).resolve().parent.parent.parent
        self.processed_dir = processed_dir or (root / "data" / "processed")
        self.processed_dir.mkdir(parents=True, exist_ok=True)

    def load_raw_csv(self, file_path: str) -> pd.DataFrame:
        """Loads and normalizes raw CSV into DataFrame."""
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            first_line = f.readline()

        has_header = "open_time" in first_line.lower() or "timestamp" in first_line.lower()
        if has_header:
            df = pd.read_csv(file_path)
            if "open_time" in df.columns:
                df = df.rename(columns={"open_time": "timestamp"})
        else:
            df = pd.read_csv(file_path, header=None, names=BINANCE_KLINE_FIELDS)
            df = df.rename(columns={"open_time": "timestamp"})

        # Timestamp normalization to UTC
        if pd.api.types.is_numeric_dtype(df["timestamp"]):
            df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        else:
            df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)

        for col in ["open", "high", "low", "close", "volume"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        df = df.sort_values("timestamp").reset_index(drop=True)
        return df

    def validate(self, df: pd.DataFrame, interval_minutes: int = 5) -> Dict[str, Any]:
        """Performs rigorous quality audit."""
        total_rows = len(df)
        nan_count = int(df[CANONICAL_COLUMNS].isna().sum().sum())
        
        zero_or_neg = int(((df["open"] <= 0) | (df["high"] <= 0) | (df["low"] <= 0) | (df["close"] <= 0)).sum())
        
        ohlc_violations = int((
            (df["high"] < df["low"]) |
            (df["high"] < df["open"]) |
            (df["high"] < df["close"]) |
            (df["low"] > df["open"]) |
            (df["low"] > df["close"])
        ).sum())

        duplicates = int(df.duplicated(subset=["timestamp"]).sum())

        expected_delta = pd.Timedelta(minutes=interval_minutes)
        time_diffs = df["timestamp"].diff().dropna()
        gaps = int((time_diffs > expected_delta).sum())

        status = "PASSED"
        if nan_count > 0 or zero_or_neg > 0 or ohlc_violations > 0:
            status = "FAILED"
        elif duplicates > 0 or gaps > 0:
            status = "WARNING"

        return {
            "total_rows": total_rows,
            "start_time": str(df["timestamp"].iloc[0]) if total_rows > 0 else None,
            "end_time": str(df["timestamp"].iloc[-1]) if total_rows > 0 else None,
            "nan_count": nan_count,
            "zero_or_negative_count": zero_or_neg,
            "ohlc_violations": ohlc_violations,
            "duplicates": duplicates,
            "unexpected_gaps": gaps,
            "status": status
        }

    def process_and_save(
        self,
        df: pd.DataFrame,
        symbol: str,
        interval: str,
        period: str
    ) -> Tuple[str, Dict[str, Any]]:
        """Removes duplicates, drops incomplete rows, and saves clean canonical dataset."""
        clean_df = df.drop_duplicates(subset=["timestamp"]).dropna(subset=CANONICAL_COLUMNS).copy()
        clean_df = clean_df.sort_values("timestamp").reset_index(drop=True)

        filename = f"{symbol.upper()}-{interval}-{period}-clean.csv"
        out_path = self.processed_dir / filename
        clean_df.to_csv(out_path, index=False)

        # Also save as Parquet if available
        parquet_path = self.processed_dir / f"{symbol.upper()}-{interval}-{period}-clean.parquet"
        try:
            clean_df.to_parquet(parquet_path, index=False)
        except Exception:
            pass

        audit = self.validate(clean_df)
        return str(out_path), audit
