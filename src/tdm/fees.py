"""Kalshi trade fee for ATP/WTA markets (USER-SUPPLIED formula, UNVERIFIED against official sources).
- taker fee = ceil(0.07 * C * P * (1 - P)); maker fee = ceil(0.0175 * C * P * (1 - P)).
- C = contracts, P = price in dollars. Rounding unit is a parameter (default one cent).
- Official page kalshi.com/fee-schedule was blocked (HTTP 429); see RESEARCH_LOG.md.
"""
import math

TAKER_RATE = 0.07
MAKER_RATE = 0.0175


# Args: contracts (int), price (float, dollars in [0, 1]), maker (bool), unit (float, rounding unit in dollars)
# Returns: float, fee in dollars rounded up to a multiple of `unit`.
# Modifies: nothing.
# Goal: apply the user-supplied quadratic fee; rounding up uses a small tolerance so float noise does not add a unit.
def trade_fee(contracts, price, maker=False, unit=0.01):
    if contracts < 0 or not 0 <= price <= 1:
        raise ValueError("contracts must be >= 0 and price in [0, 1]")
    rate = MAKER_RATE if maker else TAKER_RATE
    raw = rate * contracts * price * (1 - price)
    return round(math.ceil(round(raw / unit, 9)) * unit, 10)
