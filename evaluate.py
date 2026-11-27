"""
Model Evaluation and Backtesting CLI for CryptoPilot AI.
Loads saved model and evaluates performance on unseen test data.
"""

import argparse
import pickle
from pathlib import Path
import pandas as pd
from src.labeling.triple_barrier import TripleBarrierLabeler
from src.training.trainer import ModelTrainer
from src.backtesting.backtester import BacktestEngine


def main():
    parser = argparse.ArgumentParser(description="CryptoPilot AI Backtesting and Evaluation")
    parser.add_argument("--features", type=str, default="data/features/BTCBUSD-5m-2023-12-features.csv", help="Features CSV")
    parser.add_argument("--model", type=str, default="models/saved_models/cryptopilot_rf_model.pkl", help="Model path")

    args = parser.parse_args()
    model_path = Path(args.model)
    feat_path = Path(args.features)

    if not model_path.exists() or not feat_path.exists():
        print("Missing model or features. Run prepare_data.py and train.py first.")
        return

    df = pd.read_csv(feat_path)
    labeler = TripleBarrierLabeler()
    labeled_df = labeler.generate_labels(df)

    with open(model_path, "rb") as f:
        model = pickle.load(f)

    trainer = ModelTrainer()
    # Evaluate on last 15% out-of-sample data
    test_samples = int(len(labeled_df) * 0.15)
    test_slice = labeled_df.iloc[-test_samples:].reset_index(drop=True)
    X_test, _, _ = trainer.prepare_matrices(test_slice)
    signals = model.predict(X_test.values)

    engine = BacktestEngine()
    metrics = engine.run_backtest(test_slice, signals)

    print("=== Backtest Performance Report ===")
    print(f"Net Return:       {metrics['return_pct']:+.2f}%")
    print(f"Total Trades:     {metrics['total_trades']}")
    print(f"Win Rate:         {metrics['win_rate']:.1f}%")
    print(f"Profit Factor:    {metrics['profit_factor']:.2f}")
    print(f"Max Drawdown:     {metrics['max_drawdown_pct']:.2f}%")


if __name__ == "__main__":
    main()
