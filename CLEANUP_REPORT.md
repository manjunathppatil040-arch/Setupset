# Cleanup Report (CryptoPilot AI workspace)

Date: 2026-11-26
Workspace: `C:\Users\Manjunath\Desktop\hackers`

## Summary

This pass consolidated duplicated logic and removed misleading states. No historical DB records, datasets, trained models or secrets were deleted. No git commit/push performed.

## Removed / consolidated

- **Duplicate scanner threads**: module import previously started one `_scan_loop` thread *and* a separate `_scan_once` thread; `/api/scan_now` spawned another thread per click. Now a single controlled loop uses a wake event; scan-now coalesces into that loop.
- **Duplicate overview network work**: overview previously made 3+ full Binance calls and ran pair discovery inline; it now uses a 20s TTL cache plus a short-timeout adapter (`timeout=1`, `retries=0`) and never runs discovery inside a UI request.
- **Repeated chart S/R labels**: `createPriceLine` was called on every refresh without removing old handles. Price-line handles are now retained and removed before re-adding; a current-price line was added.
- **Ambiguous feed states**: `UNKNOWN`/`CONNECTED`/`DEGRADED` consolidated into `CONNECTING/LIVE/DELAYED/STALE/DISCONNECTED/ERROR/MARKET_CLOSED` in one module (`src/market_data/feed_health.py`). Crypto can never be MARKET_CLOSED.
- **Cross-market cards**: hardcoded BTC/ETH/NIFTY cards replaced by instrument cards rendered from the market-scoped API response (provider, symbol, feed state, source timestamp, age). No second Indian overview fetch.
- **Hardcoded `data_freshness="LIVE"`** in scanner and lifecycle replaced with normalized feed state from the adapter payload.
- **Redundant nav items**: separate Active/Completed tabs merged into a single "Active & Completed" view with status chips; main nav reduced to 7 sections.

## Confirmed bug fixed (root cause)

`src/data_collection/exchange_pairs.py::discover_pairs()` assigned `_cached_at` without declaring it `global`, raising `UnboundLocalError` on every fresh process. This made the background scanner go straight to `ERROR` and never evaluate instruments. Fixed and covered by a regression test.

## Retained essential components

- Exchange/data adapters: `src/data_collection/*` (Binance REST, exchange discovery, Indian/Yahoo adapter, WebSocket module with reconnect/backoff kept for future streaming).
- Strategy/prediction: `src/prediction/*` (lifecycle monitor, strategy engine, scanner, regime, live inference, dedupe).
- Risk/learning/notifications: `src/risk_management/*`, `src/learning/*`, `src/notifications/*`.
- Dashboard `dashboard/app.py`; database `database/cryptopilot.db` (history preserved).
- Models `models/saved_models/specialists/*`, datasets `data/*`, backtesting/analytics.
- Tests `tests/*` (50 tests).

## Potentially unnecessary components retained (not deleted without verification)

- `tools/*` contains one-off audit/patch/verification scripts created during this engagement; review before deleting.
- `reports/*`, `SYSTEM_AUDIT_REPORT.md`, `CLEANUP_REPORT.md`, `COMPLETION_REPORT.md`, `IMPLEMENTATION_CHECKLIST.md` - documentation history; can be consolidated.
- `__pycache__/` (regenerable, gitignored).
- Legacy `trade_setups`/`signal_lifecycle_events` DB tables kept for historical compatibility.

## Dependency optimization

- No packages removed. `requirements.txt` unchanged. No new third-party dependency added: `src/market_data/feed_health.py` is pure Python.

## Verification

- `python -m unittest discover -s tests -v` -> **50 tests, OK**.
- API smoke: market-scoped overviews (crypto LIVE, Indian MARKET_CLOSED), `/api/live` real candles, `/api/scan_status` real state/progress, setup filters.
- Browser smoke: market switching, theme toggle, auto-refresh ON/OFF, paused/stale banners, no console errors.

## Safety

- No `.env`, API keys, credentials or secrets exposed or committed.
- No historical records rewritten/deleted. No git commit/push.
