"""
CryptoPilot AI - Canonical technical indicator library.

Every indicator is causal: the value at bar t only uses bars <= t.  The same
functions are used by historical feature engineering, model training, and live
inference so training/serving skew cannot occur.
"""

from typing import Tuple

import numpy as np
import pandas as pd

EPS = 1e-10


def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def sma(series: pd.Series, period: int) -> pd.Series:
    return series.rolling(period).mean()


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.where(delta > 0, 0.0).ewm(alpha=1 / period, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0.0)).ewm(alpha=1 / period, adjust=False).mean()
    rs = gain / (loss + EPS)
    return 100.0 - (100.0 / (1.0 + rs))


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> Tuple[pd.Series, pd.Series, pd.Series]:
    line = ema(close, fast) - ema(close, slow)
    sig = ema(line, signal)
    return line, sig, line - sig


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    prev = close.shift(1)
    return pd.concat(
        [high - low, (high - prev).abs(), (low - prev).abs()], axis=1
    ).max(axis=1)


def atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    return true_range(high, low, close).ewm(alpha=1 / period, adjust=False).mean()


def bollinger(close: pd.Series, period: int = 20, num_std: float = 2.0):
    mid = sma(close, period)
    std = close.rolling(period).std()
    upper = mid + std * num_std
    lower = mid - std * num_std
    pct_b = (close - lower) / (upper - lower + EPS)
    width = (upper - lower) / (mid + EPS)
    return upper, mid, lower, pct_b, width


def vwap(high: pd.Series, low: pd.Series, close: pd.Series, volume: pd.Series, period: int = 20) -> pd.Series:
    typical = (high + low + close) / 3.0
    pv = (typical * volume).rolling(period).sum()
    vv = volume.rolling(period).sum()
    return pv / (vv + EPS)


def adx(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14):
    up = high.diff()
    down = -low.diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=high.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=high.index)
    atr_series = true_range(high, low, close).ewm(alpha=1 / period, adjust=False).mean()
    plus_di = 100.0 * plus_dm.ewm(alpha=1 / period, adjust=False).mean() / (atr_series + EPS)
    minus_di = 100.0 * minus_dm.ewm(alpha=1 / period, adjust=False).mean() / (atr_series + EPS)
    dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di + EPS)
    return dx.ewm(alpha=1 / period, adjust=False).mean(), plus_di, minus_di


def stochastic(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14, smooth: int = 3):
    lowest = low.rolling(period).min()
    highest = high.rolling(period).max()
    k = 100.0 * (close - lowest) / (highest - lowest + EPS)
    d = k.rolling(smooth).mean()
    return k, d


def williams_r(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    highest = high.rolling(period).max()
    lowest = low.rolling(period).min()
    return -100.0 * (highest - close) / (highest - lowest + EPS)


def cci(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 20) -> pd.Series:
    typical = (high + low + close) / 3.0
    mean = typical.rolling(period).mean()
    mad = typical.rolling(period).apply(lambda x: np.mean(np.abs(x - np.mean(x))), raw=True)
    return (typical - mean) / (0.015 * mad + EPS)


def mfi(high: pd.Series, low: pd.Series, close: pd.Series, volume: pd.Series, period: int = 14) -> pd.Series:
    typical = (high + low + close) / 3.0
    flow = typical * volume
    delta = typical.diff()
    positive = flow.where(delta > 0, 0.0).rolling(period).sum()
    negative = flow.where(delta < 0, 0.0).rolling(period).sum()
    ratio = positive / (negative + EPS)
    return 100.0 - (100.0 / (1.0 + ratio))


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    direction = np.sign(close.diff().fillna(0.0))
    return (direction * volume).cumsum()


def donchian(high: pd.Series, low: pd.Series, period: int = 20):
    return high.rolling(period).max(), low.rolling(period).min()


def keltner(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 20, mult: float = 2.0):
    mid = ema(close, period)
    band = atr(high, low, close, period) * mult
    return mid + band, mid, mid - band


def supertrend(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 10, mult: float = 3.0):
    """Iterative Supertrend; returns (direction, line) where direction is +1/-1."""
    atr_series = atr(high, low, close, period).to_numpy()
    h = high.to_numpy()
    l = low.to_numpy()
    c = close.to_numpy()
    n = len(c)
    direction = np.ones(n, dtype=int)
    line = np.zeros(n, dtype=float)
    if n == 0:
        return pd.Series(direction, index=close.index), pd.Series(line, index=close.index)

    upper = (h + l) / 2.0 + mult * atr_series
    lower = (h + l) / 2.0 - mult * atr_series
    final_upper = upper.copy()
    final_lower = lower.copy()
    for i in range(1, n):
        if np.isnan(atr_series[i]):
            direction[i] = direction[i - 1]
            line[i] = line[i - 1]
            continue
        if c[i - 1] <= final_upper[i - 1]:
            final_upper[i] = min(upper[i], final_upper[i - 1])
        else:
            final_upper[i] = upper[i]
        if c[i - 1] >= final_lower[i - 1]:
            final_lower[i] = max(lower[i], final_lower[i - 1])
        else:
            final_lower[i] = lower[i]

        if c[i] > final_upper[i]:
            direction[i] = 1
        elif c[i] < final_lower[i]:
            direction[i] = -1
        else:
            direction[i] = direction[i - 1]
        line[i] = final_lower[i] if direction[i] == 1 else final_upper[i]

    return pd.Series(direction, index=close.index), pd.Series(line, index=close.index)


def candle_metrics(df: pd.DataFrame) -> pd.DataFrame:
    rng = (df["high"] - df["low"]).replace(0, np.nan)
    body = (df["close"] - df["open"]).abs()
    return pd.DataFrame({
        "body_ratio": (body / rng).fillna(0.0),
        "upper_wick_ratio": ((df["high"] - np.maximum(df["open"], df["close"])) / rng).fillna(0.0),
        "lower_wick_ratio": ((np.minimum(df["open"], df["close"]) - df["low"]) / rng).fillna(0.0),
        "close_position": ((df["close"] - df["low"]) / rng).fillna(0.5),
    }, index=df.index)
