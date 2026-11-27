"""
Triple-Barrier Outcome Labeling Engine for CryptoPilot AI.
Replaces simplistic next-candle color labels with realistic event-driven barriers:
- Upper Barrier (Take-Profit based on dynamic ATR multiplier)
- Lower Barrier (Stop-Loss based on dynamic ATR multiplier)
- Time Barrier (Maximum holding horizon in bars)
Incorporates realistic trading fees, slippage, and capital preservation (NO TRADE).

Labels:
 1: LONG
-1: SHORT
 0: NO TRADE (Capital Preservation / Barrier not reached profitably)
"""

import pandas as pd
import numpy as np
from typing import Tuple


class TripleBarrierLabeler:
    """Labels financial time series using dynamic ATR triple barriers."""

    def __init__(
        self,
        pt_multiplier: float = 2.0,     # Take-Profit = 2.0 * ATR
        sl_multiplier: float = 1.5,     # Stop-Loss = 1.5 * ATR
        max_horizon_bars: int = 24,     # Time limit (e.g., 2 hours on 5m)
        maker_taker_fee: float = 0.0004, # 0.04% roundtrip taker fee
        slippage: float = 0.0001        # 0.01% slippage
    ):
        self.pt_mult = pt_multiplier
        self.sl_mult = sl_multiplier
        self.horizon = max_horizon_bars
        self.cost = (maker_taker_fee * 2) + (slippage * 2)

    def generate_labels(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Evaluates forward price path for each candle t:
        Determines whether LONG profit target or SHORT profit target is hit first
        net of trading fees and slippage before the stop-loss or time horizon expires.
        """
        data = df.copy()
        n = len(data)
        labels = np.zeros(n, dtype=int)
        realized_returns = np.zeros(n, dtype=float)

        close = data["close"].values
        high = data["high"].values
        low = data["low"].values
        atr = data["atr_14"].values

        for i in range(n - self.horizon):
            entry_price = close[i]
            cur_atr = atr[i]
            if cur_atr <= 0 or np.isnan(cur_atr):
                continue

            pt_dist = cur_atr * self.pt_mult
            sl_dist = cur_atr * self.sl_mult

            # Long barriers
            long_tp = entry_price + pt_dist
            long_sl = entry_price - sl_dist

            # Short barriers
            short_tp = entry_price - pt_dist
            short_sl = entry_price + sl_dist

            long_hit_tp, long_hit_sl = False, False
            short_hit_tp, short_hit_sl = False, False

            # Scan future window
            for step in range(1, self.horizon + 1):
                idx = i + step
                f_high = high[idx]
                f_low = low[idx]

                # Check Long
                if not long_hit_tp and not long_hit_sl:
                    if f_high >= long_tp and f_low <= long_sl:
                        # Ambiguous: conservative assumption hits stop loss
                        long_hit_sl = True
                    elif f_high >= long_tp:
                        long_hit_tp = True
                    elif f_low <= long_sl:
                        long_hit_sl = True

                # Check Short
                if not short_hit_tp and not short_hit_sl:
                    if f_low <= short_tp and f_high >= short_sl:
                        short_hit_sl = True
                    elif f_low <= short_tp:
                        short_hit_tp = True
                    elif f_high >= short_sl:
                        short_hit_sl = True

                if (long_hit_tp or long_hit_sl) and (short_hit_tp or short_hit_sl):
                    break

            # Assign label net of trading friction
            if long_hit_tp and not long_hit_sl and ((pt_dist / entry_price) > self.cost):
                labels[i] = 1 # LONG
                realized_returns[i] = (pt_dist / entry_price) - self.cost
            elif short_hit_tp and not short_hit_sl and ((pt_dist / entry_price) > self.cost):
                labels[i] = -1 # SHORT
                realized_returns[i] = (pt_dist / entry_price) - self.cost
            else:
                labels[i] = 0 # NO TRADE

        data["target_label"] = labels
        data["expected_return"] = realized_returns
        return data
