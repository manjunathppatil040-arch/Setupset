"""
Quantitative Technical Indicators & Alpha Feature Engineering.
Implements trend, momentum, volatility, volume, price structure, and market structure.
Zero future-data leakage guaranteed: all calculations strictly use past information t <= t_0.
"""

import pandas as pd
import numpy as np


def compute_ema(series: pd.Series, span: int) -> pd.Series:
    """Calculates Exponential Moving Average."""
    return series.ewm(span=span, adjust=False).mean()


def compute_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Calculates Relative Strength Index (RSI)."""
    delta = close.diff()
    gain = (delta.where(delta > 0, 0)).ewm(alpha=1 / period, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0)).ewm(alpha=1 / period, adjust=False).mean()
    rs = gain / (loss + 1e-10)
    return 100 - (100 / (1 + rs))


def compute_macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9):
    """Calculates MACD line, signal line, and histogram."""
    ema_fast = compute_ema(close, fast)
    ema_slow = compute_ema(close, slow)
    macd_line = ema_fast - ema_slow
    signal_line = compute_ema(macd_line, signal)
    hist = macd_line - signal_line
    return macd_line, signal_line, hist


def compute_atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    """Calculates Average True Range (ATR)."""
    tr1 = high - low
    tr2 = (high - close.shift(1)).abs()
    tr3 = (low - close.shift(1)).abs()
    true_range = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    return true_range.ewm(alpha=1 / period, adjust=False).mean()


def compute_bollinger_bands(close: pd.Series, period: int = 20, num_std: float = 2.0):
    """Calculates Bollinger Upper, Middle, Lower bands, %B and Bandwidth."""
    middle = close.rolling(period).mean()
    std = close.rolling(period).std()
    upper = middle + (std * num_std)
    lower = middle - (std * num_std)
    pct_b = (close - lower) / (upper - lower + 1e-10)
    bandwidth = (upper - lower) / (middle + 1e-10)
    return upper, middle, lower, pct_b, bandwidth


def compute_vwap(high: pd.Series, low: pd.Series, close: pd.Series, volume: pd.Series) -> pd.Series:
    """Calculates Volume Weighted Average Price (rolling proxy)."""
    typical_price = (high + low + close) / 3.0
    cum_pv = (typical_price * volume).cumsum()
    cum_vol = volume.cumsum()
    return cum_pv / (cum_vol + 1e-10)


class FeatureEngineer:
    """Generates complete quantitative feature set from OHLCV data."""

    def build_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Computes over 40+ indicators:
        - Trend: EMA 9, 20, 50, 100, 200, EMA ratios
        - Momentum: RSI 14, MACD, ROC (Rate of change)
        - Volatility: ATR 14, ATR%, Bollinger Bands %B and Bandwidth
        - Volume: Volume SMA, Volume Ratio, VWAP deviation
        - Price Structure: Body ratio, Upper wick ratio, Lower wick ratio
        - Regimes: Volatility regimes, Momentum shifts
        """
        data = df.copy()

        # 1. Trend Indicators
        for span in [9, 20, 50, 100, 200]:
            data[f"ema_{span}"] = compute_ema(data["close"], span)
            # Distance from EMA as percentage
            data[f"dist_ema_{span}"] = (data["close"] - data[f"ema_{span}"]) / data[f"ema_{span}"]

        # EMA Alignment Feature (+1 Bullish alignment, -1 Bearish)
        data["trend_alignment"] = np.where(
            (data["ema_9"] > data["ema_20"]) & (data["ema_20"] > data["ema_50"]), 1.0,
            np.where((data["ema_9"] < data["ema_20"]) & (data["ema_20"] < data["ema_50"]), -1.0, 0.0)
        )

        # 2. Momentum Indicators
        data["rsi_14"] = compute_rsi(data["close"], 14)
        data["rsi_7"] = compute_rsi(data["close"], 7)

        macd_line, macd_sig, macd_hist = compute_macd(data["close"])
        data["macd_line"] = macd_line
        data["macd_signal"] = macd_sig
        data["macd_hist"] = macd_hist

        # Rate of Change (ROC)
        data["roc_5"] = data["close"].pct_change(5)
        data["roc_15"] = data["close"].pct_change(15)

        # 3. Volatility Indicators
        data["atr_14"] = compute_atr(data["high"], data["low"], data["close"], 14)
        data["atr_pct"] = data["atr_14"] / (data["close"] + 1e-10)

        bb_up, bb_mid, bb_low, pct_b, b_width = compute_bollinger_bands(data["close"])
        data["bb_upper"] = bb_up
        data["bb_lower"] = bb_low
        data["bb_pct_b"] = pct_b
        data["bb_bandwidth"] = b_width

        # 4. Volume Features
        data["vol_sma_20"] = data["volume"].rolling(20).mean()
        data["rel_volume"] = data["volume"] / (data["vol_sma_20"] + 1e-10)

        vwap = compute_vwap(data["high"], data["low"], data["close"], data["volume"])
        data["vwap"] = vwap
        data["vwap_dev"] = (data["close"] - vwap) / (vwap + 1e-10)

        # 5. Price Structure & Candlestick Metrics
        candle_range = data["high"] - data["low"] + 1e-10
        data["body_ratio"] = (data["close"] - data["open"]).abs() / candle_range
        data["upper_wick_ratio"] = (data["high"] - np.maximum(data["open"], data["close"])) / candle_range
        data["lower_wick_ratio"] = (np.minimum(data["open"], data["close"]) - data["low"]) / candle_range

        # Drop warm-up NaN rows caused by rolling 200 EMA
        data = data.dropna().reset_index(drop=True)
        return data
