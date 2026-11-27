"""
CryptoPilot AI - Multi-Strategy Setup Engine.

Simultaneously evaluates multiple strategies on completed candles for BOTH
LONG and SHORT directions, produces ranked setups with explanations, conflict
detection, invalidation conditions, multi-timeframe confirmation, and
volatility-aware brackets.  No trade is fabricated: a strategy must genuinely
trigger and pass per-strategy + per-regime thresholds.

Strategies:
    TREND_FOLLOWING, BREAKOUT, BREAKDOWN, PULLBACK, REVERSAL, MOMENTUM,
    VOLATILITY_EXPANSION, RANGE_BOUND, MTF
"""

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from src.features import technical as ta
from src.features.pattern_engine import pattern_engine
from src.prediction.market_regime import detect_regime, REGIME_SCORE_MULTIPLIER

LONG = "LONG"
SHORT = "SHORT"

STRATEGIES = [
    "TREND_FOLLOWING", "BREAKOUT", "BREAKDOWN", "PULLBACK", "REVERSAL",
    "MOMENTUM", "VOLATILITY_EXPANSION", "RANGE_BOUND", "MTF",
]

# Per-strategy minimum quality threshold (before regime multiplier).
STRATEGY_THRESHOLD = {
    "TREND_FOLLOWING": 60.0,
    "BREAKOUT": 62.0,
    "BREAKDOWN": 62.0,
    "PULLBACK": 58.0,        # early-stage; doesn't require extreme strength
    "REVERSAL": 60.0,
    "MOMENTUM": 60.0,
    "VOLATILITY_EXPANSION": 58.0,
    "RANGE_BOUND": 58.0,
    "MTF": 62.0,
}

# Per-strategy risk profile.
STRATEGY_RR = {s: 1.8 for s in STRATEGIES}
STRATEGY_RR["VOLATILITY_EXPANSION"] = 2.2
STRATEGY_RR["RANGE_BOUND"] = 1.5
STRATEGY_RR["REVERSAL"] = 1.6


@dataclass
class SetupCandidate:
    symbol: str
    exchange: str
    market_type: str
    timeframe: str
    direction: str               # LONG / SHORT
    strategy: str
    created_at_bar: str
    entry_price: float
    entry_zone: List[float]
    stop_loss: float
    target_1: float
    target_2: float
    target_3: float
    risk_reward: float
    atr: float
    quality_score: float
    raw_score: float
    threshold: float
    regime: str
    regime_confidence: float
    confidence: float = 0.0
    calibrated_probability: Optional[float] = None
    early_stage: bool = False
    mtf_confirmed: bool = False
    mtf_detail: Dict[str, Any] = field(default_factory=dict)
    explanation: List[str] = field(default_factory=list)
    invalidation: List[str] = field(default_factory=list)
    risks: List[str] = field(default_factory=list)
    conflicts: List[str] = field(default_factory=list)
    unusual_activity: Optional[Dict[str, Any]] = None
    model_confirmation: Optional[Dict[str, Any]] = None
    setup_age_bars: int = 0
    status: str = "WATCHLIST"      # WATCHLIST | ACTIVE | TRIGGERED | ... lifecycle
    source_bar: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- helpers
def _df(candles: List[Dict[str, Any]]) -> Optional[pd.DataFrame]:
    if not candles or len(candles) < 50:
        return None
    d = pd.DataFrame(candles)
    for col in ["open", "high", "low", "close", "volume"]:
        if col not in d.columns:
            d[col] = 0.0
        d[col] = pd.to_numeric(d[col], errors="coerce")
    d = d.dropna(subset=["open", "high", "low", "close"]).reset_index(drop=True)
    return d if len(d) >= 50 else None


def _bar_timestamp(candles: List[Dict[str, Any]]) -> Optional[str]:
    return str(candles[-1].get("timestamp")) if candles else None


def _atr(df: pd.DataFrame, period: int = 14) -> float:
    val = ta.atr(df["high"].astype(float), df["low"].astype(float), df["close"].astype(float), period).iloc[-1]
    return float(val) if np.isfinite(val) and val > 0 else 0.0


def _rsi(df: pd.DataFrame, period: int = 14) -> float:
    return float(ta.rsi(df["close"].astype(float), period).iloc[-1])


def _brackets(entry: float, atr: float, direction: str, rr: float, tick: float = 1e-8):
    risk = max(atr * 1.5, entry * 0.0015)
    if direction == LONG:
        sl = entry - risk
        tp1 = entry + risk * rr
        tp2 = entry + risk * rr * 1.6
        tp3 = entry + risk * rr * 2.4
    else:
        sl = entry + risk
        tp1 = entry - risk * rr
        tp2 = entry - risk * rr * 1.6
        tp3 = entry - risk * rr * 2.4
    return float(sl), float(tp1), float(tp2), float(tp3), float(risk)


# --------------------------------------------------------------------------- conflicts
def detect_conflicts(df: pd.DataFrame, direction: str, regime_info: Dict[str, Any],
                     mtf: Dict[str, Any], model_confirmation: Optional[Dict[str, Any]]) -> List[str]:
    conflicts: List[str] = []
    close = df["close"].astype(float)
    ema9 = ta.ema(close, 9).iloc[-1]
    ema21 = ta.ema(close, 21).iloc[-1]
    ema50 = ta.ema(close, 50).iloc[-1]
    rsi = _rsi(df)
    macd_line, _, macd_hist = ta.macd(close)
    hist = float(macd_hist.iloc[-1])

    bull_trend = ema9 > ema21 > ema50
    bear_trend = ema9 < ema21 < ema50

    if direction == LONG and bear_trend:
        conflicts.append("Higher-order EMA structure is bearish against a LONG setup.")
    if direction == SHORT and bull_trend:
        conflicts.append("Higher-order EMA structure is bullish against a SHORT setup.")
    if direction == LONG and rsi >= 75:
        conflicts.append(f"RSI {rsi:.1f} overbought; long entry risk of pullback.")
    if direction == SHORT and rsi <= 25:
        conflicts.append(f"RSI {rsi:.1f} oversold; short entry risk of bounce.")
    if direction == LONG and hist < 0:
        conflicts.append("MACD histogram is negative against a LONG.")
    if direction == SHORT and hist > 0:
        conflicts.append("MACD histogram is positive against a SHORT.")
    if mtf and mtf.get("conflict"):
        conflicts.append(mtf["conflict"])
    if mtf and not mtf.get("confirmed", True):
        conflicts.append("Multi-timeframe confirmation is not aligned.")
    if regime_info.get("regime") == "UNCERTAIN":
        conflicts.append("Market regime is UNCERTAIN; conviction reduced.")
    if model_confirmation and model_confirmation.get("available"):
        md = str(model_confirmation.get("direction", "")).upper()
        if md == ("SHORT" if direction == LONG else "LONG"):
            conflicts.append(f"ML ensemble points {md} against a {direction} setup.")
        elif md == "NO_TRADE":
            conflicts.append("ML ensemble recommends NO_TRADE.")
    return conflicts


# --------------------------------------------------------------------------- multi-timeframe
def _htf_trend(htf_candles: List[Dict[str, Any]]) -> str:
    d = _df(htf_candles)
    if d is None or len(d) < 50:
        return "NEUTRAL"
    close = d["close"].astype(float)
    ema9 = ta.ema(close, 9).iloc[-1]
    ema21 = ta.ema(close, 21).iloc[-1]
    ema50 = ta.ema(close, 50).iloc[-1]
    last = float(close.iloc[-1])
    if last > ema9 > ema21 > ema50:
        return LONG
    if last < ema9 < ema21 < ema50:
        return SHORT
    return "NEUTRAL"


def check_mtf(direction: str, mtf_candles: Optional[Dict[str, List[Dict[str, Any]]]]) -> Dict[str, Any]:
    """Multi-timeframe confirmation: higher timeframes must not strongly oppose."""
    if not mtf_candles:
        return {"confirmed": True, "available": False, "detail": {}}
    detail: Dict[str, str] = {}
    opposes = 0
    aligns = 0
    checked = 0
    opposite = SHORT if direction == LONG else LONG
    for tf, candles in mtf_candles.items():
        trend = _htf_trend(candles)
        detail[tf] = trend
        if len(candles or []) < 50:
            continue
        checked += 1
        if trend == direction:
            aligns += 1
        elif trend == opposite:
            opposes += 1
    if checked == 0:
        return {"confirmed": True, "available": False, "detail": detail}
    confirmed = opposes == 0
    conflict = None
    if opposes > 0:
        conflict = f"Higher timeframes oppose: {opposes}/{checked} against {direction}."
    return {
        "confirmed": confirmed,
        "available": True,
        "aligns": aligns,
        "opposes": opposes,
        "checked": checked,
        "conflict": conflict,
        "detail": detail,
    }


# --------------------------------------------------------------------------- engine
class StrategyEngine:
    """Evaluates all strategies and returns ranked setups + watchlist."""

    def __init__(self, sl_mult: float = 1.5, min_threshold: float = 60.0):
        self.sl_mult = sl_mult
        self.min_threshold = min_threshold

    # -- per-strategy raw detection
    def _raw(self, df: pd.DataFrame, direction: str) -> Dict[str, Dict[str, Any]]:
        close = df["close"].astype(float)
        high = df["high"].astype(float)
        low = df["low"].astype(float)
        volume = df["volume"].astype(float).fillna(0.0)
        last = float(close.iloc[-1])
        prev_close = float(close.iloc[-2])

        ema9 = ta.ema(close, 9).iloc[-1]
        ema21 = ta.ema(close, 21).iloc[-1]
        ema50 = ta.ema(close, 50).iloc[-1]
        rsi = _rsi(df)
        macd_line, _, macd_hist = ta.macd(close)
        hist = float(macd_hist.iloc[-1])
        hist_prev = float(macd_hist.iloc[-2]) if len(macd_hist) >= 2 else 0.0
        roc5 = float(close.pct_change(5).iloc[-1])
        roc10 = float(close.pct_change(10).iloc[-1])
        atr = _atr(df)
        atr_pct = atr / last if last else 0.0

        # 20-bar structure
        look = 20
        recent_high = float(high.iloc[-look - 1:-1].max())
        recent_low = float(low.iloc[-look - 1:-1].min())
        range_mid = (recent_high + recent_low) / 2.0
        avg_vol = float(volume.iloc[-21:-1].mean()) if len(volume) >= 21 else float(volume.mean())
        vol_ratio = float(volume.iloc[-1]) / avg_vol if avg_vol > 0 else 1.0

        # candle anatomy
        o = float(df["open"].iloc[-1])
        h = float(high.iloc[-1])
        l = float(low.iloc[-1])
        rng = max(h - l, 1e-9)
        body = abs(last - o)
        bullish_candle = last > o
        lower_wick = (min(o, last) - l) / rng
        upper_wick = (h - max(o, last)) / rng

        # volatility squeeze
        atr_series = ta.atr(high, low, close, 14)
        atr_pct_series = (atr_series / close).replace([np.inf, -np.inf], np.nan)
        vol_median = float(atr_pct_series.rolling(50).median().iloc[-1]) if len(atr_pct_series) >= 50 else atr_pct
        vol_median = vol_median if vol_median > 0 else atr_pct or 1e-9
        squeezed = atr_pct <= vol_median * 0.7

        is_long = direction == LONG

        # --- pattern signals from pattern engine
        try:
            patterns = pattern_engine.scan_patterns(
                df.tail(60).to_dict("records"), instrument="", timeframe=""
            )
        except Exception:
            patterns = []
        want_dir = "BULLISH" if is_long else "BEARISH"
        pat_hit = any(p.get("direction") == want_dir for p in patterns)

        results: Dict[str, Dict[str, Any]] = {}

        # TREND_FOLLOWING
        trend_bull = last > ema9 > ema21 > ema50
        trend_bear = last < ema9 < ema21 < ema50
        trend_ok = trend_bull if is_long else trend_bear
        mom = roc10 > 0 if is_long else roc10 < 0
        results["TREND_FOLLOWING"] = {
            "triggered": bool(trend_ok and mom),
            "early": bool(trend_ok and not mom),
            "score": (25 if trend_ok else 5) + (15 if mom else 5),
            "reasons": (["EMA 9/21/50 aligned"] if trend_ok else []) + (["positive momentum"] if mom else []),
        }

        # BREAKOUT (long only truly, but allow upside breakout)
        bo = last > recent_high and vol_ratio >= 1.15 and (is_long)
        results["BREAKOUT"] = {
            "triggered": bool(bo),
            "early": bool(last > recent_high * 0.998 and vol_ratio >= 1.05 and is_long),
            "score": (30 if last > recent_high else 8) + (12 if vol_ratio >= 1.15 else 5),
            "reasons": (["breaking 20-bar high"] if last > recent_high else []) + (["volume expansion"] if vol_ratio >= 1.15 else []),
        }

        # BREAKDOWN (short)
        bd = last < recent_low and vol_ratio >= 1.15 and (not is_long)
        results["BREAKDOWN"] = {
            "triggered": bool(bd),
            "early": bool(last < recent_low * 1.002 and vol_ratio >= 1.05 and not is_long),
            "score": (30 if last < recent_low else 8) + (12 if vol_ratio >= 1.15 else 5),
            "reasons": (["breaking 20-bar low"] if last < recent_low else []) + (["volume expansion"] if vol_ratio >= 1.15 else []),
        }

        # PULLBACK: in trend, price retraces toward EMA21/50 then resumes
        in_trend = trend_ok
        near_ema = abs(last - ema21) / last <= 0.01 or abs(last - ema50) / last <= 0.012
        resume = (last > prev_close) if is_long else (last < prev_close)
        results["PULLBACK"] = {
            "triggered": bool(in_trend and near_ema and resume),
            "early": bool(in_trend and near_ema),
            "score": (22 if in_trend else 5) + (10 if near_ema else 3) + (8 if resume else 3),
            "reasons": (["trend intact"] if in_trend else []) + (["pulled back to dynamic support"] if near_ema else []) + (["momentum resuming"] if resume else []),
        }

        # REVERSAL
        if is_long:
            rev_ok = rsi <= 32 and (lower_wick >= 0.3 or pat_hit) and last > o
            rev_early = rsi <= 38
        else:
            rev_ok = rsi >= 68 and (upper_wick >= 0.3 or pat_hit) and last < o
            rev_early = rsi >= 62
        results["REVERSAL"] = {
            "triggered": bool(rev_ok),
            "early": bool(rev_early and not rev_ok),
            "score": (18 if (rsi <= 32 or rsi >= 68) else 6) + (12 if (lower_wick >= 0.3 or upper_wick >= 0.3) else 4) + (8 if pat_hit else 3),
            "reasons": (["extreme RSI"] if (rsi <= 32 or rsi >= 68) else []) + (["reversal wick/pattern"] if (lower_wick >= 0.3 or upper_wick >= 0.3 or pat_hit) else []),
        }

        # MOMENTUM
        if is_long:
            mom_ok = roc5 > 0 and hist > 0 and hist > hist_prev
        else:
            mom_ok = roc5 < 0 and hist < 0 and hist < hist_prev
        results["MOMENTUM"] = {
            "triggered": bool(mom_ok),
            "early": bool((roc5 > 0 if is_long else roc5 < 0) and (hist > 0 if is_long else hist < 0)),
            "score": (16 if (roc5 > 0 if is_long else roc5 < 0) else 4) + (14 if (hist > 0 if is_long else hist < 0) else 4) + (8 if (hist > hist_prev if is_long else hist < hist_prev) else 3),
            "reasons": (["positive ROC"] if (roc5 > 0 if is_long else roc5 < 0) else []) + (["MACD expanding"] if mom_ok else []),
        }

        # VOLATILITY_EXPANSION
        if is_long:
            ve_ok = squeezed and last > recent_high and vol_ratio >= 1.1
        else:
            ve_ok = squeezed and last < recent_low and vol_ratio >= 1.1
        results["VOLATILITY_EXPANSION"] = {
            "triggered": bool(ve_ok),
            "early": bool(squeezed),
            "score": (18 if squeezed else 5) + (14 if (last > recent_high or last < recent_low) else 5) + (8 if vol_ratio >= 1.1 else 4),
            "reasons": (["volatility squeeze release"] if squeezed else []) + (["range break"] if (last > recent_high or last < recent_low) else []) + (["volume confirming"] if vol_ratio >= 1.1 else []),
        }

        # RANGE_BOUND (mean reversion at range edge in ranging market)
        if is_long:
            rb_ok = last <= recent_low * 1.005 and rsi <= 45
        else:
            rb_ok = last >= recent_high * 0.995 and rsi >= 55
        results["RANGE_BOUND"] = {
            "triggered": bool(rb_ok),
            "early": bool((last <= range_mid if is_long else last >= range_mid)),
            "score": (18 if (last <= recent_low or last >= recent_high) else 6) + (10 if (rsi <= 45 or rsi >= 55) else 5),
            "reasons": (["at range edge"] if (last <= recent_low or last >= recent_high) else []) + (["RSI favorable"] if (rsi <= 45 or rsi >= 55) else []),
        }

        return results

    def evaluate(
        self,
        symbol: str,
        exchange: str,
        market_type: str,
        timeframe: str,
        candles: List[Dict[str, Any]],
        *,
        mtf_candles: Optional[Dict[str, List[Dict[str, Any]]]] = None,
        model_confirmation: Optional[Dict[str, Any]] = None,
        tick_size: float = 1e-8,
        regime_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Run all strategies for both directions; return setups + watchlist."""
        df = _df(candles)
        if df is None:
            return {"setups": [], "watchlist": [], "regime": {"regime": "UNCERTAIN"}, "rejected": "insufficient_data"}

        regime_info = detect_regime(candles)
        if regime_override:
            regime_info["regime"] = regime_override
        regime = regime_info["regime"]
        regime_mult = regime_info.get("score_multiplier", REGIME_SCORE_MULTIPLIER.get(regime, 1.0))
        suggested = regime_info.get("suggested_strategies", [])

        last = float(df["close"].iloc[-1])
        atr = _atr(df)
        bar_ts = _bar_timestamp(candles)
        entry_zone = [round(last - atr * 0.15, 8), round(last + atr * 0.15, 8)]

        setups: List[Dict[str, Any]] = []
        watchlist: List[Dict[str, Any]] = []

        for direction in (LONG, SHORT):
            raw = self._raw(df, direction)
            mtf = check_mtf(direction, mtf_candles)
            conflicts = detect_conflicts(df, direction, regime_info, mtf, model_confirmation)

            for strategy, info in raw.items():
                if not info["triggered"] and not info["early"]:
                    continue

                # Regime-aware strategy selection: skip strategies not suited to regime
                # unless triggered strongly. Keep conservative fallback.
                if suggested and strategy not in suggested and not info["triggered"]:
                    continue

                base = info["score"] * 1.8
                # MTF bonus
                if mtf.get("confirmed") and mtf.get("available"):
                    base += 6
                if strategy == "MTF" or (mtf.get("aligns", 0) >= 1):
                    pass
                # ML confirmation bonus
                if model_confirmation and model_confirmation.get("available"):
                    md = str(model_confirmation.get("direction", "")).upper()
                    if md == direction:
                        base += min(10, model_confirmation.get("quality_score", 50) * 0.1)
                    elif md == ("SHORT" if direction == LONG else "LONG"):
                        base -= 8
                # conflict penalty
                base -= len(conflicts) * 2
                # regime multiplier
                score = max(0.0, min(100.0, base * regime_mult))

                threshold = STRATEGY_THRESHOLD.get(strategy, self.min_threshold)
                rr = STRATEGY_RR.get(strategy, 1.8)
                sl, tp1, tp2, tp3, risk = _brackets(last, atr, direction, rr, tick_size)
                risk_reward = round((tp1 - last) / risk, 2) if direction == LONG else round((last - tp1) / risk, 2)
                if risk_reward < 1.3:
                    continue

                explanation = list(info["reasons"])
                explanation.append(f"Regime {regime} (x{regime_mult:.2f})")
                if mtf.get("available"):
                    explanation.append("MTF aligned" if mtf.get("confirmed") else "MTF conflict")
                if model_confirmation and model_confirmation.get("available"):
                    explanation.append(f"ML {model_confirmation.get('direction')} @ {model_confirmation.get('confidence',0):.0%}")

                invalidation = [
                    f"Close {'below' if direction == LONG else 'above'} stop {sl:.6f}.",
                    "Opposing structure breaks (EMA reversal / breakout fails).",
                    "ML ensemble flips to opposite direction.",
                ]
                risks = list(conflicts) or ["No major conflicts detected; normal market risk applies."]

                cand = SetupCandidate(
                    symbol=symbol.upper(), exchange=exchange.upper(), market_type=market_type.lower(),
                    timeframe=timeframe.lower(), direction=direction, strategy=strategy,
                    created_at_bar=bar_ts or "", entry_price=float(last), entry_zone=entry_zone,
                    stop_loss=sl, target_1=tp1, target_2=tp2, target_3=tp3, risk_reward=risk_reward,
                    atr=atr, quality_score=round(score, 1), raw_score=round(base, 1), threshold=threshold,
                    regime=regime, regime_confidence=regime_info.get("confidence", 0.5),
                    confidence=round(min(0.99, score / 100.0), 3), calibrated_probability=None,
                    early_stage=bool(info["early"] and not info["triggered"]),
                    mtf_confirmed=bool(mtf.get("confirmed")), mtf_detail=mtf,
                    explanation=explanation, invalidation=invalidation, risks=risks, conflicts=conflicts,
                    model_confirmation=model_confirmation, source_bar=bar_ts,
                )

                if score >= threshold and info["triggered"] and not (mtf.get("opposes", 0) >= 2):
                    cand.status = "ACTIVE"
                    setups.append(cand.to_dict())
                else:
                    cand.status = "WATCHLIST"
                    watchlist.append(cand.to_dict())

        setups.sort(key=lambda s: s["quality_score"], reverse=True)
        watchlist.sort(key=lambda s: s["quality_score"], reverse=True)
        return {"setups": setups, "watchlist": watchlist, "regime": regime_info, "rejected": None}


strategy_engine = StrategyEngine()
