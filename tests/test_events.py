"""Tests for jump detection on synthetic price paths with known jumps."""
import numpy as np
import pandas as pd
import pytest

from src.events import find_jumps


def path(levels, step_s=10):
    """Piecewise-constant price: levels = [(seconds_from_start, price), ...] on a 10-second grid for 40 minutes."""
    idx = pd.date_range("2026-01-01 12:00", periods=240, freq=f"{step_s}s")
    p = pd.Series(np.nan, index=idx)
    for s, v in levels:
        p.iloc[s // step_s:] = v
    return p


def test_single_jump_found_with_size_time_and_delays():
    p = path([(0, 0.50), (600, 0.65)])  # +15 cents at minute 10
    j = find_jumps(p, size=8, window=2)
    assert len(j) == 1
    assert j.up.iloc[0] and j["peak_size"].iloc[0] == pytest.approx(15)
    assert j.t.iloc[0] == p.index[60]  # detected the moment the move first shows
    assert j.pre.iloc[0] == pytest.approx(0.50) and j.p0.iloc[0] == pytest.approx(0.65) and j.p60.iloc[0] == pytest.approx(0.65)


def test_small_moves_and_slow_drift_are_ignored():
    wiggle = path([(0, 0.50), (300, 0.53), (600, 0.50), (900, 0.52)])
    assert find_jumps(wiggle, size=5, window=2).empty
    drift = pd.Series(np.linspace(0.40, 0.70, 240), index=path([(0, 0.5)]).index)  # 30 cents over 40 minutes
    assert find_jumps(drift, size=8, window=2).empty  # under 2 cents per 2 minutes


def test_size_threshold_and_window_matter():
    p = path([(0, 0.50), (600, 0.56), (660, 0.62)])  # two 6-cent steps one minute apart: 12 within 2 minutes
    assert len(find_jumps(p, size=10, window=2)) == 1
    assert find_jumps(p, size=10, window=1).empty  # neither step alone reaches 10 within one minute


def test_opposite_jumps_are_separate_events_and_direction_is_right():
    p = path([(0, 0.50), (600, 0.70), (1200, 0.50)])
    j = find_jumps(p, size=8, window=2)
    assert list(j.up) == [True, False]


def test_event_after_cutoff_is_dropped():
    p = path([(0, 0.50), (2000, 0.80)])
    assert find_jumps(p, size=8, window=2, end=p.index[100]).empty


def test_event_time_is_first_crossing_not_the_peak():
    ramp = path([(0, 0.50)])
    ramp.iloc[60:80] = np.linspace(0.50, 0.70, 20)  # climbs 20 cents over ~3 minutes, then stays
    ramp.iloc[80:] = 0.70
    j = find_jumps(ramp, size=8, window=2)
    assert len(j) == 1
    assert j.t.iloc[0] < ramp.index[80]  # fires partway up, not at the top
    assert j.p0.iloc[0] < 0.62 and j.peak_size.iloc[0] >= 8


def test_no_look_ahead_cutting_the_series_does_not_change_earlier_events():
    rng = np.random.default_rng(0)
    p = path([(0, 0.5)]) + pd.Series(np.cumsum(rng.normal(0, 0.012, 240)), index=path([(0, 0.5)]).index)
    full = find_jumps(p, size=6, window=2)
    for cut in (90, 140, 200):
        part = find_jumps(p.iloc[:cut], size=6, window=2)
        assert list(part.t) == list(full.t[full.t <= p.index[cut - 1]])
