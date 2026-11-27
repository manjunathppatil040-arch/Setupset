"""
CryptoPilot AI — Unattended Forward Test Runner.
Run from command line: python run_forward_test.py

Performs: scan → start session → monitor → finalize → email → optional shutdown.

Environment variables (set in .env or shell):
  TEST_DURATION_MINUTES  : Default 60
  POST_TEST_ACTION       : KEEP_RUNNING | STOP_SCANNER | SHUTDOWN_WINDOWS | RESTART_WINDOWS
"""
import sys
import time
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

# Manual .env loader — no python-dotenv dependency required
_env_file = ROOT / ".env"
if _env_file.exists():
    for _line in _env_file.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _, _v = _line.partition("=")
            if _k.strip() and _v.strip():
                os.environ.setdefault(_k.strip(), _v.strip())

from src.data_collection.live_binance import BinanceLiveAdapter
from src.data_collection.indian_adapter import IndianMarketAdapter
from src.prediction.opportunity_scanner import MarketOpportunityScanner
from src.backtesting.forward_tester import ForwardTestEngine
from src.utils.shutdown_manager import shutdown_manager

DURATION_MINUTES = int(os.environ.get("TEST_DURATION_MINUTES", "60"))
POST_TEST_ACTION = os.environ.get("POST_TEST_ACTION", "KEEP_RUNNING")
POLL_INTERVAL_SECONDS = 60


def main():
    print(f"[CryptoPilot] Starting {DURATION_MINUTES}-minute forward test...")
    print(f"[CryptoPilot] Post-test action: {POST_TEST_ACTION}")

    # Set post-test action
    shutdown_manager.set_post_test_action(POST_TEST_ACTION)

    # Initialize engines
    binance = BinanceLiveAdapter()
    indian = IndianMarketAdapter()
    scanner = MarketOpportunityScanner()
    engine = ForwardTestEngine()

    # Data quality gate — abort if no live data source responds
    print("[CryptoPilot] Checking live data connectivity...")
    if not scanner.data_quality_check():
        print("[CryptoPilot] WARNING: No live data sources reachable. Aborting forward test.")
        sys.exit(1)

    # Scan for setups
    print("[CryptoPilot] Scanning market for setups...")
    try:
        setups = scanner.get_all_ranked_setups(sort_by="strongest")
        print(f"[CryptoPilot] Found {len(setups)} setups")
    except Exception as e:
        print(f"[CryptoPilot] Scanner error: {e}")
        setups = []

    # Start session
    sess = engine.start_session(duration_minutes=DURATION_MINUTES)
    session_id = sess["session_id"]
    print(f"[CryptoPilot] Session started: {session_id}")

    # Register top 5 setups
    for setup in setups[:5]:
        try:
            engine.register_signal_for_monitoring(session_id, setup)
        except Exception as e:
            print(f"[CryptoPilot] Signal registration error: {e}")

    print(f"[CryptoPilot] Monitoring until {sess['end_time']}...")

    # Monitor loop
    while True:
        current = engine.get_current_session()
        if not current or current["status"] != "RUNNING":
            print("[CryptoPilot] Session completed or interrupted.")
            break

        # Update live ticks for open signals
        signals = engine.get_session_signals(session_id)
        for s in signals:
            if s["lifecycle_status"] in ["SIGNAL_GENERATED", "ENTRY_TRIGGERED"]:
                try:
                    mtype = s.get("market_type", "").upper()
                    if "SPOT" in mtype or "CRYPTO" in mtype or "FUTURES" in mtype:
                        feed = binance.fetch_live_klines(
                            symbol=s["symbol"], interval=s["timeframe"], limit=5
                        )
                    else:
                        feed = indian.fetch_indian_klines(
                            symbol=s["symbol"], interval=s["timeframe"]
                        )
                    if feed.get("candles"):
                        last = feed["candles"][-1]
                        engine.update_signal_live_tick(
                            s["test_signal_id"],
                            last["high"],
                            last["low"],
                            last["close"],
                        )
                except Exception as e:
                    print(f"[CryptoPilot] Tick update error for {s['symbol']}: {e}")

        active = [
            s for s in signals
            if s["lifecycle_status"] in ["SIGNAL_GENERATED", "ENTRY_TRIGGERED"]
        ]
        print(f"[CryptoPilot] Active signals: {len(active)}")
        time.sleep(POLL_INTERVAL_SECONDS)

    # Finalize
    print("[CryptoPilot] Finalizing session...")
    report_saved = False
    database_committed = False
    try:
        result = engine.finalize_session(session_id)
        report_saved = bool(result.get("report_path"))
        database_committed = True
        print(f"[CryptoPilot] Report: {result.get('report_path', 'N/A')}")
        print(f"[CryptoPilot] Email:  {result.get('email_status', 'N/A')}")
    except Exception as e:
        print(f"[CryptoPilot] Finalization error: {e}")

    # Post-test action
    print(f"[CryptoPilot] Executing post-test action: {POST_TEST_ACTION}")
    shutdown_manager.trigger_post_test_lifecycle(
        session_id,
        report_saved=report_saved,
        database_committed=database_committed,
    )

    if POST_TEST_ACTION in ["SHUTDOWN_WINDOWS", "RESTART_WINDOWS"]:
        print("[CryptoPilot] Waiting for shutdown countdown (60s)...")
        time.sleep(65)

    print("[CryptoPilot] Done.")


if __name__ == "__main__":
    main()
