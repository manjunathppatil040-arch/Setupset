"""
CryptoPilot AI - Real-Time Indian Market Multi-Asset Opportunity Scanner.
Features:
1. Multi-Asset Scanning:
   - Covers NIFTY 50, BANKNIFTY, FINNIFTY, RELIANCE, TCS, INFY, HDFCBANK, Index Futures, Stock Futures.
2. Multi-Timeframe Scanning:
   - 1m, 3m, 5m, 15m, 30m, 1h, 4h, 1d.
3. Categorized Setup Lists:
   - HIGH_QUALITY (Score >= 75)
   - MEDIUM_QUALITY (Score 60-74)
   - DEVELOPING (Score 45-59)
   - REJECTED (Score < 45 or conflicting models)
4. Strongest-to-Weakest Sorting & Deduplication.
"""

from typing import Dict, Any, List, Optional
from datetime import datetime, timezone
from src.data_collection.angel_one import angel_adapter
from src.prediction.ensemble_engine import ensemble_engine

DEFAULT_INDIAN_UNIVERSE = ["NIFTY50", "BANKNIFTY", "FINNIFTY", "RELIANCE", "TCS", "INFY", "HDFCBANK"]
SUPPORTED_TIMEFRAMES = ["5m", "15m", "1h", "1d"]


class IndianMarketScanner:
    """Institutional scanner for Indian equities, indices, and derivatives."""

    def __init__(self):
        self.cached_scan_results: Dict[str, Any] = {
            "high_quality": [],
            "medium_quality": [],
            "developing": [],
            "rejected": [],
            "last_scan_time": None
        }

    def scan_universe(
        self,
        instruments: Optional[List[str]] = None,
        timeframe: str = "5m"
    ) -> Dict[str, Any]:
        """Scans all configured instruments and categorizes setups."""
        symbols = instruments or DEFAULT_INDIAN_UNIVERSE
        all_setups = []

        for sym in symbols:
            try:
                feed = angel_adapter.fetch_historical_candles(sym, interval=timeframe)
                candles = feed.get("candles", [])
                if not candles or len(candles) < 20:
                    continue

                eval_res = ensemble_engine.evaluate_opportunity(sym, timeframe, candles, exchange="NSE")
                if eval_res.get("decision") in ["LONG", "SHORT"]:
                    setup_dict = {
                        "signal_id": f"CP-NSE-{sym}-{timeframe.upper()}-{datetime.now().strftime('%Y%m%d%H%M')}",
                        "symbol": sym,
                        "exchange": "NSE",
                        "market_type": "indian_equity",
                        "direction": eval_res["decision"],
                        "timeframe": timeframe,
                        "entry_price": eval_res["entry_price"],
                        "stop_loss": eval_res["stop_loss"],
                        "target_1": eval_res["target_1"],
                        "target_2": eval_res["target_2"],
                        "initial_risk_reward": eval_res["risk_reward"],
                        "strength_score": eval_res["quality_score"],
                        "verdict": eval_res["verdict"],
                        "status": "ACTIVE",
                        "patterns": [p["pattern_name"] for p in eval_res.get("patterns", [])],
                        "created_at": datetime.now(timezone.utc).isoformat()
                    }
                    all_setups.append(setup_dict)
                else:
                    all_setups.append({
                        "symbol": sym,
                        "timeframe": timeframe,
                        "direction": "NO TRADE",
                        "strength_score": eval_res.get("quality_score", 40.0),
                        "verdict": "REJECTED",
                        "reason": eval_res.get("reason", "Capital preservation")
                    })
            except Exception as e:
                continue

        # Partition into categorized lists
        high_q = [s for s in all_setups if s.get("verdict") == "HIGH_QUALITY"]
        med_q = [s for s in all_setups if s.get("verdict") == "MEDIUM_QUALITY"]
        dev_q = [s for s in all_setups if s.get("verdict") == "DEVELOPING"]
        rej = [s for s in all_setups if s.get("verdict") == "REJECTED"]

        # Sort strongest to weakest
        high_q.sort(key=lambda s: s.get("strength_score", 0), reverse=True)
        med_q.sort(key=lambda s: s.get("strength_score", 0), reverse=True)

        self.cached_scan_results = {
            "high_quality": high_q,
            "medium_quality": med_q,
            "developing": dev_q,
            "rejected": rej,
            "total_scanned": len(symbols),
            "last_scan_time": datetime.now(timezone.utc).isoformat()
        }

        return self.cached_scan_results

    def get_all_ranked(self) -> List[Dict[str, Any]]:
        """Returns unified strongest-to-weakest setup list for opportunity board."""
        if not self.cached_scan_results.get("last_scan_time"):
            self.scan_universe()

        combined = self.cached_scan_results["high_quality"] + self.cached_scan_results["medium_quality"]
        combined.sort(key=lambda s: s.get("strength_score", 0), reverse=True)
        return combined


# Global singleton
indian_scanner = IndianMarketScanner()
