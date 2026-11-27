"""Ad-hoc benchmark: pure-RF training cost on the local feature set (audit only)."""
import time
import numpy as np
import pandas as pd

from src.feature_engineering.features import FeatureEngineer
from src.labeling.triple_barrier import TripleBarrierLabeler
from src.models.pure_rf import PureRandomForestClassifier

df = pd.read_csv("data/processed/BTCBUSD-5m-2023-12-clean.csv")
feat = FeatureEngineer().build_features(df)
lab = TripleBarrierLabeler().generate_labels(feat)
drop = {"timestamp", "target_label", "expected_return", "open", "high", "low", "close", "volume",
        "close_time", "quote_volume", "trades_count", "taker_buy_base_volume",
        "taker_buy_quote_volume", "ignore"}
cols = [c for c in lab.columns if c not in drop]
X = lab[cols].values[:4000]
y = lab["target_label"].values[:4000]
print("rows", X.shape, "classes", np.unique(y, return_counts=True))
t = time.time()
m = PureRandomForestClassifier(n_estimators=20, max_depth=4, min_samples_split=20, random_state=7).fit(X, y)
print("fit seconds", round(time.time() - t, 2))
t = time.time()
p = m.predict(X)
print("predict seconds", round(time.time() - t, 2), "train acc", round(float((p == y).mean()), 3))
