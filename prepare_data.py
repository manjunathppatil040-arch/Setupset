"""
Data Preparation CLI for CryptoPilot AI.
Processes raw market data, audits quality, calculates features, and writes canonical files.
"""

import argparse
from pathlib import Path
import pandas as pd
from src.data_processing.processor import HistoricalDataProcessor
from src.feature_engineering.features import FeatureEngineer


def main():
    parser = argparse.ArgumentParser(description="CryptoPilot AI Data Preparation")
    parser.add_argument("--input", type=str, default="data/raw/crypto/BTCBUSD-5m-2023-12.csv", help="Path to raw CSV file")
    parser.add_argument("--symbol", type=str, default="BTCBUSD", help="Symbol")
    parser.add_argument("--interval", type=str, default="5m", help="Interval")
    parser.add_argument("--period", type=str, default="2023-12", help="Period")

    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"File not found: {input_path}")
        return

    print(f"Processing and validating: {input_path}...")
    processor = HistoricalDataProcessor()
    raw_df = processor.load_raw_csv(str(input_path))
    clean_csv, audit = processor.process_and_save(raw_df, args.symbol, args.interval, args.period)
    print(f"Validation {audit['status']}: {audit['total_rows']} rows. Saved to: {clean_csv}")

    print("Engineering 40+ Alpha Features...")
    clean_df = pd.read_csv(clean_csv)
    engineer = FeatureEngineer()
    featured_df = engineer.build_features(clean_df)
    feat_out = Path("data/features") / f"{args.symbol}-{args.interval}-{args.period}-features.csv"
    featured_df.to_csv(feat_out, index=False)
    print(f"Features saved successfully to: {feat_out}")


if __name__ == "__main__":
    main()
