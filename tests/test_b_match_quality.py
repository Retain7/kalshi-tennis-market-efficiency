"""Tests for src/tdm/analysis/b_match_quality.py (B7 items 2 and 3): overround path, void split, edge cases. No network."""
import numpy as np
import pandas as pd

from tdm.analysis import b_match_quality as mq


def _candles(rows):
    return pd.DataFrame(rows, columns=['end_ts', 'yes_bid_c', 'yes_ask_c'])


def test_mid_on_grid_asof_and_nan():
    c = _candles([(120, 4000, 4200), (240, 5000, None)])
    mid = mq.mid_on_grid(c, np.array([60, 120, 180, 240, 300]))
    assert np.isnan(mid[0]) and mid[1] == 0.41 and mid[2] == 0.41  # before first candle: NaN; then last candle at or before t
    assert np.isnan(mid[3]) and np.isnan(mid[4])  # candle without an ask gives no mid


def test_mid_on_grid_empty_book_is_half():
    assert mq.mid_on_grid(_candles([(60, 0, 10000)]), np.array([60]))[0] == 0.5  # bid 0 / ask 1.00 is a mid of 0.5, not NaN


def test_overround_path_sums_from_when_both_quoted():
    a = _candles([(60, 5900, 6100)])  # mid 0.60
    b = _candles([(120, 3900, 4100)])  # mid 0.40, starts a minute later
    path = mq.overround_path(a, b, 180)
    assert len(path) == 2 and np.allclose(path, 1.0)  # minutes 120 and 180 (first minute with both quoted, to close, inclusive)


def test_overround_path_empty_when_a_player_never_quoted_or_close_before_start():
    a = _candles([(60, 5900, 6100)])
    assert len(mq.overround_path(a, _candles([]), 600)) == 0
    assert len(mq.overround_path(a, _candles([(600, 3900, 4100)]), 300)) == 0  # market closed before both were quoted


def test_match_overround_pairs_and_odd_matches():
    markets = pd.DataFrame({'ticker': ['A1', 'A2', 'B1', 'C1', 'C2'], 'match_id': ['A', 'A', 'B', 'C', 'C'], 'tourney_id': ['T'] * 5,
                            'close_ts': [180, 180, 180, 180, 180]})
    candles = pd.DataFrame({'ticker': ['A1', 'A2', 'A2', 'B1'], 'end_ts': [60, 60, 60, 60], 'yes_bid_c': [5900, 4000, 4000, 5000], 'yes_ask_c': [6100, 4400, 4400, 5000]})
    out, not_two = mq.match_overround(markets, candles)
    assert not_two == ['B']  # one market only: not summed
    a = out[out.match_id == 'A'].iloc[0]
    assert a.n_minutes == 3 and np.isclose(a.sum_min, 1.02) and np.isclose(a.sum_max, 1.02)  # duplicate candle row ignored
    c = out[out.match_id == 'C'].iloc[0]
    assert c.n_minutes == 0 and np.isnan(c.sum_min)  # no candles at all: reported with zero minutes


def test_draw_coverage_splits_void_and_keeps_empty_events():
    markets = pd.DataFrame({'tourney_id': ['T1'] * 6, 'match_id': ['m1', 'm1', 'm2', 'm2', 'm3', 'm3'], 'result': ['yes', 'no', 'scalar', 'scalar', 'no', 'yes']})
    in_scope = pd.DataFrame({'event': ['E1', 'E2'], 'tour': ['ATP', 'ATP'], 'level': ['1000'] * 2, 'year': [2026] * 2, 'tourney_id': ['T1', 'T2']})
    events = pd.DataFrame({'event': ['E1', 'E2'], 'max_draw_matches': [4, 55]})
    out = mq.draw_coverage(markets, events, in_scope).set_index('tourney_id')
    assert (out.loc['T1', 'matches_decided'], out.loc['T1', 'matches_void']) == (2, 1)
    assert out.loc['T1', 'share_decided'] == 0.5 and out.loc['T1', 'share_all'] == 0.75
    assert (out.loc['T2', 'matches_decided'], out.loc['T2', 'matches_void'], out.loc['T2', 'share_all']) == (0, 0, 0.0)  # event with no markets stays


def test_draw_coverage_one_scalar_market_makes_match_void():
    markets = pd.DataFrame({'tourney_id': ['T1', 'T1'], 'match_id': ['m1', 'm1'], 'result': ['scalar', 'yes']})
    in_scope = pd.DataFrame({'event': ['E1'], 'tour': ['ATP'], 'level': ['Slam'], 'year': [2026], 'tourney_id': ['T1']})
    out = mq.draw_coverage(markets, pd.DataFrame({'event': ['E1'], 'max_draw_matches': [127]}), in_scope)
    assert (out.matches_decided[0], out.matches_void[0]) == (0, 1)
