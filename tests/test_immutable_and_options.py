"""
Unit test suite for:
1. Immutable Trade Setup Engine (locked values, zero live fluctuation, append-only lifecycle).
2. Indian Options Research & Greeks Engine (Black-Scholes Delta, Gamma, Vega, Theta, PCR).
3. Contract specification adherence (lot sizes, tick sizes).
"""

import os
import unittest
from pathlib import Path
from src.risk_management.immutable_engine import ImmutableSetupEngine, init_signal_tables
from src.derivatives.indian_options import IndianOptionsResearch, NSE_CONTRACT_SPECS


class TestImmutableEngineAndIndianFO(unittest.TestCase):

    def setUp(self):
        self.test_db = Path("database/test_immutable.db")
        init_signal_tables(self.test_db)
        self.engine = ImmutableSetupEngine(db_path=self.test_db)
        self.options = IndianOptionsResearch()

    def test_immutable_trade_setup_locking(self):
        # 1. Create a setup at 10:15
        setup1 = self.engine.create_and_lock_setup(
            symbol="BTCUSDT",
            exchange="Binance",
            market_type="spot",
            direction="LONG",
            timeframe="5m",
            market_price=59383.66,
            atr=100.0,
            tick_size=0.01
        )
        self.assertIsNotNone(setup1)
        sig_id = setup1["signal_id"]
        original_entry = setup1["entry_price"]
        original_sl = setup1["stop_loss"]
        original_tp1 = setup1["target_1"]

        # 2. Live market price changes to 60,100 (5m later)
        # Attempting to fetch the active setup must return identical locked numbers
        active = self.engine.get_active_setup("BTCUSDT", "5m")
        self.assertEqual(active["entry_price"], original_entry)
        self.assertEqual(active["stop_loss"], original_sl)
        self.assertEqual(active["target_1"], original_tp1)
        self.assertEqual(active["atr_at_creation"], 100.0)

        # 3. Simulate new candle touching Target 1 (High: 59,600, Low: 59,300)
        new_status = self.engine.update_signal_lifecycle(sig_id, current_high=59600.0, current_low=59300.0, current_price=59590.0)
        self.assertEqual(new_status, "TARGET_1_HIT")

        # 4. Check setup record in DB: entry, sl, and tp are still strictly unchanged!
        conn = self.engine.db_path
        import sqlite3
        c = sqlite3.connect(str(conn))
        cur = c.cursor()
        cur.execute("SELECT entry_price, stop_loss, target_1, status FROM trade_setups WHERE signal_id = ?", (sig_id,))
        row = cur.fetchone()
        c.close()

        self.assertEqual(row[0], original_entry)
        self.assertEqual(row[1], original_sl)
        self.assertEqual(row[2], original_tp1)
        self.assertEqual(row[3], "TARGET_1_HIT")

    def test_indian_options_greeks(self):
        # NIFTY spot = 25000, strike = 25000 (ATM), 7 days to expiry, IV = 13% (0.13)
        greeks_ce = self.options.calculate_greeks(spot=25000, strike=25000, days_to_expiry=7, iv=0.13, option_type="CE")
        self.assertAlmostEqual(greeks_ce["delta"], 0.52, places=1) # ATM Call delta ~0.50-0.55
        self.assertGreater(greeks_ce["gamma"], 0.0)
        self.assertGreater(greeks_ce["vega"], 0.0)
        self.assertLess(greeks_ce["theta"], 0.0) # Time decay is negative

        # Put delta must be negative (~ -0.45 to -0.50)
        greeks_pe = self.options.calculate_greeks(spot=25000, strike=25000, days_to_expiry=7, iv=0.13, option_type="PE")
        self.assertLess(greeks_pe["delta"], 0.0)

    def test_nse_contract_specs(self):
        self.assertIn("NIFTY", NSE_CONTRACT_SPECS)
        self.assertEqual(NSE_CONTRACT_SPECS["NIFTY"]["lot_size"], 25)
        self.assertEqual(NSE_CONTRACT_SPECS["NIFTY"]["tick_size"], 0.05)
        self.assertEqual(NSE_CONTRACT_SPECS["BANKNIFTY"]["lot_size"], 15)

    def tearDown(self):
        if self.test_db.exists():
            os.remove(self.test_db)


if __name__ == "__main__":
    unittest.main()
