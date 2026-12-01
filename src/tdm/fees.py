"""Kalshi trade fee for ATP/WTA markets.
- taker fee = ceil(0.07 * C * P * (1 - P)); maker fee = ceil(0.0175 * C * P * (1 - P)).
- C = contracts, P = price in dollars. Rounding unit is a parameter (default one cent).
- The coefficients are user-supplied and secondary-sourced as of 2026-11-30; the official fee-schedule PDF could not be read (HTTP 429).
  Official rounding (docs) is up to 0.000001 dollars per trade with a per-order rebate, so the one-cent rounding here is an upper bound.
"""
import math

import numpy as np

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


# Args: price_cents (array) taker or maker price in cents; contracts (array|float) contracts per print; coefficient (float) fee coefficient (0.07 taker, 0.0175 maker);
#       round_up (bool) round each print's fee up to a whole cent (upper bound), else leave it unrounded.
# Returns: array, fee per print in cents = coefficient * contracts * P * (1 - P) x 100, with P = price_cents / 100.
# Modifies: nothing.
# Goal: vectorised fee for the tape study; the same formula as trade_fee, in cents, with the unrounded variant.
def fee_cents(price_cents, contracts, coefficient, round_up=False):
    fee = coefficient * np.asarray(contracts, float) * np.asarray(price_cents, float) * (100 - np.asarray(price_cents, float)) / 100
    return np.ceil(np.round(fee, 9)) if round_up else fee
