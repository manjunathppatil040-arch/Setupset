"""
Unit tests for Binance WebSocket engine, indicators, and real-time streaming pipeline.
"""

import unittest
from src.data_collection.live_websocket import (
    calculate_ema,
    calculate_rsi,
    calculate_macd,
    calculate_atr,
    BinanceWebSocketEngine
)


class TestLiveWebSocketEngine(unittest.TestCase):
    def test_indicator_calculations(self):
        # 30 simulated prices with trend
        prices = [100.0 + i * 0.5 + (1.0 if i % 2 == 0 else -1.0) for i in range(40)]
        
        # EMA
        ema9 = calculate_ema(prices, 9)
        self.assertIsNotNone(ema9)
        self.assertGreater(ema9, 90.0)

        # RSI
        rsi = calculate_rsi(prices, 14)
        self.assertIsNotNone(rsi)
        self.assertTrue(0 <= rsi <= 100)

        # MACD
        macd = calculate_macd(prices)
        self.assertIn("macd", macd)
        self.assertIn("signal", macd)
        self.assertIn("hist", macd)

        # ATR
        candles = []
        for i in range(25):
            base = 100 + i
            candles.append({
                "open": base,
                "high": base + 2.0,
                "low": base - 1.0,
                "close": base + 1.0,
                "volume": 100
            })
        atr = calculate_atr(candles, 14)
        self.assertIsNotNone(atr)
        self.assertGreater(atr, 0.0)

    def test_engine_snapshot_and_seeding(self):
        engine = BinanceWebSocketEngine(symbols=["BTCUSDT"], intervals=["5m"])
        
        sample_candles = [
            {"start_time_ms": 1000 + i * 300000, "open": 60000, "high": 60100, "low": 59900, "close": 60050, "volume": 10}
            for i in range(30)
        ]
        engine.seed_candles("BTCUSDT", "5m", sample_candles)
        
        snap = engine.get_snapshot("BTCUSDT", "5m")
        self.assertEqual(snap["symbol"], "BTCUSDT")
        self.assertEqual(snap["interval"], "5m")
        self.assertGreaterEqual(snap["candles_count"], 20)
        self.assertIn("indicators", snap)


if __name__ == "__main__":
    unittest.main()
