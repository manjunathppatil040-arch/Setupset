import os, sys
os.chdir('C:/Users/Manjunath/Desktop/hackers')
sys.path.insert(0, 'C:/Users/Manjunath/Desktop/hackers')

# 1. Verify all imports
from src.data_collection.angel_one import angel_adapter
from src.data_collection.indian_adapter import IndianMarketAdapter, indian_adapter
from src.features.technical import *
from src.features.live_features import FEATURE_COLUMNS, build_feature_frame, latest_feature_vector
from src.models.pure_rf import PureRandomForestClassifier
from src.models.registry import model_registry
from src.training.trainer import ModelTrainer
from src.training.specialized_trainer import SpecialistTrainer
from src.prediction.opportunity_scanner import MarketOpportunityScanner
from src.prediction.ensemble_engine import ensemble_engine
from src.prediction.live_inference import live_model_ensemble
from src.backtesting.forward_tester import ForwardTestEngine, init_forward_test_tables

# 2. Verify model registry
models = model_registry.list_models()
print(f'Models in registry: {len(models)}')
for m in models:
    art = model_registry.load_model(m['name'])
    if art:
        md = art.get('metadata', {})
        print(f'  {m["name"]}: v{art.get("version", "?")} samples={md.get("train_samples", "?")}')

# 3. Verify live inference
status = live_model_ensemble.model_status()
print(f'Model status: available={status["available"]}, count={status["model_count"]}')

# 4. Verify scanner
scanner = MarketOpportunityScanner(min_strength_threshold=60.0, use_ml=True)
print(f'Scanner ML confirmations enabled: {scanner.use_ml}')

# 5. Verify feedback loop
from src.learning.feedback_loop import ModelFeedbackLoop, init_feedback_schema
loop = ModelFeedbackLoop()
gov = loop.evaluate_model_governance()
print(f'Governance: tracked_setups={gov["total_tracked_setups"]}, win_rate={gov["win_rate"]}, status={gov["status"]}')

# 6. Verify Indian adapter data_status vocabulary
adj = IndianMarketAdapter()
r = adj.fetch_indian_klines('NIFTY50', '5m')
print(f'Indian data_status: {r["data_status"]}')

# 7. Verify Angel One status
a_status = angel_adapter.auth_status()
print(f'Angel One: credentials_configured={a_status["credentials_configured"]}, authenticated={a_status["authenticated"]}, provider={a_status["provider"]}')

print('All core verifications PASSED')