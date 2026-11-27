"""Regression tests for data-integrity, feed-health and lifecycle bugs."""

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.market_data.feed_health import (
    LIVE, DELAYED, STALE, DISCONNECTED, ERROR, MARKET_CLOSED,
    normalize_feed, candle_close_time,
)
from src.prediction.lifecycle_monitor import (
    SetupLifecycleMonitor, ACTIVE, STOP_LOSS_HIT, EXPIRED, WAITING_FOR_ENTRY,
)


def _payload(status, age_seconds=0, market="crypto"):
    src = datetime.now(timezone.utc) - timedelta(seconds=age_seconds)
    key = "source_timestamp_utc" if market == "indian" else "exchange_timestamp_utc"
    return {
        "symbol": "NIFTY50" if market == "indian" else "BTCUSDT",
        "status": status,
        "data_status": status,
        "connection_status": "CONNECTED",
        "provider": "Yahoo Finance public chart" if market == "indian" else "Binance Spot REST",
        key: src.isoformat(),
        "candles": [{"open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10}],
        "last_price": 1.5,
    }


class TestFeedHealth(unittest.TestCase):
    def test_live_delayed_stale_and_disconnected(self):
        self.assertEqual(normalize_feed(_payload("LIVE"), "crypto")["state"], LIVE)
        self.assertEqual(normalize_feed(_payload("DELAYED"), "crypto")["state"], DELAYED)
        self.assertEqual(normalize_feed(_payload("LIVE DATA DISCONNECTED"), "crypto")["state"], DISCONNECTED)
        self.assertEqual(normalize_feed(_payload("ERROR"), "crypto")["state"], ERROR)

    def test_old_exchange_timestamp_overrides_live_claim(self):
        h = normalize_feed(_payload("LIVE", age_seconds=3600), "crypto")
        self.assertEqual(h["state"], STALE)
        self.assertGreaterEqual(h["data_age_seconds"], 3599)

    def test_indian_closed_vs_crypto_never_closed(self):
        closed = _payload("MARKET CLOSED / STALE DATA", market="indian")
        self.assertEqual(normalize_feed(closed, "indian")["state"], MARKET_CLOSED)
        self.assertNotEqual(normalize_feed(closed, "crypto")["state"], MARKET_CLOSED)
        self.assertEqual(normalize_feed(closed, "crypto")["state"], STALE)

    def test_indian_public_feed_never_marked_live(self):
        self.assertEqual(normalize_feed(_payload("LIVE"), "indian")["state"], DELAYED)

    def test_candle_close_time_is_not_open_time(self):
        candle = {
            "timestamp": "2026-01-01T00:00:00+00:00",
            "open_time_ms": 1767225600000,
            "close_time_ms": 1767225899999,
        }
        close = candle_close_time(candle)
        self.assertIsNotNone(close)
        self.assertNotEqual(close, candle["timestamp"])
        self.assertTrue(close.startswith("2026-01-01T00:04:59"))

    def test_empty_payload_is_disconnected(self):
        self.assertEqual(normalize_feed({}, "crypto")["state"], DISCONNECTED)


class TestLifecycleFreshness(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()) / "t.db"
        self.m = SetupLifecycleMonitor(db_path=self.tmp)

    def _setup(self):
        return self.m.register({
            "symbol": "BTCUSDT", "exchange": "Binance", "market_type": "spot",
            "timeframe": "5m", "direction": "LONG", "strategy": "TEST",
            "entry_price": 100.0, "stop_loss": 95.0,
            "target_1": 110.0, "target_2": 115.0, "target_3": 120.0,
            "risk_reward": 2.0, "atr": 1.0, "quality_score": 80.0,
            "source_bar": "2026-01-01T00:00:00+00:00",
            "candle_close_time": "2026-01-01T00:04:59+00:00",
            "signal_generated_at": "2026-01-01T00:05:00+00:00",
            "status": WAITING_FOR_ENTRY,
        })

    def test_stale_quote_cannot_trigger_stop_loss(self):
        s = self._setup()
        self.m.update(s["setup_id"], 101, 99, 100.5, freshness=LIVE)
        # Stale candle that crosses SL must NOT close the trade
        st = self.m.update(s["setup_id"], 99, 94, 94.5, freshness=STALE)
        self.assertIsNone(st)
        row = [r for r in self.m.get_history(10) if r["setup_id"] == s["setup_id"]][0]
        self.assertEqual(row["status"], ACTIVE)
        self.assertEqual(row["data_freshness"], "STALE")
        # Fresh candle with same crossing price now closes it
        st = self.m.update(s["setup_id"], 99, 94, 94.5, freshness=LIVE)
        self.assertEqual(st, STOP_LOSS_HIT)

    def test_disconnected_quote_cannot_trigger(self):
        s = self._setup()
        self.m.update(s["setup_id"], 101, 99, 100.5, freshness=LIVE)
        st = self.m.update(s["setup_id"], 99, 94, 94.5, freshness=DISCONNECTED)
        self.assertIsNone(st)

    def test_exchange_timestamp_is_preserved(self):
        s = self._setup()
        stamp = "2026-01-01T00:04:59+00:00"
        self.m.update(s["setup_id"], 101, 99, 100.5, freshness=LIVE, source_timestamp=stamp)
        row = [r for r in self.m.get_history(10) if r["setup_id"] == s["setup_id"]][0]
        self.assertEqual(row["last_market_update_at"], stamp)

    def test_expiry_records_exit_and_pnl(self):
        s = self._setup()
        past = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
        import sqlite3
        conn = sqlite3.connect(str(self.tmp))
        conn.execute("UPDATE strategy_setups SET expires_at=?, last_market_price=95.0 WHERE setup_id=?", (past, s["setup_id"]))
        conn.commit(); conn.close()
        self.assertEqual(self.m.sweep_expired(), 1)
        row = [r for r in self.m.get_history(10) if r["setup_id"] == s["setup_id"]][0]
        self.assertEqual(row["status"], EXPIRED)
        self.assertEqual(row["exit_price"], 95.0)
        self.assertAlmostEqual(row["realized_pnl_pct"], -5.0, places=4)


class TestPairDiscovery(unittest.TestCase):
    def test_discover_pairs_sets_cache_without_unbound_local(self):
        """Regression: _cached_at was assigned without `global`, crashing discovery."""
        import src.data_collection.exchange_pairs as ep
        from unittest.mock import patch

        def fake_request(adapter, endpoint, market="spot"):
            if endpoint.endswith("exchangeInfo"):
                return {"symbols": [{
                    "symbol": "BTCUSDT", "baseAsset": "BTC", "quoteAsset": "USDT",
                    "status": "TRADING", "isSpotTradingAllowed": True,
                    "filters": [{"filterType": "LOT_SIZE", "minQty": "0.001"}],
                }]}
            if endpoint.endswith("24hr"):
                return [{"symbol": "BTCUSDT", "quoteVolume": "50000000",
                         "lastPrice": "60000", "priceChangePercent": "1.5"}]
            if endpoint.endswith("bookTicker"):
                return [{"symbol": "BTCUSDT", "bidPrice": "60000", "askPrice": "60001"}]
            return {}

        tmp = Path(tempfile.mkdtemp())
        with patch.object(ep, "_rate_limited", side_effect=fake_request), \
             patch.object(ep, "CACHE_PATH", tmp / "cache.json"):
            ep._cached_pairs.clear()
            ep._cached_at = 0.0
            result = ep.discover_pairs("spot", adapter=object())
        self.assertEqual(result["source"], "live")
        self.assertTrue(any(e["symbol"] == "BTCUSDT" for e in result["eligible"]))
        self.assertGreater(ep._cached_at, 0)


if __name__ == "__main__":
    unittest.main()
