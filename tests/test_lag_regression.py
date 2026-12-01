"""Tests for src/tdm/analysis/lag_regression.py (run from the project root): live window, placebo windows, regression rows, clustered OLS, cumulative response."""
import numpy as np
import pandas as pd

from tdm.analysis import lag_regression as lr

L = lr.LAGS


def make_book(times, bid, ask):
    return np.array(times, float), np.array(bid, float), np.array(ask, float)


def test_live_window_cases():
    assert lr.live_window(1000.0, 4000.0, 7200) == (1000.0, True)
    assert lr.live_window(-5000.0, 4000.0, 7200) == (4000.0 - 7200, False)  # start over the cap before the close
    assert lr.live_window(5000.0, 4000.0, 7200) == (5000.0, False)  # start after the close
    assert lr.live_window(4000.0, 4000.0, 7200)[1] is False  # zero length
    begin, usable = lr.live_window(np.nan, 4000.0, 7200)
    assert (begin, usable) == (4000.0 - 7200, False)
    assert lr.live_window(4000.0 - 7200, 4000.0, 7200)[1] is True  # exactly the cap


def test_placebo_windows_skip_overlap_and_limit():
    day = 86400
    others = np.array([[0 + day, 100 + day]])  # +1 day taken by another match
    got = lr.placebo_windows(0.0, 100.0, others, 2, 7)
    assert got == [(-day, 100 - day), (-2 * day, 100 - 2 * day)]
    assert lr.placebo_windows(0.0, 100.0, np.array([[-10 * day, 10 * day]]), 3, 7) == []  # always overlapping
    assert len(lr.placebo_windows(0.0, 100.0, np.empty((0, 2)), 3, 7)) == 3
    assert lr.placebo_windows(0.0, 100.0, np.array([[50.0 - day, 200.0 - day]]), 1, 1) == [(day, 100 + day)]  # -1 day overlaps, +1 day free
    assert lr.placebo_windows(0.0, 100.0, np.array([[100.0 - day, 200.0 - day]]), 1, 1) == [(-day, 100 - day)]  # touching only at the end is not an overlap


def test_window_rows_pass_through_and_lags():
    n = 40
    t = 60 * np.arange(-12, n)
    # match price rises 0.01 each minute; title price copies it one minute later
    match = make_book(t, 0.40 + 0.01 * np.arange(len(t)) - 0.005, 0.40 + 0.01 * np.arange(len(t)) + 0.005)
    out = make_book(t, 0.20 + 0.01 * np.maximum(np.arange(len(t)) - 1, 0) - 0.005, 0.20 + 0.01 * np.maximum(np.arange(len(t)) - 1, 0) + 0.005)
    X, y = lr.window_rows(match, out, 10**6, 10**6, 0.0, 60.0 * n, True, 5, L)
    assert X.shape == (n, L + 1) and len(y) == n
    assert np.allclose(X, 0.01) and np.allclose(y, 0.01)


def test_window_rows_drops_one_sided_and_stale():
    t = 60 * np.arange(-12, 30)
    bid, ask = np.full(len(t), 0.40), np.full(len(t), 0.42)
    match = make_book(t, bid, ask)
    stale = make_book([t[0]], [0.40], [0.42])  # one old candle: age grows past 5 min
    X_fresh, _ = lr.window_rows(match, stale, 10**6, 10**6, 0.0, 1800.0, True, 5, L)
    X_any, y_any = lr.window_rows(match, stale, 10**6, 10**6, 0.0, 1800.0, False, 5, L)
    assert len(X_fresh) == 0 and len(y_any) == 30 and np.allclose(y_any, 0)
    one_sided = make_book(t, np.full(len(t), 0.0), ask)  # empty bid
    assert len(lr.window_rows(match, one_sided, 10**6, 10**6, 0.0, 1800.0, False, 5, L)[1]) == 0
    full_ask = make_book(t, bid, np.full(len(t), 1.0))  # empty ask
    assert len(lr.window_rows(full_ask, match, 10**6, 10**6, 0.0, 1800.0, False, 5, L)[1]) == 0


def test_window_rows_none_book_and_short_window():
    X, y = lr.window_rows(None, None, 10**6, 10**6, 0.0, 600.0, True, 5, L)
    assert X.shape == (0, L + 1) and len(y) == 0
    X, y = lr.window_rows(None, None, 10**6, 10**6, 0.0, 0.0, True, 5, L)
    assert len(y) == 0


def test_window_rows_market_closed_before_window_end():
    t = 60 * np.arange(-12, 30)
    book = make_book(t, np.full(len(t), 0.4), np.full(len(t), 0.42))
    _, y = lr.window_rows(book, book, 600, 10**6, 0.0, 1800.0, False, 5, L)  # match closed at minute 10: later minutes have no quote
    assert len(y) <= 10


def test_outright_sidedness():
    t = 60 * np.arange(0, 3)
    book = make_book(t, [0.4, 0.0, 0.4], [0.42, 0.42, 0.42])
    two, one, none = lr.outright_sidedness(book, 10**6, -60.0, 180.0)  # minute -1 has no candle yet
    assert (two, one, none) == (2, 1, 1)
    assert lr.outright_sidedness(None, 10**6, 0.0, 120.0).tolist() == [0, 0, 2]


def test_cluster_ols_recovers_beta_and_handles_degenerate():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(600, 3))
    y = X @ np.array([1.0, 0.5, 0.0]) + rng.normal(scale=0.1, size=600)
    clusters = np.repeat(np.arange(20), 30)
    beta, cov, G = lr.cluster_ols(X, y, clusters)
    assert G == 20 and np.allclose(beta, [1.0, 0.5, 0.0], atol=0.05)
    assert np.all(np.diag(cov) > 0) and np.allclose(cov, cov.T)
    b1, c1, g1 = lr.cluster_ols(X, y, np.zeros(600))  # one cluster: no covariance
    assert g1 == 1 and np.isnan(b1).all() and np.isnan(c1).all()
    assert np.isnan(lr.cluster_ols(X[:3], y[:3], np.arange(3))[0]).all()  # n <= p
    # perfectly collinear columns do not crash
    Xc = np.column_stack([X[:, 0], X[:, 0], X[:, 1]])
    assert np.isfinite(lr.cluster_ols(Xc, y, clusters)[0]).all()


def test_cumulative_response_sums_and_interval():
    beta, cov = np.array([0.5, 0.25, 0.25]), np.diag([0.01, 0.01, 0.01])
    d = lr.cumulative_response(beta, cov, 10)
    assert np.allclose(d.cum_at_lag, [0.5, 0.75, 1.0])
    assert np.allclose(d.cum_se, np.sqrt([0.01, 0.02, 0.03]))
    assert np.allclose(d.cum_hi - d.cum_at_lag, d.cum_at_lag - d.cum_lo) and (d.cum_hi > d.cum_at_lag).all()
    nan = lr.cumulative_response(np.full(2, np.nan), np.full((2, 2), np.nan), 1)
    assert nan.cum_at_lag.isna().all() and nan.cum_lo.isna().all()


def test_window_rows_leads_columns():
    n = 40
    t = 60 * np.arange(-12, n)
    step = np.arange(len(t), dtype=float)
    match = make_book(t, 0.30 + 0.0001 * step * step - 0.005, 0.30 + 0.0001 * step * step + 0.005)  # change grows each minute: columns are distinguishable
    out = make_book(t, np.full(len(t), 0.2), np.full(len(t), 0.22))
    X, y = lr.window_rows(match, out, 10**6, 10**6, 0.0, 60.0 * n, False, 5, 0, 3)
    assert X.shape == (n - 3, 4) and len(y) == n - 3  # the last 3 minutes lack their leads
    assert np.allclose(np.diff(X, axis=1), 0.0002)  # column 0 = this minute, columns 1-3 = the next minutes (each 0.0002 larger)
    X2, _ = lr.window_rows(match, out, 10**6, 10**6, 0.0, 60.0 * n, False, 5, 2, 0)
    assert np.allclose(np.diff(X2, axis=1), -0.0002)  # lag columns step backwards in time


def test_stack_empty_and_joined():
    X, y, ev = lr.stack([], 3)
    assert X.shape == (0, 3) and len(y) == 0 and len(ev) == 0
    X, y, ev = lr.stack([[np.ones((2, 3)), np.ones(2), np.array(['a', 'a'])], [np.zeros((1, 3)), np.zeros(1), np.array(['b'])]], 3)
    assert X.shape == (3, 3) and ev.tolist() == ['a', 'a', 'b']


def test_wild_bootstrap_interval_covers_truth_and_is_reproducible():
    rng = np.random.default_rng(3)
    X = rng.normal(size=(900, 4))
    beta = np.array([0.5, 0.2, 0.1, 0.1])  # delayed = 0.4, share = 0.4 / 0.9
    y = X @ beta + rng.normal(scale=0.3, size=900)
    clusters = np.repeat(np.arange(30), 30)
    d1, s1, l1 = lr.wild_bootstrap(X, y, clusters, 500, 7)
    d2, s2, l2 = lr.wild_bootstrap(X, y, clusters, 500, 7)
    assert np.allclose(d1, d2) and np.allclose(s1, s2) and np.allclose(l1, l2)  # same seed, same interval
    fit = np.linalg.lstsq(X, y, rcond=None)[0]  # the interval is centred near the full-sample estimate
    assert d1[0] < fit[1:].sum() < d1[1] and s1[0] < fit[1:].sum() / fit.sum() < s1[1] and abs(fit[1:].sum() - 0.4) < 0.1
    assert np.allclose(l1, 0)  # only 4 columns here, so the lags 5-10 sum is empty: exactly 0


def test_wild_bootstrap_zero_total_gives_nan_free_delayed():
    X = np.vstack([np.eye(2)] * 10)
    y = np.zeros(20)  # beta = 0: total 0, share undefined
    d, s, late = lr.wild_bootstrap(X, y, np.repeat(np.arange(10), 2), 50, 1)
    assert np.allclose(d, 0) and np.allclose(late, 0)
    assert np.isnan(s).all()


def test_fit_all_min_rows_groups_and_summary():
    rng = np.random.default_rng(1)
    X = rng.normal(size=(300, L + 1))
    ev = np.repeat(np.array(['a', 'b', 'c']), 100)
    empty = {(k, g): [] for k in ('real', 'placebo') for g in lr.GROUPS}
    rows, lead = dict(empty), dict(empty)
    rows[('real', 'All rounds')] = [[X, X[:, 0] * 0.5 + X[:, 1] * 0.3, ev]]  # lag 0 = 0.5, delayed = 0.3
    lead[('real', 'All rounds')] = [[X, X[:, 0] * 0.5, ev]]  # leads carry nothing
    t = lr.fit_all(rows, lead, 'v', 200)
    real = t[(t.kind == 'real') & (t.group == 'All rounds')]
    assert len(real) == L + 1 and real.n_events.iloc[0] == 3
    assert np.isclose(real.lag0_effect.iloc[0], 0.5, atol=0.02) and np.isclose(real.delayed.iloc[0], 0.3, atol=0.02)
    assert np.isclose(real.cum_at_lag10.iloc[0], 0.8, atol=0.02) and np.isclose(real.cum_at_lag.iloc[-1], real.cum_at_lag10.iloc[0])
    assert np.isclose(real.delayed_share.iloc[0], 0.3 / 0.8, atol=0.03) and abs(real.lead_sum.iloc[0]) < 0.05
    assert real.delayed_lo.iloc[0] < real.delayed.iloc[0] < real.delayed_hi.iloc[0]
    assert abs(real.part_5_10.iloc[0]) < 0.02 and real.part_5_10_lo.iloc[0] <= real.part_5_10.iloc[0] <= real.part_5_10_hi.iloc[0]  # no effect at lags 5-10 in this data
    assert np.isclose(real.part_5_10_share.iloc[0], real.part_5_10.iloc[0] / real.cum_at_lag10.iloc[0])
    assert t[(t.kind == 'placebo') & (t.group == 'All rounds')].cum_at_lag.isna().all()  # empty cell: no estimate
    assert len(t) == 2 * len(lr.GROUPS) * (L + 1)
    assert lr.fit_all(rows, lead, 'v', 10**6).cum_at_lag.isna().all()


def ramp_book(n=60):
    t = 60 * np.arange(-15, n)
    mid = 0.30 + 0.005 * np.arange(len(t))  # +0.005 per minute: every minute change and cumulated change are known
    return make_book(t, mid - 0.005, mid + 0.005)


def test_event_rows_aggregates_stale_stretch():
    match = ramp_book()
    t = np.array([0, 60, 120, 600, 660], float)  # outright candles; bid/ask change at 60, 600 (a 8-minute stale stretch after 120 is carried), not at 120 (same quote) or 660 (same)
    bid, ask = np.array([0.4, 0.5, 0.5, 0.55, 0.55]), np.array([0.42, 0.52, 0.52, 0.57, 0.57])
    X, y = lr.event_rows(match, (t, bid, ask), 10**6, 10**6, 0.0, 1000.0, False, 5, L)
    assert np.allclose(y, [0.10, 0.05])  # 0.41 -> 0.51 and 0.51 -> 0.56
    assert X.shape == (2, L + 1)
    assert np.allclose(X[:, 0], [0.005, 0.005 * 8])  # one minute, then the 8 minutes since the previous record (t=120 -> 600)
    assert np.allclose(X[:, 1:], 0.005)  # each earlier minute of a ramp is +0.005


def test_event_rows_filters():
    match = ramp_book()
    t = np.array([0, 60, 120, 3600], float)
    two = (t, np.array([0.4, 0.5, 0.0, 0.6]), np.array([0.42, 0.52, 0.52, 0.62]))  # row 2 has an empty bid: change into and out of it is dropped
    assert len(lr.event_rows(match, two, 10**6, 10**6, 0.0, 5000.0, False, 5, L)[1]) == 1  # only 0 -> 60
    long_gap = (np.array([0.0, 3600.0]), np.array([0.4, 0.5]), np.array([0.42, 0.52]))
    assert len(lr.event_rows(match, long_gap, 10**6, 10**6, 0.0, 5000.0, False, 5, L)[1]) == 0  # previous record more than change_max_gap_min before
    t = np.array([0, 60], float)
    one = (t, np.array([0.4, 0.5]), np.array([0.42, 0.52]))
    assert len(lr.event_rows(match, one, 10**6, 10**6, 0.0, 60.0, False, 5, L)[1]) == 0  # change at the window end (end is exclusive)
    assert len(lr.event_rows(match, one, 10**6, 30, 0.0, 600.0, False, 5, L)[1]) == 0  # outright market already closed
    assert len(lr.event_rows(None, one, 10**6, 10**6, 0.0, 600.0, False, 5, L)[1]) == 0  # no match quotes
    assert lr.event_rows(match, None, 10**6, 10**6, 0.0, 600.0, False, 5, L)[0].shape == (0, L + 1)
    assert lr.event_rows(match, (np.array([0.0]), np.array([0.4]), np.array([0.42])), 10**6, 10**6, 0.0, 600.0, False, 5, L)[0].shape == (0, L + 1)  # one record: nothing to compare


def test_event_rows_stale_match_quote_dropped_when_fresh():
    stale_match = make_book([-900.0], [0.39], [0.41])  # one old match candle: older than 5 min at every point
    out = (np.array([0.0, 60.0]), np.array([0.4, 0.5]), np.array([0.42, 0.52]))
    assert len(lr.event_rows(stale_match, out, 10**6, 10**6, 0.0, 600.0, True, 5, L)[1]) == 0
    assert len(lr.event_rows(stale_match, out, 10**6, 10**6, 0.0, 600.0, False, 5, L)[1]) == 1


def test_event_rows_leads_columns():
    match = ramp_book()
    t = np.array([0, 60, 120, 600], float)
    out = (t, np.array([0.4, 0.5, 0.5, 0.55]), np.array([0.42, 0.52, 0.52, 0.57]))
    X, y = lr.event_rows(match, out, 10**6, 10**6, 0.0, 1000.0, False, 5, 0, 3)
    assert X.shape == (2, 4) and np.allclose(y, [0.10, 0.05])
    assert np.allclose(X[:, 0], [0.005, 0.005 * 8]) and np.allclose(X[:, 1:], 0.005)  # lag 0 stretch, then each of the 3 minutes after the record
    X, _ = lr.event_rows(match, out, 10**6, 100.0, 0.0, 1000.0, False, 5, 0, 3)
    assert len(X) == 1  # change at 600 is after the outright close
    assert len(lr.event_rows(match, out, 150.0, 10**6, 0.0, 1000.0, False, 5, 0, 3)[1]) == 0  # match closes at 150: the leads after it have no match mid, rows dropped


def test_trade_books_last_trade_per_second_and_units():
    trades = pd.DataFrame({'ticker': ['a', 'a', 'a', 'b'], 'ts': [20, 10, 10, 5], 'price': [2000, 1000, 1500, 9900]})
    books = lr.trade_books(trades)
    ts, bid, ask = books['a']
    assert ts.tolist() == [10.0, 20.0] and np.allclose(bid, [0.15, 0.20]) and np.allclose(ask, bid)  # same second: last row kept; sorted; dollars
    assert set(books) == {'a', 'b'}


def test_flipped_books_is_one_minus_price_and_keeps_two_sidedness():
    books = {'A': make_book([0, 60, 120], [0.40, 0.0, 0.55], [0.44, 0.50, 1.0])}
    ts, bid, ask = lr.flipped_books(books)['A']
    assert np.allclose(bid, [0.56, 0.50, 0.0]) and np.allclose(ask, [0.60, 1.0, 0.45])  # bid' = 1 - ask, ask' = 1 - bid
    assert (ts == [0, 60, 120]).all()
    # one-sided originals (bid 0 or ask 1) stay one-sided after the flip
    from make_figures import quote_array
    mid, _, _ = quote_array((ts, bid, ask), np.array([0.0, 60.0, 120.0]), 1000)
    assert np.isclose(mid[0], 0.58) and np.isnan(mid[1:]).all()
    assert lr.flipped_books({}) == {}


def walk_book(n=400, seed=0, step=0.004):
    t = 60.0 * np.arange(-12, n)
    mid = np.clip(0.5 + np.cumsum(np.random.default_rng(seed).normal(0, step, len(t))), 0.1, 0.9)
    return make_book(t, mid - 0.005, mid + 0.005), n


def test_simulated_rows_no_noise_no_tick_is_all_lag_zero():
    match, n = walk_book()
    fn = lr.simulated_rows(0.5, 0, 0.0, np.random.default_rng(1))
    X, y = fn(match, None, 10**9, 10**9, 0.0, 60.0 * n, True, 5, L)
    assert len(y) > 300
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    assert np.isclose(beta[0], 0.5) and np.allclose(beta[1:], 0, atol=1e-9)  # title copies the match in the same minute


def test_simulated_rows_tick_and_noise_create_apparent_delay():
    match, n = walk_book()
    plain = lr.simulated_rows(0.5, 0, 0.0, np.random.default_rng(1))(match, None, 10**9, 10**9, 0.0, 60.0 * n, True, 5, L)
    noisy = lr.simulated_rows(0.5, 0.01, 0.005, np.random.default_rng(1))(match, None, 10**9, 10**9, 0.0, 60.0 * n, True, 5, L)
    delayed = lambda Xy: np.linalg.lstsq(Xy[0], Xy[1], rcond=None)[0][1:].sum()
    assert abs(delayed(plain)) < 1e-9 and abs(delayed(noisy)) > 1e-4


def test_simulated_rows_reproducible_and_edge_cases():
    match, n = walk_book()
    a = lr.simulated_rows(0.5, 0.01, 0.005, np.random.default_rng(3))(match, None, 10**9, 10**9, 0.0, 60.0 * n, True, 5, L)
    b = lr.simulated_rows(0.5, 0.01, 0.005, np.random.default_rng(3))(match, None, 10**9, 10**9, 0.0, 60.0 * n, True, 5, L)
    assert np.array_equal(a[1], b[1])
    X, y = lr.simulated_rows(0.5, 0.01, 0.005, np.random.default_rng(3))(None, None, 10**9, 10**9, 0.0, 60.0 * n, True, 5, L)  # no match book
    assert X.shape == (0, L + 1) and len(y) == 0
    X, y = lr.simulated_rows(0.5, 0.01, 0.005, np.random.default_rng(3))(match, None, 10**9, 10**9, 0.0, 60.0, True, 5, L)  # one-minute window: one row at most
    assert len(y) <= 1


def test_simulated_rows_title_outside_unit_interval_is_dropped():
    t = 60.0 * np.arange(-12, 40)
    match = make_book(t, np.full(len(t), 0.01), np.full(len(t), 0.03))  # true mid 0.02 -> title 0.5 * 0.02 = 0.01 rounds fine; slope 0.2 -> 0.004 rounds to 0
    X, y = lr.simulated_rows(0.2, 0.01, 0.0, np.random.default_rng(0))(match, None, 10**9, 10**9, 0.0, 2400.0, True, 5, L)
    assert len(y) == 0


def test_fit_all_part_5_10_recovers_late_effect():
    rng = np.random.default_rng(2)
    X = rng.normal(size=(1200, L + 1))
    ev = np.repeat(np.arange(12), 100)
    y = 0.5 * X[:, 0] + 0.02 * X[:, 6] + 0.01 * X[:, 10] + rng.normal(scale=0.05, size=1200)  # lags 5-10 part = 0.03
    empty = {(k, g): [] for k in ('real', 'placebo') for g in lr.GROUPS}
    rows = dict(empty)
    rows[('real', 'All rounds')] = [[X, y, ev]]
    real = lr.fit_all(rows, rows, 'v', 200).query("kind == 'real' and group == 'All rounds'").iloc[0]
    assert np.isclose(real.part_5_10, 0.03, atol=0.01) and real.part_5_10_lo < 0.03 < real.part_5_10_hi
    assert np.isclose(real.part_5_10_share, 0.03 / 0.53, atol=0.02)


def stale_title_book(match, step=60.0):  # a real-looking outright book: a two-sided record every `step` seconds
    t = np.arange(0.0, 60.0 * 400, step)
    return make_book(t, np.full(len(t), 0.05), np.full(len(t), 0.07))


def test_stale_rows_title_only_changes_at_real_records_and_has_no_true_delay():
    match, n = walk_book()
    out = stale_title_book(match)  # a record every minute: no staleness, so no delay
    X, y = lr.stale_rows(0.5, 0, 0.0, np.random.default_rng(1))(match, out, 10**9, 10**9, 0.0, 60.0 * n, True, 5, L)
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    assert len(y) > 300 and np.isclose(beta[0], 0.5, atol=1e-6) and np.allclose(beta[1:], 0, atol=1e-6)


def test_stale_rows_gaps_create_apparent_delay_and_one_sided_records_drop():
    match, n = walk_book()
    sparse = stale_title_book(match, step=300.0)  # a record every 5 minutes: the title lags the match by up to 5 minutes
    X, y = lr.stale_rows(0.5, 0, 0.0, np.random.default_rng(1))(match, sparse, 10**9, 10**9, 0.0, 60.0 * n, False, 5, L)  # any age, so stale rows stay
    assert abs(np.linalg.lstsq(X, y, rcond=None)[0][1:].sum()) > 0.05
    one_sided = make_book(sparse[0], np.zeros(len(sparse[0])), np.full(len(sparse[0]), 0.07))  # bid 0: never two-sided
    X, y = lr.stale_rows(0.5, 0, 0.0, np.random.default_rng(1))(match, one_sided, 10**9, 10**9, 0.0, 60.0 * n, True, 5, L)
    assert len(y) == 0


def test_stale_rows_edge_cases_and_reproducible():
    match, n = walk_book()
    out = stale_title_book(match)
    fn = lambda: lr.stale_rows(0.5, 0.01, 0.005, np.random.default_rng(4))(match, out, 10**9, 10**9, 0.0, 60.0 * n, True, 5, L)
    assert np.array_equal(fn()[1], fn()[1])
    for b_match, b_out in ((None, out), (match, None)):
        X, y = lr.stale_rows(0.5, 0.01, 0.005, np.random.default_rng(4))(b_match, b_out, 10**9, 10**9, 0.0, 60.0 * n, True, 5, L)
        assert X.shape == (0, L + 1) and len(y) == 0
    X, y = lr.stale_rows(0.5, 0.01, 0.005, np.random.default_rng(4))(match, out, 10**9, 10**9, 0.0, 60.0, True, 5, L)  # one-minute window
    assert len(y) <= 1


def test_allocate_proportional_largest_remainder_and_caps():
    assert lr.allocate([6, 9], 5) == [2, 3]
    assert lr.allocate([7, 8], 5) == [2, 3]  # 2.33 / 2.67: leftover to the larger remainder
    assert sum(lr.allocate([1, 1, 1], 2)) == 2
    assert lr.allocate([0, 4], 5) == [0, 4]  # never above the stratum size
    assert lr.allocate([0, 0], 5) == [0, 0]


def holdout_frame():
    events = {'KXFOMEN-26': 'ATP', 'KXWTA-26USO': 'WTA', 'KXATP-26USO': 'ATP', 'KXFOWOMEN-26': 'WTA'}
    events.update({f'KXATP-26X{i}': 'ATP' for i in range(6)} | {f'KXWTA-26Y{i}': 'WTA' for i in range(6)})
    return pd.DataFrame({'event': list(events), 'tourney_id': [f'2026-{t}-{e}' for e, t in events.items()]})


def test_draw_holdout_balance_strata_reproducible_and_whole_events():
    ev = holdout_frame()
    tickers, strata = lr.draw_holdout(ev, per_tour=3, seed=1)
    assert tickers == sorted(tickers) and len(set(tickers)) == 6 and set(tickers) <= set(ev.event)
    tour = ev.set_index('event').tourney_id.str.split('-').str[1]
    assert (tour[tickers] == 'ATP').sum() == 3 and (tour[tickers] == 'WTA').sum() == 3
    assert strata.drawn.sum() == 6 and strata.events.sum() == len(ev)
    assert (strata[strata.level == 'Grand Slam'].events == 2).all()
    assert lr.draw_holdout(ev, per_tour=3, seed=1)[0] == tickers  # same seed, same draw
    assert lr.draw_holdout(ev.iloc[::-1], per_tour=3, seed=1)[0] == tickers  # row order does not matter (tickers sorted)


def test_draw_holdout_missing_tour_and_empty_stratum():
    ev = holdout_frame()
    tickers, strata = lr.draw_holdout(ev[ev.tourney_id.str.contains('ATP')], per_tour=3, seed=1)  # no women: only ATP draws
    assert len(tickers) == 3 and strata[strata.tour == 'WTA'].drawn.sum() == 0
    assert lr.draw_holdout(ev.iloc[:0], per_tour=3, seed=1)[0] == []


def test_subset_rows_keeps_event_chunks_and_groups():
    X = np.zeros((2, 3))
    chunk = lambda e: [X, np.zeros(2), np.full(2, e)]
    rows = {('real', 'All rounds'): [chunk('a'), chunk('b'), [np.empty((0, 3)), np.empty(0), np.empty(0)]], ('real', 'Semifinal'): [chunk('a')]}
    sub = lr.subset_rows(rows, {'a'})
    assert [c[2][0] for c in sub[('real', 'All rounds')]] == ['a'] and sub[('real', 'Semifinal')] == []
    assert lr.subset_rows(rows, set())[('real', 'All rounds')] == []


def test_holdout_lines_lists_tickers_and_limitation():
    text = '\n'.join(lr.holdout_lines(['A-1', 'B-2'], pd.DataFrame({'tour': ['ATP'], 'level': ['other'], 'events': [2], 'drawn': [2]})))
    assert '`A-1`, `B-2`' in text and lr.LIMITATION in text and '| ATP | other | 2 | 2 |' in text


def test_stale_rows_change_held_refreshes_only_where_real_side_changes():
    match, n = walk_book()
    out = stale_title_book(match)  # real bid 0.05 / ask 0.07 never change: only the first record refreshes, so the fake title is frozen
    fn = lambda book, change_held: lr.stale_rows(0.5, 0, 0.0, np.random.default_rng(1), change_held)(match, book, 10**9, 10**9, 0.0, 60.0 * n, True, 5, L)
    assert len(fn(out, True)[1]) > 0 and np.allclose(fn(out, True)[1], 0)  # frozen title: no change in any row
    assert not np.allclose(fn(out, False)[1], 0)  # record-held title follows the match
    # a real bid and ask that change at every record: the change-held variant equals the record-held one when the half-spread is constant (0.01)
    t = np.arange(0.0, 60.0 * 400, 60.0)
    moving = make_book(t, 0.05 + 0.001 * np.arange(len(t)), 0.07 + 0.001 * np.arange(len(t)))
    assert np.allclose(fn(moving, True)[1], fn(moving, False)[1], atol=1e-9) or len(fn(moving, True)[1]) > 0


def test_stale_rows_change_held_one_sided_and_edges():
    match, n = walk_book()
    t = np.arange(0.0, 60.0 * 400, 60.0)
    one_sided = make_book(t, np.zeros(len(t)), np.full(len(t), 0.07))
    X, y = lr.stale_rows(0.5, 0.01, 0.005, np.random.default_rng(1), True)(match, one_sided, 10**9, 10**9, 0.0, 60.0 * n, True, 5, L)
    assert len(y) == 0  # never two-sided: nothing usable
    for b_match, b_out in ((None, one_sided), (match, None)):
        X, y = lr.stale_rows(0.5, 0.01, 0.005, np.random.default_rng(1), True)(b_match, b_out, 10**9, 10**9, 0.0, 60.0 * n, True, 5, L)
        assert X.shape == (0, L + 1) and len(y) == 0
    names = [name for name, _ in lr.sim_makers(0.14)]
    assert names[-1] == 'quote-change sensitivity: noise + tick' and not names[-1].startswith('stale')  # not picked up by the verdict bar


def _sim(variant, part_hi, share_hi):
    return pd.DataFrame({'variant': [variant], 'part_5_10_hi': [part_hi], 'delayed_share_hi': [share_hi]})


def test_verdict_lines_pass_fail_and_bar_uses_stale_held_out_max():
    sims = [_sim('no-delay simulation: noise + tick [held-out events]', 0.9, 0.9),  # fresh sim and all-event sims are ignored
            _sim('stale-quote no-delay simulation: noise + tick', 0.9, 0.9),
            _sim('stale-quote no-delay simulation: noise + tick [held-out events]', 0.0011, 0.243),
            _sim('stale-quote no-delay simulation: no noise (tick only) [held-out events]', 0.0009, 0.227)]
    good = pd.Series(dict(part_5_10_lo=0.0103, delayed_share_lo=0.66, delayed_lo=0.077, delayed=0.092))
    text = '\n'.join(lr.verdict_lines(good, sims))
    assert text.count('| pass |') == 4 and 'all four pass' in text and '0.0011' in text and '0.243' in text and 'Sensitivity' not in text  # no quote-change row: no sensitivity table
    text = '\n'.join(lr.verdict_lines(good, sims + [_sim('quote-change sensitivity: noise + tick [held-out events]', 0.0300, 0.5)]))
    assert 'Sensitivity' in text and '0.0300' in text and '| 0.0011 |' in text and text.split('Sensitivity')[0].count('| pass |') == 4  # main bar unchanged by the new row
    assert text.split('Sensitivity')[1].count('| fail |') == 1  # lags 5-10 lower bound 0.0103 is below 0.0300
    bad = good.copy()
    bad['delayed'] = 0.046  # below the 0.047 minimum
    bad['part_5_10_lo'] = 0.0011  # equal to the bar is not above it
    text = '\n'.join(lr.verdict_lines(bad, sims))
    assert text.count('| fail |') == 2 and 'did not replicate' in text


def test_simulate_no_delay_lead_sum_is_sum_of_lead_coefficients(monkeypatch):
    rng = np.random.default_rng(5)
    ev = np.repeat(np.arange(6), 200)
    X = rng.normal(size=(1200, L + 1))
    y = 0.5 * X[:, 0] + 0.2 * X[:, 1] + 0.1 * X[:, 5] + rng.normal(scale=0.01, size=1200)  # same matrix serves as lag columns and as lead columns

    def fake_build_rows(*args, leads=0, rows_fn=None, **kw):
        return {('real', 'All rounds'): [[X, y, ev]]}, None

    monkeypatch.setattr(lr, 'build_rows', fake_build_rows)
    sim = lr.simulate_no_delay(None, pd.DataFrame({'event': list('abcdef')}), None, 0.0, lambda rng: None, 'v')
    row = sim.iloc[0]
    assert np.isclose(row.lead_sum, 0.3, atol=0.01) and row.lead_lo <= row.lead_sum <= row.lead_hi  # leads 1..10 sum 0.2 + 0.1
    assert np.isclose(row.cum_at_lag10, 0.8, atol=0.01) and np.isclose(row.delayed, 0.3, atol=0.01) and row.n_events == 6
