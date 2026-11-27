from pathlib import Path
p = Path(r'C:\Users\Manjunath\Desktop\hackers\src\prediction\lifecycle_monitor.py')
s = p.read_text(encoding='utf-8')

def rep(old, new):
    global s
    assert old in s, 'NOT FOUND: ' + old[:100]
    s = s.replace(old, new, 1)

rep('''OPEN_STATES = {WAITING_FOR_ENTRY, DETECTED, ACTIVE, TRIGGERED, TARGET_1_HIT, TARGET_2_HIT}
''',
'''OPEN_STATES = {WAITING_FOR_ENTRY, DETECTED, ACTIVE, TRIGGERED, TARGET_1_HIT, TARGET_2_HIT}

# Data from these feed states must NEVER trigger a lifecycle transition.
# DELAYED is allowed (e.g. NSE public feed is always delayed) but is labelled.
BLOCKING_FRESHNESS = {"STALE", "DISCONNECTED", "ERROR", "MARKET_CLOSED", "CONNECTING", "UNKNOWN", "NOT REQUESTED"}
''')

rep('''    def update(self, setup_id: str, current_high: float, current_low: float, current_price: float,
               entry_triggered: Optional[bool] = None) -> Optional[str]:
        """Advance lifecycle from a new candle. Never edits entry/SL/TP."""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM strategy_setups WHERE setup_id=?", (setup_id,)).fetchone()
        if not row:
            conn.close(); return None
        s = dict(row)
        if s["status"] in TERMINAL:
            conn.close(); return s["status"]
''',
'''    def update(self, setup_id: str, current_high: float, current_low: float, current_price: float,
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
''')

rep('''        try:
            if datetime.now(timezone.utc) > datetime.fromisoformat(s["expires_at"].replace("Z", "+00:00")):
                new_status = EXPIRED; notes = "Setup expired before target/SL"
        except (ValueError, TypeError, AttributeError):
            pass
''',
'''        try:
            if fresh_ok and datetime.now(timezone.utc) > datetime.fromisoformat(s["expires_at"].replace("Z", "+00:00")):
                new_status = EXPIRED; notes = "Setup expired before target/SL"
        except (ValueError, TypeError, AttributeError):
            pass
''')

rep('''        if not new_status and is_waiting:''', '''        if fresh_ok and not new_status and is_waiting:''')
rep('''        if (not new_status or new_status == ACTIVE) and (is_open_trade or new_status == ACTIVE):''',
    '''        if fresh_ok and (not new_status or new_status == ACTIVE) and (is_open_trade or new_status == ACTIVE):''')

rep('''        # always update last market price / freshness
        now_ts = _now()
        last_upd_fields = {"last_market_price": float(current_price), "last_market_update_at": now_ts, "data_freshness": "LIVE"}
''',
'''        # always update last market price, but stamp the EXCHANGE timestamp and
        # the REAL feed state - never fabricate "LIVE".
        now_ts = _now()
        stamp_ts = price_ts if fresh_ok else now_ts
        last_upd_fields = {
            "last_market_price": float(current_price),
            "last_market_update_at": stamp_ts,
            "data_freshness": feed_state,
        }
''')

rep('''                (new_status, now_ts, last_upd_fields["last_market_price"], last_upd_fields["last_market_update_at"], "LIVE",
                 exit_price, exit_time, realized_pnl_pct, setup_id)''',
'''                (new_status, stamp_ts, last_upd_fields["last_market_price"], last_upd_fields["last_market_update_at"], feed_state,
                 exit_price, exit_time, realized_pnl_pct, setup_id)''')

rep('''                (setup_id, now_ts, old, new_status, float(exit_price if exit_price is not None else current_price), notes),''',
'''                (setup_id, stamp_ts, old, new_status, float(exit_price if exit_price is not None else current_price), notes),''')

rep('''        conn.execute("UPDATE strategy_setups SET last_market_price=?, last_market_update_at=?, data_freshness=?, updated_at=? WHERE setup_id=?",
                     (last_upd_fields["last_market_price"], last_upd_fields["last_market_update_at"], "LIVE", now_ts, setup_id))''',
'''        conn.execute("UPDATE strategy_setups SET last_market_price=?, last_market_update_at=?, data_freshness=?, updated_at=? WHERE setup_id=?",
                     (last_upd_fields["last_market_price"], last_upd_fields["last_market_update_at"], feed_state, now_ts, setup_id))''')

# monitor_open_setups: pass freshness/timestamp to update, remove duplicate stamp
rep('''                # stale feed guard
                ts = px.get("timestamp")
                freshness = px.get("data_freshness") or px.get("status") or "LIVE"
                new_status = self.update(s["setup_id"], high, low, price)
                # always stamp freshness
                conn = sqlite3.connect(str(self.db_path))
                conn.execute("UPDATE strategy_setups SET last_market_price=?, last_market_update_at=?, data_freshness=? WHERE setup_id=?",
                             (price, ts or _now(), str(freshness), s["setup_id"]))
                conn.commit(); conn.close()
                if new_status:''',
'''                # Stale feeds update the displayed price but cannot trigger transitions.
                ts = px.get("timestamp")
                freshness = px.get("data_freshness") or px.get("status") or "LIVE"
                new_status = self.update(
                    s["setup_id"], high, low, price,
                    source_timestamp=ts, freshness=freshness,
                )
                if new_status:''')

# sweep_expired: consistent exit accounting
rep('''        for (sid,) in rows:
            conn.execute("UPDATE strategy_setups SET status=?, updated_at=? WHERE setup_id=?", (EXPIRED, now, sid))
            conn.execute("INSERT INTO strategy_lifecycle_events (setup_id, timestamp, old_status, new_status, trigger_price, notes) VALUES (?,?,?,?,?,?)",
                         (sid, now, None, EXPIRED, None, "Auto-expired"))''',
'''        for (sid,) in rows:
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
                         (sid, now, None, EXPIRED, exit_px, "Auto-expired"))''')

p.write_text(s, encoding='utf-8')
print('stage4 ok')
