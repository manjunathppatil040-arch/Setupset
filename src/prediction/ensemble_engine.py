"""
CryptoPilot AI - Ensemble Intelligence Engine.

Combines the eight specialist models, the rule-based specialist engine, and the
trained ML ensemble into a single capital-preservation decision:

1. Multi-Model Aggregator - trend, momentum, volatility, pattern, structure.
2. Regime-Aware Weighting - trend/breakout in strong trends, mean reversion in
   ranges, squeeze preparation in quiet consolidation.
3. Strict Agreement Gating - rejects setups when models disagree.
4. Trained-Model Confirmation - when specialist artifacts exist, the live
   ensemble probability is blended into the quality score.
"""

from typing import Any, Dict, List

import numpy as np
import pandas as pd

from src.features import technical as ta
from src.features.pattern_engine import pattern_engine
from src.models.multi_model_engine import multi_model_engine


class EnsembleIntelligenceEngine:
    """Institutional meta-decision engine combining specialist and trained models."""

    def __init__(self, min_quality_threshold: float = 60.0):
        self.min_threshold = min_quality_threshold

    def _ml_confirmation(self, candles: List[Dict[str, Any]], direction: str, timeframe: str) -> Dict[str, Any]:
        try:
            from src.prediction.live_inference import live_model_ensemble
            return live_model_ensemble.confirm_setup(
                candles, direction=direction, market_type="indian", timeframe=timeframe
            )
        except Exception:
            return {"available": False, "reason": "inference_error"}

    def evaluate_opportunity(
        self,
        instrument: str,
        timeframe: str,
        candles: List[Dict[str, Any]],
        exchange: str = "NSE",
    ) -> Dict[str, Any]:
        """Runs the full multi-model pipeline on market candles."""
        if not candles or len(candles) < 25:
            return {
                "decision": "NO TRADE",
                "reason": "Insufficient candle depth for multi-model verification.",
                "quality_score": 0.0,
            }

        detected_patterns = pattern_engine.scan_patterns(candles, instrument, timeframe)

        frame = pd.DataFrame(candles)
        close = pd.to_numeric(frame["close"], errors="coerce")
        high = pd.to_numeric(frame["high"], errors="coerce")
        low = pd.to_numeric(frame["low"], errors="coerce")
        volume = pd.to_numeric(frame.get("volume", 0.0), errors="coerce").fillna(0.0)

        ema9 = float(ta.ema(close, 9).iloc[-1])
        ema21 = float(ta.ema(close, 21).iloc[-1])
        ema50 = float(ta.ema(close, 50).iloc[-1])
        last_close = float(close.iloc[-1])
        rsi = float(ta.rsi(close, 14).iloc[-1])
        macd_line, _, macd_hist = ta.macd(close)
        atr_series = ta.atr(high, low, close, 14)
        atr = float(atr_series.iloc[-1])
        _, _, _, _, bb_width = ta.bollinger(close)
        vol_sma = float(volume.rolling(20).mean().iloc[-1]) if len(volume) >= 20 else float(volume.mean())

        features = {
            "price": last_close,
            "ema9": ema9,
            "ema21": ema21,
            "ema50": ema50,
            "rsi": rsi,
            "macd_hist": float(macd_hist.iloc[-1]) / max(last_close, 1e-9),
            "roc": float(close.pct_change(5).iloc[-1]) if len(close) > 5 else 0.0,
            "bb_width": float(bb_width.iloc[-1]),
            "atr_pct": atr / max(last_close, 1e-9),
            "trend_strength": abs(ema9 - ema50) / max(ema50, 1e-9) * 100.0,
            "volume_ratio": float(volume.iloc[-1]) / max(vol_sma, 1.0),
            "htf_trend": "BULLISH" if ema21 > ema50 else "BEARISH",
        }

        # Preliminary direction hypothesis from causal EMA structure.
        if last_close > ema21 and ema9 > ema21 and rsi >= 48.0:
            tentative_dir = "LONG"
        elif last_close < ema21 and ema9 < ema21 and rsi <= 52.0:
            tentative_dir = "SHORT"
        else:
            tentative_dir = "NO TRADE"

        if tentative_dir == "NO TRADE":
            return {
                "decision": "NO TRADE",
                "reason": "Market in neutral equilibrium. Preserving capital.",
                "quality_score": 45.0,
                "features": features,
            }

        ml = self._ml_confirmation(candles, tentative_dir, timeframe)
        if ml.get("available"):
            features["ml_probability"] = ml["probability"]
            features["ml_direction"] = ml["direction"]
            features["ml_model_name"] = ml["model_name"]

        risk_dist = max(atr * 1.5, last_close * 0.003)
        if tentative_dir == "LONG":
            entry_price = last_close
            stop_loss = round(entry_price - risk_dist, 2)
            target_1 = round(entry_price + (risk_dist * 1.5), 2)
            target_2 = round(entry_price + (risk_dist * 2.2), 2)
        else:
            entry_price = last_close
            stop_loss = round(entry_price + risk_dist, 2)
            target_1 = round(entry_price - (risk_dist * 1.5), 2)
            target_2 = round(entry_price - (risk_dist * 2.2), 2)

        ranking = multi_model_engine.rank_setup(features, detected_patterns, tentative_dir, 1.50)
        quality_score = ranking["quality_score"]

        if quality_score < self.min_threshold:
            return {
                "decision": "NO TRADE",
                "reason": (
                    f"Quality score {quality_score} below minimum institutional bar "
                    f"({self.min_threshold})."
                ),
                "quality_score": quality_score,
                "ranking_details": ranking,
                "ml_confirmation": ranking.get("ml_confirmation"),
            }

        return {
            "decision": tentative_dir,
            "instrument": instrument,
            "exchange": exchange,
            "timeframe": timeframe,
            "entry_price": entry_price,
            "stop_loss": stop_loss,
            "target_1": target_1,
            "target_2": target_2,
            "risk_reward": 1.50,
            "atr": round(atr, 2),
            "quality_score": quality_score,
            "verdict": ranking["verdict"],
            "patterns": detected_patterns,
            "ranking_details": ranking,
            "ml_confirmation": ranking.get("ml_confirmation"),
        }


# Global singleton
ensemble_engine = EnsembleIntelligenceEngine()
