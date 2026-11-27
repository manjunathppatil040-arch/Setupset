"""
CryptoPilot AI - Market Regime Intelligence.

Classifies the current market environment and recommends which strategies are
suitable.  Pure causal computation on completed candles; no look-ahead.

Regimes:
    TRENDING            - directional, persistent (ADX high, EMAs ordered)
    RANGING             - mean-reverting, compressed
    HIGH_VOLATILITY     - ATR% expanded / chaotic
    LOW_VOLATILITY      - squeezed / quiet
    UNCERTAIN           - conflicting signals, low conviction
"""

from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from src.features import technical as ta

TRENDING = "TRENDING"
RANGING = "RANGING"
HIGH_VOLATILITY = "HIGH_VOLATILITY"
LOW_VOLATILITY = "LOW_VOLATILITY"
UNCERTAIN = "UNCERTAIN"

# Strategy selector: which strategies fit which regime.
STRATEGY_BY_REGIME: Dict[str, List[str]] = {
    TRENDING: ["TREND_FOLLOWING", "MOMENTUM", "PULLBACK", "BREAKOUT", "BREAKDOWN", "MTF"],
    RANGING: ["RANGE_BOUND", "REVERSAL", "MOMENTUM"],
    HIGH_VOLATILITY: ["VOLATILITY_EXPANSION", "BREAKOUT", "BREAKDOWN", "REVERSAL"],
    LOW_VOLATILITY: ["RANGE_BOUND", "VOLATILITY_EXPANSION", "BREAKOUT"],
    UNCERTAIN: ["RANGE_BOUND", "REVERSAL"],
}

# Per-regime confidence multiplier applied on top of strategy thresholds.
REGIME_SCORE_MULTIPLIER: Dict[str, float] = {
    TRENDING: 1.05,
    RANGING: 0.95,
    HIGH_VOLATILITY: 0.90,   # noisier -> stricter
    LOW_VOLATILITY: 1.00,
    UNCERTAIN: 0.80,         # conservative
}


def _frame(candles: List[Dict[str, Any]]) -> Optional[pd.DataFrame]:
    if not candles or len(candles) < 30:
        return None
    df = pd.DataFrame(candles)
    for col in ["open", "high", "low", "close", "volume"]:
        if col not in df.columns:
            df[col] = 0.0
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"])
    return df.reset_index(drop=True) if len(df) >= 30 else None


def detect_regime(candles: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Return regime classification + diagnostics for one instrument/timeframe."""
    df = _frame(candles)
    if df is None:
        return {
            "regime": UNCERTAIN, "confidence": 0.0, "reasons": ["insufficient_data"],
            "trend_strength": 0.0, "volatility_ratio": 1.0, "adx": 0.0, "direction": "NEUTRAL",
        }

    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)

    ema9 = ta.ema(close, 9).iloc[-1]
    ema21 = ta.ema(close, 21).iloc[-1]
    ema50 = ta.ema(close, 50).iloc[-1]
    adx_series, _, _ = ta.adx(high, low, close)
    adx = float(adx_series.iloc[-1]) if len(adx_series) else 0.0

    atr_series = ta.atr(high, low, close, 14)
    atr_pct = float((atr_series.iloc[-1] / close.iloc[-1])) if close.iloc[-1] else 0.0
    # volatility ratio = current ATR% / its own rolling median
    atr_pct_series = (atr_series / close).replace([np.inf, -np.inf], np.nan)
    vol_median = float(atr_pct_series.rolling(50).median().iloc[-1]) if len(atr_pct_series) >= 50 else atr_pct
    vol_median = vol_median if vol_median and vol_median > 0 else atr_pct or 1e-9
    vol_ratio = atr_pct / vol_median if vol_median else 1.0

    # trend direction + strength
    last = float(close.iloc[-1])
    bullish = last > ema9 > ema21 > ema50
    bearish = last < ema9 < ema21 < ema50
    trend_strength = abs(ema9 - ema50) / (ema50 + 1e-9) * 100.0
    direction = "BULLISH" if last > ema50 else ("BEARISH" if last < ema50 else "NEUTRAL")

    reasons: List[str] = []
    regime = UNCERTAIN
    confidence = 0.5

    if vol_ratio >= 1.6 and atr_pct >= 0.015:
        regime = HIGH_VOLATILITY
        confidence = min(0.95, 0.6 + (vol_ratio - 1.6) * 0.2)
        reasons.append(f"ATR% {atr_pct:.2%} expanded vs median (x{vol_ratio:.2f})")
    elif vol_ratio <= 0.55:
        regime = LOW_VOLATILITY
        confidence = min(0.9, 0.6 + (0.55 - vol_ratio) * 0.5)
        reasons.append(f"Volatility squeezed (x{vol_ratio:.2f} of median)")
    elif adx >= 22 and (bullish or bearish):
        regime = TRENDING
        confidence = min(0.95, 0.6 + (adx - 22) / 100.0)
        reasons.append(f"ADX {adx:.1f}, EMAs ordered {'bullish' if bullish else 'bearish'}")
    elif adx <= 18:
        regime = RANGING
        confidence = min(0.85, 0.55 + (18 - adx) / 100.0)
        reasons.append(f"ADX {adx:.1f} weak, range-bound")
    else:
        regime = UNCERTAIN
        confidence = 0.45
        reasons.append(f"Mixed signals (ADX {adx:.1f}, vol x{vol_ratio:.2f})")

    return {
        "regime": regime,
        "confidence": round(float(confidence), 3),
        "direction": direction,
        "trend_strength": round(float(trend_strength), 3),
        "adx": round(adx, 2),
        "atr_pct": round(atr_pct, 5),
        "volatility_ratio": round(float(vol_ratio), 3),
        "ema9": round(float(ema9), 6),
        "ema21": round(float(ema21), 6),
        "ema50": round(float(ema50), 6),
        "reasons": reasons,
        "score_multiplier": REGIME_SCORE_MULTIPLIER.get(regime, 1.0),
        "suggested_strategies": STRATEGY_BY_REGIME.get(regime, []),
    }


def select_strategies(regime_info: Dict[str, Any], all_strategies: List[str]) -> List[str]:
    """Strategy selector: pick strategies suitable for the current regime."""
    allowed = set(regime_info.get("suggested_strategies", []))
    picked = [s for s in all_strategies if s in allowed]
    # In uncertain markets, still allow conservative strategies rather than nothing.
    if not picked:
        picked = [s for s in ("RANGE_BOUND", "REVERSAL") if s in all_strategies] or list(all_strategies)
    return picked
