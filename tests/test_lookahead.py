"""Tests that nothing computed at time t uses information from after t (project rule: no look-ahead)."""
import pandas as pd
import pytest

from src.events import cell_median


def test_price_at_a_cell_label_uses_only_earlier_trades():
    t = pd.Series(pd.to_datetime(["2026-01-01 12:00:07", "2026-01-01 12:00:12", "2026-01-01 12:00:30"]))
    p = pd.Series([0.50, 0.60, 0.70])
    g = cell_median(t, p, pd.Timestamp("2026-01-01 12:00:00"), pd.Timestamp("2026-01-01 12:00:40"))
    assert g[pd.Timestamp("2026-01-01 12:00:10")] == 0.50  # the 12:00:12 trade must NOT show up at 12:00:10
    assert g[pd.Timestamp("2026-01-01 12:00:20")] == 0.60
    assert g[pd.Timestamp("2026-01-01 12:00:30")] == 0.70  # a trade exactly on the boundary counts for that label
    assert g[pd.Timestamp("2026-01-01 12:00:40")] == 0.70  # quiet cell carries the last price forward


def test_cells_before_first_trade_are_empty_not_back_filled():
    t = pd.Series(pd.to_datetime(["2026-01-01 12:00:25"]))
    g = cell_median(t, pd.Series([0.4]), pd.Timestamp("2026-01-01 12:00:00"), pd.Timestamp("2026-01-01 12:00:40"))
    assert g.index.min() == pd.Timestamp("2026-01-01 12:00:30")


def test_trailing_smoothing_never_uses_later_prices():
    p = pd.Series(range(20), index=pd.date_range("2026-01-01", periods=20, freq="10s"), dtype=float)
    smooth = p.rolling(6).median().dropna()
    cut = p.iloc[:12].rolling(6).median().dropna()
    assert smooth.iloc[:len(cut)].tolist() == cut.tolist()  # same values whether or not the future exists
