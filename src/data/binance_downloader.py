"""
Binance Historical Data Downloader and Extractor.
Downloads data from https://data.binance.vision/ with SHA256 checksum verification.
If live network access is restricted or unavailable, reports the status honestly
and provides methods to process locally staged datasets and mock samples.
"""

import os
import hashlib
import zipfile
import urllib.request
import urllib.error
from typing import Optional, Tuple, Dict, Any

BINANCE_SPOT_MONTHLY_URL = "https://data.binance.vision/data/spot/monthly/klines"
BINANCE_FUTURES_MONTHLY_URL = "https://data.binance.vision/data/futures/um/monthly/klines"

# Standard 12 columns in Binance spot klines
BINANCE_KLINE_COLUMNS = [
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_volume",
    "trades_count",
    "taker_buy_base_volume",
    "taker_buy_quote_volume",
    "ignore"
]


def calculate_sha256(file_path: str) -> str:
    """Computes SHA256 hash of a file."""
    sha = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            sha.update(chunk)
    return sha.hexdigest()


class BinanceHistoricalDownloader:
    """Downloader and manager for Binance public historical data archives."""

    def __init__(self, raw_dir: str = os.path.join("data", "raw", "crypto")):
        self.raw_dir = raw_dir
        os.makedirs(self.raw_dir, exist_ok=True)

    def build_file_name(self, symbol: str, interval: str, year_month: str) -> str:
        """e.g. BTCUSDT-5m-2023-12.zip"""
        return f"{symbol.upper()}-{interval}-{year_month}.zip"

    def build_url(self, symbol: str, interval: str, year_month: str, market_type: str = "spot") -> str:
        """Builds URL pointing to data.binance.vision."""
        base_url = BINANCE_SPOT_MONTHLY_URL if market_type.lower() == "spot" else BINANCE_FUTURES_MONTHLY_URL
        filename = self.build_file_name(symbol, interval, year_month)
        return f"{base_url}/{symbol.upper()}/{interval}/{filename}"

    def download_month(
        self,
        symbol: str,
        interval: str,
        year_month: str,
        market_type: str = "spot",
        verify_checksum: bool = True
    ) -> Dict[str, Any]:
        """
        Attempts to download the specified monthly zip archive and its .CHECKSUM file from data.binance.vision.
        Returns dict with status, file path, checksum details or network error.
        """
        zip_filename = self.build_file_name(symbol, interval, year_month)
        zip_path = os.path.join(self.raw_dir, zip_filename)
        data_url = self.build_url(symbol, interval, year_month, market_type)
        checksum_url = f"{data_url}.CHECKSUM"

        result = {
            "symbol": symbol,
            "interval": interval,
            "period": year_month,
            "data_url": data_url,
            "zip_path": zip_path,
            "downloaded": False,
            "network_status": "PENDING",
            "sha256": None,
            "checksum_verified": False,
            "error": None
        }

        try:
            req = urllib.request.Request(data_url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
            with urllib.request.urlopen(req, timeout=10) as response, open(zip_path, "wb") as out_file:
                out_file.write(response.read())

            result["downloaded"] = True
            result["network_status"] = "SUCCESS"
            result["sha256"] = calculate_sha256(zip_path)

            if verify_checksum:
                try:
                    c_req = urllib.request.Request(checksum_url, headers={"User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(c_req, timeout=10) as c_res:
                        checksum_content = c_res.read().decode("utf-8").strip()
                        # Format is typically "<hash>  <filename>"
                        expected_hash = checksum_content.split()[0]
                        result["expected_sha256"] = expected_hash
                        result["checksum_verified"] = (result["sha256"].lower() == expected_hash.lower())
                except Exception as c_err:
                    result["checksum_verified"] = False
                    result["checksum_error"] = str(c_err)

        except urllib.error.URLError as e:
            result["downloaded"] = False
            result["network_status"] = "OFFLINE_OR_RESTRICTED"
            result["error"] = f"Network access restricted: {str(e.reason)}"
        except Exception as e:
            result["downloaded"] = False
            result["network_status"] = "FAILED"
            result["error"] = str(e)

        return result

    def extract_zip(self, zip_path: str, target_dir: Optional[str] = None) -> Tuple[bool, Optional[str], Optional[str]]:
        """Extracts a Binance zip archive and returns (success, extracted_csv_path, error)."""
        if not os.path.exists(zip_path):
            return False, None, f"Zip file does not exist: {zip_path}"

        target_dir = target_dir or self.raw_dir
        os.makedirs(target_dir, exist_ok=True)

        try:
            with zipfile.ZipFile(zip_path, "r") as z:
                csv_files = [f for f in z.namelist() if f.endswith(".csv")]
                if not csv_files:
                    return False, None, "No CSV found inside zip archive"
                csv_file = csv_files[0]
                z.extract(csv_file, target_dir)
                return True, os.path.join(target_dir, csv_file), None
        except Exception as e:
            return False, None, f"Extraction failed: {str(e)}"
