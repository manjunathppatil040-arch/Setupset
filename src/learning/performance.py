"""
CryptoPilot AI - Trade Performance Tracking.

Computes performance across detected/triggered/winning/losing setups, win rate,
average RR, profit factor, max drawdown, results by coin/strategy/timeframe.
Clearly distinguishes BACKTESTED, PAPER, and LIVE performance and NEVER mixes
them.

Sources (kept separate):
  - PAPER live-scanned setups: strategy_outcomes (performance_class='PAPER')
    + strategy_setups (detection counts)
  - BACKTESTED: backtesting results table / reports (read-only)
  - LIVE: no real-money execution exists; always empty (and labelled).
"""

import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DB_PATH = ROOT_DIR / "database" / "cryptopilot.db"


def _stats(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"samples": 0, "win_rate": 0.0, "profit_factor": 0.0, "max_drawdown_r": 0.0, "avg_risk_reward": 0.0}
    wins = [r for r in rows if r["realized_pnl"] > 0]
    losses = [r for r in rows if r["realized_pnl"] < 0]
    gross_profit = sum(r["realized_pnl"] for r in wins)
    gross_loss = abs(sum(r["realized_pnl"] for r in losses))
    pf = (gross_profit / gross_loss) if gross_loss > 0 else (99.99 if gross_profit > 0 else 0.0)
    eq = 0.0; peak = 0.0; max_dd = 0.0
    for r in rows:
        eq += r["realized_r"]; peak = max(peak, eq); max_dd = max(max_dd, peak - eq)
    return {
        "samples": n,
        "winning": len(wins),
        "losing": len(losses),
        "win_rate": round(len(wins) / n, 4),
        "profit_factor": round(pf, 2),
        "max_drawdown_r": round(max_dd, 3),
        "avg_realized_r": round(sum(r["realized_r"] for r in rows) / n, 3),
    }


def _group(rows: List[Dict[str, Any]], key: str) -> Dict[str, Dict[str, Any]]:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault(str(r.get(key) or "unknown"), []).append(r)
    return {k: _stats(v) for k, v in groups.items()}


def paper_performance(db_path: Path = DB_PATH) -> Dict[str, Any]:
    conn = sqlite3.connect(str(db_path)); conn.row_factory = sqlite3.Row
    # detection counts
    try:
        total_detected = conn.execute("SELECT COUNT(*) FROM strategy_setups").fetchone()[0]
        total_triggered = conn.execute("SELECT COUNT(*) FROM strategy_setups WHERE status NOT IN ('WATCHLIST','DETECTED','ACTIVE')").fetchone()[0]
    except sqlite3.Error:
        total_detected = total_triggered = 0
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM strategy_outcomes WHERE performance_class='PAPER' ORDER BY completed_at").fetchall()]
    except sqlite3.Error:
        rows = []
    # also read legacy paper trading table if present
    legacy: List[Dict[str, Any]] = []
    try:
        legacy = [dict(r) for r in conn.execute(
            "SELECT instrument AS symbol, strategy AS strategy, timeframe, realized_pnl, realized_r, realized_outcome FROM strategy_outcomes WHERE 0").fetchall()]
    except sqlite3.Error:
        pass
    conn.close()

    base = _stats(rows)
    # avg risk/reward from detected setups
    conn = sqlite3.connect(str(db_path)); conn.row_factory = sqlite3.Row
    try:
        avg_rr = conn.execute("SELECT AVG(risk_reward) FROM strategy_setups").fetchone()[0] or 0.0
    except sqlite3.Error:
        avg_rr = 0.0
    conn.close()

    return {
        "performance_class": "PAPER",
        "total_detected_setups": total_detected,
        "total_triggered_setups": total_triggered,
        **base,
        "avg_risk_reward": round(avg_rr, 3),
        "by_coin": _group(rows, "symbol"),
        "by_strategy": _group(rows, "strategy"),
        "by_timeframe": _group(rows, "timeframe"),
        "note": "PAPER performance only. Backtested and live are reported separately and never mixed.",
    }


def backtested_performance() -> Dict[str, Any]:
    """Read-only backtested results (separate class)."""
    out = {"performance_class": "BACKTESTED", "samples": 0}
    for name in ("reports/backtest_results.json", "reports/backtest_report.json"):
        p = ROOT_DIR / name
        if p.exists():
            try:
                import json
                data = json.loads(p.read_text(encoding="utf-8"))
                out.update(data if isinstance(data, dict) else {"data": data})
                out["performance_class"] = "BACKTESTED"
                break
            except Exception:
                pass
    return out


def live_performance() -> Dict[str, Any]:
    """Real-money live trading is disabled; always empty and labelled."""
    return {"performance_class": "LIVE", "samples": 0, "note": "Real-money execution is disabled. No live trades."}


def full_performance(db_path: Path = DB_PATH) -> Dict[str, Any]:
    return {
        "paper": paper_performance(db_path),
        "backtested": backtested_performance(),
        "live": live_performance(),
        "mixed": False,
    }
