"""
CryptoPilot AI - Market Correlation Intelligence.

Detects correlated coins so multiple setups aren't silently the same market
exposure.  Pure NumPy on completed-candle returns.
"""

from typing import Any, Dict, List, Optional, Tuple

import numpy as np


def _returns(series: List[float]) -> np.ndarray:
    arr = np.asarray([float(x) for x in series], dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) < 3:
        return np.array([])
    prev = arr[:-1]
    prev = np.where(prev == 0, np.nan, prev)
    ret = (arr[1:] / prev) - 1.0
    return ret[np.isfinite(ret)]


def correlation_matrix(series_map: Dict[str, List[float]], min_overlap: int = 30) -> Dict[str, Any]:
    """Pearson correlation of returns across symbols; trim to common length."""
    names = list(series_map.keys())
    rets = {n: _returns(series_map[n]) for n in names}
    rets = {n: r for n, r in rets.items() if len(r) >= 5}
    names = list(rets.keys())
    k = len(names)
    matrix = np.eye(k)
    n = len(names)
    for i in range(n):
        for j in range(i + 1, n):
            a = rets[names[i]]
            b = rets[names[j]]
            L = min(len(a), len(b))
            if L < min_overlap:
                corr = 0.0
            else:
                a2 = a[-L:]
                b2 = b[-L:]
                if np.std(a2) == 0 or np.std(b2) == 0:
                    corr = 0.0
                else:
                    corr = float(np.corrcoef(a2, b2)[0, 1])
                    corr = 0.0 if not np.isfinite(corr) else corr
            matrix[i, j] = matrix[j, i] = round(corr, 3)
    return {"symbols": names, "matrix": matrix.tolist()}


def clustered_exposure(setups: List[Dict[str, Any]], series_map: Dict[str, List[float]],
                       threshold: float = 0.7) -> List[Dict[str, Any]]:
    """Warn when several setups are essentially the same market exposure."""
    cm = correlation_matrix(series_map)
    names = cm["symbols"]
    idx = {n: i for i, n in enumerate(names)}
    matrix = cm["matrix"]

    by_dir: Dict[str, List[str]] = {}
    for s in setups:
        sym = s.get("symbol")
        d = s.get("direction", "LONG")
        if sym in idx:
            by_dir.setdefault(d, []).append(sym)

    warnings: List[Dict[str, Any]] = []
    for direction, syms in by_dir.items():
        syms = sorted(set(syms))
        for i in range(len(syms)):
            for j in range(i + 1, len(syms)):
                a, b = syms[i], syms[j]
                corr = matrix[idx[a]][idx[b]] if a in idx and b in idx else 0.0
                if abs(corr) >= threshold:
                    warnings.append({
                        "direction": direction,
                        "symbols": [a, b],
                        "correlation": corr,
                        "warning": f"{a} & {b} {direction} setups are {corr:+.2f} correlated; not independent exposure.",
                    })
    return warnings
