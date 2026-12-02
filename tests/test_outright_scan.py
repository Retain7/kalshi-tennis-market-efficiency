"""Tests for src/tdm/analysis/outright_scan.py: fees per leg,
executable bundles (C2-C5 net sizes), fresh-quote rule, fill evidence, episodes, round starts, decided nodes, residual costs. No data files."""
import numpy as np
import pandas as pd

from tdm.analysis import outright_scan as osn
from tdm.fees import trade_fee


def test_leg_fee_unrounded_and_rounded_match_the_fee_function():
    assert np.isclose(osn.leg_fee_cents(np.array([50.0]))[0], 0.07 * 0.25 * 100)             # 1.75 cents at 50c
    assert np.isclose(osn.leg_fee_cents(np.array([30.0]))[0], osn.leg_fee_cents(np.array([70.0]))[0])  # symmetric in p and 1 - p
    assert osn.leg_fee_cents(np.array([0.0, 100.0])).tolist() == [0.0, 0.0]                     # no fee at the ends
    # rounded: fee on 100 contracts rounded up to a cent, per contract; agrees with trade_fee
    assert np.isclose(osn.leg_fee_cents(np.array([37.0]), True)[0], trade_fee(100, 0.37) * 100 / 100)
    assert osn.leg_fee_cents(np.array([50.0]), True)[0] >= osn.leg_fee_cents(np.array([50.0]))[0] - 1e-9


def test_fresh_two_sided_rule_and_boundaries():
    bid = np.array([5000, 0, 5000, 5000, np.nan, 5000.0])
    ask = np.array([5100, 5100, 10000, 5100, 5100, 5100.0])
    age = np.array([0, 0, 0, 5, 0, 6.0])
    assert osn.fresh_two_sided(bid, ask, age).tolist() == [True, False, False, True, False, False]  # empty bid, empty ask, NaN, age 5 ok, age 6 not


def test_no_bundle_size_requires_two_legs_and_counts_fees():
    bid = np.array([[60.0, 50.0, 0.0], [60.0, 0.0, 0.0], [40.0, 50.0, 0.0]])
    legs = np.array([[True, True, False], [True, False, False], [True, True, False]])
    gross, fee, fee_r, capital = osn.no_bundle(bid, legs)
    assert gross[0] == 10 and np.isnan(gross[1]) and gross[2] == -10           # sum of bids - 100; one leg is not a bundle
    assert np.isclose(fee[0], 0.07 * 0.4 * 0.6 * 100 + 0.07 * 0.5 * 0.5 * 100) and fee_r[0] >= fee[0] - 1e-9
    assert np.isclose(capital[0], 40 + 50 + fee[0])                           # No prices 40 + 50 plus fees
    assert np.isclose(fee[1], 0.07 * 0.4 * 0.6 * 100)                                  # fee still counted for the single leg (flag is handled by NaN gross)


def test_c3_bundle_net_is_bid_minus_ask_minus_fees():
    gross, fee, fee_r, capital = osn.c3_bundle(np.array([30.0, 20.0]), np.array([25.0, 25.0]))
    assert gross.tolist() == [5, -5]
    expected_fee = 0.07 * 0.25 * 0.75 * 100 + 0.07 * 0.70 * 0.30 * 100
    assert np.isclose(fee[0], expected_fee) and np.isclose(capital[0], 25 + 70 + expected_fee)


def test_has_print_boundaries_and_missing_trades():
    trade = (np.array([100, 160, 220]), np.array([4000, 5000, 3000]))
    assert osn.has_print(trade, 100, 220, 4500) is True       # 5000 at ts 160 is in the window and above the bid
    assert osn.has_print(trade, 100, 220, 5001) is False      # nothing at or above
    assert osn.has_print(trade, 100, 220, 5000) is True       # at the bid counts
    assert osn.has_print(trade, 160, 220, 4500) is False      # window is open at the start: ts 160 itself is excluded
    assert osn.has_print(trade, 100, 160, 4500) is True       # and closed at the end
    assert osn.has_print(None, 0, 1000, 0) is False and osn.has_print((np.array([]), np.array([])), 0, 10, 1) is False


def _eps(net_values, mask=None, settle=None, trades=None, fee_r_extra=0.0):
    grid = np.arange(0, 60 * len(net_values), 60) + 600
    net = np.array(net_values, float)
    mask = np.ones(len(net), bool) if mask is None else mask
    legs = lambda i: [('T', 1000.0 * (i + 1))]
    return osn.episode_rows('X', 'EV', 'k', grid, np.full(len(grid), 8.0), mask, net + 1.0, np.full(len(net), 1.0), np.full(len(net), 1.0 + fee_r_extra), np.full(len(net), 50.0),
                            legs, trades or {}, settle if settle is not None else grid[0] + 2 * osn.DAY_S), grid


def test_episode_rows_peak_duration_and_gross_count():
    (eps, gross_runs), grid = _eps([-1, 3, 5, -2, 4, np.nan])
    assert eps.minutes.tolist() == [2, 1] and eps.peak_net_c.tolist() == [5, 4]   # runs of net > 0; peak of each run
    assert gross_runs == 2                                                          # gross = net + 1: minutes 1-2 and 4 are positive; -1 + 1 = 0 is not
    assert eps.n_legs.tolist() == [1, 1] and np.allclose(eps.days_to_settle, [(2 * osn.DAY_S - 120) / osn.DAY_S, (2 * osn.DAY_S - 240) / osn.DAY_S])
    assert np.isclose(eps.net_per_dollar_day[0], 5 / 50 / eps.days_to_settle[0])


def test_episode_rows_mask_empty_rounded_check_and_settled_already():
    (eps, gross_runs), _ = _eps([3, 3, 3], mask=np.array([True, False, True]))
    assert eps.minutes.tolist() == [1, 1]                                            # a masked-out minute splits the run
    (eps, _), _ = _eps([-1, -2])
    assert eps.empty and list(eps.columns) == osn.EPISODE_COLUMNS                   # no episode: empty frame with the columns
    (eps, _), _ = _eps([2], fee_r_extra=3.0)
    assert eps.peak_net_c[0] == 2 and eps.peak_net_rounded_c[0] == -1.0             # rounded fee turns a 2c edge into -1c
    (eps, _), _ = _eps([2], settle=0)
    assert np.isnan(eps.days_to_settle[0]) and np.isnan(eps.net_per_dollar_day[0])  # settled before the episode: no per-day figure


def test_episode_rows_fill_evidence_counts_legs_with_a_print():
    trades = {'T': (np.array([650]), np.array([2500]))}      # a trade at Yes 2500 centicents at ts 650 (minute index 1 of the grid starting at 600)
    (eps, _), _ = _eps([3, 3], trades=trades)                # one run, peak = first minute (argmax ties go first), leg bid = 1000: 2500 >= 1000
    assert eps.legs_printed[0] == 1
    (eps, _), _ = _eps([3, 5], trades=trades)                # peak at the second minute, leg bid 2000 <= 2500 still printed
    assert eps.legs_printed[0] == 1
    (eps, _), _ = _eps([3, 3], trades={'T': (np.array([650]), np.array([500]))})
    assert eps.legs_printed[0] == 0                          # the only print is below the bid


def test_round_starts_sizes_and_missing_rounds():
    n = np.array([96, 96, 70, 64, 64, 40, 33, 32, 20, 16, 9, 8, 5, 4, 2, 2])
    assert osn.round_starts(n, 0) == [(96, 0), (64, 3), (32, 7), (16, 9), (8, 11), (4, 13), (2, 14)]
    assert osn.round_starts(np.array([128, 128, 60, 31]), 0) == [(128, 0), (64, 2), (32, 3)]         # rounds never reached are absent
    assert osn.round_starts(np.array([2, 2]), 0) == [(2, 0)]                                       # final only
    assert osn.round_starts(np.array([56, 40, 31, 20]), 1) == [(40, 1), (32, 2)]                  # starts from the given first minute; 40 -> next size 32; 16 never reached


def test_resolved_winners_marks_nodes_with_one_alive_player():
    slots = [1, 2, 3, None]                                   # 3 plays a bye
    assert osn.resolved_winners(slots, {1, 3}) == {(1, 0): 1, (1, 1): 3}                       # round 1 decided, final open (two alive)
    assert osn.resolved_winners(slots, {1, 2, 3}) == {(1, 1): 3}                              # the bye node is decided; 1 v 2 is not
    assert osn.resolved_winners(slots, {3}) == {(1, 1): 3, (2, 0): 3}                         # one alive: every node above his bye is his
    assert osn.resolved_winners(slots, set()) == {}                                           # nobody alive: nothing decided (no crash)


def _matches():
    return pd.DataFrame({'winner_elo_id': ['a', 'a'], 'loser_elo_id': ['b', 'c'], 'rating_w': [1500.0, 1520.0], 'rating_l': [1400.0, 1300.0], 'n_w': [10.0, 11.0], 'n_l': [5.0, 6.0],
                         'listing_ts': [100, 300], 'close_ts': [200, 400]})


def test_ratings_at_uses_latest_listed_else_first_after():
    r = osn.ratings_at(_matches(), 150)
    assert r.loc['a'].tolist() == [1500.0, 10.0] and r.loc['b'].tolist() == [1400.0, 5.0]       # a: latest listed at or before t is match 1
    assert r.loc['c'].tolist() == [1300.0, 6.0]                                                 # c: nothing listed yet, first match after t
    assert osn.ratings_at(_matches(), 300).loc['a'].tolist() == [1520.0, 11.0]                  # listed exactly at t counts as listed
    assert osn.ratings_at(_matches(), 10_000).loc['c'].tolist() == [1300.0, 6.0]                # after everything: still the latest of the player's matches


def test_add_costs_and_summary_buckets():
    res = pd.DataFrame({'event': 'E', 'round': ['Round of 8'] * 3, 'player_id': [1, 2, 3], 'bid': [0.09, 0.28, 0.395], 'ask': [0.11, 0.32, 0.405], 'mid': [0.10, 0.30, 0.40],
                        'model': [0.10, 0.20, 0.405]})
    out = osn.add_costs(res)
    assert np.allclose(out.residual_c, [0, 10, -0.5]) and np.allclose(out.spread_c, [2, 4, 1])
    assert np.isclose(out.fee_c[1], 0.07 * 0.21 * 100) and np.isclose(out.cost_c[1], 4 + 0.07 * 0.21 * 100)
    assert out.exceeds.tolist() == [False, True, False]                                         # 10c beats 5.5c cost; 0.5c does not beat 3.7c; zero never exceeds
    summary = osn.residual_summary(out, 'price_bucket')
    assert summary.set_index('price_bucket').n.to_dict() == {'0.05-0.15': 1, '0.15-0.4': 1, '0.4-1': 1}   # 0.40 falls in the upper bucket (left-closed)
    by_round = osn.residual_summary(out, 'round')
    assert by_round.n.tolist() == [3] and np.isclose(by_round.share_exceeding_cost[0], 1 / 3)
    assert osn.md_table(summary).startswith('| price_bucket |')


def test_current_match_quotes_picks_open_market_and_earliest_close():
    grid = np.arange(60, 60 * 7, 60)
    mm = pd.DataFrame({'ticker': ['M1', 'M2'], 'player_id': [7, 7], 'open_ts': [0, 0], 'close_ts': [240, 10_000]})
    rows = lambda bid, ask: pd.DataFrame({'end_ts': grid, 'yes_bid_c': bid, 'yes_ask_c': ask})
    candles = {'M1': rows(1000, 1100), 'M2': rows(2000, 2100)}
    bid, ask, age = osn.current_match_quotes(grid, mm, {7: 0}, candles, 1)
    # grid minutes 60,120,180 are before M1 closes at 240: M1 wins (earlier close); from 240 on only M2 is open
    assert bid[:3, 0].tolist() == [1000, 1000, 1000] and bid[3:, 0].tolist() == [2000, 2000, 2000] and ask[3, 0] == 2100 and age[0, 0] == 0
    empty = osn.current_match_quotes(grid, mm, {7: 0}, {}, 1)                                   # no candles at all: NaN, no crash
    assert np.isnan(empty[0]).all()


def _four_player_matches(rating_c):
    # listed after t = 0 so none is an input; ratings come from the first match after t
    return pd.DataFrame({'winner_elo_id': ['a', 'c'], 'loser_elo_id': ['b', 'd'], 'rating_w': [1500.0, 1500.0], 'rating_l': [1500.0, rating_c], 'n_w': [50.0, 50.0], 'n_l': [50.0, 50.0],
                         'listing_ts': [100, 100], 'close_ts': [200, 200], 'reference_ts': [np.nan, np.nan], 'price_winner': [np.nan, np.nan], 'ref_spread': [np.nan, np.nan],
                         'winner_ticker': ['x', 'y'], 'loser_ticker': ['z', 'w'], 'best_of': [3, 3]})


def test_model_titles_equal_strengths_decided_nodes_and_failure_causes():
    slots, elo_of = [1, 2, 3, 4], {1: 'a', 2: 'b', 3: 'c', 4: 'd'}
    titles, cause = osn.model_titles(slots, {1, 2, 3, 4}, elo_of, _four_player_matches(1500.0), {}, 0, False)
    assert cause == '' and all(abs(v - 0.25) < 1e-9 for v in titles.values())            # equal ratings, no inputs: the prior only
    titles, _ = osn.model_titles(slots, {1, 3, 4}, elo_of, _four_player_matches(1500.0), {}, 0, False)
    assert abs(sum(titles.values()) - 1) < 1e-9 and abs(titles[1] - 0.5) < 1e-9          # player 2 is out: 1 is through (decided), 3 v 4 open
    titles, _ = osn.model_titles(slots, {1, 3}, elo_of, _four_player_matches(1300.0), {}, 0, False)
    assert abs(titles[1] + titles[3] - 1) < 1e-9               # final between 1 and 3
    strong, _ = osn.model_titles(slots, {1, 2, 3, 4}, elo_of, _four_player_matches(1300.0), {}, 0, False)
    assert strong[4] < strong[3]                                                           # a weaker player has a lower title probability
    assert osn.model_titles(slots, {1, 2, 3, 4}, {1: 'a', 2: 'b', 3: 'c'}, _four_player_matches(1500.0), {}, 0, False) == ({}, 'missing rating')   # player 4 has no Elo id
    assert osn.model_titles(slots, {1, 2, 3, 4, 99}, {**elo_of, 99: 'z'}, _four_player_matches(1500.0), {}, 0, False) == ({}, 'missing rating')      # an Elo id with no match row
    assert osn.model_titles(slots, {1, 2, 3, 4}, elo_of, _four_player_matches(1500.0), {}, 0, True)[1] == ''                                   # best-of-5 scaling runs
    assert osn.model_titles(slots, {1, 2, 3, 4}, elo_of, _four_player_matches(1500.0).assign(n_w=0.0), {}, 0, False)[1] == ''                  # zero career count still defined
    assert osn.model_titles([1, 2, 3, 4], {1, 2, 3, 4}, elo_of, _four_player_matches(1500.0).iloc[:0], {}, 0, False) == ({}, 'missing rating')   # no matches at all
