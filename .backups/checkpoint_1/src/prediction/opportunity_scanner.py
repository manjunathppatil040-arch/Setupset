"""
AI Opportunity Scanner & Transparent Setup Strength Scoring Engine.
Scans multi-market instruments (Crypto + Indian NSE) across timeframes.
Features:
1. Strict Multi-Factor Validation (rejection logging with diagnostics).
2. Transparent 0-100 Strength Scoring (Trend, Momentum, Volume, Structure, Risk/Reward).
   - 90-100: VERY STRONG
   - 80-89: STRONG
   - 70-79: GOOD
   - 60-69: MODERATE
   - <60: REJECTED
3. Duplicate Prevention: Never generates duplicate setups for an active signal on same symbol/timeframe.
4. Immutable Lock into SQLite database.
"""

import os
import sqlite3
import numpy as np
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DB_PATH = ROOT_DIR / "database" / "cryptopilot.db"

# Update table schema to include strength_score and score_breakdown
def ensure_extended_schema(db_path: Optional[Path] = None):
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    cur = conn.cursor()
    # Check if strength_score column exists
    cur.execute("PRAGMA table_info(trade_setups)")
    cols = [c[1] for c in cur.fetchall()]
    if "strength_score" not in cols:
        cur.execute("ALTER TABLE trade_setups ADD COLUMN strength_score REAL DEFAULT 0.0")
    if "score_breakdown" not in cols:
        cur.execute("ALTER TABLE trade_setups ADD COLUMN score_breakdown TEXT DEFAULT ''")
    conn.commit()
    conn.close()


class MarketOpportunityScanner:
    """Multi-market scanner and transparent scoring engine."""

    def __init__(self, db_path: Optional[Path] = None, min_strength_threshold: float = 60.0):
        self.db_path = db_path or DB_PATH
        ensure_extended_schema(self.db_path)
        self.min_threshold = min_strength_threshold
        self.diagnostics: Dict[str, Any] = {
            "last_scan_time": None,
            "instruments_scanned": 0,
            "timeframes_scanned": 0,
            "valid_discovered": 0,
            "rejected_candidates": 0,
            "rejections": []
        }

    def data_quality_check(self) -> bool:
        """Verifies if at least one live market data source is currently accessible."""
        try:
            from src.data_collection.live_binance import BinanceLiveAdapter
            binance = BinanceLiveAdapter(timeout=3)
            ok, _ = binance.ping("spot")
            if ok:
                return True
        except Exception:
            pass
        try:
            from src.data_collection.indian_adapter import IndianMarketAdapter
            indian = IndianMarketAdapter()
            data = indian.fetch_indian_klines("NIFTY50", "5m")
            if data.get("candles"):
                return True
        except Exception:
            pass
        return False

    def calculate_strength_score(
        self,
        candles: List[Dict[str, Any]],
        direction: str,
        atr: float,
        rr: float
    ) -> Tuple[float, Dict[str, float], List[str]]:
        """
        Calculates transparent 0-100 strength score based on:
        - Trend Alignment (30 pts): EMA 9 vs EMA 20 vs EMA 50
        - Momentum (25 pts): RSI 14 in optimal zone (50-68 for Long, 32-50 for Short)
        - Volume Expansion (20 pts): Recent volume vs 20-period moving average
        - Risk / Reward Ratio (15 pts): >= 1.5 gives full marks
        - Price Action / Structure (10 pts): Clean wick-to-body expansion
        """
        closes = [c["close"] for c in candles]
        volumes = [c.get("volume", 0) for c in candles]
        highs = [c["high"] for c in candles]
        lows = [c["low"] for c in candles]
        opens = [c["open"] for c in candles]

        reasons = []
        breakdown = {
            "trend_score": 0.0,
            "momentum_score": 0.0,
            "volume_score": 0.0,
            "rr_score": 0.0,
            "structure_score": 0.0
        }

        # 1. Trend Alignment (30 pts)
        k9 = 2 / (9 + 1)
        k20 = 2 / (20 + 1)
        k50 = 2 / (50 + 1)
        e9, e20, e50 = closes[0], closes[0], closes[0]
        for c in closes:
            e9 = (c * k9) + (e9 * (1 - k9))
            e20 = (c * k20) + (e20 * (1 - k20))
            e50 = (c * k50) + (e50 * (1 - k50))

        last_close = closes[-1]
        if direction == "LONG":
            if last_close > e9 > e20 > e50:
                breakdown["trend_score"] = 30.0
                reasons.append("Bullish EMA 9 > 20 > 50 alignment")
            elif last_close > e20:
                breakdown["trend_score"] = 20.0
                reasons.append("Price holding above EMA 20")
            else:
                breakdown["trend_score"] = 5.0
        else: # SHORT
            if last_close < e9 < e20 < e50:
                breakdown["trend_score"] = 30.0
                reasons.append("Bearish EMA 9 < 20 < 50 alignment")
            elif last_close < e20:
                breakdown["trend_score"] = 20.0
                reasons.append("Price below EMA 20")
            else:
                breakdown["trend_score"] = 5.0

        # 2. Momentum / RSI 14 (25 pts)
        gains, losses = [], []
        # Use the latest 14 changes. The previous implementation accidentally
        # scored the first 14 bars, which could make a current setup disagree
        # with the momentum visible on the chart.
        for i in range(max(1, len(closes) - 14), len(closes)):
            diff = closes[i] - closes[i-1]
            gains.append(max(diff, 0))
            losses.append(max(-diff, 0))
        avg_gain = sum(gains) / len(gains) if gains else 0.001
        avg_loss = sum(losses) / len(losses) if losses else 0.001
        rs = avg_gain / (avg_loss + 1e-10)
        rsi = 100 - (100 / (1 + rs))

        if direction == "LONG":
            if 52 <= rsi <= 68:
                breakdown["momentum_score"] = 25.0
                reasons.append(f"Optimal Bullish RSI ({rsi:.1f})")
            elif 45 <= rsi <= 75:
                breakdown["momentum_score"] = 15.0
            else:
                breakdown["momentum_score"] = 5.0
        else:
            if 32 <= rsi <= 48:
                breakdown["momentum_score"] = 25.0
                reasons.append(f"Optimal Bearish RSI ({rsi:.1f})")
            elif 25 <= rsi <= 55:
                breakdown["momentum_score"] = 15.0
            else:
                breakdown["momentum_score"] = 5.0

        # 3. Volume Expansion (20 pts)
        if len(volumes) >= 20:
            avg_vol = sum(volumes[-20:]) / 20.0
            cur_vol = volumes[-1]
            if cur_vol > avg_vol * 1.3:
                breakdown["volume_score"] = 20.0
                reasons.append(f"High relative volume ({cur_vol/max(avg_vol,1):.1f}x)")
            elif cur_vol >= avg_vol * 0.9:
                breakdown["volume_score"] = 15.0
            else:
                breakdown["volume_score"] = 10.0
        else:
            breakdown["volume_score"] = 12.0

        # 4. Risk / Reward (15 pts)
        if rr >= 2.0:
            breakdown["rr_score"] = 15.0
            reasons.append(f"High Risk/Reward ratio (1:{rr})")
        elif rr >= 1.5:
            breakdown["rr_score"] = 12.0
            reasons.append(f"Valid Risk/Reward ratio (1:{rr})")
        elif rr >= 1.33:
            breakdown["rr_score"] = 8.0
        else:
            breakdown["rr_score"] = 0.0

        # 5. Price Action / Structure (10 pts)
        body = abs(closes[-1] - opens[-1])
        rng = highs[-1] - lows[-1] + 1e-10
        if (body / rng) > 0.5:
            breakdown["structure_score"] = 10.0
            reasons.append("Strong candle body expansion")
        else:
            breakdown["structure_score"] = 5.0

        total_score = round(sum(breakdown.values()), 1)
        return total_score, breakdown, reasons

    def scan_candidate(
        self,
        symbol: str,
        exchange: str,
        market_type: str,
        timeframe: str,
        candles: List[Dict[str, Any]],
        tick_size: Optional[float] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Validates candidate against strict criteria.
        If valid and score >= threshold, creates and commits immutable setup to SQLite.
        If duplicate active setup exists, preserves existing and skips insertion.
        """
        if not candles or len(candles) < 50:
            self.diagnostics["rejections"].append({
                "symbol": symbol,
                "timeframe": timeframe,
                "reason": "Insufficient candles or data unavailable"
            })
            self.diagnostics["rejected_candidates"] += 1
            return None

        interval_seconds = {"1m": 60, "3m": 180, "5m": 300, "15m": 900,
                            "30m": 1800, "1h": 3600, "4h": 14400, "1d": 86400}.get(timeframe.lower())
        try:
            stamps = [datetime.fromisoformat(str(c["timestamp"]).replace("Z", "+00:00")) for c in candles]
            if interval_seconds is None:
                raise ValueError(f"unsupported timeframe {timeframe}")
            for previous, current in zip(stamps[-50:-1], stamps[-49:]):
                gap = (current - previous).total_seconds()
                same_indian_session_day = market_type.lower().startswith("indian") and previous.date() != current.date()
                if gap <= 0 or (not same_indian_session_day and gap != interval_seconds):
                    raise ValueError("duplicate, out-of-order, or missing source candles")
        except (KeyError, TypeError, ValueError) as exc:
            self.diagnostics["rejections"].append({"symbol": symbol, "timeframe": timeframe,
                                                     "reason": f"Invalid or discontinuous source timestamps: {exc}"})
            self.diagnostics["rejected_candidates"] += 1
            return None

        # Reject malformed or non-finite bars instead of emitting a plausible
        # looking setup from corrupt feed data.
        try:
            required = ("open", "high", "low", "close")
            for candle in candles:
                values = [float(candle[key]) for key in required]
                if not all(np.isfinite(value) and value > 0 for value in values):
                    raise ValueError("non-positive or non-finite OHLC value")
                op, high, low, close = values
                if high < max(op, close, low) or low > min(op, close, high):
                    raise ValueError("invalid OHLC relationship")
        except (KeyError, TypeError, ValueError) as exc:
            self.diagnostics["rejections"].append({"symbol": symbol, "timeframe": timeframe,
                                                     "reason": f"Invalid candle data: {exc}"})
            self.diagnostics["rejected_candidates"] += 1
            return None

        closes = [float(c["close"]) for c in candles]
        highs = [float(c["high"]) for c in candles]
        lows = [float(c["low"]) for c in candles]
        volumes = [float(c["volume"]) if c.get("volume") is not None else float("nan") for c in candles]
        if not np.isfinite(volumes[-20:]).all() or any(v < 0 for v in volumes[-20:]) or sum(volumes[-20:]) <= 0:
            self.diagnostics["rejections"].append({"symbol": symbol, "timeframe": timeframe,
                                                     "reason": "Recent volume data is missing or invalid"})
            self.diagnostics["rejected_candidates"] += 1
            return None
        cur_price = closes[-1]

        # Calculate ATR 14
        tr_list = []
        for i in range(max(1, len(candles) - 14), len(candles)):
            tr = max(highs[i] - lows[i], abs(highs[i] - closes[i-1]), abs(lows[i] - closes[i-1]))
            tr_list.append(tr)
        atr = sum(tr_list) / len(tr_list) if tr_list else 0.0

        if atr <= 0:
            self.diagnostics["rejections"].append({
                "symbol": symbol, "timeframe": timeframe, "reason": "Zero or invalid volatility (ATR <= 0)"
            })
            self.diagnostics["rejected_candidates"] += 1
            return None

        def ema(period: int) -> float:
            alpha = 2 / (period + 1)
            value = closes[0]
            for close in closes[1:]:
                value = close * alpha + value * (1 - alpha)
            return value

        e9, e20, e50 = ema(9), ema(20), ema(50)
        direction = "LONG" if cur_price > e20 else "SHORT"
        aligned = (cur_price > e9 > e20 > e50) if direction == "LONG" else (cur_price < e9 < e20 < e50)
        if not aligned:
            self.diagnostics["rejections"].append({"symbol": symbol, "timeframe": timeframe,
                                                     "reason": "EMA 9/20/50 trend alignment is not confirmed"})
            self.diagnostics["rejected_candidates"] += 1
            return None

        deltas = np.diff(closes[-15:])
        avg_gain = float(np.maximum(deltas, 0).mean())
        avg_loss = float(np.maximum(-deltas, 0).mean())
        rsi = 100.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss)
        rsi_valid = 50 <= rsi <= 70 if direction == "LONG" else 30 <= rsi <= 50
        if not rsi_valid:
            self.diagnostics["rejections"].append({"symbol": symbol, "timeframe": timeframe,
                                                     "reason": f"RSI {rsi:.1f} is outside the confirmation zone"})
            self.diagnostics["rejected_candidates"] += 1
            return None

        avg_volume = float(np.mean(volumes[-21:-1]))
        if avg_volume <= 0 or volumes[-1] <= avg_volume:
            self.diagnostics["rejections"].append({"symbol": symbol, "timeframe": timeframe,
                                                     "reason": "Latest completed candle lacks volume expansion"})
            self.diagnostics["rejected_candidates"] += 1
            return None

        # A spot account cannot open an ordinary short position.
        if market_type.lower() == "spot" and direction == "SHORT":
            self.diagnostics["rejections"].append({"symbol": symbol, "timeframe": timeframe,
                                                     "reason": "Spot market cannot open a short setup"})
            self.diagnostics["rejected_candidates"] += 1
            return None

        # Calculate preliminary SL and TP
        if tick_size is None:
            sym = symbol.upper().replace("-", "").replace("/", "")
            tick_size = 0.1 if sym.startswith("BTC") else (0.01 if sym.startswith(("ETH", "SOL", "BNB", "XRP")) else 0.05)
        if not np.isfinite(tick_size) or tick_size <= 0:
            self.diagnostics["rejections"].append({"symbol": symbol, "timeframe": timeframe,
                                                     "reason": "Invalid exchange tick size"})
            self.diagnostics["rejected_candidates"] += 1
            return None
        entry = round(cur_price / tick_size) * tick_size
        atr_r = round(atr / tick_size) * tick_size
        if atr_r <= 0:
            self.diagnostics["rejections"].append({"symbol": symbol, "timeframe": timeframe,
                                                     "reason": "ATR is smaller than the exchange price increment"})
            self.diagnostics["rejected_candidates"] += 1
            return None
        sl_mult = 1.5
        tp1_mult = 2.3
        tp2_mult = 3.0
        tp3_mult = 4.5

        if direction == "LONG":
            sl = round((entry - (atr_r * sl_mult)) / tick_size) * tick_size
            tp1 = round((entry + (atr_r * tp1_mult)) / tick_size) * tick_size
            tp2 = round((entry + (atr_r * tp2_mult)) / tick_size) * tick_size
            tp3 = round((entry + (atr_r * tp3_mult)) / tick_size) * tick_size
            risk = entry - sl
            reward1 = tp1 - entry
        else:
            sl = round((entry + (atr_r * sl_mult)) / tick_size) * tick_size
            tp1 = round((entry - (atr_r * tp1_mult)) / tick_size) * tick_size
            tp2 = round((entry - (atr_r * tp2_mult)) / tick_size) * tick_size
            tp3 = round((entry - (atr_r * tp3_mult)) / tick_size) * tick_size
            risk = sl - entry
            reward1 = entry - tp1

        if risk <= 0:
            self.diagnostics["rejections"].append({
                "symbol": symbol, "timeframe": timeframe, "reason": "Invalid risk bounds (Risk <= 0)"
            })
            self.diagnostics["rejected_candidates"] += 1
            return None

        rr = round(reward1 / risk, 2)
        if rr < 1.5:
            self.diagnostics["rejections"].append({
                "symbol": symbol, "timeframe": timeframe, "reason": f"Risk/Reward below threshold (1:{rr} < 1:1.5)"
            })
            self.diagnostics["rejected_candidates"] += 1
            return None

        # Calculate Strength Score
        score, breakdown, reasons = self.calculate_strength_score(candles, direction, atr_r, rr)
        if score < self.min_threshold:
            self.diagnostics["rejections"].append({
                "symbol": symbol, "timeframe": timeframe, "reason": f"Score {score:.1f} below qualifying threshold ({self.min_threshold})"
            })
            self.diagnostics["rejected_candidates"] += 1
            return None

        source_bar = str(candles[-1].get("timestamp") or f"bar-{len(candles)}-{cur_price:.12g}")
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute("""
        SELECT * FROM trade_setups
        WHERE symbol = ? AND timeframe = ? AND market_type = ? AND supporting_reasons LIKE ?
        ORDER BY created_at DESC LIMIT 1
        """, (symbol.upper(), timeframe.lower(), market_type.lower(), f"%source_bar={source_bar}%"))
        existing = cur.fetchone()
        conn.close()
        if existing:
            # One setup per confirmed candle. If that setup already reached a
            # barrier, do not resurrect it; wait for a new qualifying candle.
            return dict(existing) if existing["status"] == "ACTIVE" else None

        # Lock and insert into SQLite
        now_utc = datetime.now(timezone.utc).strftime("%Y%m%d")
        now_iso = datetime.now(timezone.utc).isoformat()
        sym_clean = symbol.upper().replace("-", "").replace("/", "")

        conn = sqlite3.connect(str(self.db_path), timeout=10)
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        # Recheck while holding the SQLite write lock so two refresh requests
        # cannot persist duplicate signals for the same completed source bar.
        cur.execute("""
        SELECT * FROM trade_setups
        WHERE symbol = ? AND timeframe = ? AND market_type = ? AND supporting_reasons LIKE ?
        ORDER BY created_at DESC LIMIT 1
        """, (symbol.upper(), timeframe.lower(), market_type.lower(), f"%source_bar={source_bar}%"))
        existing = cur.fetchone()
        if existing:
            conn.rollback()
            conn.close()
            duplicate = dict(zip([column[0] for column in cur.description], existing))
            return duplicate if duplicate.get("status") == "ACTIVE" else None
        prefix = f"CP-{sym_clean}-{timeframe.upper()}-{now_utc}"
        cur.execute("SELECT COUNT(*) FROM trade_setups WHERE signal_id LIKE ?", (f"{prefix}%",))
        count = cur.fetchone()[0] + 1
        signal_id = f"{prefix}-{count:03d}"

        new_setup = {
            "signal_id": signal_id,
            "symbol": symbol.upper(),
            "exchange": exchange.upper(),
            "market_type": market_type.lower(),
            "direction": direction,
            "timeframe": timeframe.lower(),
            "created_at": now_iso,
            "entry_price": float(entry),
            "stop_loss": float(sl),
            "target_1": float(tp1),
            "target_2": float(tp2),
            "target_3": float(tp3),
            "atr_at_creation": float(atr_r),
            "initial_risk_reward": float(rr),
            "market_price_at_creation": float(cur_price),
            "status": "ACTIVE",
            "model_version": "v2.0-quant-scanner",
            "strategy_version": "multi-factor-scoring-v2",
            "supporting_reasons": "; ".join(reasons + [f"source_bar={source_bar}"]),
            "invalidating_conditions": f"Break of Stop Loss level at {sl}",
            "strength_score": score,
            "score_breakdown": str(breakdown)
        }

        cur.execute("""
        INSERT INTO trade_setups (
            signal_id, symbol, exchange, market_type, direction, timeframe, created_at,
            entry_price, stop_loss, target_1, target_2, target_3, atr_at_creation,
            initial_risk_reward, market_price_at_creation, status, model_version,
            strategy_version, supporting_reasons, invalidating_conditions,
            strength_score, score_breakdown
        ) VALUES (
            :signal_id, :symbol, :exchange, :market_type, :direction, :timeframe, :created_at,
            :entry_price, :stop_loss, :target_1, :target_2, :target_3, :atr_at_creation,
            :initial_risk_reward, :market_price_at_creation, :status, :model_version,
            :strategy_version, :supporting_reasons, :invalidating_conditions,
            :strength_score, :score_breakdown
        )
        """, new_setup)

        cur.execute("""
        INSERT INTO signal_lifecycle_events (signal_id, timestamp, old_status, new_status, trigger_price, notes)
        VALUES (?, ?, NULL, 'ACTIVE', ?, 'Setup generated from validated completed market candle')
        """, (signal_id, now_iso, float(cur_price)))

        conn.commit()
        conn.close()

        self.diagnostics["valid_discovered"] += 1
        return new_setup

    def get_all_ranked_setups(
        self,
        sort_by: str = "strongest",
        market_filter: Optional[str] = None,
        direction_filter: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Retrieves all active and historical trade setups from SQLite.
        Default ordering: Strongest to Weakest (highest strength_score first).
        """
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        query = "SELECT * FROM trade_setups WHERE 1=1"
        params = []

        if market_filter and market_filter.lower() != "all":
            if market_filter.lower() == "crypto":
                query += " AND market_type IN ('spot', 'futures')"
            elif market_filter.lower() == "indian":
                query += " AND market_type IN ('indian_equity', 'indian_fo', 'nse')"

        if direction_filter and direction_filter.upper() in ["LONG", "SHORT"]:
            query += " AND direction = ?"
            params.append(direction_filter.upper())

        # Sort order
        if sort_by == "strongest":
            query += " ORDER BY strength_score DESC, created_at DESC"
        elif sort_by == "weakest":
            query += " ORDER BY strength_score ASC, created_at DESC"
        elif sort_by == "newest":
            query += " ORDER BY created_at DESC"
        elif sort_by == "oldest":
            query += " ORDER BY created_at ASC"
        elif sort_by == "highest_rr":
            query += " ORDER BY initial_risk_reward DESC"
        elif sort_by == "lowest_rr":
            query += " ORDER BY initial_risk_reward ASC"
        else:
            query += " ORDER BY strength_score DESC"

        cur.execute(query, params)
        rows = [dict(r) for r in cur.fetchall()]
        conn.close()

        # Add strength category label
        for r in rows:
            sc = r.get("strength_score", 0.0)
            if sc >= 90:
                r["rank_label"] = "VERY STRONG"
            elif sc >= 80:
                r["rank_label"] = "STRONG"
            elif sc >= 70:
                r["rank_label"] = "GOOD"
            elif sc >= 60:
                r["rank_label"] = "MODERATE"
            else:
                r["rank_label"] = "UNRANKED"

        return rows
