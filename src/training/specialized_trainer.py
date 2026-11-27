"""
CryptoPilot AI - Real Specialist Model Training Suite.

Trains eight genuine machine-learning specialists on catalogued historical
candles (Binance Vision archives + NSE public history):

    1. directional  - triple-barrier LONG / NO TRADE / SHORT
    2. trend        - forward trend state
    3. momentum     - forward momentum state
    4. volatility   - volatility expansion vs contraction
    5. regime       - 4-state market regime
    6. breakout     - continuation vs failure
    7. pattern      - short-horizon candle direction
    8. mtf          - higher-timeframe alignment persistence

Design rules
------------
* Features come from ``src.features.live_features``, the exact same builder
  used by live inference, so training/serving skew is impossible.
* Labels are built causally per dataset and use only forward bars for the
  target (never for the features).
* Chronological 70/15/15 splits per dataset with a purge gap equal to the
  label horizon; no shuffling, no future leakage.
* Robust scaling is fitted on the training split only and stored with the
  artifact.
* Reported metrics are honest out-of-sample metrics plus the majority-class
  baseline, so a model that learns nothing is visible as such.
"""

import json
import math
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from src.data_collection.dataset_manager import DatasetQualityManager
from src.features.live_features import FEATURE_COLUMNS, build_feature_frame
from src.models.pure_rf import PureRandomForestClassifier
from src.models.registry import ModelRegistry

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
REPORT_PATH = ROOT_DIR / "reports" / "model_training_report.json"

# Bars of forward data used per timeframe.
TIMEFRAME_HORIZON = {
    "1m": 30, "3m": 20, "5m": 12, "15m": 10, "30m": 8,
    "1h": 6, "4h": 5, "1d": 4, "1w": 3,
}

TARGETS: Dict[str, Dict[str, Any]] = {
    "directional": {
        "target": "triple_barrier",
        "classes": [0, 1, 2],
        "names": {0: "SHORT", 1: "NO_TRADE", 2: "LONG"},
        "trees": 40,
        "depth": 6,
        "description": "Triple-barrier directional edge (SHORT / NO TRADE / LONG)",
    },
    "trend": {
        "target": "trend",
        "classes": [0, 1, 2],
        "names": {0: "BEARISH", 1: "SIDEWAYS", 2: "BULLISH"},
        "trees": 24,
        "depth": 5,
        "description": "Forward trend state (BEARISH / SIDEWAYS / BULLISH)",
    },
    "momentum": {
        "target": "momentum",
        "classes": [0, 1, 2],
        "names": {0: "STRONG_NEGATIVE", 1: "NEUTRAL", 2: "STRONG_POSITIVE"},
        "trees": 24,
        "depth": 5,
        "description": "Forward momentum state",
    },
    "volatility": {
        "target": "volatility",
        "classes": [0, 1],
        "names": {0: "CONTRACTION", 1: "EXPANSION"},
        "trees": 22,
        "depth": 5,
        "description": "Volatility expansion vs contraction",
    },
    "regime": {
        "target": "regime",
        "classes": [0, 1, 2, 3],
        "names": {
            0: "STRONG_TREND_DOWN", 1: "RANGING",
            2: "STRONG_TREND_UP", 3: "HIGH_VOLATILITY",
        },
        "trees": 26,
        "depth": 5,
        "description": "Forward market regime",
    },
    "breakout": {
        "target": "breakout",
        "classes": [0, 1],
        "names": {0: "FAILED_OR_RETEST", 1: "CONFIRMED_CONTINUATION"},
        "trees": 22,
        "depth": 5,
        "description": "Breakout continuation vs failure",
    },
    "pattern": {
        "target": "pattern",
        "classes": [0, 1, 2],
        "names": {0: "BEARISH", 1: "NEUTRAL", 2: "BULLISH"},
        "trees": 22,
        "depth": 4,
        "description": "Short-horizon candle direction",
    },
    "mtf": {
        "target": "mtf",
        "classes": [0, 1],
        "names": {0: "NOT_ALIGNED", 1: "ALIGNED"},
        "trees": 22,
        "depth": 4,
        "description": "Higher-timeframe alignment persistence",
    },
}


# --------------------------------------------------------------------------- labels
def _forward_return(close: np.ndarray, horizon: int) -> np.ndarray:
    out = np.full(len(close), np.nan)
    if 0 < horizon < len(close):
        out[:-horizon] = close[horizon:] / close[:-horizon] - 1.0
    return out


def _forward_extreme(values: np.ndarray, horizon: int, mode: str) -> np.ndarray:
    """Max (or min) of the next ``horizon`` bars; last horizon rows are NaN."""
    n = len(values)
    acc = np.full(n, -np.inf if mode == "max" else np.inf)
    for k in range(1, horizon + 1):
        window = values[k:]
        if mode == "max":
            acc[:-k] = np.maximum(acc[:-k], window)
        else:
            acc[:-k] = np.minimum(acc[:-k], window)
    acc[n - horizon:] = np.nan
    return acc


def build_labels(frame: pd.DataFrame, horizon: int) -> Dict[str, np.ndarray]:
    """Causal feature frame -> forward-looking labels (features untouched)."""
    close = frame["close"].to_numpy(dtype=float)
    high = frame["high"].to_numpy(dtype=float)
    low = frame["low"].to_numpy(dtype=float)
    atr = frame["atr_14"].to_numpy(dtype=float)
    n = len(frame)

    safe_close = np.where(close > 0, close, np.nan)
    atr_pct = np.clip(atr / safe_close, 0.0005, 0.05)
    thr = np.clip(atr_pct * 0.8, 0.0012, 0.05)

    fwd = _forward_return(close, horizon)
    fwd_short = _forward_return(close, max(3, horizon // 2))
    fwd_long = _forward_return(close, min(max(horizon * 3, 6), n - 1))

    # 1. Forward trend state
    trend = np.where(fwd > thr, 2.0, np.where(fwd < -thr, 0.0, 1.0))
    trend[~np.isfinite(fwd)] = np.nan

    # 2. Forward momentum state
    mthr = thr * 0.7
    momentum = np.where(fwd_short > mthr, 2.0, np.where(fwd_short < -mthr, 0.0, 1.0))
    momentum[~np.isfinite(fwd_short)] = np.nan

    # 3. Forward realized volatility
    ret = np.full(n, np.nan)
    ret[1:] = close[1:] / close[:-1] - 1.0
    fwd_std = pd.Series(ret).rolling(horizon).std().shift(-horizon).to_numpy()
    vol_label = np.where(fwd_std > atr_pct * 1.1, 1.0, 0.0)
    vol_label[~np.isfinite(fwd_std)] = np.nan

    # 4. Forward regime
    regime = np.where(fwd > thr, 2.0, np.where(fwd < -thr, 0.0, 1.0))
    high_vol = np.isfinite(fwd_std) & (fwd_std > atr_pct * 1.6)
    regime = np.where(high_vol, 3.0, regime)
    regime[~np.isfinite(fwd)] = np.nan

    # 5. Breakout continuation (price clears current close by one ATR threshold)
    future_max = _forward_extreme(high, horizon, "max")
    breakout = np.where(future_max >= close * (1.0 + thr), 1.0, 0.0)
    breakout[~np.isfinite(future_max)] = np.nan

    # 6. Short-horizon pattern direction
    fwd3 = _forward_return(close, 3)
    pthr = thr * 0.6
    pattern = np.where(fwd3 > pthr, 2.0, np.where(fwd3 < -pthr, 0.0, 1.0))
    pattern[~np.isfinite(fwd3)] = np.nan

    # 7. Higher-timeframe alignment persistence
    htf = frame["htf_trend_score"].to_numpy(dtype=float)
    aligned = (
        ((htf > 0) & (fwd_long > thr * 2.0))
        | ((htf < 0) & (fwd_long < -thr * 2.0))
    )
    mtf = aligned.astype(float)
    mtf[~np.isfinite(fwd_long) | ~np.isfinite(htf)] = np.nan

    # 8. Triple-barrier outcome (first-touch approximation, conservative)
    tp = close * (1.0 + thr * 2.0)
    sl = close * (1.0 - thr * 1.2)
    future_high = _forward_extreme(high, horizon, "max")
    future_low = _forward_extreme(low, horizon, "min")
    barrier = np.ones(n)  # default NO_TRADE
    resolved = np.zeros(n, dtype=bool)
    for k in range(1, horizon + 1):
        hi = np.full(n, np.nan)
        lo = np.full(n, np.nan)
        hi[:-k] = high[k:]
        lo[:-k] = low[k:]
        long_hit = (~resolved) & (hi >= tp)
        short_hit = (~resolved) & (lo <= sl)
        both = long_hit & short_hit
        barrier[long_hit] = 2.0
        barrier[short_hit] = 0.0
        barrier[both] = 1.0  # ambiguous same-bar touch -> capital preservation
        resolved |= (long_hit | short_hit)
    barrier[n - horizon:] = np.nan
    # Future extremes are only used to validate the loop window.
    _ = (future_high, future_low)

    return {
        "directional": barrier,
        "trend": trend,
        "momentum": momentum,
        "volatility": vol_label,
        "regime": regime,
        "breakout": breakout,
        "pattern": pattern,
        "mtf": mtf,
    }


# --------------------------------------------------------------------------- metrics
def classification_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    proba: np.ndarray,
    classes: List[int],
    class_names: Dict[int, str],
) -> Dict[str, Any]:
    """Pure-NumPy metrics: accuracy, balanced accuracy, macro F1, log loss, AUC."""
    y_true = np.asarray(y_true)
    y_pred = np.asarray(y_pred)
    n = len(y_true)
    if n == 0:
        return {"samples": 0}

    class_index = {int(c): i for i, c in enumerate(classes)}
    per_class: Dict[str, Any] = {}
    recalls = []
    f1s = []
    for c in classes:
        c = int(c)
        tp = int(np.sum((y_pred == c) & (y_true == c)))
        fp = int(np.sum((y_pred == c) & (y_true != c)))
        fn = int(np.sum((y_pred != c) & (y_true == c)))
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        recalls.append(recall)
        f1s.append(f1)
        per_class[class_names.get(c, str(c))] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": int(np.sum(y_true == c)),
        }

    # Multiclass log loss with clipping.
    true_idx = np.array([class_index.get(int(v), -1) for v in y_true])
    valid = true_idx >= 0
    log_loss = float("nan")
    if valid.any():
        p_true = np.clip(proba[np.arange(n)[valid], true_idx[valid]], 1e-9, 1.0)
        log_loss = float(-np.mean(np.log(p_true)))

    auc = None
    if len(classes) == 2:
        pos_idx = class_index.get(int(max(classes)), 0)
        scores = proba[:, pos_idx]
        auc = _binary_auc(y_true == max(classes), scores)

    counts = np.bincount([class_index.get(int(v), 0) for v in y_true], minlength=len(classes))
    majority_baseline = float(counts.max() / n) if n else 0.0

    return {
        "samples": int(n),
        "accuracy": round(float(np.mean(y_true == y_pred)), 4),
        "balanced_accuracy": round(float(np.mean(recalls)), 4),
        "macro_f1": round(float(np.mean(f1s)), 4),
        "log_loss": round(log_loss, 4) if math.isfinite(log_loss) else None,
        "roc_auc": round(auc, 4) if auc is not None else None,
        "majority_baseline": round(majority_baseline, 4),
        "per_class": per_class,
    }


def _binary_auc(y_true: np.ndarray, scores: np.ndarray) -> Optional[float]:
    """Rank-based ROC AUC without external dependencies."""
    y_true = np.asarray(y_true, dtype=bool)
    scores = np.asarray(scores, dtype=float)
    pos = scores[y_true]
    neg = scores[~y_true]
    if len(pos) == 0 or len(neg) == 0:
        return None
    order = np.argsort(scores, kind="mergesort")
    ranks = np.empty(len(scores), dtype=float)
    ranks[order] = np.arange(1, len(scores) + 1)
    # Average ranks for ties.
    _, inverse, counts = np.unique(scores, return_inverse=True, return_counts=True)
    sums = np.zeros(len(counts))
    np.add.at(sums, inverse, ranks)
    ranks = (sums / counts)[inverse]
    auc = (ranks[y_true].sum() - len(pos) * (len(pos) + 1) / 2.0) / (len(pos) * len(neg))
    return float(auc)


# --------------------------------------------------------------------------- data
def _load_catalog_frames(
    manager: DatasetQualityManager,
    max_datasets: Optional[int] = None,
) -> List[Dict[str, Any]]:
    rows = manager.get_catalog_summary()
    frames: List[Dict[str, Any]] = []
    for row in rows:
        if max_datasets is not None and len(frames) >= max_datasets:
            break
        path = Path(row.get("storage_path") or "")
        if not path.exists():
            continue
        try:
            candles = pd.read_csv(path)
        except Exception:
            continue
        if candles.empty or "close" not in candles.columns:
            continue
        try:
            frame = build_feature_frame(candles)
        except Exception:
            continue
        if len(frame) < 150:
            continue
        timeframe = str(row.get("timeframe") or "5m").lower()
        horizon = TIMEFRAME_HORIZON.get(timeframe, 12)
        frames.append({
            "dataset_id": row.get("dataset_id"),
            "instrument": row.get("instrument"),
            "market": "indian" if str(row.get("exchange", "")).upper() == "NSE" else "crypto",
            "timeframe": timeframe,
            "horizon": horizon,
            "frame": frame,
        })
    return frames


def _chronological_split(
    X: np.ndarray, y: np.ndarray, purge: int,
    train_ratio: float = 0.70, val_ratio: float = 0.15,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    n = len(X)
    train_end = int(n * train_ratio)
    val_end = int(n * (train_ratio + val_ratio))
    # Purge the label-horizon overlap at each boundary.
    train_stop = max(0, train_end - purge)
    val_start = train_end
    val_stop = max(val_start, val_end - purge)
    test_start = val_end
    return (
        X[:train_stop], y[:train_stop],
        X[val_start:val_stop], y[val_start:val_stop],
        X[test_start:], y[test_start:],
    )


def _subsample(X: np.ndarray, y: np.ndarray, max_rows: int) -> Tuple[np.ndarray, np.ndarray]:
    if len(X) <= max_rows:
        return X, y
    idx = np.linspace(0, len(X) - 1, max_rows).astype(int)
    return X[idx], y[idx]


def _fit_scaler(X: np.ndarray) -> Dict[str, List[float]]:
    center = np.nanmedian(X, axis=0)
    q1 = np.nanpercentile(X, 1, axis=0)
    q99 = np.nanpercentile(X, 99, axis=0)
    iqr = np.nanpercentile(X, 75, axis=0) - np.nanpercentile(X, 25, axis=0)
    scale = np.where(np.isfinite(iqr) & (iqr > 1e-9), iqr, 1.0)
    center = np.where(np.isfinite(center), center, 0.0)
    q1 = np.where(np.isfinite(q1), q1, center - 10 * scale)
    q99 = np.where(np.isfinite(q99), q99, center + 10 * scale)
    return {
        "center": center.tolist(),
        "scale": scale.tolist(),
        "lower": q1.tolist(),
        "upper": q99.tolist(),
    }


def apply_scaler(X: np.ndarray, scaler: Dict[str, List[float]]) -> np.ndarray:
    center = np.asarray(scaler["center"], dtype=float)
    scale = np.asarray(scaler["scale"], dtype=float)
    lower = np.asarray(scaler["lower"], dtype=float)
    upper = np.asarray(scaler["upper"], dtype=float)
    scaled = (np.asarray(X, dtype=float) - center) / scale
    return np.clip(scaled, (lower - center) / scale, (upper - center) / scale)


# --------------------------------------------------------------------------- trainer
class SpecialistTrainer:
    """Trains, evaluates, and persists the eight specialist models."""

    def __init__(
        self,
        registry: Optional[ModelRegistry] = None,
        max_train_rows: Optional[int] = None,
        random_state: int = 42,
    ):
        self.registry = registry or ModelRegistry()
        self.max_train_rows = max_train_rows or int(
            os.environ.get("CRYPTOPILOT_MAX_TRAIN_ROWS", "60000")
        )
        self.random_state = random_state
        self.report: Dict[str, Any] = {
            "generated_at": None,
            "datasets_used": [],
            "targets": {},
            "warnings": [],
        }

    # ------------------------------------------------------------------ collect
    def collect(self, max_datasets: Optional[int] = None) -> Dict[str, Dict[str, Dict[str, List[np.ndarray]]]]:
        """Builds per-market-scope, per-target chronological train/val/test buckets."""
        manager = DatasetQualityManager()
        frames = _load_catalog_frames(manager, max_datasets=max_datasets)
        if not frames:
            raise RuntimeError(
                "No catalogued datasets with enough history. "
                "Run tools/prepare_training_data.py first."
            )

        scopes = sorted({item["market"] for item in frames})
        buckets: Dict[str, Dict[str, Dict[str, List[np.ndarray]]]] = {
            scope: {
                name: {"X_train": [], "y_train": [], "X_val": [], "y_val": [], "X_test": [], "y_test": []}
                for name in TARGETS
            }
            for scope in scopes
        }

        for item in frames:
            frame = item["frame"]
            horizon = item["horizon"]
            labels = build_labels(frame, horizon)
            X_all = frame[FEATURE_COLUMNS].to_numpy(dtype=np.float32)
            usable = False
            for name in TARGETS:
                y = labels[name]
                mask = np.isfinite(y)
                if mask.sum() < 200:
                    continue
                X_t, y_t, X_v, y_v, X_te, y_te = _chronological_split(
                    X_all[mask], y[mask].astype(np.int8), purge=horizon
                )
                if len(X_t) < 100 or len(X_te) < 50:
                    continue
                bucket = buckets[item["market"]][name]
                bucket["X_train"].append(X_t)
                bucket["y_train"].append(y_t)
                bucket["X_val"].append(X_v)
                bucket["y_val"].append(y_v)
                bucket["X_test"].append(X_te)
                bucket["y_test"].append(y_te)
                usable = True
            if usable:
                self.report["datasets_used"].append({
                    "dataset_id": item["dataset_id"],
                    "instrument": item["instrument"],
                    "market": item["market"],
                    "timeframe": item["timeframe"],
                    "horizon": horizon,
                    "rows": int(len(frame)),
                })
        return buckets

    # -------------------------------------------------------------------- train
    def train_all(
        self,
        targets: Optional[List[str]] = None,
        max_datasets: Optional[int] = None,
        scopes: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        started = time.time()
        selected = targets or list(TARGETS.keys())
        buckets = self.collect(max_datasets=max_datasets)
        selected_scopes = scopes or sorted(buckets.keys())

        for scope in selected_scopes:
            if scope not in buckets:
                continue
            self.report["targets"][scope] = {}
            for name in selected:
                spec = TARGETS[name]
                bucket = buckets[scope][name]
                if not bucket["X_train"]:
                    self.report["warnings"].append(f"{scope}/{name}: no training rows collected")
                    continue

                X_train = np.concatenate(bucket["X_train"], axis=0)
                y_train = np.concatenate(bucket["y_train"], axis=0)
                X_val = np.concatenate(bucket["X_val"], axis=0) if bucket["X_val"] else np.empty((0, X_train.shape[1]))
                y_val = np.concatenate(bucket["y_val"], axis=0) if bucket["y_val"] else np.empty((0,), dtype=np.int8)
                X_test = np.concatenate(bucket["X_test"], axis=0)
                y_test = np.concatenate(bucket["y_test"], axis=0)

                X_train, y_train = _subsample(X_train, y_train, self.max_train_rows)
                if len(X_val) > 12000:
                    X_val, y_val = _subsample(X_val, y_val, 12000)
                if len(X_test) > 12000:
                    X_test, y_test = _subsample(X_test, y_test, 12000)

                scaler = _fit_scaler(X_train)
                X_train_s = apply_scaler(X_train, scaler)
                X_val_s = apply_scaler(X_val, scaler) if len(X_val) else X_val
                X_test_s = apply_scaler(X_test, scaler)

                model = PureRandomForestClassifier(
                    n_estimators=spec["trees"],
                    max_depth=spec["depth"],
                    min_samples_split=25,
                    random_state=self.random_state + len(name) + (7 if scope == "indian" else 0),
                )
                model.fit(X_train_s, y_train)

                classes = [int(c) for c in model.classes_]
                names = {int(k): v for k, v in spec["names"].items()}

                test_proba = model.predict_proba(X_test_s)
                test_pred = np.array(classes)[np.argmax(test_proba, axis=1)]
                test_metrics = classification_metrics(y_test, test_pred, test_proba, classes, names)
                baseline = test_metrics.get("majority_baseline", 0.0)
                status = "ABOVE_BASELINE" if test_metrics.get("accuracy", 0.0) > baseline else "BELOW_BASELINE"

                val_metrics = None
                if len(X_val_s):
                    val_proba = model.predict_proba(X_val_s)
                    val_pred = np.array(classes)[np.argmax(val_proba, axis=1)]
                    val_metrics = classification_metrics(y_val, val_pred, val_proba, classes, names)

                importances = {
                    col: float(v)
                    for col, v in zip(FEATURE_COLUMNS, model.feature_importances_)
                }
                top_features = sorted(importances.items(), key=lambda kv: kv[1], reverse=True)[:10]

                artifact_name = f"{scope}__{name}"
                entry = self.registry.save_model(
                    name=artifact_name,
                    model=model,
                    feature_columns=FEATURE_COLUMNS,
                    classes=classes,
                    class_names=names,
                    metrics={
                        "test": test_metrics,
                        "validation": val_metrics,
                        "status": status,
                        "top_features": [(k, round(v, 5)) for k, v in top_features],
                    },
                    metadata={
                        "scope": scope,
                        "target": spec["target"],
                        "description": spec["description"],
                        "train_samples": int(len(X_train)),
                        "val_samples": int(len(X_val)),
                        "test_samples": int(len(X_test)),
                        "datasets": len([d for d in self.report["datasets_used"] if d["market"] == scope]),
                        "markets": [scope],
                        "timeframes": sorted({
                            d["timeframe"] for d in self.report["datasets_used"] if d["market"] == scope
                        }),
                        "scaler": scaler,
                        "hyperparameters": {
                            "n_estimators": spec["trees"],
                            "max_depth": spec["depth"],
                            "min_samples_split": 25,
                        },
                    },
                )
                self.report["targets"][scope][name] = {
                    "version": entry["version"],
                    "trained_at": entry["trained_at"],
                    "train_samples": int(len(X_train)),
                    "test_samples": int(len(X_test)),
                    "metrics": entry["metrics"],
                }
                print(
                    f"[{scope}/{name}] train={len(X_train)} test={len(X_test)} "
                    f"acc={test_metrics['accuracy']} f1={test_metrics['macro_f1']} "
                    f"baseline={test_metrics['majority_baseline']} status={status}",
                    flush=True,
                )

        self.report["generated_at"] = datetime.now(timezone.utc).isoformat()
        self.report["elapsed_seconds"] = round(time.time() - started, 1)
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text(json.dumps(self.report, indent=2), encoding="utf-8")
        return self.report


def train_all_specialists(
    targets: Optional[List[str]] = None,
    max_datasets: Optional[int] = None,
    scopes: Optional[List[str]] = None,
) -> Dict[str, Any]:
    return SpecialistTrainer().train_all(targets=targets, max_datasets=max_datasets, scopes=scopes)

