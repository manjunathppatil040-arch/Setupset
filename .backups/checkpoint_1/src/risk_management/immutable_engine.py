"""
Immutable Trade Setup Engine & SQLite Signal Registry.
Enforces the core institutional principle:
When a trade setup is generated, its Entry, Stop Loss, Target 1, Target 2, Target 3,
Initial Risk/Reward, and ATR at creation are IMMUTABLY LOCKED in SQLite.
- Live price updates NEVER overwrite existing setups.
- Status changes (ACTIVE -> TARGET_1_HIT, STOP_LOSS_HIT, etc.) are recorded in an append-only event log.
- New signals receive unique identifiers (e.g., CP-BTCUSDT-5M-20261125-001).
- Trailing stop-loss is disabled by default and requires explicit activation.
"""

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DB_PATH = ROOT_DIR / "database" / "cryptopilot.db"


def init_signal_tables(db_path: Optional[Path] = None) -> None:
    """Initializes tables for immutable signals and append-only status lifecycle events."""
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    cursor = conn.cursor()

    # Immutable signals table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS trade_setups (
        signal_id TEXT PRIMARY KEY,
        symbol TEXT NOT NULL,
        exchange TEXT NOT NULL,
        market_type TEXT NOT NULL,          -- 'spot', 'futures', 'indian_equity', 'indian_fo'
        direction TEXT NOT NULL,            -- 'LONG', 'SHORT', 'NO TRADE'
        timeframe TEXT NOT NULL,            -- '1m', '5m', '15m', '1h', etc.
        created_at TEXT NOT NULL,
        entry_price REAL NOT NULL,
        stop_loss REAL NOT NULL,
        target_1 REAL NOT NULL,
        target_2 REAL NOT NULL,
        target_3 REAL NOT NULL,
        atr_at_creation REAL NOT NULL,
        initial_risk_reward REAL NOT NULL,
        market_price_at_creation REAL NOT NULL,
        status TEXT NOT NULL,               -- 'ACTIVE', 'TARGET_1_HIT', 'STOP_LOSS_HIT', 'EXPIRED', 'CANCELLED'
        model_version TEXT NOT NULL,
        strategy_version TEXT NOT NULL,
        supporting_reasons TEXT,
        invalidating_conditions TEXT
    );
    """)

    # Append-only status lifecycle history
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS signal_lifecycle_events (
        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
        signal_id TEXT NOT NULL,
        timestamp TEXT NOT NULL,
        old_status TEXT,
        new_status TEXT NOT NULL,
        trigger_price REAL NOT NULL,
        notes TEXT,
        FOREIGN KEY(signal_id) REFERENCES trade_setups(signal_id)
    );
    """)

    conn.commit()
    conn.close()


class ImmutableSetupEngine:
    """Calculates, locks, stores, and evaluates immutable trade setups."""

    def __init__(
        self,
        db_path: Optional[Path] = None,
        sl_mult: float = 1.5,
        tp1_mult: float = 2.0,
        tp2_mult: float = 3.0,
        tp3_mult: float = 4.5,
        min_rr: float = 1.33
    ):
        self.db_path = db_path or DB_PATH
        init_signal_tables(self.db_path)
        self.sl_mult = sl_mult
        self.tp1_mult = tp1_mult
        self.tp2_mult = tp2_mult
        self.tp3_mult = tp3_mult
        self.min_rr = min_rr

    def generate_signal_id(self, symbol: str, timeframe: str) -> str:
        """Generates unique deterministic human-readable signal ID."""
        now_str = datetime.now(timezone.utc).strftime("%Y%m%d")
        sym = symbol.upper().replace("-", "").replace("/", "")
        tf = timeframe.upper()

        conn = sqlite3.connect(str(self.db_path))
        cur = conn.cursor()
        prefix = f"CP-{sym}-{tf}-{now_str}"
        cur.execute("SELECT COUNT(*) FROM trade_setups WHERE signal_id LIKE ?", (f"{prefix}%",))
        count = cur.fetchone()[0] + 1
        conn.close()
        return f"{prefix}-{count:03d}"

    def create_and_lock_setup(
        self,
        symbol: str,
        exchange: str,
        market_type: str,
        direction: str,
        timeframe: str,
        market_price: float,
        atr: float,
        model_version: str = "v1.0-pure-rf",
        strategy_version: str = "triple-barrier-atr-v1",
        tick_size: float = 0.01,
        supporting_reasons: str = "",
        invalidating_conditions: str = ""
    ) -> Optional[Dict[str, Any]]:
        """
        Calculates and permanently writes an immutable trade setup into SQLite.
        Will reject setups if risk/reward is below minimum threshold or if direction is NO TRADE.
        """
        if direction.upper() not in ["LONG", "SHORT"] or atr <= 0 or market_price <= 0:
            return None

        entry = round(market_price / tick_size) * tick_size
        atr_rounded = round(atr / tick_size) * tick_size

        if direction.upper() == "LONG":
            sl = round((entry - (atr_rounded * self.sl_mult)) / tick_size) * tick_size
            tp1 = round((entry + (atr_rounded * self.tp1_mult)) / tick_size) * tick_size
            tp2 = round((entry + (atr_rounded * self.tp2_mult)) / tick_size) * tick_size
            tp3 = round((entry + (atr_rounded * self.tp3_mult)) / tick_size) * tick_size
            risk = entry - sl
            reward1 = tp1 - entry
        else: # SHORT
            sl = round((entry + (atr_rounded * self.sl_mult)) / tick_size) * tick_size
            tp1 = round((entry - (atr_rounded * self.tp1_mult)) / tick_size) * tick_size
            tp2 = round((entry - (atr_rounded * self.tp2_mult)) / tick_size) * tick_size
            tp3 = round((entry - (atr_rounded * self.tp3_mult)) / tick_size) * tick_size
            risk = sl - entry
            reward1 = entry - tp1

        if risk <= 0:
            return None

        rr1 = round(reward1 / risk, 2)
        if rr1 < self.min_rr:
            return None # Rejection on insufficient risk/reward

        signal_id = self.generate_signal_id(symbol, timeframe)
        created_at = datetime.now(timezone.utc).isoformat()

        setup = {
            "signal_id": signal_id,
            "symbol": symbol.upper(),
            "exchange": exchange.upper(),
            "market_type": market_type.lower(),
            "direction": direction.upper(),
            "timeframe": timeframe.lower(),
            "created_at": created_at,
            "entry_price": float(entry),
            "stop_loss": float(sl),
            "target_1": float(tp1),
            "target_2": float(tp2),
            "target_3": float(tp3),
            "atr_at_creation": float(atr_rounded),
            "initial_risk_reward": float(rr1),
            "market_price_at_creation": float(market_price),
            "status": "ACTIVE",
            "model_version": model_version,
            "strategy_version": strategy_version,
            "supporting_reasons": supporting_reasons,
            "invalidating_conditions": invalidating_conditions
        }

        # Commit to SQLite
        conn = sqlite3.connect(str(self.db_path))
        cur = conn.cursor()
        cur.execute("""
        INSERT INTO trade_setups (
            signal_id, symbol, exchange, market_type, direction, timeframe, created_at,
            entry_price, stop_loss, target_1, target_2, target_3, atr_at_creation,
            initial_risk_reward, market_price_at_creation, status, model_version,
            strategy_version, supporting_reasons, invalidating_conditions
        ) VALUES (
            :signal_id, :symbol, :exchange, :market_type, :direction, :timeframe, :created_at,
            :entry_price, :stop_loss, :target_1, :target_2, :target_3, :atr_at_creation,
            :initial_risk_reward, :market_price_at_creation, :status, :model_version,
            :strategy_version, :supporting_reasons, :invalidating_conditions
        )
        """, setup)

        # Record initial creation in lifecycle history
        cur.execute("""
        INSERT INTO signal_lifecycle_events (signal_id, timestamp, old_status, new_status, trigger_price, notes)
        VALUES (?, ?, NULL, 'ACTIVE', ?, 'Setup generated and locked into immutable registry')
        """, (signal_id, created_at, float(market_price)))

        conn.commit()
        conn.close()
        return setup

    def get_active_setup(self, symbol: str, timeframe: str, market_type: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Retrieves the latest active locked setup for the asset."""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        if market_type:
            cur.execute("""
            SELECT * FROM trade_setups
            WHERE symbol = ? AND timeframe = ? AND market_type = ? AND status = 'ACTIVE'
            ORDER BY created_at DESC LIMIT 1
            """, (symbol.upper(), timeframe.lower(), market_type.lower()))
        else:
            cur.execute("""
            SELECT * FROM trade_setups
            WHERE symbol = ? AND timeframe = ? AND status = 'ACTIVE'
            ORDER BY created_at DESC LIMIT 1
            """, (symbol.upper(), timeframe.lower()))
        row = cur.fetchone()
        conn.close()
        return dict(row) if row else None

    def get_active_setups(self, symbol: str, timeframe: str, market_type: str) -> List[Dict[str, Any]]:
        """List current immutable signals for one exact instrument/market/timeframe."""
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute("""
        SELECT * FROM trade_setups
        WHERE symbol = ? AND timeframe = ? AND market_type = ? AND status = 'ACTIVE'
        ORDER BY created_at ASC
        """, (symbol.upper(), timeframe.lower(), market_type.lower()))
        rows = [dict(row) for row in cur.fetchall()]
        conn.close()
        return rows

    def update_signal_lifecycle(
        self,
        signal_id: str,
        current_high: float,
        current_low: float,
        current_price: float
    ) -> Optional[str]:
        """
        Monitors an active signal against new candles.
        CRITICAL: Never alters entry, stop_loss, or targets.
        Only updates lifecycle status and logs the event in signal_lifecycle_events.
        """
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute("SELECT * FROM trade_setups WHERE signal_id = ? AND status = 'ACTIVE'", (signal_id,))
        row = cur.fetchone()
        if not row:
            conn.close()
            return None

        setup = dict(row)
        direction = setup["direction"]
        sl = setup["stop_loss"]
        tp1 = setup["target_1"]
        tp2 = setup["target_2"]
        tp3 = setup["target_3"]
        now_utc = datetime.now(timezone.utc).isoformat()
        new_status = None

        if direction == "LONG":
            if current_low <= sl:
                new_status = "STOP_LOSS_HIT"
            elif current_high >= tp3:
                new_status = "TARGET_3_HIT"
            elif current_high >= tp2:
                new_status = "TARGET_2_HIT"
            elif current_high >= tp1:
                new_status = "TARGET_1_HIT"
        else: # SHORT
            if current_high >= sl:
                new_status = "STOP_LOSS_HIT"
            elif current_low <= tp3:
                new_status = "TARGET_3_HIT"
            elif current_low <= tp2:
                new_status = "TARGET_2_HIT"
            elif current_low <= tp1:
                new_status = "TARGET_1_HIT"

        if new_status and new_status != setup["status"]:
            # Update only status in trade_setups (preserving entry, sl, and tp completely unchanged)
            cur.execute("UPDATE trade_setups SET status = ? WHERE signal_id = ?", (new_status, signal_id))
            # Append to lifecycle events
            cur.execute("""
            INSERT INTO signal_lifecycle_events (signal_id, timestamp, old_status, new_status, trigger_price, notes)
            VALUES (?, ?, ?, ?, ?, 'Price barrier touched on live market candle')
            """, (signal_id, now_utc, setup["status"], new_status, current_price))
            conn.commit()

        conn.close()
        return new_status
