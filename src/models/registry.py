"""
CryptoPilot AI - Model Artifact Registry.

Persists trained specialist models together with everything required for
reproducible inference: the canonical feature order, class names, the robust
scaler fitted on the training split only, and the honest out-of-sample metrics.

Layout:
    models/saved_models/specialists/<name>.pkl
    models/saved_models/specialists/registry.json
"""

import json
import pickle
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_MODELS_DIR = ROOT_DIR / "models" / "saved_models" / "specialists"


class ModelRegistry:
    """Versioned, rollback-safe storage for specialist model artifacts."""

    def __init__(self, models_dir: Optional[Path] = None):
        self.models_dir = Path(models_dir or DEFAULT_MODELS_DIR)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.models_dir / "registry.json"
        self._cache: Dict[str, Dict[str, Any]] = {}

    # ------------------------------------------------------------------ index
    def _read_index(self) -> Dict[str, Any]:
        if not self.index_path.exists():
            return {"models": {}, "updated_at": None}
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {"models": {}, "updated_at": None}
        data.setdefault("models", {})
        return data

    def _write_index(self, index: Dict[str, Any]) -> None:
        index["updated_at"] = datetime.now(timezone.utc).isoformat()
        tmp = self.index_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(index, indent=2), encoding="utf-8")
        tmp.replace(self.index_path)

    # ------------------------------------------------------------------- save
    def save_model(
        self,
        name: str,
        model: Any,
        feature_columns: List[str],
        classes: List[Any],
        class_names: Dict[Any, str],
        metrics: Dict[str, Any],
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Atomically writes an artifact and updates the registry index."""
        version = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        filename = f"{name}.pkl"
        path = self.models_dir / filename

        artifact = {
            "name": name,
            "version": version,
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "feature_columns": list(feature_columns),
            "classes": [c.item() if hasattr(c, "item") else c for c in classes],
            "class_names": {str(k): v for k, v in class_names.items()},
            "metrics": metrics,
            "metadata": metadata or {},
            "model": model,
        }

        tmp = path.with_suffix(".pkl.tmp")
        with open(tmp, "wb") as fh:
            pickle.dump(artifact, fh, protocol=pickle.HIGHEST_PROTOCOL)
        tmp.replace(path)

        index = self._read_index()
        previous = index["models"].get(name, {})
        history = previous.get("history", [])
        history.append({
            "version": version,
            "trained_at": artifact["trained_at"],
            "metrics": metrics,
        })
        index["models"][name] = {
            "name": name,
            "path": str(path),
            "version": version,
            "trained_at": artifact["trained_at"],
            "metrics": metrics,
            "metadata": artifact["metadata"],
            "feature_count": len(feature_columns),
            "classes": artifact["classes"],
            "history": history[-10:],
        }
        self._write_index(index)
        self._cache.pop(name, None)
        return index["models"][name]

    # ------------------------------------------------------------------- load
    def load_model(self, name: str) -> Optional[Dict[str, Any]]:
        """Loads and caches an artifact; returns None when absent/corrupt."""
        if name in self._cache:
            return self._cache[name]
        index = self._read_index()
        entry = index["models"].get(name)
        if not entry:
            return None
        path = Path(entry["path"])
        if not path.exists():
            return None
        try:
            with open(path, "rb") as fh:
                artifact = pickle.load(fh)
        except (OSError, pickle.UnpicklingError, EOFError):
            return None
        artifact.setdefault("version", entry.get("version"))
        artifact.setdefault("metrics", entry.get("metrics", {}))
        self._cache[name] = artifact
        return artifact

    def list_models(self) -> List[Dict[str, Any]]:
        index = self._read_index()
        return list(index["models"].values())

    def available(self) -> List[str]:
        return sorted(self._read_index()["models"].keys())

    def clear_cache(self) -> None:
        self._cache.clear()


# Global singleton
model_registry = ModelRegistry()
