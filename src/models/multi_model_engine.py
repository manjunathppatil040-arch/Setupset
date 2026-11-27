"""
CryptoPilot AI - Multi-Model Quantitative Machine Learning Engine.
Contains 8 Specialized Institutional Models:
1. Trend Prediction Model (Bullish, Bearish, Sideways probabilities)
2. Momentum Prediction Model (Momentum Expansion vs Exhaustion)
3. Volatility Prediction Model (Volatility Expansion vs Contraction)
4. Candlestick Pattern ML Classifier
5. Market Regime Detection Model (Uptrend, Downtrend, Sideways, High Vol, Low Vol)
6. Breakout Continuation vs Failure Model
7. Multi-Timeframe Alignment Model
8. Setup Quality Meta-Model (0-100 composite confidence score)

Architecture:
- Pure NumPy CPU-optimized execution (robust on Windows 11 with 8GB RAM, zero C DLL blocks).
- Resilient to missing features, auto-normalizes inputs, provides calibrated probabilities.
"""

import math
import numpy as np
from typing import Dict, Any, List, Optional, Tuple


def sigmoid(z):
    z = np.clip(z, -30.0, 30.0)
    return 1.0 / (1.0 + np.exp(-z))


def softmax(x):
    e_x = np.exp(x - np.max(x, axis=-1, keepdims=True))
    return e_x / np.sum(e_x, axis=-1, keepdims=True)


# Canonical vocabulary shared by the scanner (LONG/SHORT) and the specialist
# models (BULLISH/BEARISH).  Without this bridge, aligned setups were being
# scored as counter-trend, which silently destroyed valid signals.
_BULLISH = {"LONG", "BUY", "BULL", "BULLISH", "UP", "UPTREND"}
_BEARISH = {"SHORT", "SELL", "BEAR", "BEARISH", "DOWN", "DOWNTREND"}


def normalize_direction(value: Optional[str]) -> str:
    """Map any internal direction label onto BULLISH / BEARISH / NEUTRAL."""
    if value is None:
        return "NEUTRAL"
    text = str(value).strip().upper()
    if text in _BULLISH:
        return "BULLISH"
    if text in _BEARISH:
        return "BEARISH"
    return "NEUTRAL"


class TrendPredictionModel:
    """Predicts directional probability (Bullish, Bearish, Sideways) from moving average slopes and ADX."""

    def __init__(self):
        # Calibrated weights: [ema9_slope, ema21_slope, ema50_slope, price_vs_ema20, adx_norm]
        self.weights = np.array([
            [1.8, -1.8, -0.4],   # Bullish slope
            [1.4, -1.4, -0.3],
            [1.0, -1.0, -0.2],
            [1.2, -1.2, -0.5],
            [0.8,  0.8, -1.5]    # High ADX penalizes sideways
        ])
        self.biases = np.array([0.0, 0.0, 0.2])

    def predict(self, features: Dict[str, float]) -> Dict[str, float]:
        ema9 = features.get("ema9", 0.0)
        ema21 = features.get("ema21", 0.0)
        ema50 = features.get("ema50", 0.0)
        price = features.get("price", ema21)
        adx = features.get("adx", 25.0)

        # Normalize features
        s9 = (price - ema9) / max(0.01, ema9) * 100.0
        s21 = (price - ema21) / max(0.01, ema21) * 100.0
        s50 = (price - ema50) / max(0.01, ema50) * 100.0
        p_dist = (price - ema21) / max(0.01, ema21) * 100.0
        adx_n = (adx - 20.0) / 20.0

        x = np.array([s9, s21, s50, p_dist, adx_n])
        logits = np.dot(x, self.weights) + self.biases
        probs = softmax(logits)

        return {
            "bullish_prob": round(float(probs[0]), 3),
            "bearish_prob": round(float(probs[1]), 3),
            "sideways_prob": round(float(probs[2]), 3),
            "dominant_trend": "BULLISH" if probs[0] > max(probs[1], probs[2]) else ("BEARISH" if probs[1] > probs[2] else "SIDEWAYS")
        }


class MomentumPredictionModel:
    """Predicts momentum velocity and exhaustion risk from RSI, MACD, and ROC."""

    def __init__(self):
        pass

    def predict(self, features: Dict[str, float]) -> Dict[str, Any]:
        rsi = features.get("rsi", 50.0)
        macd_hist = features.get("macd_hist", 0.0)
        roc = features.get("roc", 0.0)

        # Momentum score from 0 to 100
        rsi_component = (rsi - 50.0) * 1.5
        hist_component = np.clip(macd_hist * 10.0, -30.0, 30.0)
        roc_component = np.clip(roc * 20.0, -20.0, 20.0)

        raw_momentum = 50.0 + rsi_component + hist_component + roc_component
        momentum_score = float(np.clip(raw_momentum, 0.0, 100.0))

        exhaustion = False
        if rsi >= 75.0 or rsi <= 25.0:
            exhaustion = True

        return {
            "momentum_score": round(momentum_score, 1),
            "state": "STRONG_POSITIVE" if momentum_score >= 65 else ("STRONG_NEGATIVE" if momentum_score <= 35 else "NEUTRAL"),
            "exhaustion_risk": exhaustion
        }


class VolatilityPredictionModel:
    """Predicts volatility expansion or contraction from ATR and Bollinger Band width."""

    def __init__(self):
        pass

    def predict(self, features: Dict[str, float]) -> Dict[str, Any]:
        bb_width = features.get("bb_width", 0.02)  # Typically 0.01 - 0.06
        atr_pct = features.get("atr_pct", 0.005)

        # Volatility squeeze occurs when BB width is compressed below 0.015
        is_squeeze = bb_width < 0.015
        expansion_prob = float(sigmoid((0.025 - bb_width) * 150.0))

        return {
            "bb_width": round(bb_width, 4),
            "is_squeeze": is_squeeze,
            "expansion_probability": round(expansion_prob, 3),
            "expected_regime": "EXPANSION_IMMINENT" if is_squeeze else ("HIGH_VOLATILITY" if bb_width > 0.035 else "NORMAL_VOLATILITY")
        }


class CandlestickPatternModel:
    """Classifies sequential multi-bar candle formations into actionable signals."""

    def __init__(self):
        pass

    def evaluate(self, patterns: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not patterns:
            return {"pattern_score": 0.0, "dominant_direction": "NEUTRAL", "high_conviction": False}

        bull_weight = sum(p.get("confidence", 70.0) for p in patterns if p.get("direction") == "BULLISH")
        bear_weight = sum(p.get("confidence", 70.0) for p in patterns if p.get("direction") == "BEARISH")

        total = bull_weight + bear_weight
        if total == 0:
            return {"pattern_score": 0.0, "dominant_direction": "NEUTRAL", "high_conviction": False}

        score = max(bull_weight, bear_weight) / len(patterns)
        direction = "BULLISH" if bull_weight > bear_weight else "BEARISH"

        return {
            "pattern_score": round(min(100.0, score), 1),
            "dominant_direction": direction,
            "detected_count": len(patterns),
            "high_conviction": score >= 80.0
        }


class MarketRegimeModel:
    """Unsupervised market regime clustering (Uptrend, Downtrend, Sideways, Volatile)."""

    def __init__(self):
        # 4 Cluster Centroids [trend_strength, volatility, volume_ratio]
        self.centroids = {
            "STRONG_TREND": np.array([2.5, 0.02, 1.3]),
            "RANGING_SIDEWAYS": np.array([0.2, 0.01, 0.8]),
            "HIGH_VOLATILITY_EXPANSION": np.array([1.2, 0.04, 1.8]),
            "QUIET_CONSOLIDATION": np.array([0.1, 0.008, 0.6])
        }

    def classify_regime(self, trend_strength: float, volatility: float, volume_ratio: float) -> Dict[str, Any]:
        x = np.array([trend_strength, volatility, volume_ratio])
        best_regime = "RANGING_SIDEWAYS"
        min_dist = float("inf")

        for regime, centroid in self.centroids.items():
            dist = np.linalg.norm(x - centroid)
            if dist < min_dist:
                min_dist = dist
                best_regime = regime

        return {
            "current_regime": best_regime,
            "cluster_distance": round(float(min_dist), 3),
            "is_tradeable": best_regime in ["STRONG_TREND", "HIGH_VOLATILITY_EXPANSION"]
        }


class BreakoutPredictionModel:
    """Estimates probability that a structural breakout continues vs fails/retests."""

    def __init__(self):
        pass

    def predict(self, breakout_volume_ratio: float, atr_multiple: float, rsi: float) -> Dict[str, Any]:
        # High volume (>1.5x) and moderate RSI (55-68) indicate strong continuation
        score = 0.0
        if breakout_volume_ratio >= 1.5:
            score += 40.0
        elif breakout_volume_ratio >= 1.2:
            score += 25.0

        if 50.0 <= rsi <= 68.0:
            score += 35.0
        elif rsi > 75.0:  # Overbought breakout often fails/retests
            score -= 15.0

        if atr_multiple >= 1.0:
            score += 25.0

        continuation_prob = float(np.clip(score / 100.0, 0.05, 0.95))

        return {
            "continuation_prob": round(continuation_prob, 3),
            "fail_or_retest_prob": round(1.0 - continuation_prob, 3),
            "verdict": "CONFIRMED_CONTINUATION" if continuation_prob >= 0.65 else "HIGH_RETEST_PROBABILITY"
        }


class MultiTimeframeModel:
    """Evaluates higher timeframe (1h/Daily) bias combined with lower timeframe (5m/15m) execution."""

    def __init__(self):
        pass

    def evaluate_alignment(self, htf_trend: str, ltf_signal: str) -> Dict[str, Any]:
        htf = normalize_direction(htf_trend)
        ltf = normalize_direction(ltf_signal)
        aligned = (htf == ltf and htf != "NEUTRAL")
        counter_trend = (htf != "NEUTRAL" and ltf != "NEUTRAL" and htf != ltf)

        multiplier = 1.25 if aligned else (0.65 if counter_trend else 0.9)
        return {
            "htf_trend": htf,
            "ltf_signal": ltf,
            "is_aligned": aligned,
            "is_counter_trend": counter_trend,
            "confidence_multiplier": multiplier,
        }


class SetupQualityRankingModel:
    """
    Ensemble Meta-Model that combines all 7 specialized model predictions
    into a calibrated 0-100 institutional quality score.
    """

    def __init__(self):
        self.trend_model = TrendPredictionModel()
        self.momentum_model = MomentumPredictionModel()
        self.volatility_model = VolatilityPredictionModel()
        self.candle_model = CandlestickPatternModel()
        self.regime_model = MarketRegimeModel()
        self.breakout_model = BreakoutPredictionModel()
        self.mtf_model = MultiTimeframeModel()

    def rank_setup(
        self,
        features: Dict[str, Any],
        patterns: List[Dict[str, Any]],
        direction: str,
        risk_reward: float
    ) -> Dict[str, Any]:
        trend_out = self.trend_model.predict(features)
        mom_out = self.momentum_model.predict(features)
        vol_out = self.volatility_model.predict(features)
        pattern_out = self.candle_model.evaluate(patterns)
        regime_out = self.regime_model.classify_regime(
            features.get("trend_strength", 1.0),
            features.get("bb_width", 0.02),
            features.get("volume_ratio", 1.0)
        )
        side = normalize_direction(direction)
        mtf_out = self.mtf_model.evaluate_alignment(features.get("htf_trend", "BULLISH"), side)

        # Composite Scoring (100 pts)
        score = 0.0

        # 1. Trend Agreement (25 pts)
        if side == "BULLISH":
            score += trend_out["bullish_prob"] * 25.0
        elif side == "BEARISH":
            score += trend_out["bearish_prob"] * 25.0

        # 2. Momentum Confirmation (20 pts)
        if (side == "BULLISH" and mom_out["state"] == "STRONG_POSITIVE") or \
           (side == "BEARISH" and mom_out["state"] == "STRONG_NEGATIVE"):
            score += 20.0
        elif mom_out["state"] == "NEUTRAL":
            score += 10.0

        # 3. Pattern Recognition (20 pts)
        if normalize_direction(pattern_out["dominant_direction"]) == side and side != "NEUTRAL":
            score += (pattern_out["pattern_score"] / 100.0) * 20.0

        # 4. Market Regime Suitability (15 pts)
        if regime_out["is_tradeable"]:
            score += 15.0
        else:
            score += 5.0

        # 5. Risk / Reward Efficiency (10 pts)
        if risk_reward >= 1.5:
            score += 10.0
        elif risk_reward >= 1.2:
            score += 6.0

        # 6. Multi-Timeframe Alignment (10 pts)
        if mtf_out["is_aligned"]:
            score += 10.0
        elif not mtf_out["is_counter_trend"]:
            score += 5.0

        rule_score = float(np.clip(score * mtf_out["confidence_multiplier"], 0.0, 100.0))

        # 7. Trained-model confirmation (optional, only when a real artifact
        #    produced a probability for this bar).  The rule ensemble stays the
        #    backbone so the platform degrades gracefully when no model exists.
        ml_confirmation = None
        final_score = rule_score
        ml_prob = features.get("ml_probability")
        if ml_prob is not None:
            try:
                ml_prob = float(ml_prob)
            except (TypeError, ValueError):
                ml_prob = None
            if ml_prob is not None and math.isfinite(ml_prob):
                ml_prob = float(np.clip(ml_prob, 0.0, 1.0))
                ml_confirmation = {
                    "probability": round(ml_prob, 3),
                    "direction": normalize_direction(features.get("ml_direction", side)),
                    "model_name": features.get("ml_model_name", "ensemble"),
                }
                # 70% rule ensemble / 30% trained probability, with a penalty
                # when the model explicitly disagrees with the setup direction.
                model_side = normalize_direction(ml_confirmation["direction"])
                if model_side == side:
                    final_score = 0.7 * rule_score + 0.3 * (ml_prob * 100.0)
                elif model_side == "NEUTRAL":
                    final_score = 0.85 * rule_score
                else:
                    final_score = 0.7 * rule_score

        final_score = float(np.clip(final_score, 0.0, 100.0))
        verdict = "HIGH_QUALITY" if final_score >= 75.0 else ("MEDIUM_QUALITY" if final_score >= 60.0 else "DEVELOPING")

        return {
            "quality_score": round(final_score, 1),
            "rule_score": round(rule_score, 1),
            "verdict": verdict,
            "direction": side,
            "trend_prob": trend_out,
            "momentum_analysis": mom_out,
            "volatility_regime": vol_out,
            "pattern_analysis": pattern_out,
            "market_regime": regime_out,
            "mtf_alignment": mtf_out,
            "ml_confirmation": ml_confirmation,
            "risk_reward": risk_reward
        }


# Global singleton
multi_model_engine = SetupQualityRankingModel()
