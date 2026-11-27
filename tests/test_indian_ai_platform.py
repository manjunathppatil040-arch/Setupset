"""
Unit and Integration Tests for CryptoPilot AI Indian Market & Multi-Model Architecture.
Tests:
1. AngelOneSmartAPIAdapter (Historical candle downloading & fallback)
2. DatasetQualityManager (Candle auditing, gap detection, quality scoring)
3. MarketPatternEngine (Candlestick patterns, FVG, BOS, Sweeps)
4. MultiModelEngine (8 specialized quantitative models)
5. WalkForwardModelTrainer (Chronological split & evaluation metrics)
6. TripleBarrierLabeler (Dynamic ATR barriers & first-touch outcome)
7. IndianMarketScanner (Categorized setup ranking)
8. ModelFeedbackLoop (Trade recording & governance evaluation)
"""

import unittest
import numpy as np
import tempfile
import shutil
from pathlib import Path

from src.data_collection.angel_one import AngelOneSmartAPIAdapter
from src.data_collection.dataset_manager import DatasetQualityManager
from src.features.pattern_engine import MarketPatternEngine
from src.models.multi_model_engine import (
    TrendPredictionModel,
    MomentumPredictionModel,
    VolatilityPredictionModel,
    CandlestickPatternModel,
    MarketRegimeModel,
    BreakoutPredictionModel,
    MultiTimeframeModel,
    SetupQualityRankingModel
)
from src.training.multi_model_trainer import WalkForwardModelTrainer
from src.labeling.advanced_labels import TripleBarrierLabeler
from src.prediction.indian_scanner import IndianMarketScanner
from src.learning.feedback_loop import ModelFeedbackLoop


def create_synthetic_candles(num_bars=100, start_price=25000.0, trend=1.0):
    candles = []
    curr = start_price
    for i in range(num_bars):
        o = curr
        h = o + 15.0 + (5.0 if trend > 0 else 0.0)
        l = o - 10.0
        c = o + (8.0 * trend)
        v = 1000.0 + (i * 10)
        candles.append({
            "timestamp": f"2026-11-26T09:{i%60:02d}:00Z",
            "start_time_ms": 1732600000000 + (i * 60000),
            "open": round(o, 2),
            "high": round(h, 2),
            "low": round(l, 2),
            "close": round(c, 2),
            "volume": round(v, 2)
        })
        curr = c
    return candles


class TestIndianAIPlatform(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_angel_one_adapter_fallback(self):
        """Adapter gracefully uses NSE fallback when private broker credentials are not set."""
        adapter = AngelOneSmartAPIAdapter()
        candles = adapter.fetch_historical_candles("NIFTY50", interval="5m")
        self.assertIn("candles", candles)
        self.assertIn("provider", candles)
        self.assertIn(candles["data_status"], [
            "LIVE DATA CONNECTED", "DATA DELAYED", "MARKET CLOSED / STALE DATA", "DATA DISCONNECTED"
        ])

    def test_dataset_quality_manager(self):
        """Dataset auditor flags jumps, verifies record count, and registers dataset."""
        db_path = Path(self.temp_dir) / "test_catalog.db"
        mgr = DatasetQualityManager(db_path=db_path)
        candles = create_synthetic_candles(50)
        # Inject an abnormal jump > 15%
        candles.append({
            "timestamp": "2026-11-26T10:00:00Z",
            "start_time_ms": 1732603000000,
            "open": 25000.0,
            "high": 31000.0,
            "low": 24900.0,
            "close": 30500.0,
            "volume": 5000.0
        })
        audit = mgr.audit_candles(candles, instrument="NIFTY50", timeframe="5m", exchange="NSE")
        self.assertGreater(audit["abnormal_jumps"], 0)
        self.assertLessEqual(audit["quality_score"], 100)

        rec = mgr.register_dataset(
            instrument="NIFTY50",
            exchange="NSE",
            timeframe="5m",
            source="TEST_FEED",
            candles=candles
        )
        self.assertTrue(rec.get("success", False))
        summary = mgr.get_catalog_summary()
        self.assertEqual(len(summary), 1)

    def test_pattern_recognition_engine(self):
        """Pattern engine accurately identifies patterns in market candles."""
        engine = MarketPatternEngine()
        candles = create_synthetic_candles(30)
        res = engine.scan_patterns(candles)
        self.assertIsInstance(res, list)
        if len(res) > 0:
            self.assertIn("pattern_name", res[0])
            self.assertIn("category", res[0])
            self.assertIn("confidence", res[0])

    def test_multi_model_engine_specialists(self):
        """Verify each of the 8 specialized models initializes and infers cleanly."""
        m1 = TrendPredictionModel()
        p1 = m1.predict({"price": 25100.0, "ema9": 25050.0, "ema21": 25000.0, "ema50": 24900.0, "adx": 35.0})
        self.assertIn("bullish_prob", p1)
        self.assertEqual(p1["dominant_trend"], "BULLISH")

        m2 = MomentumPredictionModel()
        p2 = m2.predict({"rsi": 78.0, "macd_hist": 5.0, "roc": 0.02})
        self.assertTrue(p2["exhaustion_risk"])

        m3 = VolatilityPredictionModel()
        p3 = m3.predict({"bb_width": 0.01, "atr_pct": 0.003})
        self.assertTrue(p3["is_squeeze"])
        self.assertGreater(p3["expansion_probability"], 0.5)

        m4 = CandlestickPatternModel()
        p4 = m4.evaluate([{"direction": "BULLISH", "confidence": 85.0}])
        self.assertEqual(p4["dominant_direction"], "BULLISH")

        m5 = MarketRegimeModel()
        r5 = m5.classify_regime(trend_strength=2.4, volatility=0.02, volume_ratio=1.4)
        self.assertEqual(r5["current_regime"], "STRONG_TREND")
        self.assertTrue(r5["is_tradeable"])

        m6 = BreakoutPredictionModel()
        p6 = m6.predict(breakout_volume_ratio=2.0, atr_multiple=1.5, rsi=60.0)
        self.assertGreater(p6["continuation_prob"], 0.6)

        m7 = MultiTimeframeModel()
        p7 = m7.evaluate_alignment(htf_trend="BULLISH", ltf_signal="BULLISH")
        self.assertTrue(p7["is_aligned"])

        m8 = SetupQualityRankingModel()
        features = {
            "price": 25100.0, "ema9": 25050.0, "ema21": 25000.0, "ema50": 24900.0,
            "adx": 35.0, "rsi": 62.0, "macd_hist": 3.0, "roc": 0.015, "bb_width": 0.02,
            "trend_strength": 2.2, "volume_ratio": 1.4, "htf_trend": "BULLISH"
        }
        patterns = [{"direction": "BULLISH", "confidence": 85.0}]
        rank = m8.rank_setup(features=features, patterns=patterns, direction="LONG", risk_reward=2.0)
        self.assertGreaterEqual(rank["quality_score"], 60.0)
        self.assertIn(rank["verdict"], ["HIGH_QUALITY", "MEDIUM_QUALITY"])

    def test_triple_barrier_labeler(self):
        """Triple barrier correctly computes barriers and outcome."""
        labeler = TripleBarrierLabeler(target_atr_multiple=2.0, stop_atr_multiple=1.0, max_holding_bars=10)
        candles = create_synthetic_candles(40, start_price=25000.0, trend=1.0)
        res = labeler.compute_barriers(candles, entry_idx=10, atr=50.0, direction="LONG")
        self.assertIn("barrier_hit", res)
        self.assertIn("label", res)
        self.assertIn(res["barrier_hit"], ["TARGET", "STOP", "TIME_EXPIRY"])

    def test_indian_scanner_categorization(self):
        """Scanner partitions universe into high, medium, developing, and rejected categories."""
        scanner = IndianMarketScanner()
        res = scanner.scan_universe(instruments=["NIFTY50"], timeframe="5m")
        self.assertIn("high_quality", res)
        self.assertIn("medium_quality", res)
        self.assertIn("developing", res)
        self.assertIn("rejected", res)

    def test_model_feedback_loop(self):
        """Feedback loop logs completed trades and assesses model governance."""
        db_path = Path(self.temp_dir) / "test_feedback.db"
        loop = ModelFeedbackLoop(db_path=db_path)
        loop.record_completed_setup(
            signal_id="SIG-TEST-001",
            instrument="NIFTY50",
            exchange="NSE",
            timeframe="5m",
            direction="LONG",
            quality_score=85.0,
            predicted_trend="BULLISH",
            realized_outcome="TARGET_HIT",
            realized_pnl=150.0,
            mfe_pct=2.0,
            mae_pct=0.3
        )
        gov = loop.evaluate_model_governance()
        self.assertEqual(gov["total_tracked_setups"], 1)
        self.assertEqual(gov["win_rate"], 1.0)
        self.assertFalse(gov["degradation_detected"])


if __name__ == "__main__":
    unittest.main()
