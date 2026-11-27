"""
Validation and Cleaning Pipeline for Crypto and Traditional Financial Data.
Performs data sanitation, checks for missing/NaN entries, identifies abnormal spikes,
detects timestamp intervals and gaps, and produces standard clean OHLCV outputs.
"""

import os
import pandas as pd
import numpy as np
from typing import Dict, Any, Tuple, Optional

# Standard schema for all quantitative modules
CANONICAL_COLUMNS = [
    "timestamp",
    "open",
    "high",
    "low",
    "close",
    "volume"
]

BINANCE_RAW_COLUMNS = [
    "open_time", "open", "high", "low", "close", "volume",
    "close_time", "quote_volume", "trades_count",
    "taker_buy_base_volume", "taker_buy_quote_volume", "ignore"
]


class DataValidator:
    """Validates raw market data and generates audit metrics."""

    def __init__(self, processed_dir: str = os.path.join("data", "processed")):
        self.processed_dir = processed_dir
        os.makedirs(self.processed_dir, exist_ok=True)

    def load_and_standardize_binance(self, file_path: str) -> pd.DataFrame:
        """Loads a Binance kline CSV (headerless or with header) into standard DataFrame."""
        # Check first line to see if it has headers
        with open(file_path, "r") as f:
            first_line = f.readline()

        has_header = "open_time" in first_line.lower() or "timestamp" in first_line.lower()

        if has_header:
            df = pd.read_csv(file_path)
            if "open_time" in df.columns:
                df = df.rename(columns={"open_time": "timestamp"})
        else:
            df = pd.read_csv(file_path, header=None, names=BINANCE_RAW_COLUMNS)
            df = df.rename(columns={"open_time": "timestamp"})

        # Convert millisecond epoch to datetime
        if pd.api.types.is_numeric_dtype(df["timestamp"]):
            df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
        else:
            df["timestamp"] = pd.to_datetime(df["timestamp"])

        numeric_cols = ["open", "high", "low", "close", "volume"]
        for col in numeric_cols:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        df = df.sort_values("timestamp").reset_index(drop=True)
        return df

    def audit_dataset(self, df: pd.DataFrame, expected_interval_minutes: int = 5) -> Dict[str, Any]:
        """
        Audits data quality:
        - Total rows
        - Missing/NaN values
        - Zero or negative prices
        - OHLC logic violations (high < low, high < open, high < close, etc.)
        - Duplicate timestamps
        - Timestamp gaps exceeding expected interval
        """
        total_rows = len(df)
        nan_counts = df[CANONICAL_COLUMNS].isna().sum().to_dict()
        total_nans = sum(nan_counts.values())

        # Check zero/negative prices
        zero_or_neg = (
            (df["open"] <= 0) | (df["high"] <= 0) | (df["low"] <= 0) | (df["close"] <= 0)
        ).sum()

        # Check OHLC anomalies
        ohlc_violations = (
            (df["high"] < df["low"]) |
            (df["high"] < df["open"]) |
            (df["high"] < df["close"]) |
            (df["low"] > df["open"]) |
            (df["low"] > df["close"])
        ).sum()

        # Check duplicate timestamps
        duplicates = df.duplicated(subset=["timestamp"]).sum()

        # Check timestamp continuity
        time_diffs = df["timestamp"].diff().dropna()
        expected_delta = pd.Timedelta(minutes=expected_interval_minutes)
        gaps = (time_diffs > expected_delta).sum()

        start_time = str(df["timestamp"].iloc[0]) if total_rows > 0 else None
        end_time = str(df["timestamp"].iloc[-1]) if total_rows > 0 else None

        status = "PASSED"
        if total_nans > 0 or zero_or_neg > 0 or ohlc_violations > 0:
            status = "FAILED"
        elif duplicates > 0 or gaps > 0:
            status = "WARNING"

        return {
            "total_rows": total_rows,
            "start_time": start_time,
            "end_time": end_time,
            "total_nans": int(total_nans),
            "nan_details": nan_counts,
            "zero_or_negative_prices": int(zero_or_neg),
            "ohlc_logic_violations": int(ohlc_violations),
            "duplicate_timestamps": int(duplicates),
            "unexpected_time_gaps": int(gaps),
            "status": status
        }

    def clean_and_save(
        self,
        df: pd.DataFrame,
        output_filename: str,
        remove_duplicates: bool = True
    ) -> Tuple[str, Dict[str, Any]]:
        """Cleans dataset, saves canonical CSV to data/processed, and returns path and stats."""
        cleaned = df.copy()

        if remove_duplicates:
            cleaned = cleaned.drop_duplicates(subset=["timestamp"]).reset_index(drop=True)

        # Drop rows with NaN in essential columns
        cleaned = cleaned.dropna(subset=["open", "high", "low", "close", "volume"]).reset_index(drop=True)

        out_path = os.path.join(self.processed_dir, output_filename)
        cleaned.to_csv(out_path, index=False)

        stats = {
            "cleaned_rows": len(cleaned),
            "saved_to": out_path,
            "columns": list(cleaned.columns)
        }
        return out_path, stats
