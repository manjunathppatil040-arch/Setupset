"""Benchmark: pure NumPy RF vs scikit-learn RF on identical causal features."""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.features.live_features import build_feature_frame, FEATURE_COLUMNS
from src.training.specialized_trainer import build_labels, _chronological_split, _fit_scaler, apply_scaler
from src.models.pure_rf import PureRandomForestClassifier

df = pd.read_csv("data/validated/crypto/DS-BINANCE-BTCUSDT-5m-20261126173010.csv")
frame = build_feature_frame(df)
labels = build_labels(frame, 12)
y = labels["directional"]
mask = np.isfinite(y)
X = frame[FEATURE_COLUMNS].to_numpy(np.float32)[mask]
y = y[mask].astype(np.int8)
Xtr, ytr, Xv, yv, Xte, yte = _chronological_split(X, y, purge=12)
scaler = _fit_scaler(Xtr)
Xtr_s, Xte_s = apply_scaler(Xtr, scaler), apply_scaler(Xte, scaler)
print("rows", len(Xtr), len(Xte), "classes", np.unique(ytr, return_counts=True))

t = time.time()
m = PureRandomForestClassifier(n_estimators=30, max_depth=6, min_samples_split=20, random_state=7).fit(Xtr_s, ytr)
p = m.predict(Xte_s)
print("pure", round(time.time() - t, 1), "acc", round(float((p == yte).mean()), 4))

try:
    from sklearn.ensemble import RandomForestClassifier
    t = time.time()
    sk = RandomForestClassifier(n_estimators=200, max_depth=10, min_samples_leaf=40,
                                n_jobs=-1, random_state=7, class_weight="balanced_subsample")
    sk.fit(Xtr_s, ytr)
    p = sk.predict(Xte_s)
    print("sklearn", round(time.time() - t, 1), "acc", round(float((p == yte).mean()), 4))
    print("baseline", round(float(np.bincount(yte).max() / len(yte)), 4))
except Exception as exc:
    print("sklearn unavailable", exc)
