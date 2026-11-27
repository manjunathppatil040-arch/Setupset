# CryptoPilot AI — Live Multi-Market Quantitative Research & Paper Execution Terminal

CryptoPilot AI is an institutional-grade quantitative research and live trading platform built for cryptocurrency (Binance Spot & USDT-M Futures) and the Indian stock market (NSE/BSE Indices: NIFTY 50, BANK NIFTY).

---

## 1. Architecture: Strict Pipeline Separation

To eliminate silent fallback errors and prevent outdated historical data from masquerading as live prices, CryptoPilot AI enforces two physically distinct pipelines:

```text
┌────────────────────────────────────────────────────────────────────────┐
│                        CRYPTOPILOT AI TERMINAL                         │
└────────────────────────────────────┬───────────────────────────────────┘
                                     │
           ┌─────────────────────────┴─────────────────────────┐
           ▼                                                   ▼
┌─────────────────────────────┐             ┌─────────────────────────────────────┐
│ 1. HISTORICAL RESEARCH PIPE │             │ 2. LIVE REAL-TIME DATA PIPELINE     │
├─────────────────────────────┤             ├─────────────────────────────────────┤
│ • Binance Vision ZIP klines │             │ • Official Binance REST / WebSocket │
│ • SHA256 integrity audits   │             │ • Real-time exchange timestamps     │
│ • SQLite catalog registry   │             │ • Stale data & disconnect detection │
│ • 40+ Alpha Feature Engine  │             │ • Public Indian Market (NSE NIFTY)  │
│ • Triple-Barrier Labeling   │             │ • Broker Capability Matrix (SmartAPI│
│ • Chronological ML Training │             │   Upstox, Kite Connect schemas)     │
│ • Event-driven Backtesting  │             │ • Dynamic Live Setup Generator      │
└─────────────────────────────┘             └─────────────────────────────────────┘
```

---

## 2. Real-Time Data Safeguards
- **Real Exchange Timestamps**: All live candles include the exchange's official UTC timestamp and local polling time.
- **Data Freshness Engine**: Automatically marks market feeds as `LIVE`, `STALE MARKET DATA` (if interval > 5 mins without update), or `LIVE DATA DISCONNECTED`.
- **Zero Historical Fallback in Live Mode**: If exchange feeds drop, the live terminal presents an explicit disconnection banner rather than silently serving older datasets.
- **Indian Market Timezones & Sessions**: Regular market hours (09:15 to 15:30 IST) are tracked in `Asia/Kolkata` with pre/post-market session detection.
- **Broker Capability Matrix**: Clearly flags unconfigured broker credentials as `[NOT CONFIGURED]` and blocks fabricated quotes.

---

## 3. How to Launch and Preview

### Launch Live Terminal
```powershell
python dashboard/app.py
```
Open your browser at: **[http://localhost:8080](http://localhost:8080)**

### Run Master Pipeline (Historical Machine Learning Research)
```powershell
python run_pipeline.py
```

### Run Automated Unit & Live Tests
```powershell
python -m unittest discover tests
```
