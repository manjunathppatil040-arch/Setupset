"""
CryptoPilot AI - Global Configuration Module.
Centralizes paths, pairs, intervals, fee structures, security policies and model parameters.
Hardened against accidental secret leaks and debug exposures.
"""

import os
from pathlib import Path

from src.utils.env import env_flag, env_int, env_float

# Base Paths
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
FEATURES_DATA_DIR = DATA_DIR / "features"
MODELS_DIR = ROOT_DIR / "models" / "saved_models"
REPORTS_DIR = ROOT_DIR / "reports"
DATABASE_DIR = ROOT_DIR / "database"

# Ensure directories exist
for d in [DATA_DIR, RAW_DATA_DIR, PROCESSED_DATA_DIR, FEATURES_DATA_DIR, MODELS_DIR, REPORTS_DIR, DATABASE_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# --- SECURITY & HARDENING SETTINGS ---
DEBUG = env_flag("CRYPTOPILOT_DEBUG", False)
SECRET_KEY = os.environ.get("CRYPTOPILOT_SECRET_KEY", "")
ALLOW_GUEST_ACCESS = False
ENFORCE_RATE_LIMIT = True
MAX_REQUESTS_PER_MINUTE = 60

# Execution mode (RESEARCH / PAPER_TRADING). Real-money hooks stay disabled.
ENV_MODE = os.environ.get("ENV_MODE", "PAPER_TRADING").strip().upper()
REAL_MONEY_TRADING_ENABLED = False

# --- ANGEL ONE SMARTAPI (private broker; optional) ---
ANGEL_ONE = {
    "api_key": os.environ.get("ANGELONE_API_KEY", ""),
    "client_id": os.environ.get("ANGELONE_CLIENT_ID", ""),
    "pin": os.environ.get("ANGELONE_PIN", ""),
    "totp_secret": os.environ.get("ANGELONE_TOTP_KEY", ""),
}

# --- MODEL / SCANNER RUNTIME ---
LIVE_MODEL_ENABLED = env_flag("CRYPTOPILOT_LIVE_MODEL", True)
MODEL_SCOPE_CRYPTO = os.environ.get("CRYPTOPILOT_MODEL_SCOPE_CRYPTO", "crypto")
MODEL_SCOPE_INDIAN = os.environ.get("CRYPTOPILOT_MODEL_SCOPE_INDIAN", "indian")
MIN_SETUP_STRENGTH = env_float("CRYPTOPILOT_MIN_SETUP_STRENGTH", 60.0)
SCAN_INTERVAL_SECONDS = env_int("CRYPTOPILOT_SCAN_INTERVAL", 60)

# Default Asset Universe
DEFAULT_CRYPTO_PAIRS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT"]
DEFAULT_INDIAN_SYMBOLS = ["NIFTY50", "BANKNIFTY", "RELIANCE", "TCS", "INFY"]

# Timeframes
SCALPING_TIMEFRAMES = ["1m", "5m"]
INTRADAY_TIMEFRAMES = ["15m", "1h"]
SWING_TIMEFRAMES = ["4h", "1d"]
ALL_TIMEFRAMES = ["1m", "5m", "15m", "1h", "4h", "1d"]

# Institutional Fee & Execution Assumptions
DEFAULT_FEE_MAKER = 0.0002   # 0.02%
DEFAULT_FEE_TAKER = 0.0004   # 0.04%
DEFAULT_SLIPPAGE = 0.0001    # 0.01%
DEFAULT_FUNDING_RATE = 0.0001 # 0.01% per 8h

# Risk Management Defaults
MAX_ACCOUNT_RISK_PER_TRADE = 0.015  # 1.5% max equity at risk
MIN_RISK_REWARD_RATIO = 1.5         # Minimum 1.5:1 reward to risk
MAX_CONCURRENT_POSITIONS = 3
INITIAL_PAPER_CAPITAL = 10000.0     # $10,000 USD virtual capital
