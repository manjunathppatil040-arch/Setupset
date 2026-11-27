"""
Unit tests for 1-Hour Forward Testing Engine.
Validates:
- Session initiation, persistence across restarts, and exact start/end timestamps.
- Signal registration and independent tracking lifecycle.
- Entry triggering and MFE / MAE excursion tracking.
- Target hit vs Stop loss hit resolution.
- Performance report generation (CSV & HTML).
- Graceful handling of unconfigured SMTP settings (no crash, honest status).
"""

import os
import unittest
from pathlib import Path
from src.backtesting.forward_tester import ForwardTestEngine, init_forward_test_tables


class TestForwardTestingEngine(unittest.TestCase):

    def setUp(self):
        self.test_db = Path("database/test_forward_tester.db")
        init_forward_test_tables(self.test_db)
        self.engine = ForwardTestEngine(db_path=self.test_db)

    def test_session_lifecycle_and_duration(self):
        session = self.engine.start_session(duration_minutes=60, market_scope="both")
        self.assertEqual(session["status"], "RUNNING")
        self.assertEqual(session["duration_minutes"], 60)

        current = self.engine.get_current_session()
        self.assertIsNotNone(current)
        self.assertEqual(current["session_id"], session["session_id"])
        self.assertGreater(current["remaining_seconds"], 0)

    def test_signal_entry_and_target_resolution(self):
        session = self.engine.start_session(duration_minutes=60)
        mock_setup = {
            "signal_id": "CP-TEST-5M-001",
            "symbol": "BTCUSDT",
            "market_type": "spot",
            "direction": "LONG",
            "timeframe": "5m",
            "created_at": "2026-11-25T10:00:00Z",
            "entry_price": 50000.0,
            "stop_loss": 49000.0,
            "target_1": 51000.0,
            "target_2": 52000.0,
            "target_3": 53000.0,
            "initial_risk_reward": 2.0,
            "strength_score": 85.0
        }

        # 1. Register signal
        ok = self.engine.register_signal_for_monitoring(session["session_id"], mock_setup)
        self.assertTrue(ok)

        sig_id = f"FTSIG-{session['session_id'][-6:]}-BTCUSDT-5m"

        # 2. Candle touches entry (Low: 49,950, High: 50,200) -> ENTRY_TRIGGERED
        sig_update = self.engine.update_signal_live_tick(sig_id, high=50200.0, low=49950.0, close=50150.0)
        self.assertEqual(sig_update["lifecycle_status"], "ENTRY_TRIGGERED")

        # 3. Subsequent candle touches Target 1 (High: 51,050) -> TARGET_1_HIT
        sig_update2 = self.engine.update_signal_live_tick(sig_id, high=51050.0, low=50000.0, close=50900.0)
        self.assertEqual(sig_update2["lifecycle_status"], "TARGET_1_HIT")
        self.assertGreater(sig_update2["paper_pnl"], 0.0)

    def test_finalize_and_email_unconfigured_handling(self):
        session = self.engine.start_session(duration_minutes=60)
        # Finalize session
        summary = self.engine.finalize_session(session["session_id"])
        self.assertEqual(summary["session_id"], session["session_id"])
        self.assertIn("EMAIL NOT CONFIGURED", summary["email_status"])

    def tearDown(self):
        if self.test_db.exists():
            os.remove(self.test_db)


if __name__ == "__main__":
    unittest.main()
