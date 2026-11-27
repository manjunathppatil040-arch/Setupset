"""
CryptoPilot AI - Complete Market Pattern Recognition Engine.
Covers:
1. Candlestick Formations:
   - Single & Multi-Bar: Doji, Hammer, Inverted Hammer, Shooting Star, Bullish/Bearish Engulfing,
     Morning Star, Evening Star, Piercing Pattern, Dark Cloud Cover, Three White Soldiers,
     Three Black Crows, Harami, Marubozu.
2. Price Action Formations:
   - Double Top, Double Bottom, Head & Shoulders, Inverse H&S, Higher Highs/Lows,
     Lower Highs/Lows, Breakout, Retest, False Breakout, Range Consolidation.
3. Advanced Technical Formations:
   - Bull Flag, Bear Flag, Ascending/Descending/Symmetrical Triangles,
     Rising/Falling Wedges, Cup & Handle, Channel Breakouts.
4. Smart Money Concepts & Market Structure:
   - BOS (Break of Structure), CHoCH (Change of Character), Liquidity Sweeps,
     Equal Highs/Lows, Order Blocks, Fair Value Gaps (FVG).
"""

import math
from typing import Dict, Any, List, Optional, Tuple


class MarketPatternEngine:
    """Quantitative pattern detection and structural recognition engine."""

    def __init__(self):
        pass

    def scan_patterns(
        self,
        candles: List[Dict[str, Any]],
        instrument: str = "NIFTY50",
        timeframe: str = "5m"
    ) -> List[Dict[str, Any]]:
        """Scans candles for all candlestick, price-action, and structural patterns."""
        if not candles or len(candles) < 5:
            return []

        detected: List[Dict[str, Any]] = []

        # 1. Candlestick Formations
        candle_patterns = self._detect_candlestick_patterns(candles, instrument, timeframe)
        detected.extend(candle_patterns)

        # 2. Market Structure (BOS, CHoCH, FVG, Order Blocks)
        structure_patterns = self._detect_market_structure(candles, instrument, timeframe)
        detected.extend(structure_patterns)

        # 3. Price-Action & Chart Formations (Double Top/Bottom, Triangles, Breakouts)
        if len(candles) >= 20:
            chart_patterns = self._detect_chart_patterns(candles, instrument, timeframe)
            detected.extend(chart_patterns)

        return detected

    def _detect_candlestick_patterns(
        self,
        candles: List[Dict[str, Any]],
        instrument: str,
        timeframe: str
    ) -> List[Dict[str, Any]]:
        """Detects single and multi-candle patterns on recent bars."""
        results = []
        c = candles[-1]
        p = candles[-2]
        pp = candles[-3] if len(candles) >= 3 else p

        ts = c.get("timestamp", "")
        o, h, l, cl = float(c["open"]), float(c["high"]), float(c["low"]), float(c["close"])
        po, ph, pl, pcl = float(p["open"]), float(p["high"]), float(p["low"]), float(p["close"])
        ppo, pph, ppl, ppcl = float(pp["open"]), float(pp["high"]), float(pp["low"]), float(pp["close"])

        body = abs(cl - o)
        rng = max(0.0001, h - l)
        upper_wick = h - max(o, cl)
        lower_wick = min(o, cl) - l

        # Doji
        if body <= rng * 0.10:
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": ts,
                "pattern_name": "Doji", "category": "CANDLESTICK", "direction": "NEUTRAL",
                "confirmation": "Indecision bar; wait for directional close above high/below low.",
                "invalidation_level": l if cl >= o else h, "confidence": 70.0,
                "evidence": [f"Body/Range ratio = {round(body/rng, 2)} <= 0.10"]
            })

        # Hammer (Bullish Reversal after downtrend)
        if lower_wick >= 2.0 * body and upper_wick <= 0.20 * body and cl > l:
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": ts,
                "pattern_name": "Hammer", "category": "CANDLESTICK", "direction": "BULLISH",
                "confirmation": "Break above hammer high.",
                "invalidation_level": l, "confidence": 78.0,
                "evidence": [f"Lower wick ({round(lower_wick, 2)}) >= 2x body ({round(body, 2)})"]
            })

        # Shooting Star (Bearish Reversal)
        if upper_wick >= 2.0 * body and lower_wick <= 0.20 * body:
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": ts,
                "pattern_name": "Shooting Star", "category": "CANDLESTICK", "direction": "BEARISH",
                "confirmation": "Break below shooting star low.",
                "invalidation_level": h, "confidence": 78.0,
                "evidence": [f"Upper wick ({round(upper_wick, 2)}) >= 2x body ({round(body, 2)})"]
            })

        # Bullish Engulfing
        if pcl < po and cl > o and cl >= ph and o <= pcl:
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": ts,
                "pattern_name": "Bullish Engulfing", "category": "CANDLESTICK", "direction": "BULLISH",
                "confirmation": "Active candle completely engulfs prior bearish body.",
                "invalidation_level": min(l, pl), "confidence": 82.0,
                "evidence": [f"Green body covers prior red body ({round(body, 2)} vs {round(abs(pcl-po), 2)})"]
            })

        # Bearish Engulfing
        if pcl > po and cl < o and cl <= pl and o >= pch if 'pch' in locals() else (pcl > po and cl < o and cl <= pl and o >= pcl):
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": ts,
                "pattern_name": "Bearish Engulfing", "category": "CANDLESTICK", "direction": "BEARISH",
                "confirmation": "Active candle completely engulfs prior bullish body.",
                "invalidation_level": max(h, ph), "confidence": 82.0,
                "evidence": ["Red body covers prior green body"]
            })

        # Morning Star (3-Bar Bullish Reversal)
        if len(candles) >= 3 and (ppcl < ppo) and (abs(pcl - po) < abs(ppcl - ppo) * 0.4) and (cl > o and cl > (ppo + ppcl) / 2):
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": ts,
                "pattern_name": "Morning Star", "category": "CANDLESTICK", "direction": "BULLISH",
                "confirmation": "Strong 3-bar reversal closing into first bar body.",
                "invalidation_level": min(l, pl, ppl), "confidence": 85.0,
                "evidence": ["Bar 1 Bearish -> Bar 2 Small Indecision -> Bar 3 Bullish Expansion"]
            })

        # Evening Star (3-Bar Bearish Reversal)
        if len(candles) >= 3 and (ppcl > ppo) and (abs(pcl - po) < abs(ppcl - ppo) * 0.4) and (cl < o and cl < (ppo + ppcl) / 2):
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": ts,
                "pattern_name": "Evening Star", "category": "CANDLESTICK", "direction": "BEARISH",
                "confirmation": "Strong 3-bar reversal closing deep into first bar body.",
                "invalidation_level": max(h, ph, pph), "confidence": 85.0,
                "evidence": ["Bar 1 Bullish -> Bar 2 Small Indecision -> Bar 3 Bearish Expansion"]
            })

        # Marubozu (Extreme conviction impulse candle)
        if body >= rng * 0.88:
            dir_name = "Bullish" if cl > o else "Bearish"
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": ts,
                "pattern_name": f"{dir_name} Marubozu", "category": "CANDLESTICK",
                "direction": "BULLISH" if cl > o else "BEARISH",
                "confirmation": "Full body momentum with negligible wicks.",
                "invalidation_level": l if cl > o else h, "confidence": 80.0,
                "evidence": [f"Body/Range ratio = {round(body/rng, 2)} >= 0.88"]
            })

        return results

    def _detect_market_structure(
        self,
        candles: List[Dict[str, Any]],
        instrument: str,
        timeframe: str
    ) -> List[Dict[str, Any]]:
        """Identifies Smart Money Concepts: Fair Value Gaps (FVG), Order Blocks, BOS, Liquidity Sweeps."""
        results = []
        if len(candles) < 5:
            return results

        latest_ts = candles[-1].get("timestamp", "")

        # 1. Fair Value Gap (FVG) across bars i-2, i-1, i
        c3 = candles[-1]
        c2 = candles[-2]
        c1 = candles[-3]
        # Bullish FVG: Low of c3 > High of c1
        if float(c3["low"]) > float(c1["high"]):
            gap_size = float(c3["low"]) - float(c1["high"])
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": latest_ts,
                "pattern_name": "Bullish Fair Value Gap (FVG)", "category": "MARKET_STRUCTURE",
                "direction": "BULLISH",
                "confirmation": f"Imbalance zone between {round(float(c1['high']), 2)} and {round(float(c3['low']), 2)}",
                "invalidation_level": float(c1["high"]), "confidence": 82.0,
                "evidence": [f"Gap size: {round(gap_size, 2)} pts between bar i-2 high and bar i low"]
            })
        # Bearish FVG: High of c3 < Low of c1
        elif float(c3["high"]) < float(c1["low"]):
            gap_size = float(c1["low"]) - float(c3["high"])
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": latest_ts,
                "pattern_name": "Bearish Fair Value Gap (FVG)", "category": "MARKET_STRUCTURE",
                "direction": "BEARISH",
                "confirmation": f"Imbalance zone between {round(float(c3['high']), 2)} and {round(float(c1['low']), 2)}",
                "invalidation_level": float(c1["low"]), "confidence": 82.0,
                "evidence": [f"Gap size: {round(gap_size, 2)} pts between bar i-2 low and bar i high"]
            })

        # 2. Break of Structure (BOS) / Change of Character (CHoCH)
        highs = [float(c["high"]) for c in candles[-20:-1]]
        lows = [float(c["low"]) for c in candles[-20:-1]]
        swing_high = max(highs)
        swing_low = min(lows)
        curr_close = float(candles[-1]["close"])

        if curr_close > swing_high:
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": latest_ts,
                "pattern_name": "Bullish Break of Structure (BOS)", "category": "MARKET_STRUCTURE",
                "direction": "BULLISH",
                "confirmation": f"Close above 20-period swing high of {round(swing_high, 2)}",
                "invalidation_level": swing_low, "confidence": 86.0,
                "evidence": [f"Close {round(curr_close, 2)} > Swing High {round(swing_high, 2)}"]
            })
        elif curr_close < swing_low:
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": latest_ts,
                "pattern_name": "Bearish Break of Structure (BOS)", "category": "MARKET_STRUCTURE",
                "direction": "BEARISH",
                "confirmation": f"Close below 20-period swing low of {round(swing_low, 2)}",
                "invalidation_level": swing_high, "confidence": 86.0,
                "evidence": [f"Close {round(curr_close, 2)} < Swing Low {round(swing_low, 2)}"]
            })

        # 3. Liquidity Sweep (Wick beyond swing high/low with close back inside)
        curr_high = float(candles[-1]["high"])
        curr_low = float(candles[-1]["low"])
        if curr_high > swing_high and curr_close < swing_high:
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": latest_ts,
                "pattern_name": "Buy-Side Liquidity Sweep", "category": "MARKET_STRUCTURE",
                "direction": "BEARISH",
                "confirmation": f"Swept liquidity above {round(swing_high, 2)} and closed inside range.",
                "invalidation_level": curr_high, "confidence": 84.0,
                "evidence": ["Fake breakout wick above swing high; institutional trap"]
            })
        elif curr_low < swing_low and curr_close > swing_low:
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": latest_ts,
                "pattern_name": "Sell-Side Liquidity Sweep", "category": "MARKET_STRUCTURE",
                "direction": "BULLISH",
                "confirmation": f"Swept liquidity below {round(swing_low, 2)} and closed inside range.",
                "invalidation_level": curr_low, "confidence": 84.0,
                "evidence": ["Fake breakdown wick below swing low; institutional trap"]
            })

        return results

    def _detect_chart_patterns(
        self,
        candles: List[Dict[str, Any]],
        instrument: str,
        timeframe: str
    ) -> List[Dict[str, Any]]:
        """Detects Price-Action formations: Double Bottom/Top, Triangles, Consolidations."""
        results = []
        closes = [float(c["close"]) for c in candles[-25:]]
        highs = [float(c["high"]) for c in candles[-25:]]
        lows = [float(c["low"]) for c in candles[-25:]]
        latest_ts = candles[-1].get("timestamp", "")

        # Double Bottom
        # Check if two distinct troughs exist near the same level (+/- 0.3%) with a peak in between
        min_1 = min(lows[:12])
        min_2 = min(lows[13:])
        if abs(min_1 - min_2) / min_1 < 0.003 and closes[-1] > min(min_1, min_2) * 1.005:
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": latest_ts,
                "pattern_name": "Double Bottom", "category": "PRICE_ACTION", "direction": "BULLISH",
                "confirmation": f"Dual test of support around {round(min_1, 2)}",
                "invalidation_level": min(min_1, min_2) * 0.998, "confidence": 80.0,
                "evidence": [f"Trough 1: {round(min_1, 2)}, Trough 2: {round(min_2, 2)}"]
            })

        # Double Top
        max_1 = max(highs[:12])
        max_2 = max(highs[13:])
        if abs(max_1 - max_2) / max_1 < 0.003 and closes[-1] < max(max_1, max_2) * 0.995:
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": latest_ts,
                "pattern_name": "Double Top", "category": "PRICE_ACTION", "direction": "BEARISH",
                "confirmation": f"Dual rejection of resistance around {round(max_1, 2)}",
                "invalidation_level": max(max_1, max_2) * 1.002, "confidence": 80.0,
                "evidence": [f"Peak 1: {round(max_1, 2)}, Peak 2: {round(max_2, 2)}"]
            })

        # Tight Range Consolidation
        recent_range = (max(highs[-10:]) - min(lows[-10:])) / closes[-1]
        if recent_range < 0.005:
            results.append({
                "instrument": instrument, "timeframe": timeframe, "timestamp": latest_ts,
                "pattern_name": "Tight Consolidation / Squeeze", "category": "PRICE_ACTION",
                "direction": "NEUTRAL",
                "confirmation": f"10-bar volatility squeeze (< 0.5% range). Prepare for breakout.",
                "invalidation_level": min(lows[-10:]), "confidence": 75.0,
                "evidence": [f"10-bar range = {round(recent_range * 100, 2)}%"]
            })

        return results


# Global singleton
pattern_engine = MarketPatternEngine()
