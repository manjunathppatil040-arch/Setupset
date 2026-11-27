"""Prepare real historical datasets for the CryptoPilot ML training suite.

Downloads Binance Vision monthly archives (checksum-verified) and bounded
Yahoo Finance NSE windows, then registers each dataset in the catalog.
No synthetic or fabricated candles are produced.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.data_collection.dataset_manager import DatasetQualityManager

CRYPTO = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
MONTHS = [f"2023-{m:02d}" for m in range(1, 13)]
INDIAN_5M = ["NIFTY50", "BANKNIFTY", "RELIANCE", "TCS"]
INDIAN_1H = ["NIFTY50", "BANKNIFTY"]
INDIAN_1D = ["NIFTY50", "BANKNIFTY", "RELIANCE", "TCS"]


def main():
    manager = DatasetQualityManager()
    results = {"crypto": [], "indian": []}

    for symbol in CRYPTO:
        for month in MONTHS:
            res = manager.download_crypto_history(symbol, "5m", [month], "spot")
            results["crypto"].append({
                "symbol": symbol, "period": month,
                "success": res.get("success", False),
                "records": res.get("records", 0),
                "checksum": (res.get("months") or [{}])[0].get("checksum_verified"),
                "error": res.get("error"),
            })
            print(symbol, month, res.get("success"), res.get("records"), flush=True)

    for symbol in INDIAN_5M:
        res = manager.download_indian_history(symbol, "5m", "60d")
        results["indian"].append({"symbol": symbol, "interval": "5m",
                                  "success": res.get("success", False), "records": res.get("records", 0),
                                  "error": res.get("error")})
        print("IN", symbol, "5m", res.get("success"), res.get("records"), flush=True)

    for symbol in INDIAN_1H:
        res = manager.download_indian_history(symbol, "1h", "2y")
        results["indian"].append({"symbol": symbol, "interval": "1h",
                                  "success": res.get("success", False), "records": res.get("records", 0),
                                  "error": res.get("error")})
        print("IN", symbol, "1h", res.get("success"), res.get("records"), flush=True)

    for symbol in INDIAN_1D:
        res = manager.download_indian_history(symbol, "1d", "10y")
        results["indian"].append({"symbol": symbol, "interval": "1d",
                                  "success": res.get("success", False), "records": res.get("records", 0),
                                  "error": res.get("error")})
        print("IN", symbol, "1d", res.get("success"), res.get("records"), flush=True)

    out = ROOT / "reports" / "dataset_preparation.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print("WROTE", out)


if __name__ == "__main__":
    main()
