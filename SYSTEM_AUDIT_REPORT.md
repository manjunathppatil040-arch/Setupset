# CryptoPilot AI — System Audit Report

Date: 2026-11-26
Workspace: `C:\Users\Manjunath\Desktop\hackers` (current project, source of truth)
Screen recording: NOT present in workspace (`*.mp4` search returned no files). Issues below are from code/runtime inspection, not guesses from a recording.

## Severity legend
- **CRITICAL**: wrong data or wrong money math reaches the user.
- **HIGH**: stale/fabricated state is displayed; lifecycle can act on bad data.
- **MEDIUM**: UX/performance issue; confusing or wasteful.
- **LOW**: cosmetic/hygiene.

---

## 1. Confirmed problems

### P1 — Crypto/Indian market mixing in Overview (CRITICAL)
- **Evidence**: `dashboard/app.py:290-302` `api_market_overview("indian")` returns `"btc_price": p1, "eth_price": p2` where `p1/p2` are NIFTY50/BANKNIFTY prices. Frontend `loadOverview()` (line 780) writes those into cards permanently labelled `BTC / USDT` and `ETH / USDT` (HTML lines ~31180). Switching to Indian therefore shows NIFTY under "BTC/USDT" — exactly the invalid behaviour in the spec. It also fetches the Indian overview a *second* time (line 781) just to fill the NIFTY card.
- **Root cause**: API contract reuses crypto field names for Indian values instead of a market-scoped instrument structure; frontend hardcodes three cards.
- **Severity**: CRITICAL.
- **Fix**: Market-scoped overview response (`market`, `instruments[]` with `symbol/provider/currency/source_timestamp/feed_state/data_age`), market-aware cards rendered by JS, no cross-fetch.
- **Tests**: assert Indian response contains no BTCUSDT/ETHUSDT price field and every price has provider+timestamp; assert frontend card labels derive from response.

### P2 — Feed states are ambiguous and partly fabricated (HIGH)
- **Evidence**: `_scan_cache["feed_status"]` starts `"UNKNOWN"` and is set to `"CONNECTED"/"DEGRADED"/"ERROR"` (lines 61, 170, 178). `api_market_overview` Indian uses adapter `data_status` verbatim (`"MARKET CLOSED / STALE DATA"`, `"DATA DELAYED"`), crypto uses scan-level `"CONNECTED"`. `last_update` for Indian is `datetime.now(timezone.utc)` (system clock, line 299); crypto uses `last_scan_at` (system clock, line 167). Required states (CONNECTING/LIVE/DELAYED/STALE/DISCONNECTED/ERROR/MARKET_CLOSED) are not implemented.
- **Root cause**: No normalization layer mapping adapter-specific status strings + **exchange** timestamps into a single explicit vocabulary; system clock used as "last update".
- **Severity**: HIGH.
- **Fix**: `src/market_data/feed_health.py` normalization from adapter payloads using `source_timestamp_utc`/`exchange_timestamp_utc`/candle close time, with age thresholds; expose provider, last successful update, data age, selected instrument, refresh state. Crypto can never be MARKET_CLOSED (Binance adapter already reports `OPEN 24/7`).
- **Tests**: LIVE→DELAYED→STALE→DISCONNECTED transitions from synthetic payloads; Indian MARKET_CLOSED mapping; crypto never MARKET_CLOSED; age computed from source timestamp, not local clock.

### P3 — Lifecycle acts on stale prices and stamps fabricated freshness (HIGH/CRITICAL)
- **Evidence**: `lifecycle_monitor.monitor_open_setups()` lines 452-459 computes `freshness` but **never uses it to skip transitions**, then calls `update()`. `update()` line 307 hardcodes `data_freshness="LIVE"` and line 306 uses `_now()` (system clock) for `last_market_update_at`, overwriting exchange timestamp in monitor. Expiry check line 258 uses system clock. `sweep_expired()` line 486-495 sets EXPIRED without `exit_price`/`realized_pnl_pct`, unlike `update()`'s EXPIRED path.
- **Root cause**: Freshness computed but not enforced; freshness field treated as decoration; no single deterministic path for terminal transitions.
- **Severity**: CRITICAL (a stopped-out/crossed trade can be triggered by a stale quote; P&L inconsistent between expiry paths).
- **Fix**: `update(..., source_timestamp=None, freshness=None)`: skip all transitions when freshness is STALE/DISCONNECTED/ERROR/MARKET_CLOSED (still record last price with the real source timestamp), use exchange timestamp for `last_market_update_at`, unify expiry through the same terminal-accounting path, propagate freshness from `monitor_open_setups`.
- **Tests**: stale price must not change status; stale price still updates last price; exchange timestamp preserved; expiry accounting matches update() path.

### P4 — Setup detail chart uses Binance for every instrument (HIGH)
- **Evidence**: `api_setup_detail()` lines 432-440 always calls `binance_adapter.fetch_live_klines(sym, tf, 120, "spot")` regardless of `market_type`/`exchange`.
- **Root cause**: Adapter selection hardcoded to crypto.
- **Severity**: HIGH (Indian setup analysis shows wrong/no chart, violating symbol-to-price mapping).
- **Fix**: Select adapter by setup market (`indian_adapter.fetch_indian_klines` for NSE/BSE/market_type indian), return chart metadata (provider, market, source timestamp, feed state).
- **Tests**: Indian setup detail uses Indian adapter; crypto uses Binance; response includes source metadata.

### P5 — Scanner state is not truthful/complete (HIGH)
- **Evidence**: `/api/scan_status` returns only `scanning`, `last_scan_at`, `eligible`, `scanned`, `feed_status`. No RUNNING/PAUSED/WAITING_FOR_DATA/ERROR/DISABLED state, no next scan time, no instruments-evaluated count exposed (frontend `scan-status` uses non-existent `d.total_setups` at line 789 and shows "Idle" whenever a scan is between ticks). `/api/scan_now` spawns an unbounded thread per call (guarded by lock, but still spawns).
- **Root cause**: Cache lacks a scheduler state model; UI guesses state from a boolean.
- **Severity**: HIGH.
- **Fix**: Add `scanner_state`, `next_scan_at`, `instruments_evaluated`, `scan_duration_seconds` to cache; `scan_status` endpoint returns them; `scan_now` only requests a scan (no raw thread spawn).
- **Tests**: state transitions on success/failure; next_scan_at advances; scan_now does not spawn duplicate work.

### P6 — Repeated chart S/R labels (MEDIUM)
- **Evidence**: `loadChart()` line 773 calls `candle.createPriceLine(...)` every refresh without `removePriceLine()`; repeated labels accumulate on every 45s refresh.
- **Root cause**: No lifecycle management of chart price lines.
- **Severity**: MEDIUM.
- **Fix**: Keep handles, remove before re-adding; add current-price line; make EMA/VWAP/RSI/MACD/SR toggleable via user settings; theme-aware chart colors.
- **Tests**: JS smoke via browser — line count stable after two refreshes.

### P7 — Setup metadata hardcodes freshness and uses candle *open* time as close time (MEDIUM/HIGH)
- **Evidence**: `opportunity_scanner.scan_multi_strategy()` lines 621-630 sets `candle_close_time = candles[-1]["timestamp"]` (open time), `data_freshness="LIVE"`, `last_market_update_at=_now()`.
- **Root cause**: Adapter provides `close_time_ms` and `status`; not propagated.
- **Severity**: HIGH for integrity of displayed timestamps.
- **Fix**: Derive close time from `close_time_ms`; derive `data_freshness` from feed status; keep signal_generated_at as system generation time (explicitly distinct).
- **Tests**: close_time != open_time for 5m; freshness reflects feed state.

### P8 — Duplicate/overlapping background work (MEDIUM)
- **Evidence**: Module import starts `_scan_thread` plus a separate `_scan_once` thread (lines 190-192) and a monitor thread; `/api/scan_now` adds more threads. WS module (`src/data_collection/live_websocket.py`) implements reconnect/backoff but is not used by the dashboard; REST polling is the only actual feed.
- **Root cause**: No single controlled scheduler; WS not wired.
- **Severity**: MEDIUM (extra API calls, memory on 8GB).
- **Fix**: Start exactly one scanner thread and one monitor thread; make scan-now a flag consumed by the single loop; document REST-first mode and WS module availability honestly.
- **Tests**: thread count stable; scan-now coalesces.

### P9 — Frontend auto-refresh/theme/search gaps (MEDIUM)
- **Evidence**: Auto-refresh added earlier exists but there is no visible "paused" state, no market/exchange filter in Live Setups, no min-quality filter, and no indicator toggles. `api_setups` supports only symbol/direction/strategy/timeframe/status.
- **Root cause**: Incremental UI additions without full coverage of requested filters.
- **Severity**: MEDIUM.
- **Fix**: Add `exchange`/`min_quality` API filters, market-aware Live Setups controls, paused banner, empty/loading/stale/disconnected states.
- **Tests**: API filter assertions; UI smoke.

### P10 — Historical/DB safety (LOW — verified OK)
- **Evidence**: DB tables preserved (`strategy_setups` 20 rows, `strategy_lifecycle_events` 36, `strategy_outcomes` 16, `dataset_catalog` 44). `.gitignore` excludes `.env`. No secrets exposed in responses.
- **Root cause**: n/a.
- **Severity**: LOW.
- **Fix**: No destructive changes. Add data-age metadata only via API responses; never rewrite history.

---

## Implementation plan (priority order)
1. Feed-health normalization + market-scoped overview + adapter-correct setup detail (P1/P2/P4).
2. Lifecycle freshness guard + unified expiry accounting (P3).
3. Scanner status model + truthful metadata (P5/P7/P8).
4. UI: market-aware cards, feed badges, paused/stale states, chart line cleanup, filters (P6/P9).
5. Regression tests for P1-P9; run app; verify live APIs; update CLEANUP_REPORT.md.

## Verification required after fixes
- `python -m unittest discover -s tests -v` (all pass, incl. new tests).
- Live API smoke for crypto + Indian overview, `/api/live`, `/api/setup`, `/api/scan_status`.
- Browser: switch markets repeatedly, verify card labels/prices, feed badge, auto-refresh ON/OFF, chart line count.

## Addendum — fixes implemented & evidence (same day)

| Problem | Status | Evidence |
|---|---|---|
| P1 market mixing | FIXED | Overview API now returns `instruments[]` scoped by market; Indian response has `btc_price=None, eth_price=None`; browser shows NIFTY50/BANKNIFTY cards in Indian mode and BTC/ETH in crypto mode. |
| P2 feed states | FIXED | `src/market_data/feed_health.py` maps adapter statuses + exchange timestamps to explicit states; Indian shows `MARKET_CLOSED`, crypto `LIVE` and never `MARKET_CLOSED`. |
| P3 lifecycle freshness | FIXED | `update(source_timestamp, freshness)` ignores transitions on STALE/DISCONNECTED; exchange timestamp preserved; `sweep_expired()` records exit/P&L. Regression tests added. |
| P4 setup detail adapter | FIXED | `api_setup_detail()` selects Indian vs Binance adapter and returns `chart_meta` (provider, source timestamp, feed state). |
| P5 scanner state | FIXED | `/api/scan_status` returns state, next scan, evaluated count, progress, duration, errors. |
| P6 repeated chart labels | FIXED | S/R and last-price line handles removed before re-adding; indicator toggles + theme-aware charts added. |
| P7 setup timestamps | FIXED | candle close time from `close_time_ms`; freshness from feed payload; signal-generation time kept separate. |
| P8 duplicate threads | FIXED | Single scan loop + wake event; overview TTL cache; short-timeout adapters. |
| Extra root cause found | FIXED | `discover_pairs()` `_cached_at` missing `global` caused `UnboundLocalError` and permanent scanner ERROR on fresh process. Regression test added. |

Live scan evidence: one completed pass evaluated **30 instruments** in **75.36s**, discovered **131 eligible pairs**, no errors, next scan scheduled; open setups have `data_freshness=LIVE`, zero duplicate `(symbol,direction,strategy,timeframe,source_bar)` keys, and independent strategies coexist on the same symbol.

Tests: **50 tests, OK**.

