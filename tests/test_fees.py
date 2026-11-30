"""Tests for tdm.fees.trade_fee (user-supplied formula; 3 worked examples, edges)."""
import pytest

from tdm.fees import trade_fee


def test_worked_examples():
    # 100 contracts at 0.50: 0.07*100*0.25 = 1.75 taker; 0.0175*100*0.25 = 0.4375 -> 0.44 maker
    assert trade_fee(100, 0.50) == 1.75
    assert trade_fee(100, 0.50, maker=True) == 0.44
    # 10 contracts at 0.30: 0.07*10*0.21 = 0.147 -> 0.15
    assert trade_fee(10, 0.30) == 0.15


def test_lower_bounds_per_100_contracts():
    # at 0.01: taker 0.0693 -> 0.07, maker 0.0173 -> 0.02
    assert trade_fee(100, 0.01) == 0.07
    assert trade_fee(100, 0.01, maker=True) == 0.02


def test_edges():
    assert trade_fee(0, 0.5) == 0
    assert trade_fee(100, 0) == 0 and trade_fee(100, 1) == 0
    assert trade_fee(1, 0.5, unit=0.0001) == 0.0175
    with pytest.raises(ValueError):
        trade_fee(1, 1.5)
