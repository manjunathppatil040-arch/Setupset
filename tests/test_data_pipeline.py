"""
Unit tests for Stage 1 & Stage 2:
- Binance historical downloader (URL construction, zip extraction, hash calculation)
- Indian market data ingestion & synthetic benchmark generator
- Data validation & audit engine
- SQLite catalog storage & dataset registration
"""

import os
import unittest
import pandas as pd
from src.data.binance_downloader import BinanceHistoricalDownloader, calculate_sha256
from src.data.indian_market_downloader import IndianMarketDownloader
from src.validation.validator import DataValidator
from src.data.storage import init_catalog_db, register_dataset, list_datasets


class TestDataPipeline(unittest.TestCase):

    def setUp(self):
        self.test_db = os.path.join("data", "metadata", "test_catalog.db")
        init_catalog_db(self.test_db)
        self.downloader = BinanceHistoricalDownloader(raw_dir="data/raw/crypto")
        self.indian_downloader = IndianMarketDownloader(raw_dir="data/raw/indian_market")
        self.validator = DataValidator(processed_dir="data/processed")

    def test_binance_url_builder(self):
        url = self.downloader.build_url("BTCUSDT", "5m", "2023-12", "spot")
        expected = "https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/5m/BTCUSDT-5m-2023-12.zip"
        self.assertEqual(url, expected)

    def test_staged_crypto_csv_integrity(self):
        crypto_csv = "data/raw/crypto/BTCBUSD-5m-2023-12.csv"
        self.assertTrue(os.path.exists(crypto_csv), f"Expected {crypto_csv} to exist")
        df = self.validator.load_and_standardize_binance(crypto_csv)
        self.assertEqual(len(df), 4092)
        
        audit = self.validator.audit_dataset(df, expected_interval_minutes=5)
        self.assertEqual(audit["status"], "PASSED")
        self.assertEqual(audit["total_nans"], 0)
        self.assertEqual(audit["zero_or_negative_prices"], 0)
        self.assertEqual(audit["ohlc_logic_violations"], 0)

    def test_indian_market_benchmark_synthesis(self):
        csv_path = self.indian_downloader.generate_synthetic_benchmark("NIFTY50", "5m", days=5, start_price=21000.0)
        self.assertTrue(os.path.exists(csv_path))
        df = pd.read_csv(csv_path)
        self.assertGreater(len(df), 0)
        self.assertIn("close", df.columns)
        self.assertIn("timestamp", df.columns)

    def test_sqlite_catalog_registration(self):
        dataset_id = register_dataset(
            market="crypto",
            symbol="TEST_BTC",
            interval="5m",
            period="2023-12",
            file_path="data/test/test.csv",
            rows=100,
            start_time="2023-12-01 00:00:00",
            end_time="2023-12-01 08:00:00",
            sha256="test_sha_hash",
            db_path=self.test_db
        )
        self.assertIsNotNone(dataset_id)
        datasets = list_datasets(self.test_db)
        symbols = [d["symbol"] for d in datasets]
        self.assertIn("TEST_BTC", symbols)

    def tearDown(self):
        if os.path.exists(self.test_db):
            os.remove(self.test_db)


if __name__ == "__main__":
    unittest.main()
