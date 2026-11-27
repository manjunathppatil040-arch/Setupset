"""
Download CLI for CryptoPilot AI.
Usage:
  python download_data.py --symbol BTCUSDT --interval 5m --period 2023-12 --market spot
"""

import argparse
from pathlib import Path
from src.data_collection.binance_collector import BinanceHistoricalCollector


def main():
    parser = argparse.ArgumentParser(description="CryptoPilot AI Binance Downloader CLI")
    parser.add_argument("--symbol", type=str, default="BTCUSDT", help="Symbol name (e.g., BTCUSDT, ETHUSDT)")
    parser.add_argument("--interval", type=str, default="5m", help="Candle interval (e.g., 1m, 5m, 15m, 1h)")
    parser.add_argument("--period", type=str, default="2023-12", help="Year-Month period (YYYY-MM)")
    parser.add_argument("--market", type=str, default="spot", choices=["spot", "futures"], help="Market type")
    parser.add_argument("--force", action="store_true", help="Force redownload even if in manifest")

    args = parser.parse_args()

    collector = BinanceHistoricalCollector()
    print(f"Requesting download: {args.symbol} {args.interval} {args.period} ({args.market})...")
    res = collector.download_month(args.symbol, args.interval, args.period, args.market, args.force)

    if res.get("status") == "ALREADY_EXISTS":
        print(f"File already downloaded and recorded in manifest: {res['zip_path']}")
    elif res.get("downloaded"):
        print(f"Downloaded successfully: {res['zip_path']}")
        print(f"SHA256: {res['sha256']}")
        print(f"Checksum Verified: {res['checksum_verified']}")
    else:
        print(f"Download could not complete via live network: {res.get('error')}")
        print("Note: If running in an isolated or sandboxed environment, place historical zip archives into data/raw/spot or data/raw/futures.")


if __name__ == "__main__":
    main()
