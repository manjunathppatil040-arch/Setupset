"""
CryptoPilot AI - Scale-invariant model feature builder.

One function builds the exact feature matrix used for both training and live
inference.  All features are normalized by price / rolling statistics so a
model trained on multiple instruments can score any symbol or timeframe.

Causality: every feature at row t uses only rows <= t.  No resampling, no
forward-looking windows, no future labels.
"""

from typing import Any, Dict, List, Optional, Sequence, Union

import numpy as np
import pandas as pd

from src.features import technical as ta

MIN_BARS = 110

FEATURE_COLUMNS: List[str] = [
    "ret_1", "ret_3", "ret_5", "ret_10", "ret_20",
    "dist_ema_9", "dist_ema_21", "dist_ema_50", "dist_ema_100",
    "ema_9_21", "ema_21_50", "ema_50_100",
    "rsi_14", "rsi_7",
    "macd_line_pct", "macd_signal_pct", "macd_hist_pct",
    "roc_5", "roc_15",
    "atr_pct", "bb_pct_b", "bb_bandwidth",
    "rel_volume", "vol_z", "vwap_dev",
    "body_ratio", "upper_wick_ratio", "lower_wick_ratio", "close_position",
    "trend_alignment", "adx_norm", "plus_di_norm", "minus_di_norm",
    "stoch_k", "stoch_d", "williams_r", "cci_norm", "mfi",
    "obv_slope", "donchian_pos", "keltner_pos", "supertrend_dir",
    "htf_trend_score", "htf_slope", "volatility_ratio", "range_expansion", "gap_pct",
]

# Columns retained for labeling/backtesting but never fed to the model.
CONTEXT_COLUMNS = ["timestamp", "open", "high", "low", "close", "volume", "atr_14"]


def candles_to_frame(candles: Union[pd.DataFrame, Sequence[Dict[str, Any]]]) -> pd.DataFrame:
    """Normalize candle input into a sorted, numeric, timezone-aware frame."""
    if isinstance(candles, pd.DataFrame):
        df = candles.copy()
    else:
        df = pd.DataFrame(list(candles))
    if df.empty:
        return df

    required = {"timestamp", "open", "high", "low", "close"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Candles missing required columns: {sorted(missing)}")

    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, errors="coerce")
    for col in ["open", "high", "low", "close", "volume"]:
        if col not in df.columns:
            df[col] = 0.0
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["timestamp", "open", "high", "low", "close"])
    df = df.sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True)
    df["volume"] = df["volume"].fillna(0.0).clip(lower=0.0)
    return df


def build_feature_frame(candles: Union[pd.DataFrame, Sequence[Dict[str, Any]]]) -> pd.DataFrame:
    """Return context + 47 causal features for every sufficiently warmed bar."""
    df = candles_to_frame(candles)
    if len(df) < MIN_BARS:
        return pd.DataFrame(columns=CONTEXT_COLUMNS + FEATURE_COLUMNS)

    close = df["close"]
    high = df["high"]
    low = df["low"]
    open_ = df["open"]
    volume = df["volume"]

    out = df[["timestamp", "open", "high", "low", "close", "volume"]].copy()
    out["atr_14"] = ta.atr(high, low, close, 14)

    # Returns
    for horizon in (1, 3, 5, 10, 20):
        out[f"ret_{horizon}"] = close.pct_change(horizon)

    # Trend structure
    ema9 = ta.ema(close, 9)
    ema21 = ta.ema(close, 21)
    ema50 = ta.ema(close, 50)
    ema100 = ta.ema(close, 100)
    for span, series in ((9, ema9), (21, ema21), (50, ema50), (100, ema100)):
        out[f"dist_ema_{span}"] = close / (series + ta.EPS) - 1.0
    out["ema_9_21"] = ema9 / (ema21 + ta.EPS) - 1.0
    out["ema_21_50"] = ema21 / (ema50 + ta.EPS) - 1.0
    out["ema_50_100"] = ema50 / (ema100 + ta.EPS) - 1.0

    # Momentum
    out["rsi_14"] = ta.rsi(close, 14) / 100.0
    out["rsi_7"] = ta.rsi(close, 7) / 100.0
    macd_line, macd_signal, macd_hist = ta.macd(close)
    out["macd_line_pct"] = macd_line / (close + ta.EPS)
    out["macd_signal_pct"] = macd_signal / (close + ta.EPS)
    out["macd_hist_pct"] = macd_hist / (close + ta.EPS)
    out["roc_5"] = close.pct_change(5)
    out["roc_15"] = close.pct_change(15)

    # Volatility
    out["atr_pct"] = out["atr_14"] / (close + ta.EPS)
    _, _, _, pct_b, bandwidth = ta.bollinger(close)
    out["bb_pct_b"] = pct_b
    out["bb_bandwidth"] = bandwidth
    atr_mean = out["atr_pct"].rolling(50).mean()
    out["volatility_ratio"] = out["atr_pct"] / (atr_mean + ta.EPS) - 1.0
    out["range_expansion"] = (high - low) / (out["atr_14"] + ta.EPS)

    # Volume
    vol_sma = volume.rolling(20).mean()
    vol_std = volume.rolling(20).std()
    out["rel_volume"] = (volume / (vol_sma + ta.EPS)).clip(0.0, 10.0)
    out["vol_z"] = ((volume - vol_sma) / (vol_std + ta.EPS)).clip(-5.0, 5.0)
    out["vwap_dev"] = close / (ta.vwap(high, low, close, volume) + ta.EPS) - 1.0

    # Candle anatomy
    anatomy = ta.candle_metrics(df)
    for col in anatomy.columns:
        out[col] = anatomy[col]

    # Trend strength / oscillators
    alignment = np.where((ema9 > ema21) & (ema21 > ema50), 1.0,
                         np.where((ema9 < ema21) & (ema21 < ema50), -1.0, 0.0))
    out["trend_alignment"] = alignment
    adx_series, plus_di, minus_di = ta.adx(high, low, close)
    out["adx_norm"] = (adx_series / 100.0).clip(0.0, 1.0)
    out["plus_di_norm"] = (plus_di / 100.0).clip(0.0, 1.0)
    out["minus_di_norm"] = (minus_di / 100.0).clip(0.0, 1.0)
    stoch_k, stoch_d = ta.stochastic(high, low, close)
    out["stoch_k"] = stoch_k / 100.0
    out["stoch_d"] = stoch_d / 100.0
    out["williams_r"] = ta.williams_r(high, low, close) / 100.0
    out["cci_norm"] = (ta.cci(high, low, close) / 200.0).clip(-2.0, 2.0)
    out["mfi"] = ta.mfi(high, low, close, volume) / 100.0

    obv_series = ta.obv(close, volume)
    obv_scale = volume.rolling(20).mean() * 10.0 + ta.EPS
    out["obv_slope"] = (obv_series - obv_series.shift(10)) / obv_scale
    donchian_high, donchian_low = ta.donchian(high, low, 20)
    out["donchian_pos"] = (close - donchian_low) / (donchian_high - donchian_low + ta.EPS)
    kc_upper, kc_mid, kc_lower = ta.keltner(high, low, close)
    out["keltner_pos"] = (close - kc_mid) / (kc_upper - kc_lower + ta.EPS)
    st_dir, _ = ta.supertrend(high, low, close)
    out["supertrend_dir"] = st_dir.astype(float)

    # Multi-scale trend proxy (causal; no resampling leakage)
    macro = np.where((ema50 > ema100), 1.0, -1.0)
    out["htf_trend_score"] = (alignment + np.sign(out["ema_21_50"]) + macro) / 3.0
    out["htf_slope"] = ema50.pct_change(20)

    # Gaps (equity sessions / overnight)
    out["gap_pct"] = open_ / (close.shift(1) + ta.EPS) - 1.0

    out = out.replace([np.inf, -np.inf], np.nan)
    out = out.dropna(subset=FEATURE_COLUMNS).reset_index(drop=True)
    return out


def latest_feature_vector(candles: Union[pd.DataFrame, Sequence[Dict[str, Any]]]) -> Optional[Dict[str, Any]]:
    """Return the newest feature row plus context, or None when too short."""
    frame = build_feature_frame(candles)
    if frame.empty:
        return None
    row = frame.iloc[-1]
    features = {name: float(row[name]) for name in FEATURE_COLUMNS}
    return {
        "timestamp": row["timestamp"].isoformat(),
        "close": float(row["close"]),
        "atr_14": float(row["atr_14"]),
        "features": features,
        "rows_available": int(len(frame)),
    }
