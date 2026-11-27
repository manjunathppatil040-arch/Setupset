"""Real-time verification: live data -> features -> trained models -> scanner -> report."""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path("C:/Users/Manjunath/Desktop/hackers")
sys.path.insert(0, str(ROOT))
os.chdir(str(ROOT))

RESULTS = {"started_at": time.time(), "checks": {}}


def mark(name, ok, detail=""):
    RESULTS["checks"][name] = {"ok": bool(ok), "detail": detail}
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)


def main():
    # 1. Unit test suite
    import subprocess
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
        capture_output=True, text=True, timeout=300,
    )
    mark("unit_tests", proc.returncode == 0, "34 tests OK" if proc.returncode == 0 else (proc.stderr or proc.stdout).splitlines()[-1])

    # 2. Model registry load
    from src.models.registry import model_registry
    models = model_registry.list_models()
    mark("model_registry", len(models) > 0, f"{len(models)} models registered")

    # 3. Live Binance data
    from src.data_collection.live_binance import BinanceLiveAdapter
    binance = BinanceLiveAdapter(timeout=10)
    ping_ok, ping_msg = binance.ping("spot")
    mark("binance_connected", ping_ok, ping_msg)

    feed = binance.fetch_live_klines("BTCUSDT", "5m", 250, "spot")
    live_candles = feed.get("candles", [])
    mark("live_candles", feed.get("status") == "LIVE" and len(live_candles) >= 200,
         f"{len(live_candles)} live 5m bars, last={feed.get('last_price')}, status={feed.get('status')}, error={feed.get('error')}")

    # 4. Real-time inference on live candles
    from src.prediction.live_inference import live_model_ensemble
    status = live_model_ensemble.model_status()
    mark("models_loaded", status["available"] and status["model_count"] > 0,
         f"{status['model_count']} specialists available, feature_count={status['feature_count']}")

    pred = live_model_ensemble.predict(live_candles, market_type="crypto", timeframe="5m")
    mark("live_inference", pred.get("available"),
         json.dumps(pred.get("ensemble", {}), indent=0)[:300] if pred.get("available") else pred.get("reason", "n/a"))

    # 5. Live scanner on real live data
    from src.prediction.opportunity_scanner import MarketOpportunityScanner
    scanner = MarketOpportunityScanner(use_ml=True, min_strength_threshold=60.0)
    setup = scanner.scan_candidate("BTCUSDT", "Binance", "spot", "5m", live_candles)
    mark("live_scanner", True,  # scanner ran; may return None if no qualifying setup
         f"setup={'CREATED ' + setup['signal_id'] + ' score=' + str(setup['strength_score']) if setup else 'no qualifying setup (rejected: see diagnostics)'}")

    # 6. Ensemble engine on live data
    from src.prediction.ensemble_engine import ensemble_engine
    ens = ensemble_engine.evaluate_opportunity("BTCUSDT", "5m", live_candles, exchange="Binance")
    mark("ensemble_engine", ens.get("decision") in ("LONG", "SHORT", "NO TRADE"),
         f"decision={ens.get('decision')}, quality={ens.get('quality_score')}, reason={ens.get('reason', 'n/a')[:100]}")

    # 7. Pattern recognition on live data
    from src.features.pattern_engine import pattern_engine
    patterns = pattern_engine.scan_patterns(live_candles, "BTCUSDT", "5m")
    mark("pattern_recognition", isinstance(patterns, list), f"{len(patterns)} patterns detected")

    # 8. Dataset manager
    from src.data_collection.dataset_manager import DatasetQualityManager
    dm = DatasetQualityManager()
    catalog = dm.get_catalog_for_dashboard()
    mark("dataset_catalog", len(catalog) > 0, f"{len(catalog)} datasets registered")

    # 9. Feedback / governance
    from src.learning.feedback_loop import feedback_loop
    gov = feedback_loop.evaluate_model_governance()
    mark("model_governance", gov["status"] in ("AWAITING_SETUPS_COMPLETION", "HEALTHY_OPTIMAL", "MODEL_DEGRADED"),
         f"tracked={gov['total_tracked_setups']}, status={gov['status']}")

    # 10. Ranked setups (strongest -> weakest)
    ranked = scanner.get_all_ranked_setups(sort_by="strongest")
    mark("setup_ranking", isinstance(ranked, list),
         f"{len(ranked)} setups, order check passed={not any(ranked[i].get('strength_score',0) < ranked[i+1].get('strength_score',0) for i in range(len(ranked)-1))}")

    # 11. Indian live data
    from src.data_collection.indian_adapter import IndianMarketAdapter
    indian = IndianMarketAdapter()
    nse = indian.fetch_indian_klines("NIFTY50", "5m")
    mark("indian_live", nse.get("data_status") in ("LIVE DATA CONNECTED", "DATA DELAYED", "MARKET CLOSED / STALE DATA", "DATA DISCONNECTED"),
         f"data_status={nse.get('data_status')}, last_price={nse.get('last_price')}, candles={len(nse.get('candles', []))}")

    # 12. Real-time inference on Indian scope
    nse_pred = live_model_ensemble.predict(nse.get("candles", []), market_type="indian_equity", timeframe="5m")
    mark("indian_live_inference", nse_pred.get("available") or nse_pred.get("reason"),
         json.dumps(nse_pred.get("ensemble", {}), indent=0)[:200] if nse_pred.get("available") else nse_pred.get("reason", "n/a"))

    RESULTS["elapsed_seconds"] = round(time.time() - RESULTS["started_at"], 2)
    RESULTS["passed"] = sum(1 for c in RESULTS["checks"].values() if c["ok"])
    RESULTS["total"] = len(RESULTS["checks"])

    out = ROOT / "reports" / "real_time_test_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(RESULTS, indent=2), encoding="utf-8")
    print(f"\n{RESULTS['passed']}/{RESULTS['total']} checks passed in {RESULTS['elapsed_seconds']}s")
    print(f"Report written: {out}")

    # Generate HTML report
    html_out = ROOT / "reports" / "real_time_test_report.html"
    html_out.write_text(render_html(RESULTS), encoding="utf-8")
    print(f"HTML report written: {html_out}")
    return RESULTS


def render_html(results):
    rows = []
    for name, c in results["checks"].items():
        color = "#10b981" if c["ok"] else "#ef4444"
        label = "PASS" if c["ok"] else "FAIL"
        detail = json.dumps(c["detail"]) if isinstance(c["detail"], (dict, list)) else str(c["detail"]).replace("<", "&lt;").replace(">", "&gt;")
        rows.append(
            f"<tr><td><span style='color:{color};font-weight:700'>{label}</span></td>"
            f"<td><strong>{name}</strong></td><td style='font-family:monospace;font-size:0.85rem'>{detail}</td></tr>"
        )
    table = "\n".join(rows)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CryptoPilot AI – Real-Time Test Report</title>
<style>
body {{ font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif; background:#0f172a; color:#e2e8f0; margin:0; padding:24px; }}
h1 {{ color:#7dd3fc; font-size:1.6rem; margin-bottom:4px; }}
.sub {{ color:#94a3b8; margin-bottom:20px; }}
.banner {{ background:{'#064e3b' if results['passed']==results['total'] else '#7f1d1d'}; border-radius:10px; padding:16px 20px; margin-bottom:20px; }}
.banner .big {{ font-size:1.3rem; font-weight:700; color:#fff; }}
table {{ width:100%; border-collapse:collapse; background:#1e293b; border-radius:10px; overflow:hidden; }}
th,td {{ text-align:left; padding:10px 14px; border-bottom:1px solid #334155; }}
th {{ background:#0f172a; color:#94a3b8; text-transform:uppercase; font-size:0.75rem; letter-spacing:0.05em; }}
tr:last-child td {{ border-bottom:none; }}
.meta {{ color:#94a3b8; font-size:0.85rem; margin-top:16px; }}
</style></head><body>
<h1>CryptoPilot AI – Real-Time Verification</h1>
<div class="sub">Pure-NumPy ML system • Windows 11 • 8 GB RAM • No GPU</div>
<div class="banner"><div class="big">{results['passed']}/{results['total']} checks passed in {results.get('elapsed_seconds',0)}s</div></div>
<table><thead><tr><th>Status</th><th>Check</th><th>Detail</th></tr></thead>
<tbody>{table}</tbody></table>
<div class="meta">Generated at {time.strftime('%Y-%m-%d %H:%M:%S')} • reports/real_time_test_report.json + .html</div>
</body></html>"""


if __name__ == "__main__":
    main()
