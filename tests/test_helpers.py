"""Tests for the shared helpers: clustered bootstrap, per-contract fees, the trade-tape loader, the crossing counter and the crossed-book fill check."""
import gzip
import json

import numpy as np
import pandas as pd
import pytest

from src import kalshi
from src.analysis import cluster_ols, fee, fee_per_contract, mean_ci
from src.crossed import filled_in_minute
from src.swings import crossings


def test_mean_ci_of_a_constant_has_zero_width():
    rows = pd.DataFrame({"event_ticker": list("aabbcc"), "x": [0.02] * 6})
    mean, lo, hi = mean_ci(rows, "x", boot=200)
    assert (mean, lo, hi) == pytest.approx((2.0, 2.0, 2.0))  # scale=100 turns 0.02 into 2 cents


def test_mean_ci_resamples_whole_matches_not_rows():
    # Two matches: one with 100 rows of +1, one with a single row of -1. Row-level resampling would almost always
    # give a mean near +1; match-level resampling must show the mean can swing to the single -1 match.
    rows = pd.DataFrame({"event_ticker": ["a"] * 100 + ["b"], "x": [1.0] * 100 + [-1.0]})
    _, lo, hi = mean_ci(rows, "x", boot=500, scale=1)
    assert lo == pytest.approx(-1.0) and hi == pytest.approx(1.0)


def test_cluster_ols_recovers_an_exact_line_and_resamples_clusters():
    x = np.arange(12, dtype=float)
    X, y = np.c_[np.ones(12), x], 3.0 + 2.0 * x
    b, draws = cluster_ols(X, y, np.repeat(np.arange(4), 3), np.random.default_rng(0), boot=50)
    assert b == pytest.approx([3.0, 2.0])
    assert draws.shape == (50, 2) and draws == pytest.approx(np.tile([3.0, 2.0], (50, 1)))  # a noiseless line stays the same line in every resample


def test_fee_per_contract_is_the_hundred_contract_fee_per_unit():
    assert fee_per_contract(0.50) == pytest.approx(fee(100, 0.50) / 100)
    assert fee_per_contract(0.50, maker=True) == pytest.approx(0.0044)
    assert fee_per_contract(pd.Series([0.2, 0.8])).tolist() == pytest.approx([fee(100, 0.2) / 100] * 2)  # symmetric around 0.50


def test_load_trades_sorts_by_time_and_decodes_taker_side(tmp_path, monkeypatch):
    monkeypatch.setattr(kalshi, "RAW", tmp_path)
    (tmp_path / "trades").mkdir()
    raw = [{"created_time": "2026-01-01T12:00:05.500000Z", "yes_price_dollars": "0.6000", "count_fp": "3.00", "taker_side": "no", "trade_id": "b"},
           {"created_time": "2026-01-01T12:00:01.000000Z", "yes_price_dollars": "0.5500", "count_fp": "10.00", "taker_side": "yes", "trade_id": "a"}]
    (tmp_path / "trades" / "T.json.gz").write_bytes(gzip.compress(json.dumps(raw).encode()))
    d = kalshi.load_trades("T")
    assert d.t.tolist() == sorted(d.t.tolist())  # the later trade was listed first in the file
    assert d.yes.tolist() == [0.55, 0.60] and d.n.tolist() == [10.0, 3.0] and d.taker_yes.tolist() == [True, False]


def test_crossings_ignore_wiggles_inside_the_five_cent_band():
    assert crossings([0.52, 0.48, 0.53, 0.47]) == 0  # never gets 5 cents past 0.50
    assert crossings([0.60, 0.40, 0.60]) == 2  # two full swings
    assert crossings([0.60, 0.52, 0.60]) == 0  # dipping toward 0.50 without crossing is not a crossing


def test_filled_in_minute_needs_a_trade_at_the_quote_inside_the_minute():
    tape = pd.DataFrame({"t": pd.to_datetime(["2026-01-01 12:00:30", "2026-01-01 12:03:00"]), "yes": [0.50, 0.40], "n": [5.0, 5.0], "taker_yes": [True, False]})
    t = pd.Timestamp("2026-01-01 12:01:00")
    assert filled_in_minute(tape, t, 0.52, buying=True)  # a taker bought Yes at 0.50, at or below our 0.52 ask
    assert not filled_in_minute(tape, t, 0.48, buying=True)  # that buy was above a 0.48 ask
    assert not filled_in_minute(tape, t, 0.45, buying=False)  # no taker sold in this minute (the seller came 2 minutes later)
    assert filled_in_minute(tape, pd.Timestamp("2026-01-01 12:03:30"), 0.38, buying=False)  # a taker sold at 0.40, at or above a 0.38 bid


def test_load_markets_filters_by_series(tmp_path, monkeypatch):
    monkeypatch.setattr(kalshi, "RAW", tmp_path)
    for series, source, tickers in [("KXATPMATCH", "live", ["A1"]), ("KXATPMATCH", "historical", ["A1", "A2"]), ("KXWTAMATCH", "live", ["W1"])]:
        (tmp_path / f"markets_{series}_{source}.json").write_text(json.dumps([{"ticker": t} for t in tickers]))
    assert sorted(m["ticker"] for m in kalshi.load_markets()) == ["A1", "A2"]  # default series only, a ticker in both sources once
    assert [m["ticker"] for m in kalshi.load_markets(["KXWTAMATCH"])] == ["W1"]
