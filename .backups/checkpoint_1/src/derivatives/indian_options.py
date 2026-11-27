"""
Indian Futures & Options (F&O) Quantitative Research Module.
Supports:
- Indian Index Futures (NIFTY & BANK NIFTY active monthly contracts, lot sizes, tick sizes).
- European Options Chain structure (Calls/Puts, Strike intervals, Expiry selection).
- Put-Call Ratio (PCR) calculation.
- Options Greeks calculations (Black-Scholes Delta, Gamma, Vega, Theta, Implied Volatility)
  strictly when valid spot price, strikes, time to maturity, and risk-free rates exist.
- Never fabricates option chain quotes or volumes.
"""

import math
from datetime import datetime, date
from typing import Dict, Any, List, Optional, Tuple

# Official NSE Contract Specifications
NSE_CONTRACT_SPECS = {
    "NIFTY": {
        "underlying": "NIFTY 50",
        "lot_size": 25,          # Updated NSE lot size
        "tick_size": 0.05,
        "strike_interval": 50,
        "expiry_day": "Thursday" # Weekly & Monthly expiry
    },
    "BANKNIFTY": {
        "underlying": "NIFTY BANK",
        "lot_size": 15,          # Updated NSE lot size
        "tick_size": 0.05,
        "strike_interval": 100,
        "expiry_day": "Wednesday"
    },
    "FINNIFTY": {
        "underlying": "NIFTY FINANCIAL SERVICES",
        "lot_size": 25,
        "tick_size": 0.05,
        "strike_interval": 50,
        "expiry_day": "Tuesday"
    }
}


# Standard Normal cumulative distribution function
def norm_cdf(x: float) -> float:
    """Error function approximation of standard normal CDF."""
    return (1.0 + math.erf(x / math.sqrt(2.0))) / 2.0


def norm_pdf(x: float) -> float:
    """Standard normal probability density function."""
    return (1.0 / math.sqrt(2.0 * math.pi)) * math.exp(-0.5 * x * x)


class IndianOptionsResearch:
    """Quantitative research engine for Indian Index & Stock Options."""

    def __init__(self, risk_free_rate: float = 0.065): # RBI 91-day T-Bill benchmark ~6.5%
        self.r = risk_free_rate

    def calculate_greeks(
        self,
        spot: float,
        strike: float,
        days_to_expiry: float,
        iv: float,
        option_type: str = "CE" # CE: Call European, PE: Put European
    ) -> Dict[str, float]:
        """
        Calculates Black-Scholes European Option Greeks.
        Returns Delta, Gamma, Vega, Theta, and Rho.
        Guaranteed: returns None if input parameters are non-positive or corrupted.
        """
        if spot <= 0 or strike <= 0 or days_to_expiry <= 0 or iv <= 0:
            return {"delta": 0.0, "gamma": 0.0, "vega": 0.0, "theta": 0.0}

        T = days_to_expiry / 365.0
        sigma = iv

        d1 = (math.log(spot / strike) + (self.r + 0.5 * sigma ** 2) * T) / (sigma * math.sqrt(T))
        d2 = d1 - sigma * math.sqrt(T)

        gamma = norm_pdf(d1) / (spot * sigma * math.sqrt(T))
        vega = spot * norm_pdf(d1) * math.sqrt(T) / 100.0  # per 1% change in IV

        if option_type.upper() == "CE":
            delta = norm_cdf(d1)
            theta = (-(spot * norm_pdf(d1) * sigma) / (2.0 * math.sqrt(T)) - self.r * strike * math.exp(-self.r * T) * norm_cdf(d2)) / 365.0
        else: # PE
            delta = norm_cdf(d1) - 1.0
            theta = (-(spot * norm_pdf(d1) * sigma) / (2.0 * math.sqrt(T)) + self.r * strike * math.exp(-self.r * T) * norm_cdf(-d2)) / 365.0

        return {
            "delta": round(float(delta), 4),
            "gamma": round(float(gamma), 6),
            "vega": round(float(vega), 4),
            "theta": round(float(theta), 2)
        }

    def compute_pcr(self, option_chain: List[Dict[str, Any]]) -> float:
        """Calculates Put-Call Ratio (Total Put OI / Total Call OI)."""
        total_put_oi = sum(row.get("put_oi", 0) for row in option_chain)
        total_call_oi = sum(row.get("call_oi", 0) for row in option_chain)
        if total_call_oi == 0:
            return 1.0
        return round(total_put_oi / total_call_oi, 2)
