"""
CryptoPilot AI - Live Model Inference & Ensemble.

Loads the trained specialist artifacts from the registry, builds the exact same
causal feature vector used during training, and produces calibrated
probabilities plus a combined trading decision.

The ensemble never invents a prediction: when no artifact is available (or the
candle history is too short) it returns ``available=False`` and the rule-based
scanner continues to work on its own.
"""

import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Union

import numpy as np
import pandas as pd

from src.features.live_features import FEATURE_COLUMNS, latest_feature_vector
from src.models.registry import ModelRegistry, model_registry

SPECIALIST_TARGETS = [
    "directional", "trend", "momentum", "volatility",
    "regime", "breakout", "pattern", "mtf",
]

MARKET_SCOPE = {
    "spot": "crypto",
    "futures": "crypto",
    "crypto": "crypto",
    "indian_equity": "indian",
    "indian_fo": "indian",
    "nse": "indian",
    "indian": "indian",
}


def resolve_scope(market_type: Optional[str]) -> str:
    key = str(market_type or "crypto").strip().lower()
    return MARKET_SCOPE.get(key, "crypto")


def _apply_scaler_row(row: np.ndarray, scaler: Dict[str, List[float]]) -> np.ndarray:
    center = np.asarray(scaler["center"], dtype=float)
    scale = np.asarray(scaler["scale"], dtype=float)
    lower = np.asarray(scaler["lower"], dtype=float)
    upper = np.asarray(scaler["upper"], dtype=float)
    scaled = (row - center) / scale
    return np.clip(scaled, (lower - center) / scale, (upper - center) / scale)


class LiveModelEnsemble:
    """Runs the trained specialists on the newest completed candle."""

    def __init__(self, registry: Optional[ModelRegistry] = None):
        self.registry = registry or model_registry
        self.min_confidence = float(os.environ.get("CRYPTOPILOT_ML_MIN_CONFIDENCE", "0.45"))
        self._status_cache: Optional[Dict[str, Any]] = None

    # ------------------------------------------------------------------ status
    def model_status(self) -> Dict[str, Any]:
        """Dashboard-friendly inventory of trained/loaded specialists."""
        if self._status_cache is not None:
            return self._status_cache
        models: Dict[str, Any] = {}
        loaded = 0
        for entry in self.registry.list_models():
            name = entry["name"]
            artifact = self.registry.load_model(name)
            if artifact is None:
                continue
            loaded += 1
            metadata = artifact.get("metadata", {})
            models[name] = {
                "version": artifact.get("version"),
                "trained_at": artifact.get("trained_at"),
                "scope": metadata.get("scope"),
                "target": metadata.get("target"),
                "description": metadata.get("description"),
                "train_samples": metadata.get("train_samples"),
                "test_samples": metadata.get("test_samples"),
                "metrics": artifact.get("metrics", {}),
            }
        status = {
            "available": loaded > 0,
            "model_count": loaded,
            "models": models,
            "feature_count": len(FEATURE_COLUMNS),
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }
        self._status_cache = status
        return status

    # ----------------------------------------------------------------- predict
    def predict(
        self,
        candles: Union[pd.DataFrame, Sequence[Dict[str, Any]]],
        market_type: str = "crypto",
        timeframe: str = "5m",
    ) -> Dict[str, Any]:
        """Returns per-model probabilities and the combined ensemble decision."""
        scope = resolve_scope(market_type)
        vector = latest_feature_vector(candles)
        if vector is None:
            return {
                "available": False,
                "reason": "insufficient_history",
                "scope": scope,
                "timeframe": timeframe,
                "models_used": [],
            }

        raw = np.array([vector["features"][c] for c in FEATURE_COLUMNS], dtype=float)
        outputs: Dict[str, Dict[str, Any]] = {}
        models_used: List[str] = []
        versions: Dict[str, str] = {}

        for target in SPECIALIST_TARGETS:
            artifact = self.registry.load_model(f"{scope}__{target}")
            if artifact is None:
                continue
            if artifact.get("feature_columns") != FEATURE_COLUMNS:
                continue
            scaler = artifact.get("metadata", {}).get("scaler")
            if not scaler:
                continue
            x = _apply_scaler_row(raw, scaler).reshape(1, -1)
            try:
                proba = artifact["model"].predict_proba(x)[0]
            except Exception:
                continue
            classes = artifact.get("classes", [])
            names = artifact.get("class_names", {})
            dist = {
                names.get(str(int(c)), str(c)): round(float(p), 4)
                for c, p in zip(classes, proba)
            }
            outputs[target] = {
                "probabilities": dist,
                "top": max(dist.items(), key=lambda kv: kv[1])[0] if dist else None,
            }
            models_used.append(f"{scope}__{target}")
            versions[target] = artifact.get("version")

        if not outputs:
            return {
                "available": False,
                "reason": "no_models_for_scope",
                "scope": scope,
                "timeframe": timeframe,
                "models_used": [],
                "feature_timestamp": vector["timestamp"],
            }

        directional = outputs.get("directional", {}).get("probabilities", {})
        trend = outputs.get("trend", {}).get("probabilities", {})
        momentum = outputs.get("momentum", {}).get("probabilities", {})
        pattern = outputs.get("pattern", {}).get("probabilities", {})
        volatility = outputs.get("volatility", {}).get("probabilities", {})
        regime = outputs.get("regime", {}).get("probabilities", {})
        breakout = outputs.get("breakout", {}).get("probabilities", {})
        mtf = outputs.get("mtf", {}).get("probabilities", {})

        def p(dist: Dict[str, float], key: str, default: float = 0.0) -> float:
            return float(dist.get(key, default))

        # Directional evidence.  Missing specialists contribute their neutral
        # probability so the weights always sum to one.
        bull = (
            0.45 * p(directional, "LONG")
            + 0.20 * p(trend, "BULLISH")
            + 0.20 * p(pattern, "BULLISH")
            + 0.15 * p(breakout, "CONFIRMED_CONTINUATION")
        )
        bear = (
            0.45 * p(directional, "SHORT")
            + 0.20 * p(trend, "BEARISH")
            + 0.20 * p(pattern, "BEARISH")
            + 0.15 * (1.0 - p(breakout, "CONFIRMED_CONTINUATION"))
        )
        no_trade = (
            0.45 * p(directional, "NO_TRADE")
            + 0.20 * p(trend, "SIDEWAYS")
            + 0.20 * p(pattern, "NEUTRAL")
        )

        # Momentum confirmation shifts probability toward the matching side.
        mom_bull = p(momentum, "STRONG_POSITIVE")
        mom_bear = p(momentum, "STRONG_NEGATIVE")
        bull *= 0.85 + 0.30 * mom_bull
        bear *= 0.85 + 0.30 * mom_bear

        # Higher-timeframe alignment raises conviction, not direction.
        aligned = p(mtf, "ALIGNED", 0.5)
        bull *= 0.85 + 0.30 * aligned
        bear *= 0.85 + 0.30 * aligned
        no_trade *= 1.15 - 0.30 * aligned

        # Volatility expansion and high-volatility regimes increase risk.
        expansion = p(volatility, "EXPANSION")
        high_vol_regime = p(regime, "HIGH_VOLATILITY")
        risk = min(0.35, 0.18 * expansion + 0.20 * high_vol_regime)
        bull *= 1.0 - risk
        bear *= 1.0 - risk
        no_trade *= 1.0 + risk

        total = bull + bear + no_trade
        if total <= 0:
            total = 1.0
        bull, bear, no_trade = bull / total, bear / total, no_trade / total

        best_side = "LONG" if bull >= bear else "SHORT"
        best_prob = max(bull, bear)
        if best_prob < self.min_confidence or no_trade >= best_prob:
            direction = "NO_TRADE"
            confidence = no_trade
        else:
            direction = best_side
            confidence = best_prob

        # Cross-model agreement (how many specialists point the same way).
        votes = []
        if directional:
            votes.append("LONG" if p(directional, "LONG") >= p(directional, "SHORT") else "SHORT")
        if trend:
            votes.append("LONG" if p(trend, "BULLISH") >= p(trend, "BEARISH") else "SHORT")
        if pattern:
            votes.append("LONG" if p(pattern, "BULLISH") >= p(pattern, "BEARISH") else "SHORT")
        if momentum:
            votes.append("LONG" if p(momentum, "STRONG_POSITIVE") >= p(momentum, "STRONG_NEGATIVE") else "SHORT")
        agreement = (votes.count(best_side) / len(votes)) if votes else 0.0

        regime_top = outputs.get("regime", {}).get("top")
        volatility_top = outputs.get("volatility", {}).get("top")
        breakout_top = outputs.get("breakout", {}).get("top")

        explanations = [
            f"Directional model: LONG {p(directional,'LONG'):.2f} / "
            f"NO TRADE {p(directional,'NO_TRADE'):.2f} / SHORT {p(directional,'SHORT'):.2f}",
            f"Trend specialist: {outputs.get('trend', {}).get('top', 'n/a')}",
            f"Pattern specialist: {outputs.get('pattern', {}).get('top', 'n/a')}",
            f"Momentum specialist: {outputs.get('momentum', {}).get('top', 'n/a')}",
            f"Regime: {regime_top or 'n/a'} | Volatility: {volatility_top or 'n/a'}",
            f"Breakout: {breakout_top or 'n/a'} | MTF aligned: {aligned:.2f}",
            f"Cross-model agreement: {agreement:.0%}",
        ]

        return {
            "available": True,
            "scope": scope,
            "timeframe": timeframe,
            "feature_timestamp": vector["timestamp"],
            "close": vector["close"],
            "atr_14": vector["atr_14"],
            "rows_available": vector["rows_available"],
            "models_used": models_used,
            "model_versions": versions,
            "specialists": outputs,
            "ensemble": {
                "long_probability": round(bull, 4),
                "short_probability": round(bear, 4),
                "no_trade_probability": round(no_trade, 4),
                "recommended_direction": direction,
                "confidence": round(float(confidence), 4),
                "agreement": round(float(agreement), 4),
                "quality_score": round(float(best_prob * 100.0), 1),
            },
            "explanations": explanations,
        }

    # --------------------------------------------------------------- shortcuts
    def confirm_setup(
        self,
        candles: Union[pd.DataFrame, Sequence[Dict[str, Any]]],
        direction: str,
        market_type: str = "crypto",
        timeframe: str = "5m",
    ) -> Dict[str, Any]:
        """Compact confirmation payload consumed by the rule-based scanner."""
        result = self.predict(candles, market_type=market_type, timeframe=timeframe)
        if not result.get("available"):
            return {"available": False, "reason": result.get("reason")}
        ensemble = result["ensemble"]
        side = str(direction).upper()
        if side in ("LONG", "BUY", "BULLISH"):
            probability = ensemble["long_probability"]
        elif side in ("SHORT", "SELL", "BEARISH"):
            probability = ensemble["short_probability"]
        else:
            probability = ensemble["no_trade_probability"]
        return {
            "available": True,
            "probability": probability,
            "direction": ensemble["recommended_direction"],
            "confidence": ensemble["confidence"],
            "agreement": ensemble["agreement"],
            "quality_score": ensemble["quality_score"],
            "models_used": len(result["models_used"]),
            "model_name": f"ensemble-{result['scope']}",
            "explanations": result["explanations"],
            "feature_timestamp": result["feature_timestamp"],
        }


# Global singleton
live_model_ensemble = LiveModelEnsemble()
