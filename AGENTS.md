# AGENTS.md - CryptoPilot AI Architecture & Multi-Market Specification

## 1. Project Overview
**CryptoPilot AI** is an institutional-grade quantitative machine-learning research and paper-trading platform. It learns cryptocurrency and multi-market (including Indian equity/indices like NIFTY50, BankNIFTY) price behavior from historical data and generates high-conviction:
- `LONG`
- `SHORT`
- `NO TRADE` (Capital Preservation)

## 2. Supported Markets & Instruments
1. **Cryptocurrency Markets**:
   - Symbols: `BTCUSDT`, `ETHUSDT`, `SOLUSDT` (Spot & USDT-M Futures)
   - Data Source: Binance Historical (`data.binance.vision`), Binance Live REST/WebSocket, CoinGlass, CryptoPanic
2. **Indian Markets (NSE/BSE)**:
   - Symbols: `NIFTY 50`, `BANKNIFTY`, Large Caps (`RELIANCE.NS`, `TCS.NS`, `INFY.NS`, etc.)
   - Data Source: Yahoo Finance (`yfinance`), NSE Open Data / Bhavcopy, AlphaVantage / Zerodha Kite Connect schema

## 3. Supported Horizons & Timeframes
- **Scalping**: 1m, 5m
- **Intraday**: 15m, 1h
- **Short-Term Swing**: 4h, 1d

## 4. Multi-Agent & Modular System Architecture

```mermaid
flowchart TD
    A[Data Ingestion Engine] --> B[Data Cleaning & Validation Layer]
    B --> C[Parquet & SQLite Storage]
    C --> D[Multi-Timeframe Feature Engineering]
    D --> E[Alternative Data: Sentiment & Order Book]
    E --> F[ML Modeling: XGBoost & Random Forest]
    F --> G[Prediction & Signal Generator]
    G --> H[Risk Management Engine]
    H --> I[Paper Trading & Execution Simulator]
    I --> J[Streamlit Analytics Dashboard]
```

### Subsystems & Responsibilities
1. **`src/data/` (Data Ingestion & Storage)**:
   - `binance_downloader.py`: Historical monthly and daily klines downloader with automatic SHA256 verification and checksum comparison against `.CHECKSUM` files.
   - `indian_market_downloader.py`: Historical and intraday downloader for Indian indices and equities.
   - `storage.py`: SQLite metadata registry and partitioned Parquet historical storage.
2. **`src/validation/` (Data Validation & Cleaning)**:
   - `validator.py`: Zero/negative price detection, timestamp continuity/gap detection, duplicate handling, volume sanity, forward-filling limits.
3. **`src/features/` (Feature Engineering)**:
   - `technical.py`: Over 45+ technical features (RSI, MACD, Bollinger Bands, ATR, Supertrend, EMA 9/21/50/200, Volume Profile, Order Flow Imbalance, VWAP).
   - `multitimeframe.py`: Higher-timeframe trend alignment (e.g. 1h/4h bias combined with 5m entries).
4. **`src/models/` (Machine Learning Engine)**:
   - `labels.py`: Triple Barrier Method (Profit-take, Stop-loss, Time horizon) and Fixed-Time Horizon forward returns.
   - `xgboost_model.py`: CPU-optimized XGBoost classifier for directional prediction.
   - `random_forest.py`: Baseline ensemble classifier.
   - `evaluation.py`: Chronological walk-forward cross-validation (Purged & Embargoed K-Fold), precision, recall, Sharpe ratio.
5. **`src/risk/` (Risk & Execution Engine)**:
   - `risk_manager.py`: Dynamic position sizing (ATR volatility targeting, Kelly criterion fractional, 1-2% account risk limit).
   - `bracket_orders.py`: Dynamic ATR-based Entry, Take-Profit, and Stop-Loss computation.
6. **`src/backtest/` (Backtesting & Paper Trading)**:
   - `engine.py`: Event-driven backtester accounting for maker/taker fees (0.04% - 0.075%), realistic slippage models, and 8-hour funding rates.
   - `paper_trader.py`: Live simulated paper portfolio with realistic fills.
7. **`src/dashboard/` (Interactive UI)**:
   - `app.py`: Streamlit and Plotly interactive quantitative dashboard.

## 5. Development Principles & Safety Standards
- **Zero Future Data Leakage**: Features computed strictly on `t <= t_0`; standardizations fitted exclusively on training splits.
- **Safety First**: Paper trading only. Real-money API trading execution hooks are disabled.
- **Strict Verification**: Every module contains unit tests and standalone verification scripts.
