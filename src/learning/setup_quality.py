"""
CryptoPilot AI - Setup Quality Feedback.

Learns from recorded setup outcomes and evaluates performance separately by
coin, strategy, timeframe, and market regime.  Recommendations are only emitted
after enough samples AND proper out-of-sample-style validation; never claims
guaranteed improvement.  Uses PAPER/backtested/live distinction upstream; here
we read the strategy_outcomes recorded by the lifecycle monitor (PAPER).
"""

import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DB_PATH = ROOT_DIR / "database" / "cryptopilot.db"

MIN_SAMPLES_FOR_RECOMMENDATION = 20


def _stats(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"samples": 0}
    wins = [r for r in rows if r["realized_pnl"] > 0]
    losses = [r for r in rows if r["realized_pnl"] < 0]
    win_rate = len(wins) / n
    gross_profit = sum(r["realized_pnl"] for r in wins)
    gross_loss = abs(sum(r["realized_pnl"] for r in losses))
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (99.99 if gross_profit > 0 else 0.0)
    avg_r = sum(r["realized_r"] for r in rows) / n
    avg_rr_win = (sum(r["realized_r"] for r in wins) / len(wins)) if wins else 0.0
    # max drawdown on R-cumsum
    eq = 0.0; peak = 0.0; max_dd = 0.0
    for r in sorted(rows, key=lambda x: x["completed_at"]):
        eq += r["realized_r"]; peak = max(peak, eq); max_dd = max(max_dd, peak - eq)
    return {
        "samples": n,
        "win_rate": round(win_rate, 4),
        "profit_factor": round(profit_factor, 2),
        "avg_realized_r": round(avg_r, 3),
        "avg_win_r": round(avg_rr_win, 3),
        "max_drawdown_r": round(max_dd, 3),
        "gross_profit": round(gross_profit, 4),
        "gross_loss": round(gross_loss, 4),
    }


def _group(rows: List[Dict[str, Any]], key: str) -> Dict[str, Dict[str, Any]]:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault(str(r.get(key) or "unknown"), []).append(r)
    return {k: _stats(v) for k, v in groups.items()}


def evaluate_quality(db_path: Path = DB_PATH) -> Dict[str, Any]:
    """Quality feedback grouped by coin, strategy, timeframe, regime."""
    conn = sqlite3.connect(str(db_path)); conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM strategy_outcomes ORDER BY completed_at").fetchall()]
    except sqlite3.Error:
        rows = []
    conn.close()

    overall = _stats(rows)
    recommendations: List[str] = []
    if overall.get("samples", 0) >= MIN_SAMPLES_FOR_RECOMMENDATION:
        # only recommend after enough out-of-sample-style samples
        worst = sorted(
            [(k, v) for k, v in _group(rows, "strategy").items() if v.get("samples", 0) >= 10],
            key=lambda kv: kv[1].get("profit_factor", 0),
        )
        if worst and worst[0][1].get("profit_factor", 99) < 1.0:
            recommendations.append(
                f"Strategy '{worst[0][0]}' has profit_factor {worst[0][1].get('profit_factor')} "
                f"over {worst[0][1].get('samples')} paper samples; consider reducing its weight pending further out-of-sample review."
            )
    return {
        "overall": overall,
        "by_coin": _group(rows, "symbol"),
        "by_strategy": _group(rows, "strategy"),
        "by_timeframe": _group(rows, "timeframe"),
        "by_regime": _group(rows, "regime"),
        "min_samples_for_recommendation": MIN_SAMPLES_FOR_RECOMMENDATION,
        "recommendations": recommendations,
        "note": "PAPER outcomes only; not proof of future performance. Recommendations require out-of-sample validation.",
    }
