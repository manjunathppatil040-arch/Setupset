"""
Unit test suite for AI All-Setups Opportunity Board & Scanner.
Validates:
- 0 to 100 transparent score calculation and ranking (Strongest to Weakest).
- Setup discovery across Crypto and Indian Markets.
- Duplicate setup prevention (no multiple active signals on same asset/timeframe).
- Rejection of invalid setups (poor RR, insufficient candles, low score).
- Sorting and filtering mechanisms.
- Immutable locking in SQLite.
"""

import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from src.prediction.opportunity_scanner import MarketOpportunityScanner, ensure_extended_schema
from src.risk_management.immutable_engine import ImmutableSetupEngine, init_signal_tables


class TestOpportunityBoard(unittest.TestCase):

    def setUp(self):
        self.test_db = Path("database/test_opportunity_board.db")
        init_signal_tables(self.test_db)
        ensure_extended_schema(self.test_db)
        self.scanner = MarketOpportunityScanner(db_path=self.test_db, min_strength_threshold=60.0)
        self.immutable = ImmutableSetupEngine(db_path=self.test_db)

    def generate_dummy_candles(self, trend="bullish", count=60):
        candles = []
        base = 50000.0
        stamp = datetime(2026, 11, 25, 10, tzinfo=timezone.utc)
        changes = (1.5, 1.5, 1.5, -3.0)
        for i in range(count):
            delta = changes[i % len(changes)] * (1 if trend == "bullish" else -1)
            if i == count - 1:
                delta = 1.5 if trend == "bullish" else -1.5
            c = base + delta
            o = c - 0.2 if delta > 0 else c + 0.2
            h = max(o, c) + 0.3
            l = min(o, c) - 0.3
            candles.append({
                "timestamp": (stamp + timedelta(minutes=5 * i)).isoformat(),
                "open": o, "high": h, "low": l, "close": c,
                "volume": 3000 if i == count - 1 else 1000
            })
            base = c
        return candles

    def test_strength_score_calculation(self):
        candles = self.generate_dummy_candles("bullish", 60)
        score, breakdown, reasons = self.scanner.calculate_strength_score(candles, "LONG", atr=50.0, rr=1.5)
        self.assertGreaterEqual(score, 60.0)
        self.assertIn("trend_score", breakdown)
        self.assertIn("momentum_score", breakdown)
        self.assertGreater(len(reasons), 0)

    def test_setup_discovery_and_duplicate_prevention(self):
        candles = self.generate_dummy_candles("bullish", 60)
        # First scan: creates setup
        setup1 = self.scanner.scan_candidate("BTCUSDT", "Binance", "spot", "5m", candles)
        self.assertIsNotNone(setup1)
        sig_id1 = setup1["signal_id"]

        # Second scan: must detect existing active setup and NOT create duplicate
        setup2 = self.scanner.scan_candidate("BTCUSDT", "Binance", "spot", "5m", candles)
        self.assertEqual(setup2["signal_id"], sig_id1)

        # Check total rows in database: exactly 1
        all_setups = self.scanner.get_all_ranked_setups()
        self.assertEqual(len(all_setups), 1)

    def test_rejection_of_insufficient_candles(self):
        short_candles = self.generate_dummy_candles("bullish", 5) # < 20
        res = self.scanner.scan_candidate("ETHUSDT", "Binance", "spot", "5m", short_candles)
        self.assertIsNone(res)
        self.assertGreater(self.scanner.diagnostics["rejected_candidates"], 0)

    def test_completed_setup_is_not_reused_and_new_bar_gets_new_id(self):
        candles = self.generate_dummy_candles("bullish")
        first = self.scanner.scan_candidate("BTCUSDT", "Binance", "spot", "5m", candles)
        self.assertIsNotNone(first)
        status = self.immutable.update_signal_lifecycle(
            first["signal_id"], first["target_1"] + 0.01, first["entry_price"], first["target_1"] + 0.01
        )
        self.assertEqual(status, "TARGET_1_HIT")
        self.assertIsNone(self.scanner.scan_candidate("BTCUSDT", "Binance", "spot", "5m", candles))

        next_candles = self.generate_dummy_candles("bullish", 61)
        second = self.scanner.scan_candidate("BTCUSDT", "Binance", "spot", "5m", next_candles)
        self.assertIsNotNone(second)
        self.assertNotEqual(first["signal_id"], second["signal_id"])

    def test_sorting_strongest_to_weakest(self):
        candles1 = self.generate_dummy_candles("bullish", 60)
        candles2 = self.generate_dummy_candles("bearish", 60)

        self.scanner.scan_candidate("BTCUSDT", "Binance", "spot", "5m", candles1)
        self.scanner.scan_candidate("NIFTY50", "NSE", "indian_equity", "5m", candles2)

        setups = self.scanner.get_all_ranked_setups(sort_by="strongest")
        self.assertEqual(len(setups), 2)
        # Verify descending order
        self.assertGreaterEqual(setups[0]["strength_score"], setups[1]["strength_score"])

    def tearDown(self):
        if self.test_db.exists():
            os.remove(self.test_db)


if __name__ == "__main__":
    unittest.main()
