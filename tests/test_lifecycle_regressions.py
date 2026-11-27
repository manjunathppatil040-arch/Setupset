import tempfile
import unittest
from pathlib import Path

from src.prediction.lifecycle_monitor import (
    SetupLifecycleMonitor,
    WAITING_FOR_ENTRY,
    ACTIVE,
    TARGET_1_HIT,
    TARGET_2_HIT,
    TARGET_3_HIT,
    STOP_LOSS_HIT,
    EXPIRED,
    INVALIDATED,
)


class TestLifecycleRegressions(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()) / "t.db"
        self.m = SetupLifecycleMonitor(db_path=self.tmp)

    def _base(self, **kw):
        d = {
            "symbol": "BTCUSDT", "exchange": "Binance", "market_type": "spot",
            "timeframe": "5m", "direction": "LONG", "strategy": "TEST",
            "entry_price": 100.0, "stop_loss": 95.0, "target_1": 110.0,
            "target_2": 115.0, "target_3": 120.0, "risk_reward": 2.0, "atr": 1.0,
            "quality_score": 80.0, "source_bar": "2026-01-01T00:00:00Z",
            "candle_close_time": "2026-01-01T00:00:00Z",
            "signal_generated_at": "2026-01-01T00:00:01Z",
            "status": WAITING_FOR_ENTRY,
        }
        d.update(kw)
        return d

    def test_long_sl_hit_marks_terminal_and_not_active(self):
        s = self.m.register(self._base())
        self.assertEqual(s["status"], WAITING_FOR_ENTRY)
        st = self.m.update(s["setup_id"], 101, 99, 100.5)  # entry
        self.assertEqual(st, ACTIVE)
        st = self.m.update(s["setup_id"], 99, 94.0, 94.5)  # SL
        self.assertEqual(st, STOP_LOSS_HIT)
        row = self.m.get_history(10)[0]
        self.assertEqual(row["status"], STOP_LOSS_HIT)
        self.assertEqual(row["exit_price"], 95.0)
        self.assertAlmostEqual(row["realized_pnl_pct"], -5.0, places=4)
        active_ids = {r["setup_id"] for r in self.m.get_active()}
        self.assertNotIn(s["setup_id"], active_ids)

    def test_short_sl_hit(self):
        s = self.m.register(self._base(symbol="ETHUSDT", direction="SHORT", stop_loss=105.0, target_1=90.0, target_2=85.0, target_3=80.0, source_bar="2026-01-01T00:05:00Z"))
        self.m.update(s["setup_id"], 101, 99, 100)
        st = self.m.update(s["setup_id"], 106, 100, 105.5)
        self.assertEqual(st, STOP_LOSS_HIT)
        row = [r for r in self.m.get_history(10) if r["setup_id"] == s["setup_id"]][0]
        self.assertEqual(row["exit_price"], 105.0)
        self.assertAlmostEqual(row["realized_pnl_pct"], -5.0, places=4)

    def test_tp_progression(self):
        s = self.m.register(self._base(source_bar="2026-01-01T00:10:00Z"))
        self.m.update(s["setup_id"], 101, 99, 100)  # entry
        st = self.m.update(s["setup_id"], 111, 100, 110.5)
        self.assertEqual(st, TARGET_1_HIT)
        st = self.m.update(s["setup_id"], 116, 110, 115.5)
        self.assertEqual(st, TARGET_2_HIT)
        st = self.m.update(s["setup_id"], 121, 115, 120.5)
        self.assertEqual(st, TARGET_3_HIT)
        row = [r for r in self.m.get_history(10) if r["setup_id"] == s["setup_id"]][0]
        self.assertEqual(row["status"], TARGET_3_HIT)
        self.assertEqual(row["exit_price"], 120.0)
        self.assertAlmostEqual(row["realized_pnl_pct"], 20.0, places=4)

    def test_duplicate_prevention_and_different_strategy(self):
        s1 = self.m.register(self._base(source_bar="2026-01-01T00:20:00Z"))
        dup = self.m.register(self._base(source_bar="2026-01-01T00:20:00Z"))
        self.assertIsNotNone(s1)
        self.assertIsNone(dup)
        diff = self.m.register(self._base(strategy="OTHER", source_bar="2026-01-01T00:20:00Z"))
        self.assertIsNotNone(diff)

    def test_new_setup_after_completed(self):
        s1 = self.m.register(self._base(source_bar="2026-01-01T00:30:00Z"))
        self.m.update(s1["setup_id"], 101, 99, 100)
        self.m.update(s1["setup_id"], 99, 94, 94.5)
        s2 = self.m.register(self._base(source_bar="2026-01-01T00:35:00Z"))
        self.assertIsNotNone(s2)


if __name__ == "__main__":
    unittest.main()
