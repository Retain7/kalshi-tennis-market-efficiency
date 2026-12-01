"""Tests for src/tdm/entities/elo.py: no look-ahead, K decay, zero-sum update, blend, walkover/retirement, scores, fits, seed baseline, loader."""
import numpy as np
import pandas as pd
import pytest

from tdm.entities import elo

PARAMS = {'k_numerator': 250, 'k_offset': 5, 'k_exponent': 0.4, 'k_scale': 1.0, 'surface_blend_alpha': 0.5, 'bo5_factor': 1.0, 'drop_retirements': False}


def match(date, rnd, w, l, surface='Hard', best_of=3, wr=np.nan, lr=np.nan, ret=False, wo=False, tour='ATP', event='E1'):
    return dict(date=pd.Timestamp(date), tour=tour, tourney_id=event, round_order=rnd, winner_id=w, loser_id=l, surface=surface, best_of=best_of,
                winner_rank=wr, loser_rank=lr, retirement=ret, walkover=wo)


def table(rows):
    return pd.DataFrame(rows)


def run(rows, **params):
    return elo.run_elo(table(rows), {**PARAMS, **params})


def random_matches(n=60, seed=1):
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        a, b = rng.choice(8, 2, replace=False)
        rows.append(match(pd.Timestamp('2024-01-01') + pd.Timedelta(days=7 * (i // 4)), i % 4 + 1, int(a), int(b), surface=['Hard', 'Clay'][i % 2],
                          event=f'E{i // 4}'))
    return rows


# 1. no look-ahead
def test_deleting_later_dates_leaves_earlier_predictions_unchanged():
    rows = random_matches()
    full, _ = run(rows)
    cut = pd.Timestamp('2024-02-01')
    kept, _ = run([r for r in rows if r['date'] <= cut])
    n = len(kept)
    assert n < len(full)
    pd.testing.assert_frame_equal(full.iloc[:n].reset_index(drop=True), kept.reset_index(drop=True))


def test_deleting_later_rounds_of_same_event_leaves_earlier_rounds_unchanged():
    rows = random_matches()
    full, _ = run(rows)
    kept_rows = [r for r in rows if not (r['date'] == pd.Timestamp('2024-01-15') and r['round_order'] >= 3)]
    kept, _ = run(kept_rows)
    key = ['date', 'round_order', 'winner_id', 'loser_id']
    merged = kept.merge(full, on=key, suffixes=('_k', '_f'))
    assert len(merged) == len(kept)
    # every kept match that comes before the deleted rounds is identical; later matches may legitimately differ
    early = merged[(merged.date < '2024-01-15') | ((merged.date == '2024-01-15') & (merged.round_order < 3))]
    assert len(early) > 0
    assert np.allclose(early.p_winner_k, early.p_winner_f)


def test_same_batch_matches_do_not_see_each_other():
    # round robin: same date and round_order, player 1 plays twice; the second match must be predicted from the state before the batch
    out, state = run([match('2024-01-01', 1, 1, 2), match('2024-01-01', 1, 3, 1)])
    assert out.p_winner.tolist() == [0.5, 0.5]
    # and the batch is applied in full: player 1 played twice, K decays on the second update
    assert state[('ATP', 1)]['n'] == 2
    k0, k1 = elo.k_factor(0, PARAMS), elo.k_factor(1, PARAMS)
    assert state[('ATP', 1)]['surface']['Hard'] == pytest.approx(1500 + k0 / 2 - k1 * elo.expected(1500 + k0 / 2, 1500))


def test_hand_computed_three_matches():
    # Hard, best of 3, alpha 0.5, all new players at 1500. K(n) = 250/(n+5)^0.4 written out here, not taken from the module.
    K = lambda n: 250 / (n + 5) ** 0.4
    E = lambda a, b: 1 / (1 + 10 ** ((b - a) / 400))
    a1, b1 = 1500 + K(0) / 2, 1500 - K(0) / 2                      # day 1: A beats B (p = 0.5)
    pa2 = E(a1, 1500)                                              # day 2: A beats C
    a2, c2 = a1 + K(1) * (1 - pa2), 1500 - K(0) * (1 - pa2)
    pb3 = E(b1, c2)                                                # day 3: B beats C
    b3 = b1 + K(1) * (1 - pb3)
    out, state = run([match('2024-01-01', 1, 'A', 'B'), match('2024-01-02', 1, 'A', 'C'), match('2024-01-03', 1, 'B', 'C')])
    assert out.p_winner.tolist() == pytest.approx([0.5, pa2, pb3])
    assert state[('ATP', 'A')]['overall'] == pytest.approx(a2) and state[('ATP', 'B')]['overall'] == pytest.approx(b3)
    assert state[('ATP', 'A')]['surface']['Hard'] == pytest.approx(a2)


def test_same_event_later_round_uses_earlier_round_result():
    out, _ = run([match('2024-01-01', 1, 1, 2), match('2024-01-01', 2, 1, 3)])
    assert out.rating_winner.iloc[1] > out.rating_loser.iloc[1]      # 1 won round 1, so rated above fresh player 3


# 2. K decay and zero-sum
def test_k_decays_with_matches():
    ks = [elo.k_factor(n, PARAMS) for n in (0, 1, 10, 100)]
    assert ks == sorted(ks, reverse=True)
    assert elo.k_factor(0, PARAMS) == pytest.approx(250 / 5 ** 0.4)
    assert elo.k_factor(0, {**PARAMS, 'k_scale': 0.5}) == pytest.approx(0.5 * 250 / 5 ** 0.4)


def test_update_zero_sum_for_equal_k():
    _, state = run([match('2024-01-01', 1, 1, 2)])
    w, l = state[('ATP', 1)], state[('ATP', 2)]
    assert w['overall'] + l['overall'] == pytest.approx(3000)
    assert w['overall'] - 1500 == pytest.approx(elo.k_factor(0, PARAMS) / 2)          # 50-50 expected
    assert w['surface']['Hard'] + l['surface']['Hard'] == pytest.approx(3000)
    assert w['n'] == l['n'] == 1


def test_expected_probability():
    assert elo.expected(1500, 1500) == 0.5
    assert elo.expected(1900, 1500) == pytest.approx(10 / 11)
    assert elo.expected(1500, 1900) == pytest.approx(1 / 11)


# 3. blend
def test_blend_mixes_overall_and_surface():
    rows = [match('2024-01-01', 1, 1, 2, surface='Clay'), match('2024-02-01', 1, 1, 3, surface='Hard')]
    _, state = run(rows)
    first, _ = run(rows)
    p1 = state[('ATP', 1)]
    # player 1's Hard rating is still the start (1500) after one Clay win; overall moved up
    assert p1['overall'] > 1500 and 'Clay' in p1['surface']
    for alpha in (0.0, 0.5, 1.0):
        out, _ = run(rows[:1] + [match('2024-02-01', 1, 1, 3, surface='Clay')], surface_blend_alpha=alpha)
        clay_after_first = 1500 + elo.k_factor(0, PARAMS) / 2
        overall_after_first = clay_after_first       # one match: both start equal and move together
        assert out.rating_winner.iloc[1] == pytest.approx(alpha * overall_after_first + (1 - alpha) * clay_after_first)
    # on a new surface the blend is alpha*overall + (1-alpha)*start
    out, _ = run(rows[:1] + [match('2024-02-01', 1, 1, 3, surface='Grass')], surface_blend_alpha=0.25)
    assert out.rating_winner.iloc[1] == pytest.approx(0.25 * (1500 + elo.k_factor(0, PARAMS) / 2) + 0.75 * 1500)
    assert first.rating_winner.iloc[0] == 1500


def test_missing_surface_uses_overall_only():
    out, state = run([match('2024-01-01', 1, 1, 2, surface=np.nan)])
    assert state[('ATP', 1)]['surface'] == {}
    assert state[('ATP', 1)]['overall'] > 1500
    assert out.p_winner.iloc[0] == 0.5


# 4. walkover / retirement
def test_walkover_dropped_retirement_counted_and_flag():
    rows = [match('2024-01-01', 1, 1, 2, wo=True), match('2024-01-01', 2, 3, 4, ret=True)]
    out, state = run(rows)
    assert len(out) == 1 and out.winner_id.iloc[0] == 3                     # walkover gone, retirement kept
    assert ('ATP', 1) not in state and state[('ATP', 3)]['n'] == 1
    out2, state2 = run(rows, drop_retirements=True)
    assert len(out2) == 0 and state2 == {}


def test_missing_walkover_column_and_nan_flags():
    df = table([match('2024-01-01', 1, 1, 2)]).drop(columns='walkover')
    df['retirement'] = np.nan
    out, _ = elo.run_elo(df, PARAMS)
    assert len(out) == 1


def test_input_not_modified_and_empty_input():
    df = table(random_matches(8))
    before = df.copy()
    elo.run_elo(df, PARAMS)
    pd.testing.assert_frame_equal(df, before)
    out, state = elo.run_elo(df.iloc[0:0], PARAMS)
    assert len(out) == 0 and state == {}


def test_tours_are_separate():
    rows = [match('2024-01-01', 1, 1, 2, tour='ATP'), match('2024-01-02', 1, 1, 2, tour='WTA')]
    out, state = run(rows)
    assert out.p_winner.tolist() == [0.5, 0.5]                              # WTA 1 v 2 did not inherit the ATP result
    assert state[('WTA', 1)]['n'] == 1


def test_unsorted_input_same_as_sorted_and_same_day_ids_may_repeat():
    rows = random_matches(20)
    a, _ = run(rows)
    b, _ = run(rows[::-1])
    key = ['date', 'round_order', 'winner_id', 'loser_id']
    m = a.merge(b, on=key)
    assert np.allclose(m.p_winner_x, m.p_winner_y)


# new-player start, best of 5
def test_rank_map_defaults_and_direction():
    f = elo.make_rank_map(slope=100, anchor=100)
    assert f(100) == 1500 and f(10) > 1500 > f(1000)
    assert f(np.nan) == 1500 and f(None) == 1500 and f(0) == 1500 and f(-3) == 1500
    assert elo.make_rank_map(None)(5) == 1500


def test_new_player_starts_from_entry_ranking():
    rank_map = elo.make_rank_map(slope=100, anchor=100)
    out, _ = elo.run_elo(table([match('2024-01-01', 1, 1, 2, wr=10, lr=1000)]), PARAMS, rank_map)
    assert out.rating_winner.iloc[0] == pytest.approx(rank_map(10)) and out.rating_loser.iloc[0] == pytest.approx(rank_map(1000))
    assert out.p_winner.iloc[0] > 0.5


def test_fit_slope_recovers_known_slope_and_rejects_empty():
    rng = np.random.default_rng(0)
    x = rng.normal(size=200000)
    won = rng.random(200000) < 1 / (1 + np.exp(-0.8 * x))
    assert elo.fit_slope(np.where(won, x, -x)) == pytest.approx(0.8, abs=0.02)   # winner-oriented: flip sign when the "first" side lost
    with pytest.raises(ValueError):
        elo.fit_slope([np.nan])
    with pytest.raises(ValueError):
        elo.fit_slope([0.0, 0.0])


def test_fits_refuse_matches_after_training_end():
    df = table([match('2024-01-01', 1, 1, 2, wr=5, lr=50), match('2025-01-01', 1, 1, 2, wr=5, lr=50)])
    with pytest.raises(ValueError):
        elo.fit_rank_slope(df, '2024-12-31')
    assert elo.fit_rank_slope(df.iloc[:1], '2024-12-31') > 0                   # higher-ranked (smaller number) winner: positive slope
    with pytest.raises(ValueError):
        elo.fit_bo5_factor(df.assign(rating_winner=1, rating_loser=0), '2024-12-31')
    with pytest.raises(ValueError):
        elo.seed_baseline(df.assign(winner_seed=1, loser_seed=2, draw_size=32), df, '2024-12-31')


def test_rank_slope_ignores_missing_and_zero_ranks():
    df = table([match('2024-01-01', 1, 1, 2, wr=5, lr=50), match('2024-01-02', 1, 1, 2, wr=np.nan, lr=50), match('2024-01-03', 1, 1, 2, wr=0, lr=9)])
    assert elo.fit_rank_slope(df, '2024-12-31') == elo.fit_rank_slope(df.iloc[:1], '2024-12-31')


def test_bo5_factor_above_one_when_favourites_win_more_and_bo5_changes_prediction():
    rng = np.random.default_rng(3)
    gap = rng.normal(0, 150, 20000)
    p_true = 1 / (1 + 10 ** (-1.5 * gap / 400))                                 # true factor 1.5
    fav_wins = rng.random(len(gap)) < p_true
    train = pd.DataFrame({'date': pd.Timestamp('2024-01-01'), 'best_of': 5, 'rating_winner': np.where(fav_wins, gap, 0), 'rating_loser': np.where(fav_wins, 0, gap)})
    # first column holds the favourite's rating gap, so winner minus loser is +gap when the favourite won, -gap otherwise
    train['rating_loser'] = np.where(fav_wins, 0, gap)
    train['rating_winner'] = np.where(fav_wins, gap, 0)
    assert elo.fit_bo5_factor(train, '2024-12-31') == pytest.approx(1.5, abs=0.1)
    rows = [match('2024-01-01', 1, 1, 2, best_of=3), match('2024-02-01', 1, 1, 3, best_of=3), match('2024-02-01', 1, 4, 5, best_of=5), match('2024-02-01', 1, 6, 7, best_of=5)]
    out, _ = run(rows, bo5_factor=1.0)
    out5, _ = run(rows, bo5_factor=2.0)
    assert out5.p_winner.iloc[0] == out.p_winner.iloc[0]                         # best-of-3 untouched
    assert elo.expected(1700, 1500, 2.0) > elo.expected(1700, 1500, 1.0)


# 5. scores and seed baseline
def test_brier_logloss_values_nan_and_empty():
    s = elo.brier_logloss([0.5, 0.5])
    assert s['brier'] == pytest.approx(0.25) and s['log_loss'] == pytest.approx(np.log(2)) and s['n'] == 2
    s = elo.brier_logloss([1.0, np.nan, 0.0])
    assert s['n'] == 2 and np.isfinite(s['log_loss'])                            # clipped, so no infinity
    assert elo.brier_logloss([])['n'] == 0 and np.isnan(elo.brier_logloss([])['brier'])
    assert elo.brier_logloss([0.9])['brier'] < elo.brier_logloss([0.6])['brier']


def seed_table(date, seeds_w, seeds_l, draw=32):
    return pd.DataFrame({'date': pd.Timestamp(date), 'winner_seed': seeds_w, 'loser_seed': seeds_l, 'draw_size': draw})


def test_seed_baseline_unseeded_default_and_fit_on_train_only():
    train = seed_table('2024-01-01', [1, 2, np.nan, 3], [8, 16, 4, np.nan])
    test = seed_table('2025-01-01', [1, np.nan, 5], [np.nan, 1, 5])
    gap = elo._seed_gap(test)
    assert gap.tolist() == [9 - 1, 1 - 9, 0]                                     # unseeded in a 32 draw = 32/4 + 1 = 9
    p = elo.seed_baseline(train, test, '2024-12-31')
    assert p.iloc[0] > 0.5 > p.iloc[1] and p.iloc[2] == 0.5
    assert np.isnan(elo.seed_baseline(train, seed_table('2025-01-01', [np.nan], [3], draw=np.nan), '2024-12-31').iloc[0])


def test_seed_baseline_scores_better_than_coin_when_seeds_predictive():
    rng = np.random.default_rng(5)
    n = 4000
    gap = rng.integers(-15, 15, n)
    won = rng.random(n) < 1 / (1 + np.exp(-0.15 * gap))                          # gap = loser seed - first-side seed
    w_seed = np.where(won, 10, 10 + gap)
    l_seed = np.where(won, 10 + gap, 10)
    d = seed_table('2024-01-01', w_seed, l_seed)
    p = elo.seed_baseline(d.iloc[:2000], d.iloc[2000:].assign(date=pd.Timestamp('2025-01-01')), '2024-12-31')
    assert elo.brier_logloss(p)['brier'] < 0.25


# loader
def test_load_sackmann_flags_and_rounds(tmp_path):
    f = tmp_path / 'atp_matches_x.csv'
    pd.DataFrame({'tourney_id': ['T', 'T', 'T'], 'tourney_date': [20240101] * 3, 'round': ['R32', 'F', 'Q1'], 'winner_id': [1, 2, 3], 'loser_id': [4, 5, 6],
                  'surface': ['Hard', 'Clay', np.nan], 'best_of': [3, 5, 3], 'winner_rank': [1, 2, np.nan], 'loser_rank': [3, 4, 5],
                  'score': ['6-4 6-4', '6-4 3-2 RET', 'W/O'], 'winner_seed': [1, np.nan, np.nan], 'loser_seed': [np.nan] * 3, 'draw_size': [32] * 3}).to_csv(f, index=False)
    d = elo.load_sackmann(f, 'ATP')
    assert d.round_order.tolist() == [3, 7, -3]
    assert d.retirement.tolist() == [False, True, False] and d.walkover.tolist() == [False, False, True]
    assert d.date.iloc[0] == pd.Timestamp('2024-01-01') and (d.tour == 'ATP').all()
    bad = pd.read_csv(f)
    bad.loc[0, 'round'] = 'ZZ'
    bad.to_csv(f, index=False)
    with pytest.raises(ValueError):
        elo.load_sackmann(f, 'ATP')


# 8. look-ahead lag between events
LAG = dict(lag_days=7, long_event_lag_days=14, long_event_draw_size=96)


def lag_rows(second_start, draw_size=32):
    first = {**match('2024-01-01', 1, 'A', 'B', event='E1'), 'draw_size': draw_size}
    second = {**match(second_start, 1, 'A', 'C', event='E2'), 'draw_size': 32}
    return [first, second]


def second_event_p(second_start, draw_size=32, **params):
    preds, _ = run(lag_rows(second_start, draw_size), **{**LAG, **params})
    return preds[preds['tourney_id'] == 'E2']['p_winner'].iloc[0]


def test_other_event_visible_only_after_lag():
    unseen = second_event_p('2024-01-01')                 # same start: A's win over B is not visible
    assert unseen == pytest.approx(0.5)
    assert second_event_p('2024-01-07') == pytest.approx(0.5)      # 6 days: still hidden
    assert second_event_p('2024-01-08') > 0.5                       # exactly 7 days: visible


def test_long_event_needs_fourteen_days():
    assert second_event_p('2024-01-14', draw_size=128) == pytest.approx(0.5)   # 13 days
    assert second_event_p('2024-01-15', draw_size=128) > 0.5                   # 14 days


def test_same_event_later_round_sees_earlier_round_despite_lag():
    rows = [match('2024-01-01', 1, 'A', 'B'), match('2024-01-01', 2, 'A', 'C')]
    preds, _ = run(rows, **LAG)
    assert preds['p_winner'].iloc[1] > 0.5


def test_overlapping_events_merge_both_results_into_final_state():
    rows = lag_rows('2024-01-03')                         # E2 starts inside E1's lag window
    _, state = run(rows, **LAG)
    _, state_no_lag = run(rows)
    assert state[('ATP', 'A')]['n'] == 2
    assert state[('ATP', 'A')]['overall'] > 1500
    assert state[('ATP', 'A')]['overall'] != pytest.approx(state_no_lag[('ATP', 'A')]['overall'])  # second match did not see the first


def test_no_rating_uses_a_hidden_result():
    # Deleting an event that started inside the lag window leaves the later event's predictions unchanged.
    rows = [match('2024-01-01', 1, 'A', 'B', event='E1'), match('2024-01-04', 1, 'C', 'D', event='E2'), match('2024-01-04', 1, 'A', 'D', event='E2')]
    full, _ = run(rows, **LAG)
    without, _ = run([rows[0], rows[2]], **LAG)
    p_full = full[(full['winner_id'] == 'A') & (full['tourney_id'] == 'E2')]['p_winner'].iloc[0]
    assert p_full == pytest.approx(without[without['tourney_id'] == 'E2']['p_winner'].iloc[0])


# 9. tuning and bootstrap
def test_tune_refuses_later_dates_and_returns_grid():
    rows = table(random_matches())
    with pytest.raises(ValueError):
        elo.tune_elo(rows, '2024-01-02', '2024-01-01', PARAMS, None, [1.0], [0.5])
    grid = elo.tune_elo(rows, '2030-01-01', '2024-01-01', PARAMS, None, [0.5, 1.0], [0.0, 1.0])
    assert len(grid) == 4 and set(grid.columns) >= {'k_scale', 'surface_blend_alpha', 'brier'}


def test_cluster_bootstrap_mean_repeatable_and_edges():
    values, clusters = [-1.0, -1.0, -1.0, -1.0], ['a', 'a', 'b', 'c']
    assert elo.cluster_bootstrap_mean(values, clusters) == elo.cluster_bootstrap_mean(values, clusters)
    assert elo.cluster_bootstrap_mean(values, clusters) == pytest.approx((-1.0, -1.0, -1.0))
    assert all(np.isnan(elo.cluster_bootstrap_mean([np.nan], ['a'])))
    mean, low, high = elo.cluster_bootstrap_mean([0.0, 1.0, 0.0, 1.0], ['a', 'a', 'b', 'b'], reps=500)
    assert low <= mean <= high
