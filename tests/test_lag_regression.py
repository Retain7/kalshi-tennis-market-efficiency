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
    d1, s1 = lr.wild_bootstrap(X, y, clusters, 500, 7)
    d2, s2 = lr.wild_bootstrap(X, y, clusters, 500, 7)
    assert np.allclose(d1, d2) and np.allclose(s1, s2)  # same seed, same interval
    fit = np.linalg.lstsq(X, y, rcond=None)[0]  # the interval is centred near the full-sample estimate
    assert d1[0] < fit[1:].sum() < d1[1] and s1[0] < fit[1:].sum() / fit.sum() < s1[1] and abs(fit[1:].sum() - 0.4) < 0.1


def test_wild_bootstrap_zero_total_gives_nan_free_delayed():
    X = np.vstack([np.eye(2)] * 10)
    y = np.zeros(20)  # beta = 0: total 0, share undefined
    d, s = lr.wild_bootstrap(X, y, np.repeat(np.arange(10), 2), 50, 1)
    assert np.allclose(d, 0)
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
