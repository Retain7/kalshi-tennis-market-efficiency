"""Tests for the other-players study and second formal test in data_visualization/make_figures.py (run from the project root)."""
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, 'data_visualization')
import make_figures as mf  # noqa: E402

@pytest.fixture(autouse=True)
def tmp_out(tmp_path, monkeypatch):  # every test writes to a temp folder, never to data_visualization/
    monkeypatch.setattr(mf, 'OUT', tmp_path)
    for d in ('other_players', 'elimination'):
        (tmp_path / d).mkdir(exist_ok=True)


POS = {i: i for i in range(16)}  # player id = slot, draw of 16: quarters of 4, halves of 8


def test_assign_group_order():
    # winner 0, opponent 2 (sibling pair), quarter = slots 0-3, half = 0-7
    g = {p: mf.assign_group(POS, 16, 0, 2, p) for p in (0, 1, 2, 3, 5, 9)}
    assert g == {0: 'winner', 1: 'same quarter', 2: 'next-round opponent', 3: 'same quarter', 5: 'same half', 9: 'other half'}


def test_assign_group_no_opponent():
    assert mf.assign_group(POS, 16, 0, None, 2) == 'same quarter'


def wins_table():
    # round-1 pairs (block 2): 0 beat 1 at t=100; 2 beat 3 at t=200; block 4: 0 beat 2 at t=900
    return pd.DataFrame({'winner': [0, 2, 0], 'loser': [1, 3, 2], 'block': [2, 2, 4], 'close_ts': [100, 200, 900]})


def test_next_opponent_found_and_time_limit():
    w = wins_table()
    first = w.iloc[0]
    assert mf.next_opponent(w, first, POS, known_by=200) == 2
    assert mf.next_opponent(w, first, POS, known_by=199) is None  # sibling match closes too late: no look-ahead


def test_next_opponent_other_block_size_ignored():
    w = wins_table()
    # winner of block 2 at slot 0 has sibling block slots 2-3 only; the block-4 match must not count
    assert mf.next_opponent(w.iloc[[0, 2]], w.iloc[0], POS, known_by=10_000) is None


def test_placebo_times_gap_count_and_seed():
    closes = np.array([0, 10_000, 20_000])
    t = mf.placebo_times(closes, 50, np.random.default_rng(1), 3600)
    assert len(t) == 50 and t.min() >= 0 and t.max() <= 20_000
    assert (np.abs(t[:, None] - closes[None, :]).min(1) >= 3600).all()
    assert (t == mf.placebo_times(closes, 50, np.random.default_rng(1), 3600)).all()


def test_placebo_times_too_short_raises():
    with pytest.raises(ValueError):
        mf.placebo_times(np.array([0, 100]), 5, np.random.default_rng(1), 3600)


def book(rows):  # rows: (end_ts seconds, bid, ask) in dollars -> the tuple book() builds
    a = np.array(rows, float)
    return a[:, 0], a[:, 1], a[:, 2]


def test_quote_array_matches_scalar_quote():
    b = book([(100, .40, .50), (400, 0, .60), (700, .30, .40)])
    times = np.array([50, 100, 399, 400, 699, 700, 1000, 1500])
    mid, age, _ = mf.quote_array(b, times, close=1500)
    for k, t in enumerate(times):
        m, _, a = mf.quote(b, int(t), 1500)
        assert (np.isnan(m) and np.isnan(mid[k])) or m == pytest.approx(mid[k])
        assert (np.isnan(a) and np.isnan(age[k])) or a == pytest.approx(age[k])


def test_quote_array_edges():
    b = book([(100, .40, .50), (400, 0, .60)])
    mid, age, _ = mf.quote_array(b, np.array([99, 100, 400, 1000]), close=1000)
    assert np.isnan(mid[0]) and np.isnan(age[0])  # before the first candle
    assert mid[1] == pytest.approx(.45) and age[1] == 0
    assert np.isnan(mid[2]) and age[2] == 0  # bid 0 = one side empty, but the candle is new
    assert np.isnan(mid[3]) and np.isnan(age[3])  # at the close: market over
    mid, age, _ = mf.quote_array(None, np.array([1, 2]), 10)
    assert np.isnan(mid).all()
    mid, _, _ = mf.quote_array(book([(0, .5, 1.0)]), np.array([60]), 1000)
    assert np.isnan(mid[0])  # ask = 1 dollar = empty ask


def test_changes_two_sided_and_fresh():
    mid = np.full((2, 80), np.nan)
    age = np.full((2, 80), 100.0)
    mid[0, 0], mid[0, 1 + mf.I60] = .10, .13
    mid[1, 0], mid[1, 1 + mf.I60] = .10, .12
    age[1, 0] = age[1, 1 + mf.I60] = 3.0
    ch = mf.changes(mid, age, fresh_only=False)
    assert ch[0, mf.I60] == pytest.approx(.03) and ch[1, mf.I60] == pytest.approx(.02)
    assert np.isnan(ch[0, 0])  # no quote at that point
    fresh = mf.changes(mid, age, fresh_only=True)
    assert np.isnan(fresh[0, mf.I60]) and fresh[1, mf.I60] == pytest.approx(.02)
    assert mf.changes(mid[:0], age[:0], False).shape == (0, 79)  # empty input


def test_extremes():
    ch = np.full((3, 79), np.nan)
    ch[0, 5], ch[0, 10] = .04, -.02
    ch[1, :] = 0.0
    ex = mf.extremes(ch)
    assert ex.rise[0] == pytest.approx(.04) and ex.rise_min[0] == mf.GRID[5] and ex.fall[0] == pytest.approx(-.02) and ex.fall_min[0] == mf.GRID[10]
    assert ex.rise[1] == 0 and np.isnan(ex.rise_min[1]) and ex.fall[1] == 0  # flat path: no rise or fall
    assert ex.rise.isna()[2] and ex.fall.isna()[2]  # nothing quoted
    only_fall = np.full((1, 79), np.nan)
    only_fall[0, 3] = -.01
    assert mf.extremes(only_fall).rise[0] == 0  # rise is clipped at 0 when every change is negative


def test_group_stats_counts_and_share():
    ch = np.full((4, 79), np.nan)
    ch[:, 0] = [.01, .03, .05, np.nan]
    ok = np.zeros((4, 79), bool)
    ok[:, 0] = True
    upd = np.zeros((4, 79), bool)
    upd[:2, 0] = True
    s = mf.group_stats(ch, ok, upd, np.array(['a', 'a', 'b', 'c']))
    assert s.n[0] == 3 and s.events[0] == 2 and s['median'][0] == pytest.approx(.03)
    assert s.share_updated[0] == 0.5 and np.isnan(s.share_updated[1])  # no usable quote at offset 1


def test_holm_known_values_and_monotone():
    adj = mf.holm({'a': .01, 'b': .04})
    assert adj == {'a': pytest.approx(.02), 'b': pytest.approx(.04)}
    adj = mf.holm({'a': .03, 'b': .04})  # step-down: b cannot fall below a
    assert adj['b'] == pytest.approx(.06) and adj['a'] == pytest.approx(.06)
    assert mf.holm({'a': .9, 'b': .8})['a'] == 1.0  # capped
    assert mf.holm({}) == {}


def test_wild_cluster_p():
    rng = np.random.default_rng(0)
    clusters = np.repeat(np.arange(20), 5)
    stat, p = mf.wild_cluster_p(np.full(100, .01), clusters, 2000, rng, two_sided=False)
    assert stat == pytest.approx(.01) and p < .01  # same sign in every cluster
    _, p = mf.wild_cluster_p(np.zeros(100), clusters, 500, rng, two_sided=False)
    assert p == 1.0  # nothing to reject
    sym = np.tile([.01, -.01], 50)  # mean exactly 0
    assert mf.wild_cluster_p(sym, clusters, 500, rng, two_sided=True)[1] > .5
    _, p_one = mf.wild_cluster_p(np.full(100, -.01), clusters, 2000, rng, two_sided=False)
    assert p_one > .9  # wrong direction under a one-sided test
    _, p_two = mf.wild_cluster_p(np.full(100, -.01), clusters, 2000, rng, two_sided=True)
    assert p_two < .01


def test_wild_cluster_p_single_cluster_cannot_reject():
    # one cluster: only two sign patterns exist, so the smallest possible p is about 0.5
    _, p = mf.wild_cluster_p(np.full(10, .02), np.zeros(10), 1000, np.random.default_rng(0), two_sided=True)
    assert p > .4


def test_grid_shape():
    assert len(mf.GRID) == 79 and mf.GRID[0] == -30 and mf.GRID[-1] == 120 and (np.diff(mf.GRID[:61]) == 1).all() and (np.diff(mf.GRID[60:]) == 5).all()
    assert mf.ALL_OFFSETS[0] == mf.ELIM_REF and mf.GRID[mf.I60] == 60


def test_placebo_times_match_hour_follows_close_hours_and_gap():
    day = 86400
    closes = np.array([d * day + 20 * 3600 + 1800 for d in range(10)])  # every close at 20:30 UTC, a day apart
    t = mf.placebo_times(closes, 200, np.random.default_rng(3), 600, match_hour=True)
    assert len(t) == 200 and t.min() >= closes[0] and t.max() <= closes[-1]
    assert ((t % day) // 3600 == 20).mean() == 1  # hour 20 only (the hour of every close)
    assert np.abs(t[:, None] - closes[None, :]).min() >= 600
    assert (t == mf.placebo_times(closes, 200, np.random.default_rng(3), 600, match_hour=True)).all()


def test_placebo_times_match_hour_short_event_raises():
    with pytest.raises(ValueError):
        mf.placebo_times(np.array([20 * 3600, 20 * 3600 + 100]), 5, np.random.default_rng(1), 3600, match_hour=True)


def test_quote_array_returns_spread():
    b = book([(100, .40, .50), (400, 0, .60)])
    _, _, spread = mf.quote_array(b, np.array([99, 100, 400]), close=1000)
    assert np.isnan(spread[0]) and spread[1] == pytest.approx(.10) and np.isnan(spread[2])


def test_group_stats_mean_ci_and_share_moved():
    ch = np.full((4, 79), np.nan)
    ch[:, 0] = [.0, .01, .02, .03]
    ok, upd = np.ones((4, 79), bool), np.zeros((4, 79), bool)
    s = mf.group_stats(ch, ok, upd, np.array(['a', 'a', 'b', 'b']))
    assert s['mean'][0] == pytest.approx(.015) and s.share_moved[0] == pytest.approx(.75)  # .01 counts as moved (float32-safe threshold)
    assert s.mean_ci_lo[0] < .015 < s.mean_ci_hi[0]
    one_event = mf.group_stats(ch, ok, upd, np.array(['a'] * 4))
    assert np.isnan(one_event.mean_ci_lo[0])  # one cluster: no interval
    assert np.isnan(s['mean'][1]) and np.isnan(s.share_moved[1])  # no valid change at offset 1


def test_clustered_mean():
    r = mf.clustered_mean([1, 3, np.nan, 5], ['a', 'a', 'a', 'b'])
    assert r['n'] == 3 and r['events'] == 2 and r['mean'] == pytest.approx(3)
    assert mf.clustered_mean([np.nan], ['a'])['n'] == 0
    assert np.isnan(mf.clustered_mean([1, 2], ['a', 'a'])['ci_lo'])


def moves_frame():
    rows = []
    for k, (ev, stage, out_ref) in enumerate([('e1', 'Semifinal', .01), ('e2', 'Quarterfinal', .10), ('e3', 'Earlier rounds', .30), ('e4', 'Round of 16', .02)]):
        rows.append({'event': ev, 'stage': stage, 'out_ref': out_ref, 'implied': out_ref + .02, 'match_ref': .5, 'mid_-5': out_ref, 'mid_5': out_ref + .02,
                     'mid_60': out_ref + .01 * k, 'mid_-180': out_ref, 'age_ref': 1, 'age_-5': 1, 'age_5': 1, 'age_60': 1, 'spread_5': .02, 'spread_60': np.nan if k == 0 else .04})
    return pd.DataFrame(rows).assign(**{f'mid_{k}': .5 for k in mf.ELIM_OFFSETS if f'mid_{k}' not in ('mid_-5', 'mid_5', 'mid_60', 'mid_-180')})


def test_elimination_usable_drops_implied_above_one():
    m = moves_frame()
    m.loc[1, 'implied'] = 1.076
    u = mf.elimination_usable(m)
    assert len(u) == 3 and 'e2' not in set(u.event)


def test_winner_splits_groups_and_label():
    out = mf.winner_splits(moves_frame())
    assert len(out) == 7 and (out.status == 'exploratory').all() and out.variant.str.contains('exploratory').all()
    by = out.set_index('variant').n
    assert by['winner gap split, round: Semifinal (exploratory)'] == 1 and by['winner gap split, round: Earlier rounds (exploratory)'] == 1
    assert by['winner gap split, title price below 0.02 (exploratory)'] == 1  # out_ref .01 only; .02 falls in the middle group
    assert by['winner gap split, title price 0.02 to 0.15 (exploratory)'] == 2
    assert by['winner gap split, title price 0.15 or more (exploratory)'] == 1


def test_event_wins_override_makes_leaver_the_loser(tmp_path, monkeypatch):
    import json
    (tmp_path / 'data/processed/draws').mkdir(parents=True)
    (tmp_path / 'data/processed/draws/T.json').write_text(json.dumps({'slots': [{'player_id': 1, 'slot': 1}, {'player_id': 2, 'slot': 2}, {'player_id': 3, 'slot': 3}, {'player_id': 4, 'slot': 4}]}))
    monkeypatch.chdir(tmp_path)
    mo = pd.DataFrame({'ticker': ['o1'], 'tourney_id': ['T'], 'player_id': [1.0], 'close_ts': [9]})
    mm = pd.DataFrame({'ticker': ['a-1', 'a-2', 'b-3', 'b-4'], 'tourney_id': 'T', 'match_id': ['A', 'A', 'B', 'B'], 'player_id': [1., 2., 3., 4.],
                       'player_name': ['P1', 'P2', 'P3', 'P4'], 'close_ts': [100, 100, 200, 200], 'settle_value': [2500, 7500, 2500, 7500]})  # both settle in the middle
    assert mf.event_wins('T', mo, mm)[3].empty  # no override: no clean win
    wins = mf.event_wins('T', mo, mm, {'A': 'P2'})[3]
    assert list(wins.match_id) == ['A'] and wins.winner[0] == 1 and wins.loser[0] == 2
    assert mf.event_wins('T', mo, mm, {'A': 'Nobody'})[3].empty  # name not in the match: ignored


# second_test cost view, opponent: edge = real signed move minus half the gaps (no placebo subtraction), same for the buy-No direction; net = minus the fee at both midpoints.
def test_second_test_opponent_edge_uses_real_signed_move(monkeypatch):
    monkeypatch.setitem(mf.CFG, 'bootstrap_reps', 50)
    i60 = 1 + mf.I60
    rows = [('A', 'A:1', 'real', 0.10, 0.14, 0.3), ('A', 'A:1', 'placebo', 0.10, 0.11, 0.3),   # upset predicted: buy, change +0.04, placebo +0.01
            ('B', 'B:1', 'real', 0.20, 0.16, 0.8), ('B', 'B:1', 'placebo', 0.20, 0.20, 0.8)]  # fall predicted: buy No, change -0.04 -> signed +0.04
    meta = pd.DataFrame({'event': [r[0] for r in rows], 'close_id': [r[1] for r in rows], 'match_id': 1, 'kind': [r[2] for r in rows], 'draw': 0, 'group': 'next-round opponent'})
    mid, age, spread = (np.full((4, 80), np.nan, np.float32) for _ in range(3))
    mid[:, 0], mid[:, i60] = [r[3] for r in rows], [r[4] for r in rows]
    age[:] = 0
    spread[:, 0] = spread[:, i60] = 0.02
    moves = pd.DataFrame({'event': ['A', 'B'], 'match_id': 1, 'match_ref': [0.3, 0.8], 'implied': 0.5, 'out_ref': 0.1, 'stage': 'Semifinal', 'age_ref': 0.0})
    for k in mf.ELIM_OFFSETS:
        moves[f'mid_{k}'], moves[f'age_{k}'] = 0.2, 0.0
    moves['spread_5'] = moves['spread_60'] = 0.02
    res = mf.second_test(meta, mid, age, spread, moves, 'v', False, 'reference').iloc[1]
    assert res.n == 2 and res.statistic == pytest.approx((0.03 + 0.04) / 2)
    assert res.cost_view_edge_at_ask == pytest.approx(0.04 - 0.02)
    assert res.cost_view_edge_net_fee < res.cost_view_edge_at_ask


def test_match_mid_sides_and_average():
    mb = {'w': book([(0, .58, .62)]), 'l': book([(0, .38, .42)])}
    w = type('W', (), {'winner_ticker': 'w', 'loser_ticker': 'l'})()
    avg, own, other = mf.match_mid(mb, w, 1000, -1)
    assert own == pytest.approx(.60) and other == pytest.approx(.60) and avg == pytest.approx(.60)
    avg, own, other = mf.match_mid(mb, type('W', (), {'winner_ticker': 'w', 'loser_ticker': 'none'})(), 1000, -1)
    assert avg == pytest.approx(.60) and np.isnan(other)  # loser side missing: average = winner side alone
    assert np.isnan(mf.match_mid(mb, w, 1000, 0)[0])  # at the close: no quote


def test_winner_noise_control_no_noise_gives_zero_simulated_gap():
    m = moves_frame().assign(match_ref=.5, match_150=.5, match_210=.5, match_w=.5, match_l=.5, mid_60=.05)
    t = mf.winner_noise_control(m)
    sim = t[t.variant.str.startswith('simulation')].iloc[0]
    assert sim.noise_sd == 0 and sim.mean_gap == pytest.approx(0, abs=1e-12)  # equal reads: noise sd 0, so an efficient market has no gap
    one = t.iloc[0]
    assert one.n == 4 and one.mean_gap == pytest.approx((m.mid_60 - m.out_ref / .5).mean())
    assert len(t) == 7


def test_big_match_moves_counts_outside_last_minutes(monkeypatch):
    wins = pd.DataFrame({'match_id': ['M'], 'winner_ticker': ['w'], 'loser_ticker': ['l'], 'close_ts': [3600], 'block': [16]})
    monkeypatch.setattr(mf, 'event_wins', lambda tid, mo, mm, left=None: (16, None, None, wins))
    mb = {'w': book([(0, .49, .51), (1200, .09, .11), (3100, .95, .97)]), 'l': book([(0, .49, .51), (1200, .89, .91), (3100, .01, .03)])}
    ev = pd.DataFrame({'tourney_id': ['T']})
    t = mf.big_match_moves((None, mb, None, None, ev), pd.Series({'M': 0.0}), 6 * 3600, 600).iloc[0]
    assert t.stage == 'Final' and t.matches == 1 and t.minutes == 49 and t.minutes_filtered == 49
    assert t['moves_0.18_unfiltered'] == t['moves_0.18_filtered'] == 1 and t['moves_0.43_unfiltered'] == 0  # .40 move at minute 20; the move at 3100 s is in the excluded last 10 minutes
    assert t.share_two_sided == 1 and t.player_minutes == 100
    none = mf.big_match_moves((None, mb, None, None, ev), pd.Series({'M': np.nan}), 6 * 3600, 600)
    assert none.empty  # unknown start: not a usable live window


def test_big_match_moves_wide_gap_is_filtered_out(monkeypatch):
    wins = pd.DataFrame({'match_id': ['M'], 'winner_ticker': ['w'], 'loser_ticker': ['none'], 'close_ts': [3600], 'block': [16]})
    monkeypatch.setattr(mf, 'event_wins', lambda tid, mo, mm, left=None: (16, None, None, wins))
    mb = {'w': book([(0, .49, .51), (1200, .09, .99)])}  # the quote jumps to a 0.90 gap: midpoint .54 (a move of .04) and never a tight pair
    ev = pd.DataFrame({'tourney_id': ['T']})
    t = mf.big_match_moves((None, mb, None, None, ev), pd.Series({'M': 0.0}), 6 * 3600, 600).iloc[0]
    assert t['moves_0.18_unfiltered'] == 0
    mb = {'w': book([(0, .49, .51), (1200, 0.01, .99), (1260, .09, .11)])}  # wide gap one minute, then tight: the .40 move is not counted as filtered
    t = mf.big_match_moves((None, mb, None, None, ev), pd.Series({'M': 0.0}), 6 * 3600, 600).iloc[0]
    assert t['moves_0.18_filtered'] == 0 and t.minutes_filtered < t.minutes


def late_move_inputs():
    # closes A (upset predicted, sign +1) and B (match_ref .8, sign -1); a third close C has no +60 quote. Columns: 0 = reference, 1 + index(+5), 1 + I60.
    lo, hi = 1 + int(np.flatnonzero(mf.GRID == 5)[0]), 1 + mf.I60
    rows = [('A', 'A:1', 'real', .10, .15), ('A', 'A:1', mf.TM, .10, .11), ('B', 'B:1', 'real', .20, .17), ('B', 'B:1', mf.TM, .20, .20),
            ('C', 'C:1', 'real', .20, np.nan), ('C', 'C:1', mf.TM, .20, .20)]
    meta = pd.DataFrame({'event': [r[0] for r in rows], 'close_id': [r[1] for r in rows], 'match_id': 1, 'kind': [r[2] for r in rows], 'draw': 0, 'group': 'next-round opponent'})
    mid, age = np.full((6, 80), np.nan, np.float32), np.zeros((6, 80), np.float32)
    mid[:, lo], mid[:, hi] = [r[3] for r in rows], [r[4] for r in rows]
    moves = pd.DataFrame({'event': ['A', 'B', 'C'], 'match_id': 1, 'match_ref': [.3, .8, .3]})
    return meta, mid, age, moves, lo


# opponent_late_move: +5 to +60 change, signed, real minus time-matched placebo; NaN closes dropped; fresh sample drops stale quotes; writes the csv.
def test_opponent_late_move_signed_difference_and_fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(mf, 'OUT', tmp_path)
    meta, mid, age, moves, lo = late_move_inputs()
    t = mf.opponent_late_move(meta, mid, age, moves).set_index(['sample', 'measure'])
    assert (t.status == 'exploratory').all() and (tmp_path / 'other_players/opponent_late_move.csv').exists()
    real = t.loc[('all two-sided', 'real closes')]
    assert real.n == 2 and real.events == 2 and real['mean'] == pytest.approx((0.05 + 0.03) / 2)  # B: -0.03 x -1; C dropped (no +60)
    assert t.loc[('all two-sided', 'real minus placebo'), 'mean'] == pytest.approx((0.04 + 0.03) / 2)
    age[0, lo] = 10  # A real is stale at +5
    fresh = mf.opponent_late_move(meta, mid, age, moves).set_index(['sample', 'measure']).loc[('fresh two-sided', 'real closes')]
    assert fresh.n == 1 and fresh['mean'] == pytest.approx(0.03)


# opponent_same_closes: both windows on the closes that have both; a stale reference quote drops the reference window only in the fresh sample; counts show each drop.
def test_opponent_same_closes_intersection_and_fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(mf, 'OUT', tmp_path)
    meta, mid, age, moves, lo = late_move_inputs()
    mid[:4, 0] = [.10, .10, .20, .20]  # references for A and B (and their placebos); C has no +60 quote
    t = mf.opponent_same_closes(meta, mid, age, moves).set_index(['sample', 'window'])
    assert (tmp_path / 'other_players/opponent_same_closes.csv').exists()
    a, b = t.loc[('all two-sided', 'reference to +60')], t.loc[('all two-sided', '+5 to +60')]
    assert a.closes_with_move == b.closes_with_move == 2 and a.n_shared == b.n_shared == 2 and a.n_all == 2
    assert a.mean_shared == pytest.approx((0.05 - 0.01 + 0.03) / 2) and b.mean_shared == pytest.approx(a.mean_shared) and b.mean_all == pytest.approx(a.mean_shared)  # reference = +5 quote here
    age[0, 0] = 10  # A real is stale at the reference: only the reference window loses it in the fresh sample
    t = mf.opponent_same_closes(meta, mid, age, moves).set_index(['sample', 'window'])
    a, b = t.loc[('fresh two-sided', 'reference to +60')], t.loc[('fresh two-sided', '+5 to +60')]
    assert a.closes_with_move == 1 and b.closes_with_move == 2 and a.n_shared == b.n_shared == 1 and b.n_all == 2 and a.n_all == 1
    assert a.mean_shared == pytest.approx(0.03) and a.events_shared == 1


def test_opponent_late_move_empty_gives_nan_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(mf, 'OUT', tmp_path)
    meta, mid, age, moves, _ = late_move_inputs()
    t = mf.opponent_late_move(meta, np.full_like(mid, np.nan), age, moves)
    assert (t.n == 0).all() and t['mean'].isna().all()


# winner_pair_check: pair gap = title at +60 minus (winner's + loser's title price at the reference); loser without a price is dropped and counted.
def test_winner_pair_check_pair_gap_and_dropped(tmp_path, monkeypatch):
    monkeypatch.setattr(mf, 'OUT', tmp_path)
    t0, ref = 100000, 100000 + 60 * mf.ELIM_REF
    out = pd.DataFrame({'ticker': ['ow1', 'ol1', 'ow2'], 'close_ts': 10**7}, index=[1, 2, 3])  # match 2: loser 4 has no outright market
    wins = pd.DataFrame({'match_id': ['m1', 'm2'], 'winner': [1, 3], 'loser': [2, 4], 'winner_ticker': 'x', 'loser_ticker': 'y', 'close_ts': t0, 'block': 2})
    ob = {'ol1': book([(ref - 60, .10, .12)])}  # loser 2 mid .11
    monkeypatch.setattr(mf, 'load_elimination_inputs', lambda: (ob, {}, None, None, pd.DataFrame({'tourney_id': ['T']})))
    monkeypatch.setattr(mf, 'event_wins', lambda tid, mo, mm, left=None: (4, {}, out, wins))
    m = moves_frame().iloc[:2].assign(match_id=['m1', 'm2'], event='e1')
    m['out_ref'], m['mid_60'], m['implied'] = [.20, .20], [.35, .35], [.30, .30]
    m['age_ref'] = [1., 1.]
    m['mid_-5'] = m['mid_5'] = .2
    for k in mf.ELIM_OFFSETS:
        if f'mid_{k}' not in m:
            m[f'mid_{k}'] = .2
    t = mf.winner_pair_check(m).set_index('sample')
    a = t.loc['all two-sided']
    assert a.wins == 2 and a.no_loser_price == 1 and a.n == 1
    assert a.pair_gap_mean == pytest.approx(.35 - (.20 + .11)) and a.implied_gap_mean == pytest.approx(.35 - .30)
    assert t.loc['fresh two-sided', 'n'] == 1  # all ages under 5 min
    assert (tmp_path / 'other_players/winner_pair_check.csv').exists()


# winner_pair_times: same rows at every time (a row missing one time is dropped from all); gap = title at that time minus winner's plus loser's reference price.
def test_winner_pair_times_same_rows_and_gap(tmp_path, monkeypatch):
    monkeypatch.setattr(mf, 'OUT', tmp_path)
    monkeypatch.setattr(mf, 'winner_joined', lambda moves: moves)
    m = moves_frame().iloc[:2].assign(event='e1', out_ref=.2, loser_ref=.1, age_ref=1., loser_age_ref=1.)
    for k in (5, 15, 60, 120):
        m[f'mid_{k}'], m[f'excess_{k}'], m[f'age_{k}'] = [.4, .5], .05, 1.
    m.loc[m.index[1], 'mid_120'] = np.nan  # second row lacks +120: dropped at every time
    t = mf.winner_pair_times(m)
    a = t[t['sample'] == 'all two-sided'].set_index('minutes_after')
    assert (a.n == 1).all() and a.pair_gap_mean[15] == pytest.approx(.4 - .3) and a.implied_gap_mean[60] == pytest.approx(.05)
    assert (tmp_path / 'other_players/winner_pair_times.csv').exists()


# second_test on_fresh_closes: any-age values kept, but only the real closes with a fresh change; status labels follow the answered decisions.
def test_second_test_on_fresh_closes_drops_stale_real_close(monkeypatch):
    monkeypatch.setitem(mf.CFG, 'bootstrap_reps', 50)
    i60 = 1 + mf.I60
    rows = [('A', 'A:1', 'real', 0.10, 0.14, 0.3, 0), ('A', 'A:1', 'placebo', 0.10, 0.11, 0.3, 0),
            ('B', 'B:1', 'real', 0.20, 0.16, 0.8, 99), ('B', 'B:1', 'placebo', 0.20, 0.20, 0.8, 0)]  # B's real +60 quote is 99 min old
    meta = pd.DataFrame({'event': [r[0] for r in rows], 'close_id': [r[1] for r in rows], 'match_id': 1, 'kind': [r[2] for r in rows], 'draw': 0, 'group': 'next-round opponent'})
    mid, age, spread = (np.full((4, 80), np.nan, np.float32) for _ in range(3))
    mid[:, 0], mid[:, i60] = [r[3] for r in rows], [r[4] for r in rows]
    age[:], age[:, i60] = 0, [r[6] for r in rows]
    spread[:, 0] = spread[:, i60] = 0.02
    moves = pd.DataFrame({'event': ['A', 'B'], 'match_id': 1, 'match_ref': [0.3, 0.8], 'implied': 0.5, 'out_ref': 0.1, 'stage': 'Semifinal', 'age_ref': 0.0})
    for k in mf.ELIM_OFFSETS:
        moves[f'mid_{k}'], moves[f'age_{k}'] = 0.2, 0.0
    moves['spread_5'] = moves['spread_60'] = 0.02
    both = mf.second_test(meta, mid, age, spread, moves, 'v', False, 'reference')
    kept = mf.second_test(meta, mid, age, spread, moves, 'v', False, 'reference', on_fresh_closes=True)
    assert both.iloc[1].n == 2 and kept.iloc[1].n == 1 and kept.iloc[1].statistic == pytest.approx(0.03)
    assert kept.iloc[0].status == mf.WINNER_STATUS and 'optimistic' in mf.WINNER_STATUS


def test_calibration_reliability_picks_main_rows_and_writes_png(tmp_path):
    base = 'clean split, does not depend on the close: same matches, detected start (0.02 x 3 of 10), '
    rows = []
    for suffix in ['15 min before', '30 min after', '15 min before [sensitivity]', '30 min after [scheduled start only]']:
        for i in range(2):
            rows.append(dict(bin=f'b{i}', n=10, events=3, mean_price=0.1 + 0.2 * i, win_rate=0.1 + 0.2 * i, win_ci_lo=0.0, win_ci_hi=0.7,
                             sample=base + suffix, tour='all', round='all'))
    rows.append(dict(rows[0], tour='ATP'))  # other tour must be ignored
    bins = pd.DataFrame(rows)
    before, after = mf.calibration_before_after_rows(bins)
    assert len(before) == 2 and len(after) == 2
    bins.to_csv(tmp_path / 'bins.csv', index=False)
    mf.calibration_reliability(tmp_path / 'bins.csv')
    assert (tmp_path / 'calibration' / 'reliability_before_after.png').exists()


def lag_table():  # minimal lag_regression.csv: one primary group (real + placebo) and two simulation variants, lags 0-2
    rows = []
    for variant, group, kind, base in [('primary', 'All rounds', 'real', 0.05), ('primary', 'All rounds', 'placebo', 0.0),
                                       ('no-delay simulation: noise + tick', 'All rounds', 'sim', 0.14), ('no-delay simulation: noise only', 'All rounds', 'sim', 0.13),
                                       ('stale-quote no-delay simulation: noise + tick', 'All rounds', 'sim', 0.12), ('no-delay simulation: noise + tick [held-out events]', 'All rounds', 'sim', 0.11),
                                       ('live window 4 h', 'All rounds', 'real', 0.9)]:
        for lag in range(3):
            rows.append(dict(variant=variant, group=group, kind=kind, lag=lag, cum_at_lag=base, cum_lo=base - 0.01, cum_hi=base + 0.01, lag0_effect=0.05, cum_at_lag10=0.14,
                             delayed=0.09, delayed_lo=0.08, delayed_hi=0.1, delayed_share=0.6, delayed_share_lo=0.5, delayed_share_hi=0.7, n_rows=100, n_events=5))
    return pd.DataFrame(rows)


def test_lag_regression_parts_split():
    parts = mf.lag_regression_parts(lag_table())
    assert set(parts['primary']['variant']) == {'primary'} and set(parts['primary']['kind']) == {'real', 'placebo'}
    assert set(parts['sim']['kind']) == {'sim'} and parts['sim']['variant'].nunique() == 3 and len(parts['sim']) == 9  # held-out simulations are left out of the figure


def test_lag_regression_parts_no_sim_rows():
    parts = mf.lag_regression_parts(lag_table().query("kind != 'sim'"))
    assert parts['sim'].empty and not parts['primary'].empty


def test_lag_regression_with_sim_writes_png(tmp_path):
    csv = tmp_path / 'lag.csv'
    lag_table().to_csv(csv, index=False)
    mf.lag_regression_with_sim(csv)
    assert (tmp_path / 'lag_regression' / 'lag_regression.png').stat().st_size > 0


def test_lag_regression_with_sim_works_without_sim_rows(tmp_path):
    csv = tmp_path / 'lag.csv'
    lag_table().query("kind != 'sim'").to_csv(csv, index=False)
    mf.lag_regression_with_sim(csv)
    assert (tmp_path / 'lag_regression' / 'lag_regression.png').exists()
