"""
Binance Official Historical Data Downloader.
Downloads monthly zipped klines from data.binance.vision for Spot and USDT-M Futures.
Maintains a download_manifest.json and supports integrity verification.
"""

import os
import sys
import json
import hashlib
import zipfile
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
MANIFEST_PATH = ROOT_DIR / "download_manifest.json"

SPOT_URL_TEMPLATE = "https://data.binance.vision/data/spot/monthly/klines/{symbol}/{interval}/{symbol}-{interval}-{period}.zip"
FUTURES_URL_TEMPLATE = "https://data.binance.vision/data/futures/um/monthly/klines/{symbol}/{interval}/{symbol}-{interval}-{period}.zip"


def calculate_sha256(file_path: str) -> str:
    """Calculates SHA256 checksum of a file."""
    sha = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            sha.update(chunk)
    return sha.hexdigest()


class BinanceHistoricalCollector:
    """Manages automatic downloading, integrity checks, and extraction."""

    def __init__(self, raw_base_dir: Optional[Path] = None):
        self.raw_base_dir = raw_base_dir or (ROOT_DIR / "data" / "raw")
        self.manifest = self.load_manifest()

    def load_manifest(self) -> Dict[str, Any]:
        """Loads download manifest or initializes a new one."""
        if MANIFEST_PATH.exists():
            try:
                with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"last_updated": str(datetime.utcnow()), "downloads": []}

    def save_manifest(self) -> None:
        """Saves current state to manifest."""
        self.manifest["last_updated"] = str(datetime.utcnow())
        with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
            json.dump(self.manifest, f, indent=2)

    def get_download_url(self, symbol: str, interval: str, period: str, market_type: str = "spot") -> str:
        """Constructs official data.binance.vision download URL."""
        template = SPOT_URL_TEMPLATE if market_type.lower() == "spot" else FUTURES_URL_TEMPLATE
        return template.format(symbol=symbol.upper(), interval=interval, period=period)

    def download_month(
        self,
        symbol: str,
        interval: str,
        period: str,
        market_type: str = "spot",
        force: bool = False
    ) -> Dict[str, Any]:
        """
        Downloads a single monthly zip archive.
        Checks manifest to avoid duplicate downloads unless force=True.
        """
        symbol_upper = symbol.upper()
        target_dir = self.raw_base_dir / market_type.lower() / symbol_upper / interval
        target_dir.mkdir(parents=True, exist_ok=True)

        zip_name = f"{symbol_upper}-{interval}-{period}.zip"
        zip_path = target_dir / zip_name
        data_url = self.get_download_url(symbol_upper, interval, period, market_type)
        checksum_url = f"{data_url}.CHECKSUM"

        # Check if already recorded in manifest
        existing = next((item for item in self.manifest["downloads"] if item.get("file_name") == zip_name), None)
        if existing and zip_path.exists() and not force:
            return {
                "status": "ALREADY_EXISTS",
                "zip_path": str(zip_path),
                "sha256": existing.get("sha256"),
                "details": "Skipped download, already present in manifest."
            }

        result = {
            "symbol": symbol_upper,
            "interval": interval,
            "period": period,
            "market_type": market_type,
            "file_name": zip_name,
            "zip_path": str(zip_path),
            "downloaded": False,
            "network_status": "PENDING",
            "sha256": None,
            "checksum_verified": False,
            "error": None
        }

        try:
            req = urllib.request.Request(data_url, headers={"User-Agent": "CryptoPilot-AI/1.0"})
            with urllib.request.urlopen(req, timeout=12) as response, open(zip_path, "wb") as out_f:
                out_f.write(response.read())

            result["downloaded"] = True
            result["network_status"] = "SUCCESS"
            result["sha256"] = calculate_sha256(str(zip_path))

            # Attempt checksum download
            try:
                c_req = urllib.request.Request(checksum_url, headers={"User-Agent": "CryptoPilot-AI/1.0"})
                with urllib.request.urlopen(c_req, timeout=8) as c_res:
                    c_content = c_res.read().decode("utf-8").strip()
                    expected_sha = c_content.split()[0]
                    result["expected_sha256"] = expected_sha
                    result["checksum_verified"] = (result["sha256"].lower() == expected_sha.lower())
            except Exception as c_err:
                result["checksum_verified"] = False
                result["checksum_error"] = str(c_err)

            # Update manifest
            self.manifest["downloads"].append({
                "symbol": symbol_upper,
                "interval": interval,
                "period": period,
                "market_type": market_type,
                "file_name": zip_name,
                "path": str(zip_path),
                "sha256": result["sha256"],
                "downloaded_at": str(datetime.utcnow())
            })
            self.save_manifest()

        except urllib.error.URLError as e:
            result["downloaded"] = False
            result["network_status"] = "OFFLINE_OR_RESTRICTED"
            result["error"] = f"Network access restricted: {str(e.reason)}"
        except Exception as e:
            result["downloaded"] = False
            result["network_status"] = "FAILED"
            result["error"] = str(e)

        return result

    def extract_archive(self, zip_path: str, extract_to: Optional[Path] = None) -> Optional[str]:
        """Extracts CSV from zip archive."""
        if not os.path.exists(zip_path):
            return None
        out_dir = extract_to or Path(zip_path).parent
        with zipfile.ZipFile(zip_path, "r") as z:
            csvs = [f for f in z.namelist() if f.endswith(".csv")]
            if csvs:
                z.extract(csvs[0], out_dir)
                return str(out_dir / csvs[0])
        return None
