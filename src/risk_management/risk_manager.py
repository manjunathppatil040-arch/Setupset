"""
CryptoPilot AI - Volatility-Aware Risk Manager.

Calculates position sizing and stop distances from current volatility and
user-defined risk limits.  Accuracy-first: conservative sizing, never
guarantees profit.  Paper research / sizing guidance only; no order execution.

Sizing model:
    risk_amount   = account_equity * (risk_per_trade_pct / 100)
    stop_distance = max(ATR * sl_mult, entry * min_stop_pct)
    size_units    = risk_amount / stop_distance
    notional      = size_units * entry
    notional      = min(notional, account_equity * max_leverage,
                        account_equity * max_position_pct/100)
"""

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

import os


@dataclass
class RiskConfig:
    account_equity: float = float(os.environ.get("CRYPTOPILOT_ACCOUNT_EQUITY", "10000"))
    risk_per_trade_pct: float = float(os.environ.get("CRYPTOPILOT_RISK_PER_TRADE_PCT", "1.0"))   # 1% default
    max_position_pct: float = float(os.environ.get("CRYPTOPILOT_MAX_POSITION_PCT", "10.0"))      # 10% notional
    max_leverage: float = float(os.environ.get("CRYPTOPILOT_MAX_LEVERAGE", "1.0"))               # spot = 1x
    sl_mult: float = float(os.environ.get("CRYPTOPILOT_SL_MULT", "1.5"))                         # ATR stop multiplier
    min_stop_pct: float = float(os.environ.get("CRYPTOPILOT_MIN_STOP_PCT", "0.002"))             # 0.2% floor
    max_daily_loss_pct: float = float(os.environ.get("CRYPTOPILOT_MAX_DAILY_LOSS_PCT", "3.0"))
    max_open_positions: int = int(os.environ.get("CRYPTOPILOT_MAX_OPEN_POSITIONS", "5"))
    # realistic friction
    fee_pct: float = float(os.environ.get("CRYPTOPILOT_FEE_PCT", "0.04"))                        # 0.04% taker
    slippage_pct: float = float(os.environ.get("CRYPTOPILOT_SLIPPAGE_PCT", "0.01"))              # 0.01%
    spread_pct: float = float(os.environ.get("CRYPTOPILOT_SPREAD_PCT", "0.02"))                  # 0.02%


class VolatilityAwareRiskManager:
    def __init__(self, config: Optional[RiskConfig] = None):
        self.config = config or RiskConfig()

    def friction_pct(self) -> float:
        c = self.config
        return c.fee_pct + c.slippage_pct + c.spread_pct  # round-trip approximation

    def size_position(
        self,
        entry_price: float,
        stop_loss: float,
        direction: str,
        atr: Optional[float] = None,
        equity: Optional[float] = None,
        open_positions: int = 0,
    ) -> Dict[str, Any]:
        cfg = self.config
        equity = equity if equity is not None else cfg.account_equity
        if entry_price <= 0 or stop_loss <= 0:
            return {"ok": False, "reason": "invalid prices"}

        # stop distance from provided stop; fall back to ATR-based
        provided_dist = abs(entry_price - stop_loss)
        atr_dist = (atr or 0.0) * cfg.sl_mult
        min_dist = entry_price * cfg.min_stop_pct
        stop_distance = max(provided_dist, atr_dist, min_dist)
        if stop_distance <= 0:
            return {"ok": False, "reason": "zero stop distance"}

        # effective stop reflecting realistic friction
        friction_price = entry_price * self.friction_pct() / 100.0
        effective_risk_per_unit = stop_distance + friction_price

        risk_amount = equity * (cfg.risk_per_trade_pct / 100.0)
        size_units = risk_amount / effective_risk_per_unit if effective_risk_per_unit > 0 else 0.0
        notional = size_units * entry_price

        max_notional_position = equity * (cfg.max_position_pct / 100.0)
        max_notional_leverage = equity * cfg.max_leverage
        cap = min(max_notional_position, max_notional_leverage)
        if notional > cap and cap > 0:
            notional = cap
            size_units = notional / entry_price

        # concurrent position guard
        if open_positions >= cfg.max_open_positions:
            return {"ok": False, "reason": f"max_open_positions {cfg.max_open_positions} reached",
                    "size_units": 0.0, "notional": 0.0, "risk_amount": round(risk_amount, 2)}

        size_units = round(size_units, 8)
        notional = round(notional, 2)
        risk_pct_of_equity = round(risk_amount / equity * 100.0, 3) if equity else 0.0

        # break-even move to cover friction
        break_even = round(friction_price, 8)

        return {
            "ok": True,
            "size_units": size_units,
            "notional": notional,
            "risk_amount": round(risk_amount, 2),
            "risk_pct_of_equity": risk_pct_of_equity,
            "stop_distance": round(stop_distance, 8),
            "effective_risk_per_unit": round(effective_risk_per_unit, 8),
            "friction_pct_round_trip": round(self.friction_pct(), 4),
            "break_even_move": break_even,
            "leverage_used": round(notional / equity, 3) if equity else 0.0,
            "max_open_positions": cfg.max_open_positions,
        }

    def adjust_stop_for_volatility(self, entry: float, direction: str, atr: float,
                                   current_price: Optional[float] = None) -> Dict[str, Any]:
        cfg = self.config
        risk = max(atr * cfg.sl_mult, entry * cfg.min_stop_pct)
        if direction == "LONG":
            sl = entry - risk
        else:
            sl = entry + risk
        return {"stop_loss": round(sl, 8), "stop_distance": round(risk, 8), "atr": round(atr, 8)}

    def can_open_position(self, open_positions: int, daily_pnl_pct: float = 0.0) -> Dict[str, Any]:
        cfg = self.config
        if daily_pnl_pct <= -cfg.max_daily_loss_pct:
            return {"ok": False, "reason": f"daily loss limit {cfg.max_daily_loss_pct}% hit"}
        if open_positions >= cfg.max_open_positions:
            return {"ok": False, "reason": "max open positions"}
        return {"ok": True}


risk_manager = VolatilityAwareRiskManager()
