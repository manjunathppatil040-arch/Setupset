"""
CryptoPilot AI - Unusual Activity Detector.

Detects unusual volume, volatility expansion, and abnormal price movements.
These are ALERTS ONLY - they are not automatic trade signals.
"""

from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from src.features import technical as ta


def detect_unusual_activity(candles: List[Dict[str, Any]], volume_z_threshold: float = 3.0,
                            vol_expansion_threshold: float = 2.0, price_move_sigma: float = 3.0) -> Dict[str, Any]:
    if not candles or len(candles) < 30:
        return {"unusual": False, "alerts": [], "reason": "insufficient_data"}

    df = pd.DataFrame(candles)
    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(df.get(col, 0), errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"]).reset_index(drop=True)
    if len(df) < 30:
        return {"unusual": False, "alerts": []}

    close = df["close"].astype(float)
    volume = df["volume"].astype(float).fillna(0.0)
    ret = close.pct_change().dropna()

    alerts: List[str] = []

    # volume spike
    vol_mean = float(volume.iloc[-21:-1].mean())
    vol_std = float(volume.iloc[-21:-1].std(ddof=0))
    vol_z = (float(volume.iloc[-1]) - vol_mean) / vol_std if vol_std > 0 else 0.0
    if vol_z >= volume_z_threshold:
        alerts.append(f"UNUSUAL VOLUME: z={vol_z:.1f} (spike vs 20-bar)")

    # volatility expansion
    atr_series = ta.atr(df["high"].astype(float), df["low"].astype(float), close, 14)
    atr_pct = (atr_series / close).replace([np.inf, -np.inf], np.nan).dropna()
    if len(atr_pct) >= 50:
        recent = float(atr_pct.iloc[-1])
        med = float(atr_pct.rolling(50).median().iloc[-1])
        if med > 0 and recent / med >= vol_expansion_threshold:
            alerts.append(f"VOLATILITY EXPANSION: ATR% x{recent/med:.1f} of median")

    # abnormal price move (sigma)
    if len(ret) >= 30:
        r_mean = float(ret.iloc[-31:-1].mean())
        r_std = float(ret.iloc[-31:-1].std(ddof=0))
        last_move = float(ret.iloc[-1])
        sigma = (last_move - r_mean) / r_std if r_std > 0 else 0.0
        if abs(sigma) >= price_move_sigma:
            alerts.append(f"ABNORMAL PRICE MOVE: {last_move:+.2%} ({sigma:.1f}σ)")

    return {
        "unusual": len(alerts) > 0,
        "alerts": alerts,
        "volume_z": round(vol_z, 2),
        "last_move_pct": round(float(ret.iloc[-1]) * 100, 3) if len(ret) else 0.0,
        "note": "Alert only; not a trade signal.",
    }
