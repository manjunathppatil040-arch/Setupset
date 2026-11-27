"""
CryptoPilot AI - Zero-dependency .env loader.

python-dotenv is intentionally not required: the project runs on a locked-down
Windows machine where only the standard library plus the scientific stack is
available.  Existing OS environment variables always win over .env values.
"""

import os
from pathlib import Path
from typing import Dict

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
ENV_PATH = ROOT_DIR / ".env"

_loaded = False


def parse_env_file(path: Path = ENV_PATH) -> Dict[str, str]:
    """Parse KEY=VALUE pairs, ignoring comments and blank lines."""
    values: Dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            values[key] = value
    return values


def load_env(path: Path = ENV_PATH, override: bool = False) -> Dict[str, str]:
    """Load .env into os.environ once (OS values win unless override=True)."""
    global _loaded
    values = parse_env_file(path)
    for key, value in values.items():
        if override or key not in os.environ or os.environ.get(key, "") == "":
            os.environ[key] = value
    _loaded = True
    return values


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


# Importing this module is enough to make the project configuration available.
load_env()
