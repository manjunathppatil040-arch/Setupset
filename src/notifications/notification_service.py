"""
CryptoPilot AI - Notification Service.

Configurable notifications for: new high-quality setup, entry triggered,
target reached, stop-loss reached, setup invalidated, market regime change,
data feed disconnected/stale.  Email is optional and uses env vars only -
never hardcoded secrets.  Notifications are also persisted to SQLite for
the dashboard.
"""

from __future__ import annotations

import json
import os
import smtplib
import sqlite3
import threading
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DB_PATH = ROOT_DIR / "database" / "cryptopilot.db"

EVENTS = {
    "NEW_HIGH_QUALITY_SETUP",
    "ENTRY_TRIGGERED",
    "TARGET_REACHED",
    "STOP_LOSS_REACHED",
    "SETUP_INVALIDATED",
    "REGIME_CHANGE",
    "FEED_DISCONNECTED",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_notification_tables(db_path: Path = DB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("""
    CREATE TABLE IF NOT EXISTS notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        event_type TEXT NOT NULL,
        severity TEXT NOT NULL DEFAULT 'INFO',
        title TEXT NOT NULL,
        body TEXT NOT NULL,
        payload TEXT,
        delivered_email INTEGER NOT NULL DEFAULT 0,
        read INTEGER NOT NULL DEFAULT 0
    );
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_notifications_created ON notifications(created_at DESC);")
    conn.execute("""
    CREATE TABLE IF NOT EXISTS notification_config (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    """)
    conn.commit()
    conn.close()


class NotificationService:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        init_notification_tables(db_path)
        self._email_lock = threading.Lock()

    # ---------------------------------------------------------------- config
    def config(self) -> Dict[str, Any]:
        # secrets only from env - never stored/exposed
        return {
            "email_enabled": bool(os.environ.get("SMTP_HOST") and os.environ.get("SMTP_USERNAME") and os.environ.get("EMAIL_RECIPIENT")),
            "smtp_host_set": bool(os.environ.get("SMTP_HOST")),
            "smtp_user_set": bool(os.environ.get("SMTP_USERNAME")),
            "recipient_set": bool(os.environ.get("EMAIL_RECIPIENT")),
            "events_enabled": self.enabled_events(),
        }

    def enabled_events(self) -> List[str]:
        raw = os.environ.get("CRYPTOPILOT_NOTIFY_EVENTS", "").strip()
        if not raw:
            return sorted(EVENTS)
        enabled = [e.strip().upper() for e in raw.split(",") if e.strip()]
        return [e for e in enabled if e in EVENTS] or sorted(EVENTS)

    def set_enabled_events(self, events: List[str]) -> List[str]:
        filtered = [e.upper() for e in events if e.upper() in EVENTS]
        os.environ["CRYPTOPILOT_NOTIFY_EVENTS"] = ",".join(filtered)
        return filtered

    # ---------------------------------------------------------------- emit
    def emit(self, event_type: str, title: str, body: str, severity: str = "INFO",
             payload: Optional[Dict[str, Any]] = None, email: bool = True) -> Dict[str, Any]:
        event_type = event_type.upper()
        if event_type not in EVENTS:
            event_type = "NEW_HIGH_QUALITY_SETUP"  # safe fallback category
        enabled = set(self.enabled_events())
        delivered_email = False
        if event_type in enabled:
            self._store(event_type, title, body, severity, payload)
            if email and self.config()["email_enabled"]:
                delivered_email = self._send_email(title, body)
                if delivered_email:
                    self._mark_last_email_delivered()
        return {"event_type": event_type, "delivered_email": delivered_email}

    def _store(self, event_type: str, title: str, body: str, severity: str, payload: Optional[Dict[str, Any]]) -> None:
        conn = sqlite3.connect(str(self.db_path))
        conn.execute(
            "INSERT INTO notifications (created_at,event_type,severity,title,body,payload) VALUES (?,?,?,?,?,?)",
            (_now(), event_type, severity, title, body, json.dumps(payload or {})),
        )
        conn.commit()
        conn.close()

    def _mark_last_email_delivered(self) -> None:
        conn = sqlite3.connect(str(self.db_path))
        conn.execute("UPDATE notifications SET delivered_email=1 WHERE id=(SELECT MAX(id) FROM notifications)")
        conn.commit()
        conn.close()

    def _send_email(self, subject: str, body: str) -> bool:
        host = os.environ.get("SMTP_HOST", "").strip()
        port = int(os.environ.get("SMTP_PORT", "587"))
        user = os.environ.get("SMTP_USERNAME", "").strip()
        password = os.environ.get("SMTP_PASSWORD", "")  # from env only
        sender = os.environ.get("EMAIL_SENDER", user).strip()
        recipient = os.environ.get("EMAIL_RECIPIENT", "").strip()
        if not (host and user and password and recipient):
            return False
        msg = EmailMessage()
        msg["Subject"] = f"[CryptoPilot] {subject}"
        msg["From"] = sender
        msg["To"] = recipient
        msg.set_content(body)
        try:
            with self._email_lock:
                with smtplib.SMTP(host, port, timeout=15) as smtp:
                    smtp.starttls()
                    smtp.login(user, password)
                    smtp.send_message(msg)
            return True
        except Exception:
            return False  # never crash scanning on email failure

    # ---------------------------------------------------------------- query
    def list_notifications(self, limit: int = 100, unread_only: bool = False) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        q = "SELECT * FROM notifications"
        params: List[Any] = []
        if unread_only:
            q += " WHERE read=0"
        q += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        rows = [dict(r) for r in conn.execute(q, params).fetchall()]
        conn.close()
        for r in rows:
            try:
                r["payload"] = json.loads(r.get("payload") or "{}")
            except Exception:
                r["payload"] = {}
        return rows

    def mark_read(self, ids: Optional[List[int]] = None) -> int:
        conn = sqlite3.connect(str(self.db_path))
        if ids:
            placeholders = ",".join("?" for _ in ids)
            conn.execute(f"UPDATE notifications SET read=1 WHERE id IN ({placeholders})", ids)
        else:
            conn.execute("UPDATE notifications SET read=1 WHERE read=0")
        n = conn.total_changes
        conn.commit()
        conn.close()
        return n


notification_service = NotificationService()
