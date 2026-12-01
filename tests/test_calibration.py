"""Tests for src/tdm/analysis/calibration.py (run from the project root; files are written to tmp only): rounds, names, score flags, prices, rows, bins, bootstrap, logistic fit, manifest."""
import numpy as np
import pandas as pd

from tdm.analysis import calibration as cal

NAN = np.nan


def book(times, bid, ask):
    return np.array(times, float), np.array(bid, float), np.array(ask, float)


def test_round_group_for_128_and_64_draws():
    assert [cal.round_group(b, 128) for b in (2, 4, 8, 16, 32, 64, 128)] == ['first', 'second', 'third', 'fourth/quarterfinal', 'fourth/quarterfinal', 'semifinal+final', 'semifinal+final']
    assert [cal.round_group(b, 64) for b in (2, 4, 8, 16, 32, 64)] == ['first', 'second', 'third', 'fourth/quarterfinal', 'semifinal+final', 'semifinal+final']
    assert cal.round_group(2, 2) == 'semifinal+final'  # degenerate draw: the only match is the final


def test_norm_name_accents_case_punctuation_and_non_text():
    assert cal.norm_name('Térence  Atmane') == 'terence atmane'
    assert cal.norm_name("O'Connell, Christopher") == 'o connell christopher'
    assert cal.norm_name(NAN) == '' and cal.norm_name(None) == ''


def test_score_flag_cases():
    assert cal.score_flag('6-4 6-4') == ''
    assert cal.score_flag('6-3 2-0 RET') == 'retirement'
    assert cal.score_flag('W/O') == 'walkover' and cal.score_flag('wo') == 'walkover'
    assert cal.score_flag('6-3 DEF') == 'retirement'
    assert cal.score_flag(NAN) == '' and cal.score_flag('') == ''


def test_match_flags_window_names_and_missing():
    ts = lambda s: int(pd.Timestamp(s, tz='UTC').timestamp())  # noqa: E731
    wins = pd.DataFrame({'match_id': ['a', 'b', 'c', 'd'], 'winner_name': ['Jan Novák', 'Z Zed', 'A One', 'P Q'], 'loser_name': ['Bo Li', 'Y Why', 'B Two', 'R S'],
                         'close_ts': [ts('2026-03-05'), ts('2026-03-05'), ts('2026-04-10'), ts('2026-03-05')]})
    tml = pd.DataFrame({'tourney_date': ['2026-03-01', '2026-03-01', '2026-03-01'], 'winner_name': ['Jan Novak', 'Y Why', 'A One'], 'loser_name': ['Bo Li', 'Z Zed', 'B Two'],
                        'score': ['6-4 RET', 'W/O', '6-4 6-4']})
    flags = cal.match_flags(cal.score_hits(wins, tml))
    assert flags == {'a': 'retirement', 'b': 'walkover'}  # c is 40 days after the tournament start, d is not in the file (absent, not '')
    assert cal.match_flags(cal.score_hits(wins.iloc[0:0], tml)) == {}


def test_winner_price_averages_sides_and_respects_freshness():
    books = {'W': book([0], [0.58], [0.62]), 'L': book([0], [0.36], [0.40])}  # winner mid 0.60, loser mid 0.38 -> 1 - 0.38 = 0.62
    assert np.isnan(cal.winner_price(books, 'W', 'L', 600, 10_000, True, 5))  # both sides 10 min old: not fresh, no price
    assert abs(cal.winner_price(books, 'W', 'L', 600, 10_000, False, 5) - 0.61) < 1e-9
    assert abs(cal.winner_price(books, 'W', 'L', 240, 10_000, True, 5) - 0.61) < 1e-9  # 4 min old: fresh, both sides used


def test_winner_price_uses_only_the_usable_side():
    books = {'W': book([0], [0.58], [0.62]), 'L': book([500], [0.36], [0.40])}  # at t = 600 the winner side is 10 min old, the loser side 100 s old
    assert abs(cal.winner_price(books, 'W', 'L', 600, 10_000, True, 5) - 0.62) < 1e-9
    books = {'W': book([0], [0.0], [0.62]), 'L': book([0], [0.36], [1.0])}  # both sides one-sided (bid 0 / ask 1): no price
    assert np.isnan(cal.winner_price(books, 'W', 'L', 60, 10_000, False, 5))
    assert np.isnan(cal.winner_price({}, 'W', 'L', 60, 10_000, False, 5))  # no candles
    assert np.isnan(cal.winner_price({'W': book([0], [0.5], [0.6])}, 'W', 'L', 10_000, 10_000, False, 5))  # reference at the close: no quote


def test_lower_priced_row_cases():
    assert cal.lower_priced_row(0.30, 'A', 'B') == (0.30, 1.0)  # winner was the underdog
    assert cal.lower_priced_row(0.80, 'A', 'B') == (0.2, 0.0)  # winner was the favourite: the underdog lost
    assert cal.lower_priced_row(0.5, 'A', 'B') == (0.5, 1.0)  # tie: the first ticker alphabetically is the row
    assert cal.lower_priced_row(0.5, 'B', 'A') == (0.5, 0.0)
    assert cal.lower_priced_row(NAN, 'A', 'B')[0] != cal.lower_priced_row(NAN, 'A', 'B')[0]  # NaN in, NaN out


def test_bin_index_edges_and_float_noise():
    got = cal.bin_index(np.array([0.0, 0.0999, 0.1, 0.2, 0.3, 0.30000000000000004, 0.4, 0.4999, 0.5]))
    assert got.tolist() == [0, 0, 1, 2, 3, 3, 4, 4, 4]


def rows_frame(prices, won, events):
    return pd.DataFrame({'price': prices, 'won': won, 'event': events, 'tour': 'ATP', 'round': 'first'})


def test_bin_table_counts_rates_and_se():
    rows = rows_frame([0.05, 0.05, 0.25, 0.25, 0.25, 0.45], [0, 1, 0, 0, 1, 1], ['e1', 'e2', 'e1', 'e2', 'e2', 'e1'])
    t = cal.bin_table(rows, reps=200, seed=1)
    assert t.n.tolist() == [2, 0, 3, 0, 1] and t.events.tolist() == [2, 0, 2, 0, 1]
    assert t.win_rate[0] == 0.5 and abs(t.mean_price[2] - 0.25) < 1e-12 and abs(t.gap[2] - (1 / 3 - 0.25)) < 1e-12
    assert np.isnan(t.win_rate[1]) and np.isnan(t.min_detectable[1])  # empty bin
    assert np.isnan(t.clustered_se[4])  # one event only
    # bin 0: residuals per event are -0.5 and +0.5 -> variance sum 0.5, times 2/1, sqrt, over n = 2 -> 0.5
    assert abs(t.clustered_se[0] - 0.5) < 1e-12 and abs(t.min_detectable[0] - 1.4) < 1e-12
    assert (t.win_ci_lo[:1] <= t.win_rate[:1]).all() and (t.win_ci_hi[:1] >= t.win_rate[:1]).all()


def test_bin_table_is_reproducible_and_handles_empty():
    rows = rows_frame(np.linspace(0.01, 0.5, 40), [0, 1] * 20, [f'e{i % 5}' for i in range(40)])
    assert cal.bin_table(rows, reps=100, seed=7).equals(cal.bin_table(rows, reps=100, seed=7))
    empty = cal.bin_table(rows.iloc[0:0])
    assert len(empty) == 5 and (empty.n == 0).all() and empty.win_rate.isna().all()


def test_bin_table_perfectly_predicted_bin_has_zero_se():
    rows = rows_frame([0.05] * 4, [0, 0, 0, 0], ['a', 'b', 'c', 'd'])
    t = cal.bin_table(rows, reps=50, seed=1)
    assert t.win_rate[0] == 0 and t.clustered_se[0] == 0 and t.win_ci_lo[0] == 0 and t.win_ci_hi[0] == 0


def test_tour_round_table_groups():
    rows = pd.DataFrame({'price': [0.05, 0.07, 0.45, 0.45], 'won': [0, 1, 1, 0], 'event': 'e', 'tour': ['ATP', 'ATP', 'WTA', 'WTA'], 'round': ['first', 'first', 'second', 'second']})
    t = cal.tour_round_table(rows).set_index(['tour', 'round', 'bin'])
    assert t.loc[('ATP', 'first', '0.0-0.1'), 'n'] == 2 and t.loc[('ATP', 'first', '0.0-0.1'), 'win_rate'] == 0.5
    assert abs(t.loc[('ATP', 'first', '0.0-0.1'), 'mean_price'] - 0.06) < 1e-12
    assert t.loc[('WTA', 'second', '0.4-0.5'), 'n'] == 2 and len(t) == 2


def test_logistic_fit_recovers_perfect_calibration_and_miscalibration():
    rng = np.random.default_rng(0)
    price = rng.uniform(0.03, 0.5, 6000)
    events = rng.integers(0, 30, 6000).astype(str)
    fit = cal.logistic_fit(rows_frame(price, (rng.random(6000) < price).astype(float), events))
    assert abs(fit['intercept']) < 0.2 and abs(fit['slope'] - 1) < 0.2 and fit['p'] > 0.01 and fit['events'] == 30
    biased = cal.logistic_fit(rows_frame(price, (rng.random(6000) < np.clip(price * 0.5, 0, 1)).astype(float), events))
    assert biased['intercept'] < -0.4 and biased['p'] < 1e-6  # true win chance is half the price


def test_logistic_fit_degenerate_inputs_give_nan():
    for rows in (rows_frame([0.1, 0.2, 0.3], [0, 0, 0], ['a', 'b', 'c']), rows_frame([0.1, 0.2, 0.3], [0, 1, 0], ['a', 'a', 'a']), rows_frame([0.1], [1], ['a']), rows_frame([], [], [])):
        fit = cal.logistic_fit(rows)
        assert np.isnan(fit['intercept']) and np.isnan(fit['p'])


def test_rows_for_rule_drops_missing_prices():
    matches = pd.DataFrame({'event': ['e', 'e', 'e'], 'tour': 'ATP', 'round': 'first', 'match_id': ['a', 'b', 'c'], 'retirement': [False, True, False], 'in_gap': True,
                            'winner_ticker': ['A', 'A', 'A'], 'loser_ticker': ['B', 'B', 'B'], 'fresh': [0.3, NAN, 0.9]})
    rows = cal.rows_for_rule(matches, 'fresh')
    assert rows.match_id.tolist() == ['a', 'c'] and rows.price.round(6).tolist() == [0.3, 0.1] and rows.won.tolist() == [1.0, 0.0]
    assert len(cal.rows_for_rule(matches.iloc[0:0], 'fresh')) == 0


def split_matches():
    return pd.DataFrame({'in_gap': [True, False, False, True], 'retirement': [True, False, False, False], 'fresh': [0.3, NAN, 0.2, 0.4],
                         'split': [cal.SPLITS[0], cal.SPLITS[0], cal.SPLITS[1], cal.SPLITS[2]]})


def test_sample_pool_selects_each_sample():
    m = split_matches()
    assert len(cal.sample_pool(m, 'all matches')) == 4 and len(cal.sample_pool(m, cal.GAP_LABEL)) == 2
    assert [len(cal.sample_pool(m, s)) for s in cal.SPLITS] == [2, 1, 1] and len(cal.sample_pool(m.iloc[0:0], cal.SPLITS[0])) == 0


def test_write_manifest_to_tmp(tmp_path, monkeypatch):
    out = tmp_path / 'manifest.md'
    monkeypatch.setattr(cal, 'OUT_MANIFEST', out)
    matches = split_matches()
    rows = pd.DataFrame({'retirement': [True]})
    matches['detected_split'] = [cal.SPLITS_DETECTED[0], cal.SPLITS_DETECTED[1], cal.SPLITS_DETECTED[1], cal.SPLITS_DETECTED[2]]
    matches['detected_split_chosen'] = matches['detected_split']
    holdout = pd.DataFrame({'move': [0.02] * 2, 'need': [4] * 2, 'year': [2025, 2026], 'n': [3, 4], 'coverage': [1.0, 0.5], 'median_abs_error_min': [5.0, 6.0], 'within_10_min': [0.7, 0.8]})
    cal.write_manifest(matches, {'cancelled': 1}, {('fresh', 'all matches'): rows, ('fresh', cal.GAP_LABEL): rows}, 5, holdout)
    text = out.read_text()
    assert 'cancelled 1' in text and '| fresh | all matches | 1 | 3 | 1 |' in text and f'| fresh | {cal.GAP_LABEL} | 1 | 1 | 1 |' in text and 'matched 5' in text
    assert 'not a calibration test' in text
    assert 'Denominator A, all kept matches with a scheduled start: 3; reference before start: 2.' in text
    assert 'Denominator B, matches with a scheduled start and a fresh price: 2; reference before start: 1.' in text
    assert 'chosen on 2025 = 0.02 x 4' in text and 'equals the one used for the split rows: True' in text
    assert 'fresh-priced matches (3): 4 of 10 (used)' in text and '- 2026, chosen setting: n 4, coverage 0.50' in text
    assert f'{cal.SPLITS_DETECTED[0]} 1, {cal.SPLITS_DETECTED[1]} 2, {cal.SPLITS_DETECTED[2]} 1' in text
    assert 'ATP 2021-2026' in text and 'WTA is not covered' in text


def test_score_hits_minutes_and_ambiguity():
    ts = int(pd.Timestamp('2026-03-05', tz='UTC').timestamp())
    wins = pd.DataFrame({'match_id': ['a', 'b', 'c'], 'winner_name': ['A One', 'C Cee', 'E Eee'], 'loser_name': ['B Two', 'D Dee', 'F Eff'], 'close_ts': ts})
    tml = pd.DataFrame({'tourney_date': ['2026-03-01'] * 4, 'winner_name': ['A One', 'C Cee', 'C Cee', 'E Eee'], 'loser_name': ['B Two', 'D Dee', 'D Dee', 'F Eff'],
                        'score': ['6-4 6-4', '6-4 6-4', '6-3 6-3', '6-4 6-4'], 'minutes': ['95', '80', '70', None]})
    hits = cal.score_hits(wins, tml)
    assert cal.match_minutes(hits) == {'a': 95.0}  # b found twice (ambiguous), c has no minutes
    assert set(cal.match_flags(hits)) == {'a', 'b', 'c'}
    assert cal.match_minutes(cal.score_hits(wins, tml.drop(columns='minutes'))) == {}  # no minutes column: nothing, no crash


def burst_books(moves_per_minute, start=0.0, price=0.5):
    """Winner book whose midpoint steps by the given amount each minute (loser book flat); one candle per minute from t = start."""
    times = start + 60 * np.arange(len(moves_per_minute))
    mid = price + np.cumsum(moves_per_minute)
    return {'W': book(times, mid - 0.005, mid + 0.005), 'L': book(times, np.full(len(times), 0.495), np.full(len(times), 0.505))}


def test_minute_moves_sums_both_players_and_reads_only_up_to_until():
    close = 36_000 + 7200.0
    books = burst_books([0, 0.02, 0.02, 0, 0.03], start=close - 36_000)
    grid, moves, has = cal.minute_moves(books, 'W', 'L', close, close - 36_000 + 4 * 60)
    assert has and len(grid) == 5 and np.allclose(moves, [0, 0.02, 0.02, 0, 0.03][:5][: len(moves)])
    grid2, moves2, _ = cal.minute_moves(books, 'W', 'L', close, close - 36_000 + 2 * 60)  # until earlier: the later minutes are not read
    assert len(grid2) == 3 and np.allclose(moves2, [0, 0.02, 0.02])
    assert cal.minute_moves({}, 'W', 'L', close, close)[2] is False  # no candles at all


def test_first_burst_threshold_count_base_and_short_input():
    grid = 60.0 * np.arange(20)
    moves = np.zeros(20)
    moves[8:12] = 0.02  # 4 moves in minutes 8-11
    assert cal.first_burst(grid, moves, -np.inf, 0.02, 4) == grid[11]  # fires on the 4th move
    assert np.isnan(cal.first_burst(grid, moves, -np.inf, 0.02, 5))  # only 4 in any window
    assert np.isnan(cal.first_burst(grid, moves, -np.inf, 0.03, 4))  # move below the threshold
    assert cal.first_burst(grid, moves, grid[15], 0.02, 4) == grid[15]  # base inside the window: the burst is still in the last 10 minutes
    assert np.isnan(cal.first_burst(grid, moves, grid[19], 0.02, 4))  # base after the burst has left the window
    assert cal.first_burst(grid, moves, grid[12], 0.02, 3) == grid[12]  # window still holds 3 moves at minute 12; base is inclusive
    assert np.isnan(cal.first_burst(grid[:5], moves[:5], -np.inf, 0.02, 1))  # fewer minutes than the window
    assert np.isnan(cal.first_burst(grid[:0], moves[:0], -np.inf, 0.02, 1))


def test_detected_split_before_after_none_and_no_look_ahead():
    close = 100_000.0
    first = close - 36_000
    books = burst_books([0] * 100 + [0.02] * 30, start=first)  # price moves from minute 100 on (second 6000 after the grid start)
    start_of_moves = first + 100 * 60
    assert cal.detected_split(books, 'W', 'L', close, start_of_moves - 600, np.nan) == cal.SPLITS_DETECTED[0]  # before the moves: not started
    assert cal.detected_split(books, 'W', 'L', close, start_of_moves + 600, np.nan) == cal.SPLITS_DETECTED[1]  # 10 minutes of moves: started
    assert cal.detected_split(books, 'W', 'L', close, start_of_moves + 600, start_of_moves + 3600) == cal.SPLITS_DETECTED[1]  # base = 60 min before the schedule = the first move: still reached
    assert cal.detected_split(books, 'W', 'L', close, start_of_moves + 600, start_of_moves + 3 * 3600) == cal.SPLITS_DETECTED[0]  # search starts after the reference (base 2 h after the moves)
    assert cal.detected_split({}, 'W', 'L', close, close - 600, np.nan) == cal.SPLITS_DETECTED[2]


def holdout_matches():
    close = 200_000.0
    rows, books = [], {}
    for i, year in enumerate((2025, 2026)):
        c = pd.Timestamp(f'{year}-06-01', tz='UTC').timestamp() + 0.0  # close in the year; books re-based so the moves start 60 min before a 90-min "true" start
        truth = c - 90 * 60
        times = c - 36_000 + 60 * np.arange(600)
        mid = 0.5 + 0.02 * (np.arange(600) % 2) * (times >= truth)  # flips by 0.02 every minute from the true start to the close
        books[f'W{i}'] = book(times, mid - 0.005, mid + 0.005)
        books[f'L{i}'] = book(times, np.full(600, 0.495), np.full(600, 0.505))
        rows.append(dict(tour='ATP', minutes=90.0, close_ts=c, scheduled=np.nan, winner_ticker=f'W{i}', loser_ticker=f'L{i}'))
    rows.append(dict(tour='WTA', minutes=90.0, close_ts=close, scheduled=np.nan, winner_ticker='W0', loser_ticker='L0'))  # WTA ignored
    rows.append(dict(tour='ATP', minutes=np.nan, close_ts=close, scheduled=np.nan, winner_ticker='W0', loser_ticker='L0'))  # no minutes: ignored
    return pd.DataFrame(rows), books


def test_detector_holdout_error_and_choice():
    matches, books = holdout_matches()
    h = cal.detector_holdout(matches, books)
    assert len(h) == len(cal.DETECT_GRID) * 2 and (h.n == 1).all()  # one ATP match per year
    row = h[(h.move == 0.02) & (h.need == 4) & (h.year == 2026)].iloc[0]
    assert row.coverage == 1 and row.within_10_min == 1 and row.median_abs_error_min <= 4  # fires on the 4th move: 3 min after the true start
    assert cal.choose_setting(h) == (0.01, 3)  # all settings tie on within 10 min; the lowest error (the 3-of-10 rules) wins, the first in grid order among ties
    assert np.isnan(cal.choose_setting(h[h.year == 2026])[0])  # no 2025 rows: nothing chosen
    assert all(np.isnan(v) for v in cal.choose_setting(h.iloc[0:0]))
    empty = cal.detector_holdout(matches.iloc[0:0], books)
    assert (empty.n == 0).all() and empty.within_10_min.isna().all()


def test_sample_pool_detected_splits():
    m = split_matches().assign(detected_split=[cal.SPLITS_DETECTED[0], cal.SPLITS_DETECTED[1], cal.SPLITS_DETECTED[1], cal.SPLITS_DETECTED[2]])
    assert [len(cal.sample_pool(m, s)) for s in cal.SPLITS_DETECTED] == [1, 2, 1]


def clean_books(moves_start_min, n_min=600, close_min=600, after_step=0.0):
    """Winner book flipping 0.02 every minute from minute moves_start_min (grid starts 10 h before close); loser flat 0.5. Price drifts up by after_step per minute after the start."""
    close = 300_000.0
    times = close - 36_000 + 60 * np.arange(n_min)
    mid = 0.3 + 0.02 * (np.arange(n_min) % 2) * (np.arange(n_min) >= moves_start_min)
    return close, {'W': book(times, mid - 0.005, mid + 0.005), 'L': book(times, np.full(n_min, 0.495), np.full(n_min, 0.505))}


def clean_matches(close, **extra):
    return pd.DataFrame([dict(event='E', winner_ticker='W', loser_ticker='L', close_ts=close, scheduled=np.nan, **extra)])


def test_before_after_rows_same_matches_prices_and_counts():
    close, books = clean_books(200)
    before, after, counts = cal.before_after_rows(clean_matches(close), books, 3)
    assert counts == dict(matches=1, detected=1, closed_within_30min=0, no_fresh_price=0, kept=1)
    assert len(before) == len(after) == 1 and before.event[0] == 'E'
    assert round(before.price[0], 6) == 0.4 and before.won[0] == 1.0  # winner 0.3, loser 0.5: price = mean(0.3, 0.5) = 0.4; the winner is the lower-priced player and won
    assert 0.4 <= after.price[0] <= 0.41  # after the start the winner mid flips by 0.02, so the two-sided price by 0.01


def test_before_after_rows_drops_short_undetected_and_stale_matches():
    close, books = clean_books(200)
    # detector fires a few minutes after minute 200 of the grid; a close 20 min later means the match closed within 30 min of detection
    start = close - 36_000 + 60 * 203
    early_close = start + 20 * 60
    _, _, counts = cal.before_after_rows(clean_matches(early_close), books, 3)
    assert counts['detected'] == 1 and counts['closed_within_30min'] == 1 and counts['kept'] == 0
    close2, flat = clean_books(10_000)  # moves never start: nothing detected
    assert cal.before_after_rows(clean_matches(close2), flat, 3)[2] == dict(matches=1, detected=0, closed_within_30min=0, no_fresh_price=0, kept=0)
    stale = {'W': book([close - 36_000], [0.295], [0.305]), 'L': book([close - 36_000], [0.495], [0.505])}  # one old quote: no moves, nothing detected
    assert cal.before_after_rows(clean_matches(close), stale, 3)[2]['kept'] == 0
    empty_before, empty_after, c = cal.before_after_rows(clean_matches(close).iloc[0:0], books, 3)
    assert len(empty_before) == len(empty_after) == 0 and c['matches'] == 0


def test_close_based_at_after_label_names_the_selection():
    assert 'defined using the close' in cal.SPLITS[1] and 'not a calibration test' in cal.SPLITS_DETECTED[1]


def test_logistic_beta_weights_equal_duplicated_rows():
    X = np.column_stack([np.ones(6), np.log(np.array([0.1, 0.2, 0.3, 0.4, 0.45, 0.5]) / (1 - np.array([0.1, 0.2, 0.3, 0.4, 0.45, 0.5])))])
    y = np.array([0, 0, 1, 0, 1, 1.0])
    weight = np.array([2, 0, 1, 3, 1, 1.0])
    rows = np.repeat(np.arange(6), weight.astype(int))
    assert np.allclose(cal.logistic_beta(X, y, weight), cal.logistic_beta(X[rows], y[rows], np.ones(len(rows))))


def paired_rows(prices, won, events):
    return pd.DataFrame(dict(event=events, price=prices, won=won))


def test_paired_interval_identical_times_give_zero_and_is_reproducible():
    rng = np.random.default_rng(0)
    price = rng.uniform(0.05, 0.5, 200)
    rows = paired_rows(price, (rng.uniform(size=200) < price).astype(float), np.repeat(np.arange(20), 10))
    out = cal.paired_interval(rows, rows, reps=50)
    assert list(out.quantity) == ['slope'] + [f'gap {a:.1f}-{b:.1f}' for a, b in zip(cal.EDGES[:-1], cal.EDGES[1:])]
    assert np.allclose(out[['estimate', 'ci_lo', 'ci_hi']].dropna().to_numpy(), 0) and (out.valid_draws == 50).all()  # same rows at both times: every difference is exactly 0
    assert cal.paired_interval(rows, rows.assign(won=1 - rows.won), reps=50).equals(cal.paired_interval(rows, rows.assign(won=1 - rows.won), reps=50))


def test_paired_interval_gap_difference_and_bins_missing_at_one_time():
    before = paired_rows([0.05, 0.05, 0.45, 0.45], [0, 0, 1, 1], ['A', 'A', 'B', 'B'])  # bin 0-0.1 gap -0.05, bin 0.4-0.5 gap +0.55
    after = paired_rows([0.05, 0.05, 0.45, 0.45], [1, 0, 0, 0], ['A', 'A', 'B', 'B'])  # gaps +0.45 and -0.45
    out = cal.paired_interval(before, after, reps=20).set_index('quantity')
    assert round(out.loc['gap 0.0-0.1', 'estimate'], 6) == -0.5 and round(out.loc['gap 0.4-0.5', 'estimate'], 6) == 1.0
    assert out.loc['gap 0.1-0.2', ['estimate', 'ci_lo', 'ci_hi']].isna().all() and out.loc['gap 0.1-0.2', 'valid_draws'] == 0  # no match in the bin at either time
    assert len(cal.paired_interval(before.iloc[0:0], after.iloc[0:0])) == 0


def test_no_price_causes_stale_one_sided_none():
    close, books = clean_books(200)
    matches = clean_matches(close, tour='WTA', minutes=np.nan)
    assert len(cal.no_price_causes(matches, books, 3)) == 0  # priced at both times: nothing dropped
    times, bid, ask = books['W']
    early = times < times[195]  # the winner's quotes before minute 195 (the before time is about minute 188)

    def causes(winner, loser):
        out = cal.no_price_causes(matches, {'W': winner, 'L': loser}, 3)
        return list(out.cause), list(out.tour), list(out.event)

    one_sided_w = (times, np.where(early, 0.0, bid), ask)  # bid 0 = one-sided
    one_sided_l = (times, np.where(early, 0.0, 0.495), np.full(len(times), 0.505))
    stale_l = (times[:1], np.array([0.495]), np.array([0.505]))  # one old two-sided quote
    none_w = (times[~early], bid[~early], ask[~early])  # no quote before the before time
    assert causes(one_sided_w, one_sided_l) == (['one-sided'], ['WTA'], ['E'])
    assert causes(one_sided_w, stale_l)[0] == ['stale (older than 5 min)']  # stale wins over one-sided
    assert causes(none_w, (times[~early], np.full((~early).sum(), 0.495), np.full((~early).sum(), 0.505)))[0] == ['no quote from either player']
    assert len(cal.no_price_causes(matches.iloc[0:0], books, 3)) == 0


def test_clean_sample_variants():
    close, books = clean_books(200)
    two = pd.concat([clean_matches(close, tour='ATP', minutes=np.nan, ).assign(scheduled=close - 40_000), clean_matches(close, tour='WTA', minutes=np.nan)], ignore_index=True)
    assert len(cal.clean_sample(two, books, 3, 'all matches')) == 2
    assert list(cal.clean_sample(two, books, 3, 'scheduled start only').tour) == ['ATP']
    assert len(cal.clean_sample(two, books, 3, 'ATP, start error under 10 min')) == 0  # no score-file minutes
    first = cal.first_burst(*cal.minute_moves(books, 'W', 'L', close, close)[:2], -np.inf, cal.DETECT_MOVE, 3)
    atp = clean_matches(close, tour='ATP', minutes=(close - first) / 60 + 5)  # true start 5 min after the detection: error -5 min
    assert len(cal.clean_sample(atp, books, 3, 'ATP, start error under 10 min')) == 1
    far = clean_matches(close, tour='ATP', minutes=(close - first) / 60 + 10)  # exactly 10 min off: not under 10
    assert len(cal.clean_sample(far, books, 3, 'ATP, start error under 10 min')) == 0
