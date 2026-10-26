"""Tests for the fee formula: ceil(coeff x contracts x P x (1-P)) to the cent, coeff 0.07 taker / 0.0175 maker."""
import pytest

from src.analysis import fee


def test_taker_max_fee_at_50_cents():
    assert fee(1, 0.50) == pytest.approx(0.02)  # 1.75 cents rounds up to 2 cents
    assert fee(100, 0.50) == pytest.approx(1.75)  # 100 x 0.07 x 0.25 = 1.75 exactly, no spurious round-up


def test_maker_fee_is_quarter_of_taker_coefficient():
    assert fee(100, 0.50, maker=True) == pytest.approx(0.44)  # 0.4375 rounds up to 0.44


def test_fee_is_symmetric_and_shrinks_at_extremes():
    assert fee(100, 0.20) == fee(100, 0.80)
    assert fee(100, 0.97) < fee(100, 0.50)


def test_rounds_up_never_down():
    assert fee(1, 0.99) == pytest.approx(0.01)  # 0.000693 still costs a cent


def test_multiplier_scales_fee():
    assert fee(100, 0.50, multiplier=2) == pytest.approx(3.50)
