"""Tests for src/tdm/model/strength.py and src/tdm/analysis/strength_fit_table.py (synthetic data only): ridge fit (spec 11.2), per-player prior weight, leave-one-event-out lambda,
wild cluster bootstrap, Elo career counts, fit inputs known before the fit time only."""
import numpy as np
import pandas as pd
import pytest

from tdm.analysis import strength_fit_table as ft
from tdm.model import strength as st

mf = ft.mf


# ---------- strength.py ----------

def test_clipped_logit_and_spread_weight():
    assert st.clipped_logit([0.5])[0] == 0 and st.clipped_logit([0.0, 1.0]) == pytest.approx([-np.log(99), np.log(99)])
    assert list(st.spread_weight([0.0, 0.01, 0.02, 0.1])) == pytest.approx([1.0, 1.0, 0.25, 0.01])      # floor at 0.01 dollars


def test_prior_weights_rise_with_n_and_single_lambda_is_flat():
    w = st.prior_weights([0, 5, 100, 1000], 2.0)
    assert np.all(np.diff(w) > 0) and st.prior_weights([100], 1.0)[0] == pytest.approx(((100 + 5) / 105) ** 0.4)
    assert list(st.prior_weights([0, 50, 1000], 3.0, per_player=False)) == [3.0, 3.0, 3.0]


def test_equal_n_gives_the_single_lambda_fit():
    rng = np.random.default_rng(1)
    pairs, y, w, theta0 = [[0, 1], [2, 3], [1, 2]], rng.normal(size=3), rng.uniform(1, 3, 3), rng.normal(size=4)
    n = np.full(4, 40)
    per_player = st.fit_strengths(pairs, y, w, theta0, st.prior_weights(n, 0.7, True) / ((45 / 105) ** 0.4))   # n equal: every weight is lambda * constant
    single = st.fit_strengths(pairs, y, w, theta0, st.prior_weights(n, 0.7, False))
    assert per_player == pytest.approx(single)


def test_constant_shift_leaves_differences_unchanged():
    rng = np.random.default_rng(2)
    pairs, y, w, theta0, pw = [[0, 1], [1, 2], [3, 0]], rng.normal(size=3), np.ones(3), rng.normal(size=4), np.array([0.5, 1, 2, 3.0])
    base = st.fit_strengths(pairs, y, w, theta0, pw)
    shifted = st.fit_strengths(pairs, y, w, theta0 + 7.3, pw)
    assert shifted - base == pytest.approx(np.full(4, 7.3))             # the prior shifts, so does every theta: every p_ij unchanged
    assert np.subtract.outer(shifted, shifted) == pytest.approx(np.subtract.outer(base, base))


def test_huge_lambda_returns_the_prior():
    theta0 = np.array([0.3, -0.2, 1.0, 0.0])
    theta = st.fit_strengths([[0, 1], [2, 3]], [5.0, -4.0], [1, 1], theta0, np.full(4, 1e12))
    assert theta == pytest.approx(theta0, abs=1e-6)


def test_lambda_zero_reproduces_input_logits_on_a_connected_graph():
    rng = np.random.default_rng(3)
    pairs = [[0, 1], [1, 2], [1, 3], [3, 4]]                            # a tree: the logits are consistent, so the fit is exact
    y = rng.normal(size=4)
    theta = st.fit_strengths(pairs, y, rng.uniform(0.5, 2, 4), rng.normal(size=5), np.zeros(5))
    assert [theta[a] - theta[b] for a, b in pairs] == pytest.approx(list(y))
    assert theta.mean() == pytest.approx(0.0, abs=1e-9)                 # minimum norm: component mean 0


def test_fit_with_no_matches_returns_prior_or_zero():
    assert st.fit_strengths([], [], [], [0.5, -0.5], [1.0, 1.0]) == pytest.approx([0.5, -0.5])
    assert st.fit_strengths([], [], [], [0.5, -0.5], [0.0, 0.0]) == pytest.approx([0.0, 0.0])


def make_group(inputs, ratings, n=None, target=('a', 'b', 0), bo5_target=False):
    players = sorted(ratings)
    rows = [dict(role='player', a=p, rating=ratings[p], n=(n or {}).get(p, 50)) for p in players]
    rows += [dict(role='input', a=a, b=b, y=y, weight=1.0, bo5=int(bo5)) for a, b, y, bo5 in inputs]
    rows.append(dict(role='target', a=target[0], b=target[1], y=target[2], bo5=int(bo5_target)))
    return pd.DataFrame(rows).reindex(columns=ft.COLUMNS)    # same columns as the real table, also when there are no inputs


def test_predict_target_follows_inputs_with_small_lambda_and_prior_with_large():
    group = make_group([('a', 'b', 2.0, False)], {'a': 1500, 'b': 1500})
    assert st.predict_target(group, 1e-4, True) == pytest.approx(2.0, abs=1e-3)
    group = make_group([('a', 'b', 2.0, False)], {'a': 1600, 'b': 1500})
    assert st.predict_target(group, 1e8, True) == pytest.approx(100 * np.log(10) / 400, abs=1e-4)


def test_predict_target_best_of_five_scaling_and_no_inputs():
    group = make_group([('a', 'c', 2.0 * st.BO5_FACTOR, True)], {'a': 1500, 'b': 1500, 'c': 1500}, target=('a', 'c', 0), bo5_target=True)
    assert st.predict_target(group, 1e-6, True) == pytest.approx(2.0 * st.BO5_FACTOR, abs=1e-4)   # input 2F divided by F gives a gap of 2; the best-of-5 target is multiplied by F
    empty = make_group([], {'a': 1700, 'b': 1500})
    assert st.predict_target(empty, 1.0, True) == pytest.approx(200 * np.log(10) / 400)


def test_loeo_lambda_choice_ignores_the_held_out_event():
    rng = np.random.default_rng(4)
    errors, events = rng.uniform(0, 1, (30, 9)), np.repeat(['e1', 'e2', 'e3'], 10)
    chosen, held = st.loeo_errors(errors, events)
    changed = errors.copy()
    changed[events == 'e2'] = rng.uniform(5, 9, (10, 9))                # new data for the held-out event only
    chosen2, held2 = st.loeo_errors(changed, events)
    assert chosen2['e2'] == chosen['e2'] and held2[events == 'e1'].shape == (10,)
    assert held[events == 'e2'] == pytest.approx(errors[events == 'e2', chosen['e2']])   # scored at the lambda chosen without it


def test_loeo_picks_the_best_other_event_lambda_ties_smallest_and_rejects_bad_input():
    errors = np.ones((6, 9))
    errors[:, 3] = 0.1                                                  # lambda index 3 is best everywhere
    chosen, held = st.loeo_errors(errors, np.repeat(['x', 'y', 'z'], 2))
    assert set(chosen.values()) == {3} and held == pytest.approx(np.full(6, 0.1))
    assert set(st.loeo_errors(np.ones((4, 9)), ['x', 'x', 'y', 'y'])[0].values()) == {0}   # all equal: smallest lambda
    with pytest.raises(ValueError):
        st.loeo_errors(np.ones((4, 9)), ['x'] * 4)
    with pytest.raises(ValueError):
        st.loeo_errors(np.array([[np.nan] * 9, [1.0] * 9]), ['x', 'y'])


def test_lambda_grid_is_the_registered_nine_values():
    assert len(st.LAMBDA_GRID) == 9 and st.LAMBDA_GRID[0] == pytest.approx(10 ** -1.5) and st.LAMBDA_GRID[-1] == pytest.approx(10 ** 2.5)


def test_wild_cluster_rejects_about_five_percent_under_a_true_null():
    rng = np.random.default_rng(5)
    clusters = np.repeat(np.arange(24), 6)
    rejections = sum(st.wild_cluster_test(rng.normal(0, 1, 144) + rng.normal(0, 0.5, 24)[clusters], clusters, reps=399, seed=s)['p'] < 0.05 for s in range(1000, 1600))
    assert 0.025 <= rejections / 600 <= 0.085


def test_wild_cluster_detects_a_clear_effect_and_interval_contains_mean():
    rng = np.random.default_rng(6)
    clusters = np.repeat(np.arange(24), 6)
    out = st.wild_cluster_test(rng.normal(-0.5, 1, 144), clusters, reps=2000)
    assert out['p'] < 0.01 and out['low'] < out['mean'] < out['high'] and out['high'] < 0.3
    assert st.wild_cluster_test(-rng.normal(-0.5, 1, 144), clusters, reps=2000)['p'] > 0.95      # wrong sign, side 'below'
    assert st.wild_cluster_test(-rng.normal(-0.5, 1, 144), clusters, reps=2000, side='above')['p'] < 0.01


def test_wild_cluster_is_deterministic_drops_nan_and_handles_degenerate_input():
    values, clusters = np.array([-1.0, -2.0, np.nan, -0.5, -1.5, -1.0]), np.array(list('aabbcc'))
    one, two = (st.wild_cluster_test(values, clusters, reps=500, seed=7) for _ in range(2))
    assert one == two and one['mean'] == pytest.approx(np.mean([-1, -2, -0.5, -1.5, -1]))
    assert np.isnan(st.wild_cluster_test([1.0, 2.0], ['a', 'a'])['p'])      # one event: no test
    assert np.isnan(st.wild_cluster_test([], [])['mean'])
    assert np.isnan(st.wild_cluster_test([1.0, 1.0], ['a', 'b'])['p']) and st.wild_cluster_test([1.0, 1.0], ['a', 'b'])['se'] == 0   # zero spread across events


# ---------- strength_fit_table.py ----------

def test_career_counts_follow_the_visibility_rule_and_skip_walkovers():
    params = dict(lag_days=7, long_event_lag_days=14, long_event_draw_size=96)

    def row(date, event, rnd, w, l, draw=32, walkover=False):
        return dict(date=pd.Timestamp(date), tour='ATP', tourney_id=event, round_order=rnd, winner_id=w, loser_id=l, draw_size=draw, walkover=walkover)
    results = pd.DataFrame([
        row('2026-01-01', 'A', 1, 'p', 'x'), row('2026-01-03', 'A', 2, 'p', 'y'),      # own event: second row counts the first
        row('2026-01-05', 'C', 1, 'x', 'p', draw=128),                                   # event C: A is not visible yet (starts 01-01 + 7 = 01-08)
        row('2026-01-10', 'B', 1, 'q', 'p'),                                             # A visible (01-08); C not (01-05 + 14 = 01-19)
        row('2026-01-20', 'D', 1, 'p', 'r'),                                             # everything visible
        row('2026-01-20', 'D', 1, 'z', 'p', walkover=True)])                             # walkover row is dropped
    out = ft.career_counts(results, params).reset_index(drop=True)
    p_before = [out.n_winner[0], out.n_winner[1], out.n_loser[2], out.n_loser[3], out.n_winner[4]]
    assert p_before == [0, 1, 0, 2, 4] and len(out) == 5


def test_career_counts_same_batch_rows_do_not_count_each_other():
    params = dict(lag_days=0, long_event_lag_days=0, long_event_draw_size=96)
    rows = [dict(date=pd.Timestamp('2026-01-01'), tour='ATP', tourney_id='A', round_order=1, winner_id='p', loser_id=l, draw_size=32, walkover=False) for l in ('x', 'y')]
    assert list(ft.career_counts(pd.DataFrame(rows), params).n_winner) == [0, 0]


def books_from(quotes):
    """quotes: ticker -> list of (end_ts, bid, ask) in dollars."""
    rows = [dict(ticker=t, end_ts=e, yes_bid_c=b * 1e4, yes_ask_c=a * 1e4) for t, qs in quotes.items() for e, b, a in qs]
    return mf.book(pd.DataFrame(rows))


MATCH = dict(event='E', tour='ATP', close_ts=10 ** 6, listing_ts=0, reference_ts=np.nan, price_winner=np.nan, ref_spread=np.nan, rating_w=1500.0, rating_l=1500.0, n_w=10, n_l=10,
             best_of=3, p_elo_winner=0.5, round='second')


def match(match_id, w, l, **kw):
    return {**MATCH, 'match_id': match_id, 'winner_ticker': f'{match_id}-{w}', 'loser_ticker': f'{match_id}-{l}', 'winner_elo_id': w, 'loser_elo_id': l, **kw}


def group_for(target_row, rows, books, target_price=0.6):
    event_matches = pd.DataFrame([target_row, *rows])
    return ft.build_group(next(event_matches[event_matches.match_id == target_row['match_id']].assign(target_price=target_price).itertuples()), event_matches, books)


T_LIST = 100_000


def fixture():
    target = match('T', 'p1', 'p3', listing_ts=T_LIST, rating_w=1600.0, rating_l=1450.0, n_w=30, n_l=3, price_winner=0.55, reference_ts=T_LIST + 5000)
    started = match('M1', 'p1', 'p2', listing_ts=1000, reference_ts=50_000 - 900, price_winner=0.7, ref_spread=0.02, rating_w=1550.0, rating_l=1400.0, n_w=29, n_l=8)
    unstarted = match('M2', 'p3', 'p4', listing_ts=2000, reference_ts=200_000 - 900, rating_w=1500.0, rating_l=1480.0, n_w=2, n_l=40)
    in_play = match('M3', 'p5', 'p6', listing_ts=2000, reference_ts=T_LIST - 300 - 900)
    no_ref = match('M4', 'p7', 'p8', listing_ts=2000)
    later = match('M5', 'p9', 'p10', listing_ts=T_LIST + 1, reference_ts=10 ** 5 + 9 * 10 ** 4)
    no_mid = match('M6', 'p11', 'p12', listing_ts=2000, reference_ts=300_000 - 900)
    books = books_from({'M2-p3': [(T_LIST - 60, 0.40, 0.44)], 'M2-p4': [(T_LIST - 60, 0.56, 0.60)]})
    return target, [started, unstarted, in_play, no_ref, later, no_mid], books


def test_build_group_selects_inputs_known_at_listing_and_counts_the_rest():
    target, rows, books = fixture()
    group, left_out = group_for(target, rows, books)
    inputs = group[group.role == 'input'].set_index('a')
    assert set(inputs.index) == {'p1', 'p3'}                             # started M1 and listed-unstarted M2 only
    assert inputs.loc['p1', 'y'] == pytest.approx(np.log(0.7 / 0.3)) and inputs.loc['p1', 'weight'] == pytest.approx(0.25)    # frozen price, spread 0.02
    assert inputs.loc['p3', 'y'] == pytest.approx(st.clipped_logit([(0.42 + (1 - 0.58)) / 2])[0])    # mean of the winner mid and 1 - loser mid at t
    assert inputs.loc['p3', 'weight'] == pytest.approx(0.0625)           # spread 0.04 both sides
    assert left_out == dict(zip(ft.INPUT_CAUSES, (1, 1, 1)))              # M4 no reference, M3 in play, M6 unstarted without a fresh mid
    assert (group.role == 'target').sum() == 1 and group.target_id.nunique() == 1


def test_build_group_player_snapshot_uses_latest_listed_match_and_target_row():
    target, rows, books = fixture()
    group, _ = group_for(target, rows, books)
    players = group[group.role == 'player'].set_index('a')
    assert set(players.index) == {'p1', 'p2', 'p3', 'p4'}
    assert (players.loc['p1', 'rating'], players.loc['p1', 'n']) == (1600.0, 30)      # target row, not the earlier M1 row
    assert (players.loc['p3', 'rating'], players.loc['p3', 'n']) == (1450.0, 3)       # loser side of the target, not M2
    assert (players.loc['p2', 'rating'], players.loc['p2', 'n']) == (1400.0, 8)       # only M1 lists p2
    assert (players.loc['p4', 'rating'], players.loc['p4', 'n']) == (1480.0, 40)


def test_build_group_uses_nothing_after_the_fit_time():
    target, rows, books = fixture()
    base, _ = group_for(target, rows, books)
    # a quote of the unstarted match one second after t, and a wild match listed after t, change nothing
    later_books = books_from({'M2-p3': [(T_LIST - 60, 0.40, 0.44), (T_LIST + 1, 0.90, 0.94)], 'M2-p4': [(T_LIST - 60, 0.56, 0.60), (T_LIST + 1, 0.05, 0.09)]})
    wild = match('M7', 'p13', 'p14', listing_ts=T_LIST + 1, reference_ts=T_LIST - 10 ** 4, price_winner=0.99, ref_spread=0.01)
    again, _ = group_for(target, [*rows, wild], later_books)
    pd.testing.assert_frame_equal(base.reset_index(drop=True), again.reset_index(drop=True))
    exact_time = match('M8', 'p15', 'p16', listing_ts=T_LIST, reference_ts=T_LIST - 10 ** 4, price_winner=0.8, ref_spread=0.01)      # listed exactly at t: counts (listed at or before t)
    assert 'p15' in set(group_for(target, [*rows, exact_time], books)[0].a)


def test_build_group_started_boundary_is_ten_minutes_after_the_detected_start():
    target, _, books = fixture()
    exactly = match('B1', 'p20', 'p21', listing_ts=1000, reference_ts=T_LIST - 600 - 900, price_winner=0.6, ref_spread=0.01)        # start + 10 min == t: still in play
    just_over = match('B2', 'p22', 'p23', listing_ts=1000, reference_ts=T_LIST - 601 - 900, price_winner=0.6, ref_spread=0.01)      # start + 10 min < t: started
    group, left_out = group_for(target, [exactly, just_over], books)
    assert set(group[group.role == 'input'].a) == {'p22'} and left_out[ft.INPUT_CAUSES[1]] == 1


def test_build_group_with_no_other_matches_and_nan_prices():
    target, _, books = fixture()
    group, left_out = group_for(target, [], books)
    assert list(group.role) == ['player', 'player', 'target'] and sum(left_out.values()) == 0
    nan_price = match('N1', 'p30', 'p31', listing_ts=1000, reference_ts=1000, price_winner=np.nan, ref_spread=np.nan)
    assert group_for(target, [nan_price], books)[1][ft.INPUT_CAUSES[2]] == 1                # started, but no usable price


def test_target_row_holds_the_target_values():
    target, rows, books = fixture()
    group, _ = group_for(target, rows, books, target_price=0.65)
    t = group[group.role == 'target'].iloc[0]
    assert (t.a, t.b, t.bo5) == ('p1', 'p3', 0) and t.y == pytest.approx(np.log(0.65 / 0.35)) and t.y_ref == pytest.approx(np.log(0.55 / 0.45)) and t.p_elo == 0.5


def test_fresh_price_spread_and_first_fresh_price():
    books = books_from({'X-w': [(1000, 0.40, 0.44), (5000, 0.50, 0.52)], 'X-l': [(1000, 0.54, 0.60)]})
    row = type('M', (), dict(winner_ticker='X-w', loser_ticker='X-l', close_ts=10 ** 6))
    price, spread = ft.fresh_price_spread(books, 'X-w', 'X-l', 1100, 10 ** 6)
    assert price == pytest.approx(np.mean([0.42, 1 - 0.57])) and spread == pytest.approx(np.mean([0.04, 0.06]))
    assert np.isnan(ft.fresh_price_spread(books, 'X-w', 'X-l', 1000 + 301, 10 ** 6)[0])           # quotes older than 5 minutes
    assert np.isnan(ft.fresh_price_spread(books, 'X-w', 'X-l', 10 ** 6, 10 ** 6)[0])              # at the close
    price, _ = ft.first_fresh_price(row, books, 1000 + 400)                                        # listed at 1400: the 1000 candle is stale, the first fresh quote is the 5000 candle
    assert price == pytest.approx(0.51)                                                            # loser side stale by then: winner side only
    assert np.isnan(ft.first_fresh_price(row, books, 5000 + 7 * 3600)[0])                          # beyond the window and the data


# ---------- strength_fit_run.py ----------

def test_grid_predictions_and_fold_scores_on_a_tiny_table():
    from tdm.analysis import strength_fit_run as run
    def group(tid, event, y):
        rows = [dict(role='input', a='A', b='B', y=1.0, weight=1.0, bo5=0), dict(role='player', a='A', rating=100.0, n=50), dict(role='player', a='B', rating=0.0, n=50),
                dict(role='target', a='A', b='B', y=y, bo5=0, y_ref=np.nan, p_elo=0.6)]
        return pd.DataFrame(rows).assign(target_id=tid, event=event, tour='ATP')
    table = pd.concat([group('t1', 'E1', 0.5), group('t2', 'E2', 0.5), group('t3', 'E3', 0.5)], ignore_index=True)
    targets, fitted = run.grid_predictions(table, True)
    assert fitted.shape == (3, len(st.LAMBDA_GRID)) and list(targets.target_id) == ['t1', 't2', 't3']
    assert np.all(np.diff(fitted[0]) < 0)                      # more prior weight pulls toward the Elo prior (0.25 logit) and away from the input (1.0)
    scores = run.fold_scores(targets, fitted)
    assert len(scores['sq']) == 3 and set(scores['chosen']) == {'E1', 'E2', 'E3'} and scores['curve'].shape == (len(st.LAMBDA_GRID),)


def test_frozen_target_keeps_rows_with_a_price_and_swaps_the_target():
    from tdm.analysis import strength_fit_run as run
    targets = pd.DataFrame(dict(target_id=['a', 'b', 'c'], event=['E1', 'E1', 'E2'], tour='ATP', y=[0.0, 0.5, 0.0], y_ref=[0.3, np.nan, -0.2], p_elo=0.6))
    fitted = np.arange(6.0).reshape(3, 2)
    new_targets, new_fitted = run.frozen_target(targets, fitted)
    assert list(new_targets.target_id) == ['a', 'c'] and list(new_targets.y) == [0.3, -0.2] and list(new_targets.y_first) == [0.0, 0.0]
    assert new_fitted.tolist() == [[0.0, 1.0], [4.0, 5.0]]
    assert list(targets.y) == [0.0, 0.5, 0.0]                  # the input is not modified
