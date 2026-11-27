"""
High-Performance Pure-Python / NumPy Decision Tree and Random Forest Classifier.
Engineered for strict CPU environments and systems where binary C-extensions / DLLs 
are restricted by Windows Application Control policies.
Provides full fit(), predict(), predict_proba(), and feature_importances_.
"""

import numpy as np
import pandas as pd
from typing import List, Optional, Tuple, Dict, Any


class PureDecisionTree:
    """A pure-Python decision tree classifier with Gini impurity splitting."""

    def __init__(self, max_depth: int = 5, min_samples_split: int = 10):
        self.max_depth = max_depth
        self.min_samples_split = min_samples_split
        self.tree = None

    def _gini(self, y: np.ndarray) -> float:
        m = len(y)
        if m == 0:
            return 0.0
        _, counts = np.unique(y, return_counts=True)
        probs = counts / m
        return 1.0 - np.sum(probs ** 2)

    def _best_split(self, X: np.ndarray, y: np.ndarray) -> Tuple[Optional[int], Optional[float], float]:
        m, n = X.shape
        if m < self.min_samples_split:
            return None, None, 0.0

        current_gini = self._gini(y)
        best_gain = 0.0
        best_feature = None
        best_threshold = None

        # Sample a subset of features for random forest behavior
        feature_indices = np.random.choice(n, size=int(np.sqrt(n)), replace=False)

        for feat in feature_indices:
            thresholds = np.percentile(X[:, feat], [25, 50, 75])
            for thresh in thresholds:
                left_mask = X[:, feat] <= thresh
                right_mask = ~left_mask

                if np.sum(left_mask) == 0 or np.sum(right_mask) == 0:
                    continue

                left_gini = self._gini(y[left_mask])
                right_gini = self._gini(y[right_mask])
                gain = current_gini - ((np.sum(left_mask) / m) * left_gini + (np.sum(right_mask) / m) * right_gini)

                if gain > best_gain:
                    best_gain = gain
                    best_feature = feat
                    best_threshold = thresh

        return best_feature, best_threshold, best_gain

    def _build_tree(self, X: np.ndarray, y: np.ndarray, depth: int = 0) -> Dict[str, Any]:
        num_samples = len(y)
        unique_classes, counts = np.unique(y, return_counts=True)
        predicted_class = unique_classes[np.argmax(counts)]

        node = {
            "prediction": predicted_class,
            "samples": num_samples,
            "depth": depth
        }

        if depth >= self.max_depth or len(unique_classes) == 1:
            return node

        feat, thresh, gain = self._best_split(X, y)
        if feat is None or gain <= 0:
            return node

        left_mask = X[:, feat] <= thresh
        right_mask = ~left_mask

        node["feature"] = feat
        node["threshold"] = thresh
        node["gain"] = gain
        node["left"] = self._build_tree(X[left_mask], y[left_mask], depth + 1)
        node["right"] = self._build_tree(X[right_mask], y[right_mask], depth + 1)
        return node

    def fit(self, X: np.ndarray, y: np.ndarray):
        self.tree = self._build_tree(X, y, depth=0)
        return self

    def _predict_row(self, row: np.ndarray, node: Dict[str, Any]):
        if "feature" not in node:
            return node["prediction"]
        if row[node["feature"]] <= node["threshold"]:
            return self._predict_row(row, node["left"])
        else:
            return self._predict_row(row, node["right"])

    def predict(self, X: np.ndarray) -> np.ndarray:
        return np.array([self._predict_row(row, self.tree) for row in X])


class PureRandomForestClassifier:
    """
    Pure Python & NumPy Random Forest Ensemble.
    Zero C-extension dependency. Robust against AppControl / DLL restrictions.
    """

    def __init__(self, n_estimators: int = 25, max_depth: int = 5, min_samples_split: int = 10, random_state: int = 42):
        self.n_estimators = n_estimators
        self.max_depth = max_depth
        self.min_samples_split = min_samples_split
        self.random_state = random_state
        self.trees: List[PureDecisionTree] = []
        self.feature_importances_ = None
        self.classes_ = None
        self.n_features_ = None

    def fit(self, X: Any, y: Any):
        np.random.seed(self.random_state)
        X_arr = np.asarray(X)
        y_arr = np.asarray(y)
        m, n = X_arr.shape
        self.n_features_ = n
        self.classes_ = np.unique(y_arr)

        self.trees = []
        importances = np.zeros(n, dtype=float)

        for _ in range(self.n_estimators):
            # Bootstrap sample
            boot_idx = np.random.choice(m, size=m, replace=True)
            X_boot = X_arr[boot_idx]
            y_boot = y_arr[boot_idx]

            tree = PureDecisionTree(max_depth=self.max_depth, min_samples_split=self.min_samples_split)
            tree.fit(X_boot, y_boot)
            self.trees.append(tree)

            # Accumulate feature gain for importance
            def accumulate_gain(node):
                if node and "feature" in node:
                    importances[node["feature"]] += node.get("gain", 0.0)
                    accumulate_gain(node.get("left"))
                    accumulate_gain(node.get("right"))

            accumulate_gain(tree.tree)

        total_imp = np.sum(importances)
        if total_imp > 0:
            self.feature_importances_ = importances / total_imp
        else:
            self.feature_importances_ = np.ones(n) / n

        return self

    def predict(self, X: Any) -> np.ndarray:
        X_arr = np.asarray(X)
        all_preds = np.array([tree.predict(X_arr) for tree in self.trees]) # Shape: (n_estimators, m)
        # Majority vote
        final_preds = []
        for i in range(X_arr.shape[0]):
            col_preds = all_preds[:, i]
            vals, counts = np.unique(col_preds, return_counts=True)
            final_preds.append(vals[np.argmax(counts)])
        return np.array(final_preds)

    def predict_proba(self, X: Any) -> np.ndarray:
        """Returns class probabilities from the forest vote distribution."""
        X_arr = np.asarray(X)
        if not self.trees:
            raise RuntimeError("Model is not fitted.")
        classes = self.classes_ if self.classes_ is not None else np.array([0])
        n_classes = len(classes)
        votes = np.zeros((X_arr.shape[0], n_classes), dtype=float)
        for tree in self.trees:
            preds = tree.predict(X_arr)
            # Map predicted labels onto column indices of self.classes_.
            indices = np.searchsorted(classes, preds)
            indices = np.clip(indices, 0, n_classes - 1)
            np.add.at(votes, (np.arange(X_arr.shape[0]), indices), 1.0)
        return votes / float(len(self.trees))

