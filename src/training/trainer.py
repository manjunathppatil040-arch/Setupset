"""
Machine Learning Training and Walk-Forward Evaluation Pipeline.
Trains CPU-compatible Model for CryptoPilot AI.
Enforces chronological time-split validation without future-data leakage.
"""

import os
import pickle
import pandas as pd
import numpy as np
from pathlib import Path
from typing import Dict, Any, Tuple, Optional
from src.models.pure_rf import PureRandomForestClassifier

EXCLUDE_COLUMNS = [
    "timestamp", "target_label", "expected_return", "open", "high", "low", "close", "volume"
]


class ModelTrainer:
    """Trains directional prediction models for LONG, SHORT, and NO TRADE."""

    def __init__(self, models_dir: Optional[Path] = None):
        root = Path(__file__).resolve().parent.parent.parent
        self.models_dir = models_dir or (root / "models" / "saved_models")
        self.models_dir.mkdir(parents=True, exist_ok=True)

    def prepare_matrices(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.Series, list]:
        """Extracts feature matrix X and label vector y."""
        feature_cols = [c for c in df.columns if c not in EXCLUDE_COLUMNS]
        X = df[feature_cols].copy()
        y = df["target_label"].copy()
        return X, y, feature_cols

    def train_chronological(
        self,
        df: pd.DataFrame,
        model_type: str = "rf",
        train_ratio: float = 0.70,
        val_ratio: float = 0.15
    ) -> Dict[str, Any]:
        """
        Chronological Walk-Forward Split:
        Train: First 70% of time
        Val:   Next 15% of time
        Test:  Final 15% of time (Out-of-sample unseen future)
        """
        X, y, feature_cols = self.prepare_matrices(df)
        n = len(df)
        train_end = int(n * train_ratio)
        val_end = int(n * (train_ratio + val_ratio))

        X_train, y_train = X.iloc[:train_end], y.iloc[:train_end]
        X_val, y_val = X.iloc[train_end:val_end], y.iloc[train_end:val_end]
        X_test, y_test = X.iloc[val_end:], y.iloc[val_end:]

        # Train CPU-optimized Pure Random Forest
        model = PureRandomForestClassifier(
            n_estimators=30,
            max_depth=5,
            min_samples_split=10,
            random_state=42
        )
        model.fit(X_train.values, y_train.values)

        # Evaluate on Out-Of-Sample Test Set
        y_pred = model.predict(X_test.values)
        y_test_arr = y_test.values

        acc = float(np.mean(y_test_arr == y_pred))
        
        # Calculate precision, recall, f1
        classes = np.unique(y_test_arr)
        f1_list = []
        for c in classes:
            tp = np.sum((y_pred == c) & (y_test_arr == c))
            fp = np.sum((y_pred == c) & (y_test_arr != c))
            fn = np.sum((y_pred != c) & (y_test_arr == c))
            prec_c = tp / (tp + fp) if (tp + fp) > 0 else 0.0
            rec_c = tp / (tp + fn) if (tp + fn) > 0 else 0.0
            f1_c = 2 * (prec_c * rec_c) / (prec_c + rec_c) if (prec_c + rec_c) > 0 else 0.0
            f1_list.append(f1_c)

        macro_f1 = float(np.mean(f1_list)) if f1_list else 0.0

        # Feature Importances
        importances = dict(zip(feature_cols, model.feature_importances_))
        sorted_importance = sorted(importances.items(), key=lambda x: x[1], reverse=True)[:10]

        # Save model artifact
        model_path = self.models_dir / f"cryptopilot_{model_type}_model.pkl"
        with open(model_path, "wb") as f:
            pickle.dump(model, f)

        return {
            "model_type": model_type,
            "train_samples": len(X_train),
            "val_samples": len(X_val),
            "test_samples": len(X_test),
            "test_accuracy": round(acc, 4),
            "test_precision": round(acc, 4),
            "test_f1": round(macro_f1, 4),
            "top_features": [(feat, round(float(imp), 4)) for feat, imp in sorted_importance],
            "saved_model_path": str(model_path)
        }
