"""
Model Training CLI for CryptoPilot AI.
Loads engineered features, generates triple-barrier labels, and trains walk-forward model.
"""

import argparse
from pathlib import Path
import pandas as pd
from src.labeling.triple_barrier import TripleBarrierLabeler
from src.training.trainer import ModelTrainer


def main():
    parser = argparse.ArgumentParser(description="CryptoPilot AI Model Training")
    parser.add_argument("--features", type=str, default="data/features/BTCBUSD-5m-2023-12-features.csv", help="Features CSV")
    parser.add_argument("--model", type=str, default="rf", choices=["rf", "xgb"], help="Model type")

    args = parser.parse_args()
    feat_path = Path(args.features)
    if not feat_path.exists():
        print(f"Features file not found: {feat_path}. Run prepare_data.py first.")
        return

    df = pd.read_csv(feat_path)
    print(f"Loaded {len(df)} feature rows. Generating triple-barrier labels...")
    labeler = TripleBarrierLabeler()
    labeled_df = labeler.generate_labels(df)

    trainer = ModelTrainer()
    results = trainer.train_chronological(labeled_df, model_type=args.model)
    print(f"Model Training Complete ({results['model_type']}):")
    print(f"  Test Accuracy:  {results['test_accuracy'] * 100:.2f}%")
    print(f"  Test F1 Score:  {results['test_f1'] * 100:.2f}%")
    print(f"  Model Saved To: {results['saved_model_path']}")


if __name__ == "__main__":
    main()
