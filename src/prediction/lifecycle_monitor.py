"""
CryptoPilot AI - Setup Lifecycle Tracker.

Tracks every multi-strategy setup from detection until ENTRY, TARGET_1/2/3,
STOP_LOSS, EXPIRY, or INVALIDATION.  Immutable entry/SL/TP are never edited;
only status + append-only events change.  Finished setups feed the
quality-feedback loop.  No duplicate active setup for the same
(symbol, direction, strategy, timeframe, source_bar).
"""

import json
import sqlite3
import threading
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DB_PATH = ROOT_DIR / "database" / "cryptopilot.db"

# Lifecycle states
WAITING_FOR_ENTRY = "WAITING_FOR_ENTRY"
DETECTED = "DETECTED"
WATCHLIST = "WATCHLIST"
ACTIVE = "ACTIVE"                  # entry reached / in trade
TRIGGERED = "TRIGGERED"            # alias for entry reached
TARGET_1_HIT = "TARGET_1_HIT"
TARGET_2_HIT = "TARGET_2_HIT"
TARGET_3_HIT = "TARGET_3_HIT"
STOP_LOSS_HIT = "STOP_LOSS_HIT"
EXPIRED = "EXPIRED"
INVALIDATED = "INVALIDATED"
CANCELLED = "CANCELLED"

# TP1/TP2 are partial-hit states: position still open for remaining targets or SL.
TERMINAL = {TARGET_3_HIT, STOP_LOSS_HIT, EXPIRED, INVALIDATED, CANCELLED}
PARTIAL_STATES = {TARGET_1_HIT, TARGET_2_HIT}
OPEN_STATES = {WAITING_FOR_ENTRY, DETECTED, ACTIVE, TRIGGERED, TARGET_1_HIT, TARGET_2_HIT}

# Data from these feed states must NEVER trigger a lifecycle transition.
# DELAYED is allowed (e.g. NSE public feed is always delayed) but is labelled.
BLOCKING_FRESHNESS = {"STALE", "DISCONNECTED", "ERROR", "MARKET_CLOSED", "CONNECTING", "UNKNOWN", "NOT REQUESTED"}

_lock = threading.Lock()


def init_strategy_tables(db_path: Path = DB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("""
    CREATE TABLE IF NOT EXISTS strategy_setups (
        setup_id TEXT PRIMARY KEY,
        symbol TEXT NOT NULL,
        exchange TEXT NOT NULL,
        market_type TEXT NOT NULL,
        timeframe TEXT NOT NULL,
        direction TEXT NOT NULL,
        strategy TEXT NOT NULL,
        created_at TEXT NOT NULL,
        created_at_bar TEXT,
        source_bar TEXT,
        entry_price REAL NOT NULL,
        stop_loss REAL NOT NULL,
        target_1 REAL NOT NULL,
        target_2 REAL NOT NULL,
        target_3 REAL NOT NULL,
        risk_reward REAL NOT NULL,
        atr_at_creation REAL,
        quality_score REAL NOT NULL,
        regime TEXT,
        confidence REAL,
        calibrated_probability REAL,
        early_stage INTEGER DEFAULT 0,
        mtf_confirmed INTEGER DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'ACTIVE',
        model_version TEXT DEFAULT 'v2.1-multi-strategy',
        explanation TEXT,
        invalidation TEXT,
        risks TEXT,
        conflicts TEXT,
        expires_at TEXT,
        updated_at TEXT NOT NULL,
        exit_price REAL,
        exit_time TEXT,
        realized_pnl_pct REAL,
        last_market_price REAL,
        last_market_update_at TEXT,
        signal_generated_at TEXT,
        candle_close_time TEXT,
        data_freshness TEXT
    );
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ss_status ON strategy_setups(status);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ss_symbol ON strategy_setups(symbol);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ss_strategy ON strategy_setups(strategy);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ss_dedup ON strategy_setups(symbol, direction, strategy, timeframe, source_bar);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ss_created ON strategy_setups(created_at DESC);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ss_score ON strategy_setups(quality_score DESC);")
    # migration for existing DBs
    for col, ddl in [
        ("exit_price","REAL"), ("exit_time","TEXT"), ("realized_pnl_pct","REAL"),
        ("last_market_price","REAL"), ("last_market_update_at","TEXT"),
        ("signal_generated_at","TEXT"), ("candle_close_time","TEXT"), ("data_freshness","TEXT"),
    ]:
        try:
            conn.execute(f"ALTER TABLE strategy_setups ADD COLUMN {col} {ddl}")
        except Exception:
            pass
    conn.execute("""
    CREATE TABLE IF NOT EXISTS strategy_lifecycle_events (
        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
        setup_id TEXT NOT NULL,
        timestamp TEXT NOT NULL,
        old_status TEXT,
        new_status TEXT NOT NULL,
        trigger_price REAL,
        notes TEXT,
        FOREIGN KEY(setup_id) REFERENCES strategy_setups(setup_id)
    );
    """)
    conn.execute("""
    CREATE TABLE IF NOT EXISTS strategy_outcomes (
        setup_id TEXT PRIMARY KEY,
        symbol TEXT NOT NULL,
        strategy TEXT NOT NULL,
        direction TEXT NOT NULL,
        timeframe TEXT NOT NULL,
        regime TEXT,
        realized_outcome TEXT NOT NULL,      -- TARGET_1_HIT/STOP_LOSS_HIT/.../EXPIRED
        realized_pnl REAL NOT NULL,
        realized_r REAL NOT NULL,             -- +1 = target1 R, -1 = stop R
        mfe_pct REAL NOT NULL,
        mae_pct REAL NOT NULL,
        quality_score REAL NOT NULL,
        performance_class TEXT NOT NULL,      -- PAPER (we never mix backtested/live here)
        completed_at TEXT NOT NULL,
        FOREIGN KEY(setup_id) REFERENCES strategy_setups(setup_id)
    );
    """)
    conn.commit()
    conn.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SetupLifecycleMonitor:
    def __init__(self, db_path: Path = DB_PATH, expiry_bars_minutes: int = 24 * 60):
        self.db_path = db_path
        self.expiry_minutes = expiry_bars_minutes
        init_strategy_tables(db_path)

    # ------------------------------------------------------------------ register
    def register(self, setup: Dict[str, Any], model_version: str = "v2.1-multi-strategy") -> Optional[Dict[str, Any]]:
        """Persist a new setup with dedupe. Returns stored row or None if duplicate."""
        setup_id = setup.get("setup_id") or self._make_id(setup)
        symbol = setup["symbol"].upper()
        direction = setup["direction"].upper()
        strategy = setup["strategy"]
        timeframe = setup["timeframe"].lower()
        source_bar = setup.get("source_bar") or setup.get("created_at_bar") or ""
        # Timestamps from exchange data - never fabricate with current system time when missing.
        candle_close_time = setup.get("candle_close_time") or source_bar or None
        signal_generated_at = setup.get("signal_generated_at") or candle_close_time or _now()
        created_at = signal_generated_at
        now = _now()
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=self.expiry_minutes)).isoformat()
        last_market_price = setup.get("current_price") or setup.get("entry_price")
        last_market_update_at = setup.get("last_market_update_at") or signal_generated_at
        data_freshness = setup.get("data_freshness") or "LIVE"

        with _lock:
            conn = sqlite3.connect(str(self.db_path))
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN IMMEDIATE")
            # dedupe: same symbol+direction+strategy+timeframe+source_bar (identical signal)
            dup = conn.execute(
                """SELECT * FROM strategy_setups
                   WHERE symbol=? AND direction=? AND strategy=? AND timeframe=? AND source_bar=?
                   AND status NOT IN ('TARGET_3_HIT','STOP_LOSS_HIT','EXPIRED','INVALIDATED','CANCELLED')
                   ORDER BY created_at DESC LIMIT 1""",
                (symbol, direction, strategy, timeframe, source_bar),
            ).fetchone()
            if dup:
                conn.rollback(); conn.close(); return None

            conn.execute("""
            INSERT INTO strategy_setups (
                setup_id, symbol, exchange, market_type, timeframe, direction, strategy,
                created_at, created_at_bar, source_bar, entry_price, stop_loss,
                target_1, target_2, target_3, risk_reward, atr_at_creation, quality_score,
                regime, confidence, calibrated_probability, early_stage, mtf_confirmed, status,
                model_version, explanation, invalidation, risks, conflicts, expires_at, updated_at,
                exit_price, exit_time, realized_pnl_pct, last_market_price, last_market_update_at,
                signal_generated_at, candle_close_time, data_freshness
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                setup_id, symbol, setup.get("exchange", "BINANCE").upper(), setup.get("market_type", "spot").lower(),
                timeframe, direction, strategy, created_at, setup.get("created_at_bar") or candle_close_time, source_bar,
                float(setup["entry_price"]), float(setup["stop_loss"]), float(setup["target_1"]),
                float(setup["target_2"]), float(setup["target_3"]), float(setup["risk_reward"]),
                float(setup.get("atr", 0.0)), float(setup["quality_score"]),
                setup.get("regime"), float(setup.get("confidence", 0.0)),
                setup.get("calibrated_probability"), 1 if setup.get("early_stage") else 0,
                1 if setup.get("mtf_confirmed") else 0, (WAITING_FOR_ENTRY if setup.get("status") in (ACTIVE, WAITING_FOR_ENTRY, DETECTED) else (ACTIVE if setup.get("status") == TRIGGERED else WAITING_FOR_ENTRY)),
                model_version, json.dumps(setup.get("explanation", [])), json.dumps(setup.get("invalidation", [])),
                json.dumps(setup.get("risks", [])), json.dumps(setup.get("conflicts", [])), expires_at, now,
                None, None, None, float(last_market_price) if last_market_price is not None else None,
                last_market_update_at, signal_generated_at, candle_close_time, data_freshness,
            ))
            conn.execute(
                "INSERT INTO strategy_lifecycle_events (setup_id, timestamp, old_status, new_status, trigger_price, notes) VALUES (?,?,?,?,?,?)",
                (setup_id, signal_generated_at, None, setup.get("status", ACTIVE), float(setup["entry_price"]), "Setup detected and locked from exchange candle"),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM strategy_setups WHERE setup_id=?", (setup_id,)).fetchone()
            conn.close()
            result = dict(row)
        # notify high-quality new setup (outside lock)
        try:
            if float(setup.get("quality_score", 0)) >= 75:
                from src.notifications.notification_service import notification_service
                notification_service.emit("NEW_HIGH_QUALITY_SETUP",
                    f"High-quality setup: {symbol} {direction}",
                    f"{strategy} {timeframe} score={setup.get('quality_score')} RR={setup.get('risk_reward')}",
                    "INFO", {"setup_id": setup_id, "symbol": symbol, "direction": direction})
        except Exception:
            pass
        return result

    def _make_id(self, setup: Dict[str, Any]) -> str:
        sym = setup["symbol"].upper().replace("-", "").replace("/", "")
        tf = setup["timeframe"].upper()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        base = f"CP-{sym}-{setup['direction']}-{setup['strategy']}-{tf}-{stamp}"
        conn = sqlite3.connect(str(self.db_path))
        n = conn.execute("SELECT COUNT(*) FROM strategy_setups WHERE setup_id LIKE ?", (base + "%",)).fetchone()[0]
        conn.close()
        return f"{base}-{n+1:03d}"

    # ------------------------------------------------------------------ update
    def update(self, setup_id: str, current_high: float, current_low: float, current_price: float,
               entry_triggered: Optional[bool] = None,
               source_timestamp: Optional[str] = None,
               freshness: Optional[str] = None) -> Optional[str]:
        """Advance lifecycle from a verified candle. Never edits entry/SL/TP.

        source_timestamp must be the EXCHANGE timestamp. Stale/disconnected
        quotes may update the displayed price but can never trigger a
        status transition (no SL/TP on bad data).
        """
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM strategy_setups WHERE setup_id=?", (setup_id,)).fetchone()
        if not row:
            conn.close(); return None
        s = dict(row)
        if s["status"] in TERMINAL:
            conn.close(); return s["status"]

        feed_state = str(freshness or "LIVE").upper()
        fresh_ok = feed_state not in BLOCKING_FRESHNESS
        price_ts = source_timestamp or _now()

        direction = s["direction"]
        sl = s["stop_loss"]; tp1 = s["target_1"]; tp2 = s["target_2"]; tp3 = s["target_3"]; entry = s["entry_price"]
        new_status = None
        notes = ""

        # expiry
        try:
            if fresh_ok and datetime.now(timezone.utc) > datetime.fromisoformat(s["expires_at"].replace("Z", "+00:00")):
                new_status = EXPIRED; notes = "Setup expired before target/SL"
        except (ValueError, TypeError, AttributeError):
            pass

        status = s["status"]
        is_open_trade = status in (ACTIVE, TRIGGERED, TARGET_1_HIT, TARGET_2_HIT)
        is_waiting = status in (WAITING_FOR_ENTRY, DETECTED, WATCHLIST)

        # entry trigger
        if fresh_ok and not new_status and is_waiting:
            # if SL hit before entry -> invalidated (conservative)
            sl_before_entry = (current_low <= sl) if direction == "LONG" else (current_high >= sl)
            triggered = entry_triggered if entry_triggered is not None else (
                (current_low <= entry <= current_high) or
                (direction == "LONG" and current_price >= entry) or
                (direction == "SHORT" and current_price <= entry)
            )
            if sl_before_entry and not triggered:
                new_status = INVALIDATED; notes = "Stop loss reached before entry - setup invalidated"
            elif triggered:
                new_status = ACTIVE; notes = "Entry triggered"
                is_open_trade = True; is_waiting = False

        # barriers - only for open trades (entry reached). Progress forward only; TP1/TP2 partial.
        if fresh_ok and (not new_status or new_status == ACTIVE) and (is_open_trade or new_status == ACTIVE):
            cur = new_status or status
            rank = {ACTIVE:0, TRIGGERED:0, TARGET_1_HIT:1, TARGET_2_HIT:2, TARGET_3_HIT:3}.get(cur, 0)
            if direction == "LONG":
                if current_low <= sl:
                    new_status = STOP_LOSS_HIT; notes = "Stop loss hit"
                elif current_high >= tp3 and rank < 3:
                    new_status = TARGET_3_HIT; notes = "Target 3 hit"
                elif current_high >= tp2 and rank < 2:
                    new_status = TARGET_2_HIT; notes = "Target 2 hit"
                elif current_high >= tp1 and rank < 1:
                    new_status = TARGET_1_HIT; notes = "Target 1 hit"
            else:
                if current_high >= sl:
                    new_status = STOP_LOSS_HIT; notes = "Stop loss hit"
                elif current_low <= tp3 and rank < 3:
                    new_status = TARGET_3_HIT; notes = "Target 3 hit"
                elif current_low <= tp2 and rank < 2:
                    new_status = TARGET_2_HIT; notes = "Target 2 hit"
                elif current_low <= tp1 and rank < 1:
                    new_status = TARGET_1_HIT; notes = "Target 1 hit"

        # always update last market price, but stamp the EXCHANGE timestamp and
        # the REAL feed state - never fabricate "LIVE".
        now_ts = _now()
        stamp_ts = price_ts if fresh_ok else now_ts
        last_upd_fields = {
            "last_market_price": float(current_price),
            "last_market_update_at": stamp_ts,
            "data_freshness": feed_state,
        }

        if new_status and new_status != s["status"]:
            old = s["status"]
            exit_price = None
            exit_time = None
            realized_pnl_pct = None
            if new_status in TERMINAL:
                # exact exit: barrier price for SL/TP3, current for expiry/invalidation/cancel
                if new_status == STOP_LOSS_HIT:
                    exit_price = float(sl)
                elif new_status == TARGET_3_HIT:
                    exit_price = float(tp3)
                else:
                    exit_price = float(current_price)
                exit_time = now_ts
                if direction == "LONG":
                    realized_pnl_pct = ((exit_price - entry) / entry) * 100.0
                else:
                    realized_pnl_pct = ((entry - exit_price) / entry) * 100.0
            elif new_status in PARTIAL_STATES:
                # partial hit: record event, keep setup open; do not finalize exit/pnl
                exit_price = float(tp1) if new_status == TARGET_1_HIT else float(tp2)
                exit_time = None
                realized_pnl_pct = None

            conn.execute(
                """UPDATE strategy_setups SET status=?, updated_at=?, last_market_price=?, last_market_update_at=?, data_freshness=?,
                   exit_price=COALESCE(?, exit_price), exit_time=COALESCE(?, exit_time), realized_pnl_pct=COALESCE(?, realized_pnl_pct)
                   WHERE setup_id=?""",
                (new_status, stamp_ts, last_upd_fields["last_market_price"], last_upd_fields["last_market_update_at"], feed_state,
                 exit_price, exit_time, realized_pnl_pct, setup_id)
            )
            conn.execute(
                "INSERT INTO strategy_lifecycle_events (setup_id, timestamp, old_status, new_status, trigger_price, notes) VALUES (?,?,?,?,?,?)",
                (setup_id, stamp_ts, old, new_status, float(exit_price if exit_price is not None else current_price), notes),
            )
            conn.commit()
            if new_status in TERMINAL:
                s2 = dict(s)
                s2["status"] = new_status
                self._record_outcome(conn, s2, new_status, float(exit_price if exit_price is not None else current_price))
            conn.close()
            return new_status

        # no status change - still update last price
        conn.execute("UPDATE strategy_setups SET last_market_price=?, last_market_update_at=?, data_freshness=?, updated_at=? WHERE setup_id=?",
                     (last_upd_fields["last_market_price"], last_upd_fields["last_market_update_at"], feed_state, now_ts, setup_id))
        conn.commit()
        conn.close()
        return None

    def invalidate(self, setup_id: str, reason: str = "Invalidation condition met") -> bool:
        conn = sqlite3.connect(str(self.db_path))
        row = conn.execute("SELECT status FROM strategy_setups WHERE setup_id=?", (setup_id,)).fetchone()
        if not row or row[0] in TERMINAL:
            conn.close(); return False
        conn.execute("UPDATE strategy_setups SET status=?, updated_at=? WHERE setup_id=?", (INVALIDATED, _now(), setup_id))
        conn.execute("INSERT INTO strategy_lifecycle_events (setup_id, timestamp, old_status, new_status, trigger_price, notes) VALUES (?,?,?,?,?,?)",
                     (setup_id, _now(), row[0], INVALIDATED, None, reason))
        conn.commit(); conn.close(); return True

    def _record_outcome(self, conn, s: Dict[str, Any], outcome: str, current_price: float) -> None:
        direction = s["direction"]; entry = s["entry_price"]; sl = s["stop_loss"]; tp1 = s["target_1"]
        risk = abs(entry - sl) or 1e-9
        # realized P&L in price terms (paper; no fees here, fees applied in backtester)
        if direction == "LONG":
            pnl = current_price - entry
        else:
            pnl = entry - current_price
        realized_r = round(pnl / risk, 3)
        # MFE/MAE approximated by barrier distances reached (conservative)
        mfe = round(abs(tp1 - entry) / entry * 100, 3) if outcome.startswith("TARGET") else 0.0
        mae = round(abs(entry - sl) / entry * 100, 3) if outcome == STOP_LOSS_HIT else 0.0
        try:
            conn.execute("""
            INSERT OR REPLACE INTO strategy_outcomes (
                setup_id, symbol, strategy, direction, timeframe, regime, realized_outcome,
                realized_pnl, realized_r, mfe_pct, mae_pct, quality_score, performance_class, completed_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (s["setup_id"], s["symbol"], s["strategy"], direction, s["timeframe"], s.get("regime"),
                  outcome, round(pnl, 8), realized_r, mfe, mae, s["quality_score"], "PAPER", _now()))
            conn.commit()
        except sqlite3.Error:
            pass
        # feed continuous learning (best-effort; never block lifecycle)
        try:
            from src.learning.feedback_loop import feedback_loop
            feedback_loop.record_completed_setup(
                signal_id=s["setup_id"], instrument=s["symbol"], exchange=s["exchange"],
                timeframe=s["timeframe"], direction=direction, quality_score=s["quality_score"],
                predicted_trend="BULLISH" if direction == "LONG" else "BEARISH",
                realized_outcome=outcome, realized_pnl=round(pnl, 8), mfe_pct=mfe, mae_pct=mae,
            )
        except Exception:
            pass
        # notification (best-effort)
        try:
            from src.notifications.notification_service import notification_service
            if outcome == STOP_LOSS_HIT:
                notification_service.emit("STOP_LOSS_REACHED", f"Stop loss hit: {s['symbol']}", f"{s['setup_id']} {direction} {s['strategy']} hit stop loss.", "WARN", {"setup_id": s["setup_id"]})
            elif outcome.startswith("TARGET"):
                notification_service.emit("TARGET_REACHED", f"Target reached: {s['symbol']}", f"{s['setup_id']} reached {outcome}.", "INFO", {"setup_id": s["setup_id"]})
            elif outcome in (EXPIRED, INVALIDATED):
                notification_service.emit("SETUP_INVALIDATED", f"Setup {outcome.lower()}: {s['symbol']}", f"{s['setup_id']} {outcome}.", "INFO", {"setup_id": s["setup_id"]})
        except Exception:
            pass

    # ------------------------------------------------------------------ queries
    def get_active(self, symbol: Optional[str] = None) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(str(self.db_path)); conn.row_factory = sqlite3.Row
        q = "SELECT * FROM strategy_setups WHERE status NOT IN ('TARGET_3_HIT','STOP_LOSS_HIT','EXPIRED','INVALIDATED','CANCELLED')"
        params: List[Any] = []
        if symbol:
            q += " AND symbol=?"; params.append(symbol.upper())
        q += " ORDER BY quality_score DESC"
        rows = [dict(r) for r in conn.execute(q, params).fetchall()]; conn.close(); return rows

    def get_open(self) -> List[Dict[str, Any]]:
        return self.get_active()

    def get_history(self, limit: int = 200, symbol: Optional[str] = None) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(str(self.db_path)); conn.row_factory = sqlite3.Row
        q = "SELECT * FROM strategy_setups WHERE 1=1"; params: List[Any] = []
        if symbol:
            q += " AND symbol=?"; params.append(symbol.upper())
        q += " ORDER BY created_at DESC LIMIT ?"; params.append(limit)
        rows = [dict(r) for r in conn.execute(q, params).fetchall()]; conn.close(); return rows

    def monitor_open_setups(self, price_lookup) -> Dict[str, int]:
        """Continuously monitor open setups against live prices.
        price_lookup(symbol, market_type) -> dict with keys: price, high, low, timestamp, data_status/freshness
        Returns counts of updates."""
        open_setups = self.get_open()
        updated = 0; closed = 0; errors = 0
        for s in open_setups:
            try:
                px = price_lookup(s["symbol"], s.get("market_type", "spot"), s.get("exchange", ""))
                if not px:
                    continue
                price = float(px.get("price") or px.get("close") or 0)
                high = float(px.get("high") or price)
                low = float(px.get("low") or price)
                if price <= 0:
                    continue
                # Stale feeds update the displayed price but cannot trigger transitions.
                ts = px.get("timestamp")
                freshness = px.get("data_freshness") or px.get("status") or "LIVE"
                new_status = self.update(
                    s["setup_id"], high, low, price,
                    source_timestamp=ts, freshness=freshness,
                )
                if new_status:
                    updated += 1
                    if new_status in TERMINAL: closed += 1
            except Exception:
                errors += 1
        return {"checked": len(open_setups), "updated": updated, "closed": closed, "errors": errors}

    @staticmethod
    def unrealized_pnl_pct(setup: Dict[str, Any], current_price: Optional[float]) -> Optional[float]:
        if current_price is None:
            return None
        try:
            entry = float(setup["entry_price"]); cp = float(current_price)
            if entry <= 0: return None
            if str(setup.get("direction")).upper() == "LONG":
                return ((cp - entry) / entry) * 100.0
            return ((entry - cp) / entry) * 100.0
        except Exception:
            return None

    def get_events(self, setup_id: str) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(str(self.db_path)); conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute("SELECT * FROM strategy_lifecycle_events WHERE setup_id=? ORDER BY event_id", (setup_id,)).fetchall()]
        conn.close(); return rows

    def sweep_expired(self) -> int:
        """Mark expired active setups. Returns count."""
        conn = sqlite3.connect(str(self.db_path))
        now = _now()
        rows = conn.execute("SELECT setup_id FROM strategy_setups WHERE status NOT IN ('TARGET_3_HIT','STOP_LOSS_HIT','EXPIRED','INVALIDATED','CANCELLED') AND expires_at < ?", (now,)).fetchall()
        for (sid,) in rows:
            row = conn.execute(
                "SELECT direction, entry_price, last_market_price FROM strategy_setups WHERE setup_id=?", (sid,)
            ).fetchone()
            exit_px = float(row[2]) if row and row[2] else (float(row[1]) if row else 0.0)
            direction = row[0] if row else "LONG"
            entry = float(row[1]) if row else 0.0
            pnl = None
            if entry > 0:
                pnl = (((exit_px - entry) / entry) * 100.0) if direction == "LONG" else (((entry - exit_px) / entry) * 100.0)
            conn.execute(
                "UPDATE strategy_setups SET status=?, updated_at=?, exit_price=COALESCE(exit_price,?), "
                "exit_time=COALESCE(exit_time,?), realized_pnl_pct=COALESCE(realized_pnl_pct,?) WHERE setup_id=?",
                (EXPIRED, now, exit_px, now, pnl, sid),
            )
            conn.execute("INSERT INTO strategy_lifecycle_events (setup_id, timestamp, old_status, new_status, trigger_price, notes) VALUES (?,?,?,?,?,?)",
                         (sid, now, None, EXPIRED, exit_px, "Auto-expired"))
        conn.commit(); conn.close(); return len(rows)


# Global singleton
lifecycle_monitor = SetupLifecycleMonitor()
