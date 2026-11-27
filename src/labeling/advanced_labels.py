"""
CryptoPilot AI - Advanced Triple-Barrier Labeling System.
Features:
1. Triple-Barrier Method (Marcos Lopez de Prado inspired):
   - Upper Barrier: Entry + (Target Multiplier * ATR)
   - Lower Barrier: Entry - (Stop Loss Multiplier * ATR)
   - Time Barrier: Maximum holding period in bars (e.g. 12 bars)
2. Path-Dependent Excursion Analysis:
   - Maximum Favorable Excursion (MFE): Best profit reached during trade lifetime.
   - Maximum Adverse Excursion (MAE): Worst drawdown experienced during trade lifetime.
   - First touch barrier determines label (1 = Target Hit, -1 = Stop Hit, 0 = Time Expired).
3. Strict Temporal Separation:
   - Features computed on t <= t_0. Barriers evaluated strictly on t_0 < t <= t_0 + H.
"""

from typing import Dict, Any, List, Optional, Tuple


class TripleBarrierLabeler:
    """Quantitative labeling engine using dynamic ATR barriers."""

    def __init__(
        self,
        target_atr_multiple: float = 2.0,
        stop_atr_multiple: float = 1.5,
        max_holding_bars: int = 12
    ):
        self.target_mult = target_atr_multiple
        self.stop_mult = stop_atr_multiple
        self.max_bars = max_holding_bars

    def compute_barriers(
        self,
        candles: List[Dict[str, Any]],
        entry_idx: int,
        atr: float,
        direction: str = "LONG"
    ) -> Dict[str, Any]:
        """
        Computes triple barrier outcome from entry_idx forward without lookahead leakage.
        """
        if entry_idx >= len(candles) - 1 or atr <= 0:
            return {"label": 0, "mfe": 0.0, "mae": 0.0, "ret": 0.0, "barrier_hit": "NONE"}

        entry_candle = candles[entry_idx]
        entry_price = float(entry_candle["close"])

        if direction == "LONG":
            target_price = entry_price + (self.target_mult * atr)
            stop_price = entry_price - (self.stop_mult * atr)
        else:
            target_price = entry_price - (self.target_mult * atr)
            stop_price = entry_price + (self.stop_mult * atr)

        mfe = 0.0
        mae = 0.0
        label = 0
        barrier_hit = "TIME_EXPIRY"
        exit_price = entry_price

        horizon_end = min(len(candles), entry_idx + 1 + self.max_bars)

        for i in range(entry_idx + 1, horizon_end):
            c = candles[i]
            h = float(c["high"])
            l = float(c["low"])
            cl = float(c["close"])

            if direction == "LONG":
                favorable = max(0.0, (h - entry_price) / entry_price)
                adverse = max(0.0, (entry_price - l) / entry_price)
            else:
                favorable = max(0.0, (entry_price - l) / entry_price)
                adverse = max(0.0, (h - entry_price) / entry_price)

            mfe = max(mfe, favorable)
            mae = max(mae, adverse)

            # Check Stop Loss first (conservative evaluation)
            if (direction == "LONG" and l <= stop_price) or (direction == "SHORT" and h >= stop_price):
                label = -1
                barrier_hit = "STOP_LOSS"
                exit_price = stop_price
                break

            # Check Target
            if (direction == "LONG" and h >= target_price) or (direction == "SHORT" and l <= target_price):
                label = 1
                barrier_hit = "TARGET"
                exit_price = target_price
                break

            exit_price = cl

        realized_return = ((exit_price - entry_price) / entry_price) if direction == "LONG" else ((entry_price - exit_price) / entry_price)

        return {
            "entry_index": entry_idx,
            "entry_price": round(entry_price, 2),
            "target_price": round(target_price, 2),
            "stop_price": round(stop_price, 2),
            "label": label,
            "barrier_hit": barrier_hit,
            "mfe_pct": round(mfe * 100.0, 2),
            "mae_pct": round(mae * 100.0, 2),
            "realized_return_pct": round(realized_return * 100.0, 2)
        }


# Global singleton
triple_barrier_labeler = TripleBarrierLabeler()
