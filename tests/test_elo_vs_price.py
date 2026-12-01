"""Tests for src/tdm/analysis/elo_match_table.py and elo_vs_price.py (synthetic data only): linking, Elo lookup and drops, reference price and asks, bootstrap, verdicts, trading rule, Holm, logit fit."""
import numpy as np
import pandas as pd
import pytest

from tdm.analysis import elo_match_table as mt
from tdm.analysis import elo_vs_price as ev
from tdm.entities import elo


def ts(date):
    return int(pd.Timestamp(date, tz='UTC').timestamp())


# ---------- elo_match_table ----------

def test_predictions_with_flags_removes_repeated_keys_and_adds_flag():
    key = dict(tour='ATP', tourney_id='T', round_order=1, winner_id='a', loser_id='b')
    preds = pd.DataFrame([{**key, 'p_winner': 0.6}, {**key, 'winner_id': 'c', 'p_winner': 0.7}, {**key, 'winner_id': 'c', 'p_winner': 0.8}])
    results = pd.DataFrame([{**key, 'retirement': True}, {**key, 'winner_id': 'c', 'retirement': False}, {**key, 'winner_id': 'c', 'retirement': False}])
    out, removed = mt.predictions_with_flags(preds, results)
    assert removed == 2 and len(out) == 1 and bool(out.retirement.iloc[0]) is True and out.p_winner.iloc[0] == 0.6


def test_link_players_atp_map_wta_identity_and_unknowns():
    matches = pd.DataFrame({'tour': ['ATP', 'ATP', 'WTA', 'WTA'], 'winner_ticker': ['w1', 'w2', 'w3', 'w4'], 'loser_ticker': ['l1', 'l1', 'l3', 'l3']})
    players = {'w1': 11, 'w2': 12, 'l1': 13, 'w3': 21, 'w4': 22, 'l3': 23}
    out = mt.link_players(matches, players, {'11': 'TML1', '13': 'TML3', '12': 'sack:12'}, {'TML1', 'TML3', '21', '23'})
    assert list(out.winner_elo_id.fillna('none')) == ['TML1', 'none', '21', 'none']      # 12 maps to an id with no results; 22 has none
    assert list(out.loser_elo_id) == ['TML3', 'TML3', '23', '23']
    assert mt.link_players(matches.iloc[:0], players, {}, set()).empty  # empty input


def make_match(match_id, winner, loser, close='2026-03-10', start='2026-03-04', end='2026-03-15', tour='ATP'):
    return dict(match_id=match_id, tour=tour, winner_elo_id=winner, loser_elo_id=loser, event_start=pd.Timestamp(start), event_end=pd.Timestamp(end), close_ts=ts(close))


def make_pred(date, winner, loser, p, tour='ATP', ret=False):
    return dict(tour=tour, date=pd.Timestamp(date), winner_id=winner, loser_id=loser, p_winner=p, retirement=ret)


def test_attach_elo_unique_missing_reversed_multiple_and_window_edges():
    matches = pd.DataFrame([make_match(name, w, lo) for name, w, lo in [('ok', 'a', 'b'), ('none', 'a', 'z'), ('rev', 'c', 'd'), ('multi', 'e', 'f'), ('early', 'g', 'h'), ('edge', 'i', 'j')]])
    preds = pd.DataFrame([make_pred('2026-03-12', 'a', 'b', 0.7, ret=True), make_pred('2026-03-12', 'd', 'c', 0.4),
                          make_pred('2026-03-05', 'e', 'f', 0.5), make_pred('2026-03-06', 'e', 'f', 0.6),
                          make_pred('2026-02-27', 'g', 'h', 0.5),                      # 5 days before the first match close of the event: outside
                          make_pred('2026-02-28', 'i', 'j', 0.55),                     # 4 days before the event start (2026-03-04 here): inside
                          make_pred('2026-03-12', 'a', 'b', 0.9, tour='WTA')])         # other tour: ignored
    kept, causes = mt.attach_elo(matches, preds)
    assert sorted(kept.match_id) == ['edge', 'ok']
    assert kept.set_index('match_id').p_elo_winner.to_dict() == {'ok': 0.7, 'edge': 0.55}
    assert bool(kept.set_index('match_id').retirement['ok']) is True
    assert causes == {mt.CAUSES[2]: 2, mt.CAUSES[3]: 1, mt.CAUSES[4]: 1}              # 'none' and 'early' have no row; 'rev' is reversed; 'multi' has two
    kept, causes = mt.attach_elo(matches.iloc[:0], preds)                              # empty input
    assert kept.empty and sum(causes.values()) == 0


def test_attach_elo_event_end_allows_one_day_after():
    matches = pd.DataFrame([make_match('m', 'a', 'b')])
    assert len(mt.attach_elo(matches, pd.DataFrame([make_pred('2026-03-16', 'a', 'b', 0.6)]))[0]) == 1
    assert len(mt.attach_elo(matches, pd.DataFrame([make_pred('2026-03-17', 'a', 'b', 0.6)]))[0]) == 0


def test_drop_events_after_results_boundary_and_event_dates():
    matches = pd.DataFrame({'event': ['A', 'A', 'B', 'C'], 'tour': ['WTA', 'WTA', 'WTA', 'ATP'],
                            'close_ts': [ts('2026-05-25 23:00'), ts('2026-06-02'), ts('2026-05-26 00:30'), ts('2026-05-26')]})
    kept, dropped = mt.drop_events_after_results(matches, {'WTA': pd.Timestamp('2026-05-25'), 'ATP': pd.Timestamp('2026-10-18')})
    assert sorted(kept.event.unique()) == ['A', 'C'] and dropped == 1      # A starts on the last result day: kept; B starts the day after: dropped
    first = kept[kept.event == 'A'].iloc[0]
    assert first.event_start == pd.Timestamp('2026-05-25') and first.event_end == pd.Timestamp('2026-06-02')


def test_fresh_ask_two_sided_stale_one_sided_and_close():
    book = (np.array([0.0, 600.0]), np.array([0.40, 0.0]), np.array([0.44, 0.50]))
    assert mt.fresh_ask(book, 120, 10000) == pytest.approx(0.44)
    assert np.isnan(mt.fresh_ask(book, 599, 10000))     # latest candle 9.98 min old: stale
    assert np.isnan(mt.fresh_ask(book, 660, 10000))     # latest candle has an empty bid: one-sided
    assert np.isnan(mt.fresh_ask(book, 10000, 10000))   # at the close
    assert np.isnan(mt.fresh_ask(None, 120, 10000))     # no book


def burst_book(times, start, mid_w, loser=False, gap=None):
    """Quotes every minute (spread 0.02); flat before `start`, then the midpoint jumps by 0.05 up and down each minute. gap = (from, to) seconds with no candles."""
    mid = np.where(times < start, mid_w, mid_w + np.where((times // 60) % 2 == 0, 0.05, -0.05))
    mid = 1 - mid if loser else mid
    keep = np.ones(len(times), bool) if gap is None else ~((times >= gap[0]) & (times < gap[1]))
    return times[keep], (mid - 0.01)[keep], (mid + 0.01)[keep]


def test_add_reference_detected_start_price_asks_and_drops():
    close = ts('2026-03-10 12:00')
    times = np.arange(close - 6 * 3600, close, 60.0)
    start = close - 3600
    flat = (times, np.full(len(times), 0.49), np.full(len(times), 0.51))
    books = {'W': burst_book(times, start, 0.6), 'L': burst_book(times, start, 0.6, loser=True), 'W2': flat, 'L2': flat}
    matches = pd.DataFrame([dict(match_id='live', winner_ticker='W', loser_ticker='L', close_ts=close, scheduled=np.nan),
                            dict(match_id='flat', winner_ticker='W2', loser_ticker='L2', close_ts=close, scheduled=np.nan),
                            dict(match_id='nobook', winner_ticker='X', loser_ticker='Y', close_ts=close, scheduled=np.nan)])
    out, drops = mt.add_reference(matches, books)
    assert list(out.match_id) == ['live'] and drops == {mt.CAUSES[5]: 2, mt.CAUSES[6]: 0}
    row = out.iloc[0]
    assert start < row.reference_ts + 60 * mt.BEFORE_MIN <= start + 600                 # reference = detected start minus 15 minutes; detection within minutes of the true burst
    assert row.price_winner == pytest.approx(0.6) and row.ask_winner == pytest.approx(0.61) and row.ask_loser == pytest.approx(0.41)


def test_add_reference_stale_quotes_at_reference_dropped_and_counted():
    close = ts('2026-03-10 12:00')
    times = np.arange(close - 6 * 3600, close, 60.0)
    start = close - 3600
    gap = (start - 3600, start - 120)                                                    # no candles for the hour before the burst: the reference minute reads an old quote
    books = {'W': burst_book(times, start, 0.6, gap=gap), 'L': burst_book(times, start, 0.6, loser=True, gap=gap)}
    out, drops = mt.add_reference(pd.DataFrame([dict(match_id='m', winner_ticker='W', loser_ticker='L', close_ts=close, scheduled=np.nan)]), books)
    assert out.empty and drops == {mt.CAUSES[5]: 0, mt.CAUSES[6]: 1}


# ---------- elo_vs_price ----------

def test_boot_means_matches_elo_cluster_bootstrap_and_is_repeatable():
    rng = np.random.default_rng(0)
    values, clusters = rng.normal(size=60), np.repeat(np.arange(12), 5)
    mean, draws = ev.boot_means(values, clusters)
    ref_mean, ref_low, ref_high = elo.cluster_bootstrap_mean(values, clusters)
    assert mean == pytest.approx(ref_mean) and np.percentile(draws, [2.5, 97.5]) == pytest.approx([ref_low, ref_high])
    assert np.array_equal(draws, ev.boot_means(values, clusters)[1])         # seed repeatable
    assert not np.array_equal(draws, ev.boot_means(values, clusters, seed=7)[1])
    assert len(draws) == 2000


def test_boot_means_nan_empty_and_single_event():
    mean, draws = ev.boot_means([np.nan, np.nan], ['a', 'b'])
    assert np.isnan(mean) and len(draws) == 0
    mean, draws = ev.boot_means([1.0, np.nan, 3.0], ['a', 'a', 'b'])         # NaN dropped
    assert mean == 2.0
    mean, draws = ev.boot_means([2.0, 4.0], ['a', 'a'])                       # one event: every draw equals the mean
    assert set(draws) == {3.0}


def test_score_differences_brier_and_clipped_log_loss():
    table = pd.DataFrame({'p_elo_winner': [0.8, 0.0], 'price_winner': [0.5, 1.0]})
    d = ev.score_differences(table)
    assert d.brier.tolist() == pytest.approx([0.04 - 0.25, 1.0 - 0.0])
    assert d.log_loss.tolist() == pytest.approx([-np.log(0.8) + np.log(0.5), -np.log(0.01) + np.log(0.99)])   # 0 and 1 clipped to 0.01 and 0.99
    assert ev.score_differences(table.iloc[:0]).empty


def test_verdict_label_boundaries():
    summary = lambda b, lo: {'brier': (0, *b), 'log_loss': (0, *lo)}  # noqa: E731
    assert ev.verdict_label(summary((-0.02, -0.001), (-0.05, -0.001))) == 'Elo beats price'
    assert ev.verdict_label(summary((-0.02, 0.0), (-0.05, -0.001))) == 'inconclusive'            # upper bound must be below 0 (0 is not)
    assert ev.verdict_label(summary((-0.004, 0.01), (-0.011, 0.02))) == 'Elo adds nothing'
    assert ev.verdict_label(summary((-0.005, 0.01), (-0.011, 0.02))) == 'inconclusive'           # lower bound exactly at -0.005 is not above it
    assert ev.verdict_label(summary((-0.004, 0.01), (-0.013, 0.02))) == 'inconclusive'           # both metrics must agree
    assert ev.verdict_label(summary((np.nan, np.nan), (np.nan, np.nan))) == 'inconclusive'


def fee(ask):
    return 0.07 * ask * (1 - ask)


def test_trades_fee_sign_threshold_and_missing_asks():
    table = pd.DataFrame({'event': list('ABCDE'), 'p_elo_winner': [0.70, 0.30, 0.515, 0.70, 0.70],
                          'ask_winner': [0.60, 0.60, 0.50, np.nan, 0.60], 'ask_loser': [0.45, 0.45, 0.52, 0.45, np.nan]})
    out = ev.trades(table).set_index('event')
    assert fee(0.6) == pytest.approx(0.0168) and fee(0.5) == pytest.approx(0.0175)
    assert out.loc['A', 'side'] == 'winner' and out.loc['A', 'profit'] == pytest.approx(1 - 0.60 - fee(0.60))   # winner side bought; the table is winner-oriented, so it won
    assert out.loc['B', 'side'] == 'loser' and out.loc['B', 'profit'] == pytest.approx(0 - 0.45 - fee(0.45))   # loser side bought (0.70 vs ask 0.45); it lost
    assert 'C' not in out.index                  # 0.515 - 0.50 = 0.015 is below the fee 0.0175: no trade
    assert 'D' not in out.index                  # winner side has no fresh ask, loser side has no edge
    assert out.loc['E', 'side'] == 'winner'      # loser side has no ask: only the winner side can be bought
    assert out.loc['A', 'fee'] == pytest.approx(fee(0.60)) and out.loc['A', 'ask'] == 0.60


def test_trades_exact_threshold_larger_edge_and_empty():
    exactly = pd.DataFrame({'event': ['A'], 'p_elo_winner': [0.5 + fee(0.5) + 0.0], 'ask_winner': [0.5], 'ask_loser': [0.9]})
    assert ev.trades(exactly).empty                                           # edge exactly 0 (up to float noise below): not above the fee
    both = pd.DataFrame({'event': ['A'], 'p_elo_winner': [0.5], 'ask_winner': [0.40], 'ask_loser': [0.45]})
    out = ev.trades(both)                                                     # both sides have an edge (asks sum below 1): the larger one is bought
    assert list(out.side) == ['winner']
    assert ev.trades(both.iloc[:0]).empty and list(ev.trades(both.iloc[:0]).columns) == ['event', 'side', 'ask', 'fee', 'profit']


def test_holm_adjustment_order_cap_and_nan():
    assert ev.holm({'a': 0.01, 'b': 0.03}) == pytest.approx({'a': 0.02, 'b': 0.03})
    assert ev.holm({'a': 0.03, 'b': 0.01}) == pytest.approx({'a': 0.03, 'b': 0.02})
    assert ev.holm({'a': 0.04, 'b': 0.02})['a'] == pytest.approx(0.04)        # monotone: the larger p never gets a smaller adjusted value
    assert ev.holm({'a': 0.6, 'b': 0.9}) == pytest.approx({'a': 1.0, 'b': 1.0})
    adjusted = ev.holm({'a': np.nan, 'b': 0.01})
    assert adjusted['b'] == pytest.approx(0.02) and adjusted['a'] == 1.0


def test_boot_p_direction_and_ties():
    draws = np.array([-0.2, -0.1, 0.0, 0.1])
    assert ev.boot_p(draws, 'below') == pytest.approx((1 + 2) / 5)            # draws at or above 0 count against "below 0"
    assert ev.boot_p(draws, 'above') == pytest.approx((1 + 3) / 5)            # draws at or below 0 count against "above 0"
    assert np.isnan(ev.boot_p(np.array([]), 'below'))


def test_logit_fit_elo_informative_and_degenerate_inputs():
    rng = np.random.default_rng(3)
    n = 1500
    true = rng.uniform(0.2, 0.8, n)
    won = rng.uniform(size=n) < true                                           # the first player wins with probability `true`
    price_noise = np.clip(true + rng.normal(0, 0.15, n), 0.05, 0.95)           # price: noisy; Elo: exact
    table = pd.DataFrame({'event': np.arange(n) // 3, 'price_winner': np.where(won, price_noise, 1 - price_noise), 'p_elo_winner': np.where(won, true, 1 - true)})
    fit = ev.logit_fit(table)
    assert fit['n'] == n and fit['elo_coef'] > 0.5 and fit['elo_low'] > 0 and fit['elo_low'] < fit['elo_coef'] < fit['elo_high']
    assert fit['valid_draws'] > 1900
    one_outcome = ev.logit_fit(pd.DataFrame({'event': ['a', 'b', 'c'], 'price_winner': [0.7, 0.7, 0.7], 'p_elo_winner': [0.6, 0.6, 0.6]}))   # every winner is the favourite: one outcome only
    assert np.isnan(one_outcome['elo_coef'])
    assert np.isnan(ev.logit_fit(table.iloc[:2])['elo_coef'])


def test_summarize_tiny_sample_and_commit_hash_string():
    table = pd.DataFrame({'event': ['a', 'a', 'b'], 'p_elo_winner': [0.6, 0.7, 0.8], 'price_winner': [0.5, 0.7, 0.9]})
    summary, draws = ev.summarize(table)
    assert summary['brier'][0] == pytest.approx(np.mean([0.16 - 0.25, 0.09 - 0.09, 0.04 - 0.01]))
    assert summary['brier'][1] <= summary['brier'][0] <= summary['brier'][2] and len(draws['log_loss']) == 2000
    assert isinstance(ev.commit_hash(), str)


# ---------- exploratory lag-0 switch ----------
def test_lag_params_only_changes_lags_and_only_when_asked():
    frozen = {'k_scale': 0.75, 'lag_days': 7, 'long_event_lag_days': 14, 'long_event_draw_size': 96}
    assert mt.lag_params(frozen, False) == frozen
    changed = mt.lag_params(frozen, True)
    assert changed == {**frozen, 'lag_days': 0, 'long_event_lag_days': 0}
    assert frozen['lag_days'] == 7                                   # input not modified


def test_run_elo_lag0_sees_earlier_days_not_same_event_later_rounds_or_own_round():
    # Event X (day 1, R1 and R2) and event Y (day 2, R1). P plays X R1 (wins) and Y R1; Q plays X R2 later than Y's date is irrelevant: X R2 is dated day 3.
    rows = [('2025-01-01', 'X', 1, 'P', 'A'), ('2025-01-02', 'Y', 1, 'P', 'B'), ('2025-01-03', 'X', 2, 'P', 'C')]
    df = pd.DataFrame([dict(date=pd.Timestamp(d), tour='ATP', tourney_id=t, round_order=r, winner_id=w, loser_id=l, surface='Hard', best_of=3,
                            winner_rank=50, loser_rank=50, retirement=False) for d, t, r, w, l in rows])
    params = dict(surface_blend_alpha=0.5, k_scale=1.0, k_numerator=40, k_offset=5, k_exponent=0.4)
    base = elo.run_elo(df, {**params, 'lag_days': 7, 'long_event_lag_days': 14})[0].set_index('tourney_id')
    zero = elo.run_elo(df, {**params, 'lag_days': 0, 'long_event_lag_days': 0})[0]
    y_zero = zero[zero.tourney_id == 'Y'].iloc[0]
    y_base = base.loc['Y']
    assert y_zero.rating_winner > y_base.rating_winner                # lag 0: X's day-1 win is visible on day 2; lag 7: not yet
    assert y_base.rating_winner == pytest.approx(y_base.rating_loser)  # lag 7: both unrated-equal
    x_r1 = zero[(zero.tourney_id == 'X') & (zero.round_order == 1)].iloc[0]
    assert x_r1.rating_winner == pytest.approx(x_r1.rating_loser)     # own-round result never seen before the match
    x_r2 = zero[(zero.tourney_id == 'X') & (zero.round_order == 2)].iloc[0]
    assert x_r2.rating_winner > x_r2.rating_loser                     # same event: earlier round is visible
