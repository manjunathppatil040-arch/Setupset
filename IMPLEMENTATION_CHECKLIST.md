# CryptoPilot AI — Advanced Expansion: Implementation Checklist

## Pre-change audit (Step 1)

**Existing frontend:** `dashboard/app.py` — `ThreadingHTTPServer` (GET-only `_route_get`), embedded `HTML_TEMPLATE`, 6 pages (terminal / Indian scanner / model intelligence / dataset catalog / all setups / forward tester). No POST/PUT. `src/dashboard/app.py` exists but is a secondary Streamlit app (not wired to main server).
**Existing backend:** `src/prediction/opportunity_scanner.py` (single-strategy rule scanner + SQLite immutable lock), `src/prediction/ensemble_engine.py`, `src/models/multi_model_engine.py` (8 hard-weighted heuristics), `src/prediction/live_inference.py` (8 trained pure-RF specialists per scope `crypto/indian`), `src/risk_management/immutable_engine.py`, `src/learning/feedback_loop.py`, `src/backtesting/forward_tester.py`, `src/data_collection/live_binance.py`, `src/data_collection/live_websocket.py`, `src/data_collection/angel_one.py`, `src/data_collection/indian_adapter.py`, `src/features/technical.py`, `src/features/live_features.py`, `src/features/pattern_engine.py`, `src/feature_engineering/features.py`.
**Database:** SQLite `database/cryptopilot.db` — `trade_setups`, `signal_lifecycle_events`, `forward_test_sessions`, `forward_test_signals`, `dataset_catalog`, `completed_setup_feedback`. No DB indexes defined beyond PKs. No `watchlist`/`notifications` tables.
**Data pipeline:** `src/data_collection/binance_collector.py`, `src/data/data/binance_downloader.py`, `src/data_collection/dataset_manager.py`, `src/validation/validator.py`, `src/data_processing/processor.py`, `src/labeling/triple_barrier.py`, `src/training/{trainer,multi_model_trainer,specialized_trainer}.py`, `src/models/{pure_rf,registry}.py`. Chronological splits + purge; robust scaler fitted on train only. sklearn **blocked** by Windows Application Control; pure-NumPy only.
**Models:** 24 artifacts in `models/saved_models/specialists/` + legacy `cryptopilot_rf_model.pkl`. Feature order = `src.features.live_features.FEATURE_COLUMNS` (47 causal). No ML probability calibration beyond RF vote proportions; no regime-specific evaluation yet.
**Scanner limits:** `scan_candidate` enforces ≥50 closed bars, EMA 9/20/50 alignment, RSI zone, volume expansion, RR≥1.5, score≥60, one setup per confirmed candle. Single-strategy. Only callers pass a small hardcoded symbol list; no exchange pair discovery; no multi-timeframe check; no per-strategy threshold; no conflict detector; no watchlist; no expiry; no outcome feedback call.
**Hardcoded coins:** `live_websocket.SUPPORTED_SYMBOLS=[BTCUSDT,ETHUSDT,SOLUSDT,BNBUSDT,XRPUSDT]`; dashboard `<option>` list; `indian_scanner.DEFAULT_INDIAN_UNIVERSE`. No Binance `exchangeInfo` discovery. (Crypto expansion targets the crypto scanner.)
**Notifications:** none implemented. SMTP keys present in `.env` but empty; no `src/notifications`.
**Risk:** `ImmutableSetupEngine` (ATR SL/TP1/2/3, min RR); no volatility-aware position sizing module.
**Testing mode / panels to remove:** `page-tester` forward tester + shutdown; `page-intel` model internals + governance; `page-catalog` dataset catalog. Backend tables/functions retained.

## Step 2–10 checklist

- [x] **Increase valid opportunities:** multi-strategy engine (`strategy_engine.py`); LONG+SHORT; per-strategy + per-regime thresholds; early-stage; MTF confirmation; rank; dedupe; full lifecycle; no fabrication.
- [x] **Expand coins:** `exchange_pairs.py` discovery + filtering + watchlist + rate limiting + newly-listed detection + no hardcoded list when endpoint available.
- [x] **Remove dataset + model panels from frontend; keep backend.**
- [x] **Remove testing panel from frontend; keep forward-test backend.**
- [x] **Clean dashboard:** Market Overview / Live Trading Setups / Individual Setup Analysis / Coin Scanner / Trade Performance.
- [x] **Innovative intelligence 1–10:** regime, strategy selector, explanation, conflicts, watchlist, lifecycle, vol-risk, unusual activity, correlation, quality feedback.
- [x] **Accuracy/signal quality:** keep chronological train/val/test + walk-forward + leakage control; fees/slippage/spread; per coin/strategy/timeframe eval; calibration gate; disagreement; data-quality; stale rejection; no unvalidated confidence; no guarantees. (ML panels hidden; logic unchanged.)
- [x] **Backend architecture:** integrate existing modules; add `strategy_engine`, `market_regime`, `risk_manager`, `exchange_pairs`, `unusual_activity`, `correlation`, `setup_quality`, `performance`, `notification_service`, `lifecycle_monitor`. No duplicate modules.
- [x] **Performance/reliability:** CPU-only; batch scan; cache; controlled rate; WS reconnect (existing); DB indexes; no retraining during scan; non-blocking frontend.
- [x] **Notifications:** configurable events; secure email; no hardcoded secrets.
- [x] **Strict testing:** run app; live data; multi-coin; LONG+SHORT; ranking; dup-prevention; lifecycle; responsiveness; backend inference; feed-failure/reconnect; verify removed panels + testing panel; no mock in production. Add `TEST_MODE` label.
