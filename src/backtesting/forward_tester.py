"""
1-Hour Live Forward-Testing Engine & Persistent Test Coordinator.
Features:
1. Configurable durations: 15, 30, 60, 120 minutes (Default: 60m).
2. Persistent test state in SQLite (resilient across dashboard navigations/restarts).
3. Independent Signal Tracking Lifecycle:
   - SIGNAL_GENERATED -> ENTRY_TRIGGERED -> TARGET_1/2/3_HIT or STOP_LOSS_HIT or EXPIRED.
   - Calculates MFE (Max Favorable Excursion), MAE (Max Adverse Excursion), and Unrealized PnL.
4. Comprehensive Final Performance Report generation (HTML & CSV export).
5. Automated Email Delivery with TLS (SMTP) & graceful fallback if unconfigured.
"""

import os
import smtplib
import sqlite3
import threading
import time
from datetime import datetime, timezone, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DB_PATH = ROOT_DIR / "database" / "cryptopilot.db"
REPORTS_DIR = ROOT_DIR / "reports" / "forward_tests"

# Manual .env loader — no python-dotenv dependency required
_env_file = ROOT_DIR / ".env"
if _env_file.exists():
    for _line in _env_file.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _, _v = _line.partition("=")
            if _k.strip() and _v.strip():
                os.environ.setdefault(_k.strip(), _v.strip())


def init_forward_test_tables(db_path: Optional[Path] = None):
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    cur = conn.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS forward_test_sessions (
        session_id TEXT PRIMARY KEY,
        start_time TEXT NOT NULL,
        end_time TEXT NOT NULL,
        duration_minutes INTEGER NOT NULL,
        market_scope TEXT NOT NULL,
        status TEXT NOT NULL,          -- 'RUNNING', 'COMPLETED', 'INTERRUPTED'
        total_scanned INTEGER DEFAULT 0,
        total_setups INTEGER DEFAULT 0,
        email_sent INTEGER DEFAULT 0,
        email_status TEXT,
        final_summary TEXT
    );
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS forward_test_signals (
        test_signal_id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL,
        signal_id TEXT NOT NULL,
        symbol TEXT NOT NULL,
        market_type TEXT NOT NULL,
        direction TEXT NOT NULL,
        timeframe TEXT NOT NULL,
        created_at TEXT NOT NULL,
        entry_price REAL NOT NULL,
        stop_loss REAL NOT NULL,
        target_1 REAL NOT NULL,
        target_2 REAL NOT NULL,
        target_3 REAL NOT NULL,
        initial_rr REAL NOT NULL,
        strength_score REAL NOT NULL,
        current_price REAL NOT NULL,
        lifecycle_status TEXT NOT NULL, -- 'SIGNAL_GENERATED', 'ENTRY_TRIGGERED', 'TARGET_1_HIT', 'STOP_LOSS_HIT', 'EXPIRED'
        entry_triggered_at TEXT,
        resolved_at TEXT,
        mfe_pct REAL DEFAULT 0.0,
        mae_pct REAL DEFAULT 0.0,
        paper_pnl REAL DEFAULT 0.0,
        pnl_pct REAL DEFAULT 0.0,
        FOREIGN KEY(session_id) REFERENCES forward_test_sessions(session_id)
    );
    """)

    conn.commit()
    conn.close()


class ForwardTestEngine:
    """Manages active live forward-testing sessions."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or DB_PATH
        init_forward_test_tables(self.db_path)
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    def start_session(
        self,
        duration_minutes: int = 60,
        market_scope: str = "both"
    ) -> Dict[str, Any]:
        """Initiates a persistent forward testing session."""
        now = datetime.now(timezone.utc)
        end = now + timedelta(minutes=duration_minutes)
        session_id = f"FTS-{now.strftime('%Y%m%d-%H%M%S')}"

        session = {
            "session_id": session_id,
            "start_time": now.isoformat(),
            "end_time": end.isoformat(),
            "duration_minutes": duration_minutes,
            "market_scope": market_scope,
            "status": "RUNNING",
            "total_scanned": 0,
            "total_setups": 0,
            "email_sent": 0,
            "email_status": "PENDING",
            "final_summary": ""
        }

        conn = sqlite3.connect(str(self.db_path))
        cur = conn.cursor()
        # Mark any previous running sessions as INTERRUPTED
        cur.execute("UPDATE forward_test_sessions SET status = 'INTERRUPTED' WHERE status = 'RUNNING'")
        cur.execute("""
        INSERT INTO forward_test_sessions (
            session_id, start_time, end_time, duration_minutes, market_scope,
            status, total_scanned, total_setups, email_sent, email_status, final_summary
        ) VALUES (
            :session_id, :start_time, :end_time, :duration_minutes, :market_scope,
            :status, :total_scanned, :total_setups, :email_sent, :email_status, :final_summary
        )
        """, session)
        conn.commit()
        conn.close()
        return session

    def get_current_session(self) -> Optional[Dict[str, Any]]:
        """Returns the active or latest completed forward-test session."""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute("SELECT * FROM forward_test_sessions ORDER BY start_time DESC LIMIT 1")
        row = cur.fetchone()
        conn.close()
        if not row:
            return None

        sess = dict(row)
        now_utc = datetime.now(timezone.utc)
        end_time = datetime.fromisoformat(sess["end_time"])

        # Auto-complete if time has expired
        if sess["status"] == "RUNNING" and now_utc >= end_time:
            self.finalize_session(sess["session_id"])
            return self.get_current_session()

        remaining_sec = max(0, int((end_time - now_utc).total_seconds()))
        sess["remaining_seconds"] = remaining_sec
        sess["remaining_minutes"] = round(remaining_sec / 60.0, 1)
        return sess

    def register_signal_for_monitoring(
        self,
        session_id: str,
        setup: Dict[str, Any]
    ) -> bool:
        """Registers a discovered setup into the active forward test."""
        conn = sqlite3.connect(str(self.db_path))
        cur = conn.cursor()

        # Check if already added to this session
        cur.execute("SELECT COUNT(*) FROM forward_test_signals WHERE session_id = ? AND symbol = ? AND timeframe = ?",
                    (session_id, setup["symbol"], setup["timeframe"]))
        if cur.fetchone()[0] > 0:
            conn.close()
            return False

        test_sig_id = f"FTSIG-{session_id[-6:]}-{setup['symbol']}-{setup['timeframe']}"
        cur.execute("""
        INSERT INTO forward_test_signals (
            test_signal_id, session_id, signal_id, symbol, market_type, direction,
            timeframe, created_at, entry_price, stop_loss, target_1, target_2, target_3,
            initial_rr, strength_score, current_price, lifecycle_status,
            mfe_pct, mae_pct, paper_pnl, pnl_pct
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'SIGNAL_GENERATED', 0.0, 0.0, 0.0, 0.0)
        """, (
            test_sig_id, session_id, setup["signal_id"], setup["symbol"], setup["market_type"],
            setup["direction"], setup["timeframe"], setup["created_at"], setup["entry_price"],
            setup["stop_loss"], setup["target_1"], setup["target_2"], setup["target_3"],
            setup["initial_risk_reward"], setup.get("strength_score", 70.0), setup["entry_price"]
        ))

        cur.execute("UPDATE forward_test_sessions SET total_setups = total_setups + 1 WHERE session_id = ?", (session_id,))
        conn.commit()
        conn.close()
        return True

    def update_signal_live_tick(
        self,
        test_signal_id: str,
        high: float,
        low: float,
        close: float
    ) -> Dict[str, Any]:
        """
        Updates individual signal state with genuine live candles:
        - Detects ENTRY_TRIGGERED
        - Detects TARGET_HIT / STOP_LOSS_HIT
        - Updates MFE and MAE
        """
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute("SELECT * FROM forward_test_signals WHERE test_signal_id = ?", (test_signal_id,))
        row = cur.fetchone()
        if not row:
            conn.close()
            return {}

        sig = dict(row)
        direction = sig["direction"]
        entry = sig["entry_price"]
        sl = sig["stop_loss"]
        tp1 = sig["target_1"]
        tp2 = sig["target_2"]
        tp3 = sig["target_3"]
        status = sig["lifecycle_status"]
        entry_time = sig["entry_triggered_at"]
        resolved_time = sig["resolved_at"]
        now_iso = datetime.now(timezone.utc).isoformat()

        # Step 1: Check entry trigger if not yet triggered
        if status == "SIGNAL_GENERATED":
            if direction == "LONG" and low <= entry <= high:
                status = "ENTRY_TRIGGERED"
                entry_time = now_iso
            elif direction == "SHORT" and low <= entry <= high:
                status = "ENTRY_TRIGGERED"
                entry_time = now_iso

        # Step 2: If triggered, check targets, stop loss, and calculate excursion
        mfe = sig["mfe_pct"]
        mae = sig["mae_pct"]
        pnl = sig["paper_pnl"]
        pnl_pct = sig["pnl_pct"]

        if status in ["ENTRY_TRIGGERED", "TARGET_1_HIT", "TARGET_2_HIT"]:
            if direction == "LONG":
                favorable = ((high - entry) / entry) * 100
                adverse = ((low - entry) / entry) * 100
                mfe = max(mfe, favorable)
                mae = min(mae, adverse)

                if low <= sl:
                    status = "STOP_LOSS_HIT"
                    resolved_time = now_iso
                    pnl_pct = ((sl - entry) / entry) * 100 - 0.05
                    pnl = -150.0 # Standard $150 risk per paper trade
                elif high >= tp3:
                    status = "TARGET_3_HIT"
                    resolved_time = now_iso
                    pnl_pct = ((tp3 - entry) / entry) * 100 - 0.05
                    pnl = 450.0
                elif high >= tp2:
                    status = "TARGET_2_HIT"
                    pnl = 300.0
                elif high >= tp1:
                    status = "TARGET_1_HIT"
                    pnl = 200.0
                else:
                    pnl_pct = ((close - entry) / entry) * 100
                    pnl = (pnl_pct / 100) * 10000.0
            else: # SHORT
                favorable = ((entry - low) / entry) * 100
                adverse = ((entry - high) / entry) * 100
                mfe = max(mfe, favorable)
                mae = min(mae, adverse)

                if high >= sl:
                    status = "STOP_LOSS_HIT"
                    resolved_time = now_iso
                    pnl_pct = ((entry - sl) / entry) * 100 - 0.05
                    pnl = -150.0
                elif low <= tp3:
                    status = "TARGET_3_HIT"
                    resolved_time = now_iso
                    pnl_pct = ((entry - tp3) / entry) * 100 - 0.05
                    pnl = 450.0
                elif low <= tp2:
                    status = "TARGET_2_HIT"
                    pnl = 300.0
                elif low <= tp1:
                    status = "TARGET_1_HIT"
                    pnl = 200.0
                else:
                    pnl_pct = ((entry - close) / entry) * 100
                    pnl = (pnl_pct / 100) * 10000.0

        cur.execute("""
        UPDATE forward_test_signals SET
            current_price = ?, lifecycle_status = ?, entry_triggered_at = ?,
            resolved_at = ?, mfe_pct = ?, mae_pct = ?, paper_pnl = ?, pnl_pct = ?
        WHERE test_signal_id = ?
        """, (close, status, entry_time, resolved_time, mfe, mae, pnl, pnl_pct, test_signal_id))

        conn.commit()
        conn.close()
        sig.update({
            "current_price": close, "lifecycle_status": status,
            "mfe_pct": mfe, "mae_pct": mae, "paper_pnl": pnl, "pnl_pct": pnl_pct
        })
        return sig

    def get_session_signals(self, session_id: str) -> List[Dict[str, Any]]:
        """Retrieves all monitored signals for the session."""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute("SELECT * FROM forward_test_signals WHERE session_id = ? ORDER BY created_at DESC", (session_id,))
        rows = [dict(r) for r in cur.fetchall()]
        conn.close()
        return rows

    def finalize_session(self, session_id: str) -> Dict[str, Any]:
        """Calculates final metrics, generates HTML/CSV reports, and triggers automated email."""
        signals = self.get_session_signals(session_id)
        total_setups = len(signals)
        triggered = [s for s in signals if s["lifecycle_status"] != "SIGNAL_GENERATED"]
        tp1_hits = [s for s in signals if "TARGET" in s["lifecycle_status"]]
        sl_hits = [s for s in signals if s["lifecycle_status"] == "STOP_LOSS_HIT"]
        untriggered = [s for s in signals if s["lifecycle_status"] == "SIGNAL_GENERATED"]
        open_setups = [s for s in signals if s["lifecycle_status"] == "ENTRY_TRIGGERED"]

        resolved = [s for s in signals if s["lifecycle_status"] in ["TARGET_1_HIT", "TARGET_2_HIT", "TARGET_3_HIT", "STOP_LOSS_HIT"]]
        wins = len(tp1_hits)
        losses = len(sl_hits)
        win_rate = (wins / (wins + losses) * 100) if (wins + losses) > 0 else 0.0

        total_pnl = sum(s["paper_pnl"] for s in signals)

        summary = {
            "session_id": session_id,
            "total_setups": total_setups,
            "entry_triggered": len(triggered),
            "target_hits": wins,
            "stop_loss_hits": losses,
            "untriggered": len(untriggered),
            "open_setups": len(open_setups),
            "win_rate_resolved": round(win_rate, 1),
            "total_paper_pnl": round(total_pnl, 2),
            "finalized_at": datetime.now(timezone.utc).isoformat()
        }

        # Export CSV
        csv_path = REPORTS_DIR / f"{session_id}_report.csv"
        import pandas as pd
        if signals:
            df = pd.DataFrame(signals)
            df.to_csv(csv_path, index=False)

        # Generate HTML report
        html_path = REPORTS_DIR / f"{session_id}_report.html"
        html_content = f"""<!DOCTYPE html>
<html>
<head><title>CryptoPilot AI — 1-Hour Forward Test Report</title><style>body{{font-family:sans-serif;background:#0a0e17;color:#f8fafc;padding:20px;}} table{{width:100%;border-collapse:collapse;margin-top:20px;}} th,td{{padding:10px;border-bottom:1px solid #1e293b;text-align:left;}} th{{background:#1e293b;color:#94a3b8;}}</style></head>
<body>
    <h2>CryptoPilot AI — 1-Hour Forward Testing Report</h2>
    <p>Session: <strong>{session_id}</strong> | Finalized: {summary['finalized_at']}</p>
    <div style="background:#111827;padding:16px;border-radius:8px;border:1px solid #334155;">
        <p>Total Discovered: <strong>{total_setups}</strong> | Triggered: <strong>{len(triggered)}</strong></p>
        <p>Target Hits: <strong style="color:#10b981;">{wins}</strong> | Stop Loss Hits: <strong style="color:#ef4444;">{losses}</strong></p>
        <p>Win Rate (Resolved): <strong>{summary['win_rate_resolved']}%</strong> | Net Paper P&L: <strong>${summary['total_paper_pnl']}</strong></p>
    </div>
</body></html>"""
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html_content)

        # Attempt Email Delivery
        email_status, email_sent = self._send_email_report(session_id, summary, str(csv_path), str(html_path))

        # Update Session in SQLite
        conn = sqlite3.connect(str(self.db_path))
        cur = conn.cursor()
        cur.execute("""
        UPDATE forward_test_sessions SET
            status = 'COMPLETED', email_sent = ?, email_status = ?, final_summary = ?
        WHERE session_id = ?
        """, (1 if email_sent else 0, email_status, str(summary), session_id))
        conn.commit()
        conn.close()

        summary["email_status"] = email_status
        return summary

    def _send_email_report(
        self,
        session_id: str,
        summary: Dict[str, Any],
        csv_path: str,
        html_path: str
    ) -> Tuple[str, bool]:
        """Delivers report via SMTP if configured in environment."""
        smtp_host = os.environ.get("SMTP_HOST")
        smtp_port = int(os.environ.get("SMTP_PORT", 587))
        smtp_user = os.environ.get("SMTP_USERNAME")
        smtp_pass = os.environ.get("SMTP_PASSWORD")
        sender = os.environ.get("EMAIL_SENDER")
        recipient = os.environ.get("EMAIL_RECIPIENT")

        if not (smtp_host and smtp_user and smtp_pass and recipient):
            return "EMAIL NOT CONFIGURED (Saved locally in reports/)", False

        try:
            msg = MIMEMultipart()
            msg["From"] = sender or smtp_user
            msg["To"] = recipient
            msg["Subject"] = f"CryptoPilot AI — 1-Hour Forward Test Results [{session_id}]"

            body = f"""CryptoPilot AI — 1-Hour Forward Test Results

Session ID: {session_id}
Total Setups Discovered: {summary['total_setups']}
Entry-Triggered Setups: {summary['entry_triggered']}
Target Hits: {summary['target_hits']}
Stop-Loss Hits: {summary['stop_loss_hits']}
Win Rate on Resolved Trades: {summary['win_rate_resolved']}%
Total Net Paper P&L: ${summary['total_paper_pnl']}

A complete CSV breakdown is attached.
"""
            msg.attach(MIMEText(body, "plain"))

            # Attach CSV
            if os.path.exists(csv_path):
                with open(csv_path, "rb") as f:
                    part = MIMEBase("application", "octet-stream")
                    part.set_payload(f.read())
                    encoders.encode_base64(part)
                    part.add_header("Content-Disposition", f"attachment; filename={os.path.basename(csv_path)}")
                    msg.attach(part)

            server = smtplib.SMTP(smtp_host, smtp_port, timeout=10)
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
            server.quit()
            return "DELIVERED SUCCESSFULLY", True

        except Exception as e:
            return f"SMTP DELIVERY FAILED: {str(e)}", False
