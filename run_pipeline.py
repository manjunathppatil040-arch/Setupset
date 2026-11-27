"""
Master Pipeline Script for CryptoPilot AI.
Automates:
1. Manifest and Dataset Audit
2. Data Processing & Cleaning
3. 40+ Alpha Feature Engineering
4. Triple-Barrier Event Labeling
5. Walk-Forward ML Model Training
6. Realistic Out-of-Sample Backtesting & Execution Simulation
7. Quantitative Reporting
"""

import sys
import json
import pickle
from pathlib import Path
import pandas as pd
import numpy as np

from src.data_processing.processor import HistoricalDataProcessor
from src.feature_engineering.features import FeatureEngineer
from src.labeling.triple_barrier import TripleBarrierLabeler
from src.training.trainer import ModelTrainer
from src.backtesting.backtester import BacktestEngine


def run_full_pipeline():
    print("=" * 60)
    print("       CRYPTOPILOT AI - QUANTITATIVE RESEARCH PIPELINE       ")
    print("=" * 60)

    # 1. Inspect existing datasets
    staged_crypto = Path("data/raw/crypto/BTCBUSD-5m-2023-12.csv")
    if not staged_crypto.exists():
        print(f"Error: Raw dataset not found at {staged_crypto}")
        return

    print(f"\n[Step 1/6] Loading & Validating Raw Market Data ({staged_crypto.name})...")
    processor = HistoricalDataProcessor()
    raw_df = processor.load_raw_csv(str(staged_crypto))
    clean_csv, audit = processor.process_and_save(raw_df, "BTCBUSD", "5m", "2023-12")
    print(f"  Processed {audit['total_rows']} candles from {audit['start_time']} to {audit['end_time']}.")
    print(f"  Validation Status: {audit['status']} (Zero-prices: {audit['zero_or_negative_count']}, OHLC violations: {audit['ohlc_violations']})")

    # 2. Feature Engineering
    print("\n[Step 2/6] Calculating 40+ Quantitative Technical Indicators...")
    feature_eng = FeatureEngineer()
    clean_df = pd.read_csv(clean_csv)
    featured_df = feature_eng.build_features(clean_df)
    features_csv = Path("data/features/BTCBUSD-5m-2023-12-features.csv")
    featured_df.to_csv(features_csv, index=False)
    print(f"  Generated features across {len(featured_df)} valid bars. Saved to: {features_csv}")

    # 3. Triple-Barrier Event Labeling
    print("\n[Step 3/6] Generating Realistic Triple-Barrier Labels...")
    labeler = TripleBarrierLabeler(pt_multiplier=2.0, sl_multiplier=1.5, max_horizon_bars=24)
    labeled_df = labeler.generate_labels(featured_df)
    long_count = int((labeled_df["target_label"] == 1).sum())
    short_count = int((labeled_df["target_label"] == -1).sum())
    neutral_count = int((labeled_df["target_label"] == 0).sum())
    print(f"  Barrier Distribution: LONG: {long_count} | SHORT: {short_count} | NO TRADE: {neutral_count}")

    # 4. Machine Learning Model Training (Walk-Forward Split)
    print("\n[Step 4/6] Executing Chronological Model Training (Walk-Forward Validation)...")
    trainer = ModelTrainer()
    train_results = trainer.train_chronological(labeled_df, model_type="rf", train_ratio=0.70, val_ratio=0.15)
    print(f"  Train: {train_results['train_samples']} | Val: {train_results['val_samples']} | Test (Out-of-sample): {train_results['test_samples']}")
    print(f"  Test Accuracy:  {train_results['test_accuracy'] * 100:.2f}%")
    print(f"  Test Precision: {train_results['test_precision'] * 100:.2f}%")
    print(f"  Test F1-Score:  {train_results['test_f1'] * 100:.2f}%")
    print("  Top Predictive Alpha Features:")
    for feat, imp in train_results["top_features"][:5]:
        print(f"    - {feat:15s}: {imp:.4f}")

    # 5. Realistic Backtesting on Unseen Future Data
    print("\n[Step 5/6] Backtesting AI Setup Predictions with Fees & Slippage...")
    test_slice = labeled_df.iloc[-train_results['test_samples']:].reset_index(drop=True)
    
    with open(train_results["saved_model_path"], "rb") as f:
        model = pickle.load(f)
    X_test, _, _ = trainer.prepare_matrices(test_slice)
    signals = model.predict(X_test.values)

    engine = BacktestEngine(initial_capital=10000.0, fee_rate=0.0004, slippage=0.0001, max_risk_pct=0.015)
    bt_results = engine.run_backtest(test_slice, signals)

    print(f"  Initial Capital:  ${bt_results['initial_capital']:,.2f}")
    print(f"  Final Capital:    ${bt_results['final_capital']:,.2f}")
    print(f"  Net Return:       {bt_results['return_pct']:+.2f}%")
    print(f"  Total Trades:     {bt_results['total_trades']}")
    print(f"  Win Rate:         {bt_results['win_rate']:.1f}%")
    print(f"  Profit Factor:    {bt_results['profit_factor']:.2f}")
    print(f"  Max Drawdown:     {bt_results['max_drawdown_pct']:.2f}%")

    # 6. Save Pipeline Report
    print("\n[Step 6/6] Generating Master Pipeline Report...")
    report_path = Path("reports/pipeline_execution_report.json")
    summary = {
        "dataset": "BTCBUSD-5m-2023-12",
        "data_audit": audit,
        "training_metrics": train_results,
        "backtest_metrics": bt_results
    }
    with open(report_path, "w") as f:
        json.dump(summary, f, indent=2)
    print(f"  Execution report saved to: {report_path}")
    print("\n" + "=" * 60)
    print("                 PIPELINE RUN COMPLETED                     ")
    print("=" * 60)


if __name__ == "__main__":
    run_full_pipeline()
