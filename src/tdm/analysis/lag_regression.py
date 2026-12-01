"""Lag regression (PROJECT_SPEC.md I.1 items 1-2): does a player's title (outright) price follow his match price with a delay?
- Exploratory; delayed share not separated from sticky quotes.
- Per live match and per player: title-price change per minute regressed on the player's own match-price change at lags 0..10 minutes (no intercept), errors clustered by event.
- Quotes: two-sided and under fresh_max_age_min old at both ends of every change (variant: any age). Live window = scheduled start (milestones) to the match close.
- Placebo: same players, same clock hours shifted by whole days, no match window of the event overlapping; same regression, for comparison.
- Variants (config): windows 4 / 8 h, any quote age, and two change-event versions (outright candles whose bid or ask changed; outright trade prices that changed) with the match change cumulated
  since the outright's previous change (event_rows, trade_books).
- Also: lags 5-10 part (beta of lags 5..10), stale-quote no-delay simulation (real title quote times), held-out draw of 10 events (draw_holdout) with the same fit and simulations on them.
- Writes data_visualization/lag_regression/lag_regression.csv, lag_regression.png and reports/lag_regression_manifest.md. Constants: config/default.yaml, lag_regression.
Run from the project root: python3 src/tdm/analysis/lag_regression.py   (the trading check of I.1 item 3 is not built)
"""
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from numpy.lib.stride_tricks import sliding_window_view
from scipy import stats

sys.path.insert(0, 'data_visualization')  # reuse the loaders and plot style of make_figures.py (not edited)
import make_figures as mf  # noqa: E402

CFG = yaml.safe_load(Path('config/default.yaml').read_text())['lag_regression']
LAGS = CFG['max_lag_min']
LATE = 5  # first lag of the lags 5-10 part: clear of the quote-age problem of lags 1-4
STAGE_GROUPS = ['Earlier rounds', 'Round of 16', 'Quarterfinal', 'Semifinal']
GROUPS = ['All rounds'] + STAGE_GROUPS
CSV_OUT, PNG_OUT, MANIFEST = Path('data_visualization/lag_regression/lag_regression.csv'), 'lag_regression/lag_regression.png', Path('reports/lag_regression_manifest.md')


# Args: start_ts (float) scheduled start in seconds, NaN if unknown; close_ts (float) match close in seconds; cap_s (float) longest live window in seconds.
# Returns: (begin, usable): begin = max(start, close - cap) (close - cap when the start is unknown); usable = the start is known, before the close and at most cap_s before it.
# Modifies: nothing.
# Goal: the live window [begin, close) of one match and whether its scheduled start can be trusted.
def live_window(start_ts, close_ts, cap_s):
    usable = bool(start_ts == start_ts and 0 < close_ts - start_ts <= cap_s)
    begin = close_ts - cap_s if start_ts != start_ts else max(start_ts, close_ts - cap_s)
    return begin, usable


# Args: begin, close (float) real window in seconds; others (ndarray n x 2) begin and close of every match window of the event; draws (int) windows wanted; max_days (int) largest shift.
# Returns: list of (begin, close) fake windows: the real window shifted by -1, +1, -2, +2, ... whole days, the first `draws` that overlap no window in others.
# Modifies: nothing.
# Goal: placebo windows at the same clock hours with no match of the event in progress (shifts are 24 h of UTC, daylight saving ignored).
def placebo_windows(begin, close, others, draws, max_days):
    found = []
    for day in range(1, max_days + 1):
        for sign in (-1, 1):
            b, c = begin + sign * day * 86400, close + sign * day * 86400
            if not ((others[:, 0] < c) & (others[:, 1] > b)).any():
                found.append((b, c))
            if len(found) == draws:
                return found
    return found


# Args: b_match, b_out (tuple|None) books from make_figures.book; match_close, out_close (int) market closes; begin, end (float) window; fresh (bool); max_age (float) minutes; lags (int); leads
#          (int) default 0.
# Returns: (X, y): rows of usable minutes inside [begin, end): y = title-mid change into that minute, X column l = match-mid change l minutes earlier (l = 0..lags), then (if leads > 0)
#          columns lags+1.. = match-mid change 1..leads minutes LATER. A change needs a two-sided quote (and, if fresh, an age under max_age) at both its ends; a row needs y and all
#          its match changes. Empty arrays when none.
# Modifies: nothing.
# Goal: the player-minute regression rows of one window; lagged match changes may come from the lags+1 minutes before begin.
def window_rows(b_match, b_out, match_close, out_close, begin, end, fresh, max_age, lags, leads=0):
    times = begin + 60 * np.arange(-(lags + 1), int(np.ceil((end - begin) / 60)))
    times = times[times < end]
    deltas = []
    for book, close in ((b_match, match_close), (b_out, out_close)):
        mid, age, _ = mf.quote_array(book, times, close)
        usable = ~np.isnan(mid) & ((age < max_age) if fresh else True)
        deltas.append(np.diff(np.where(usable, mid, np.nan)))
    d_match, d_out = deltas
    if len(d_match) < lags + leads + 1:
        return np.empty((0, lags + leads + 1)), np.empty(0)
    win = sliding_window_view(d_match, lags + leads + 1)  # row k = d_match[k .. k + lags + leads]; the row's minute is k + lags
    X = np.hstack([win[:, lags::-1], win[:, lags + 1:]])  # lags 0..lags, then leads 1..leads
    y = d_out[lags:len(d_out) - leads]
    keep = ~np.isnan(X).any(1) & ~np.isnan(y)
    return X[keep], y[keep]


# Args: as window_rows. b_out is an outright book (end_ts, bid, ask) or a trade book (ts, price, price).
# Returns: (X, y): one row per outright CHANGE inside [begin, end): a record (candle or trade) whose bid or ask differs from the previous record, both two-sided and at most
#          CFG change_max_gap_min minutes apart. y = title-mid change since the previous record; X column 0 = match-mid change over the same stretch (previous record to this one, so a
#          stale stretch is aggregated), column l = match-mid change over the minute l-1..l minutes before the previous record (l = 1..lags),
#          then (leads > 0) columns lags+1.. = match-mid change over the minutes after this record. Match mids need a two-sided quote (and, if
#          fresh, under max_age minutes old) at every point used; rows with a missing point are dropped. Empty arrays when none.
# Modifies: nothing.
# Goal: separate stale quotes from slow reaction: only minutes (or seconds) where the outright actually moved, with the match move accumulated since its last move.
def event_rows(b_match, b_out, match_close, out_close, begin, end, fresh, max_age, lags, leads=0):
    empty = np.empty((0, lags + leads + 1)), np.empty(0)
    if b_out is None or len(b_out[0]) < 2:
        return empty
    ts, bid, ask = b_out
    two = (bid > 0) & (ask < 1)
    moved = (bid[1:] != bid[:-1]) | (ask[1:] != ask[:-1])
    now = np.flatnonzero(moved & two[1:] & two[:-1] & (ts[1:] >= begin) & (ts[1:] < end) & (ts[1:] < out_close)) + 1  # index of each qualifying change
    gap = ts[now] - ts[now - 1]
    now = now[(gap > 0) & (gap <= 60 * CFG['change_max_gap_min'])]
    if len(now) == 0:
        return empty
    y = (bid[now] + ask[now]) / 2 - (bid[now - 1] + ask[now - 1]) / 2
    # points: now; previous record minus 0..lags min; now plus 1..leads min
    points = np.column_stack([ts[now], ts[now - 1][:, None] - 60 * np.arange(lags + 1)[None, :], ts[now][:, None] + 60 * np.arange(1, leads + 1)[None, :]])
    mid, age, _ = mf.quote_array(b_match, points.ravel(), match_close)
    mid, age = mid.reshape(points.shape), age.reshape(points.shape)
    mid = np.where((age < max_age) if fresh else True, mid, np.nan)
    back, ahead = mid[:, :lags + 2], np.column_stack([mid[:, :1], mid[:, lags + 2:]])
    X = np.column_stack([back[:, 0] - back[:, 1], back[:, 1:-1] - back[:, 2:], np.diff(ahead, axis=1)])
    keep = ~np.isnan(X).any(1)
    return X[keep], y[keep]


# Args: trades (DataFrame) with ticker, ts (seconds), price (centicents).
# Returns: dict ticker -> (ts, price, price) in dollars, sorted by ts, the last trade of each second only.
# Modifies: nothing.
# Goal: trade records in the book layout used by event_rows (bid = ask = trade price).
def trade_books(trades):
    last = trades.sort_values(['ticker', 'ts'], kind='stable').drop_duplicates(['ticker', 'ts'], keep='last')
    return {t: (g.ts.to_numpy(float), g.price.to_numpy() / 1e4, g.price.to_numpy() / 1e4) for t, g in last.groupby('ticker')}


# Args: books (dict) ticker -> (ts, bid, ask) from make_figures.book.
# Returns: dict ticker -> (ts, 1 - ask, 1 - bid): the book of the opposite side of the same market (1 - the price), two-sided exactly when the original is.
# Modifies: nothing.
# Goal: read a player's match price as 1 minus his opponent's separate match market.
def flipped_books(books):
    return {t: (ts, 1 - ask, 1 - bid) for t, (ts, bid, ask) in books.items()}


# Args: b_out (tuple|None) outright book from make_figures.book; out_close (int) market close; begin, end (float) window in seconds.
# Returns: ndarray of 3 ints: minutes of [begin, end) with a two-sided outright quote, with only one side quoted (carried candle, a side empty), with no quote (no candle yet or market closed).
# Modifies: nothing.
# Goal: how often the title market is one-sided during a match window (any quote age).
def outright_sidedness(b_out, out_close, begin, end):
    times = begin + 60 * np.arange(int(np.ceil((end - begin) / 60)))
    times = times[times < end]
    mid, age, _ = mf.quote_array(b_out, times, out_close)
    two, none = (~np.isnan(mid)).sum(), np.isnan(age).sum()
    return np.array([two, len(times) - two - none, none])


# Args: X (ndarray n x p); y (ndarray n); clusters (ndarray n) cluster label per row.
# Returns: (beta, cov, n_clusters): OLS without intercept, cluster-robust covariance with factor G/(G-1) * (n-1)/(n-p); (NaN, NaN, G) when n <= p or G < 2.
# Modifies: nothing.
# Goal: the regression with errors clustered by event.
def cluster_ols(X, y, clusters):
    n, p = X.shape
    labels = np.unique(clusters)
    if n <= p or len(labels) < 2:
        return np.full(p, np.nan), np.full((p, p), np.nan), len(labels)
    bread = np.linalg.pinv(X.T @ X)
    beta = bread @ X.T @ y
    resid = y - X @ beta
    scores = np.array([X[clusters == g].T @ resid[clusters == g] for g in labels])
    G = len(labels)
    cov = bread @ (scores.T @ scores) @ bread * G / (G - 1) * (n - 1) / (n - p)
    return beta, cov, G


# Args: beta (ndarray p); cov (ndarray p x p); n_clusters (int).
# Returns: DataFrame, one row per lag 0..p-1: lag, beta, se, cum_at_lag (sum of beta up to the lag), cum_se, cum_lo, cum_hi (95% interval, t with G-1 degrees of freedom).
# Modifies: nothing.
# Goal: the cumulative response by lag with its interval.
def cumulative_response(beta, cov, n_clusters):
    p = len(beta)
    cum_matrix = np.tril(np.ones((p, p)))
    cum, cum_se = cum_matrix @ beta, np.sqrt(np.diag(cum_matrix @ cov @ cum_matrix.T))
    crit = stats.t.ppf(0.975, n_clusters - 1) if n_clusters > 1 else np.nan
    return pd.DataFrame({'lag': np.arange(p), 'beta': beta, 'se': np.sqrt(np.diag(cov)), 'cum_at_lag': cum, 'cum_se': cum_se, 'cum_lo': cum - crit * cum_se, 'cum_hi': cum + crit * cum_se})


# Args: ev (DataFrame) events (event, tourney_id); inputs (tuple) make_figures.load_elimination_inputs outputs; starts (Series) match_id -> scheduled start seconds; cap_s, fresh, max_age, as in
#          CFG; rows_fn = window_rows (minute grid) or event_rows; leads (int) 0 = the lag regression, > 0 = the lead check (lag 0 plus `leads` future match changes);
#          opponent_reading (bool) read the match move from the OPPONENT's match market instead (inputs[1] must then be flipped_books of the match books): 1 - opponent price.
# Returns: (rows, counts): rows = dict (kind, group) -> [X, y, event labels] lists of chunks, kind 'real' or 'placebo'; counts = dict of matches and windows used and dropped.
# Modifies: nothing.
# Goal: every regression row of one variant. Matches: clean-settled main-draw matches before the final with a usable start; players: those with an outright market.
def build_rows(ev, inputs, starts, cap_s, fresh, max_age, leads=0, rows_fn=window_rows, opponent_reading=False):
    ob, mb, mo, mm, _ = inputs
    rows = {(k, g): [] for k in ('real', 'placebo') for g in GROUPS}
    counts = dict(matches=0, dropped_unusable_start=0, player_windows=0, placebo_windows=0, no_placebo_window=0, minutes_two_sided=0, minutes_one_sided=0, minutes_no_quote=0)
    for event, tid in zip(ev.event, ev.tourney_id):
        size, _, out, wins = mf.event_wins(tid, mo, mm)
        wins = wins[wins.block < size]  # the final: title price equals the match price
        windows = np.array([live_window(starts.get(m, np.nan), c, cap_s)[0] for m, c in zip(wins.match_id, wins.close_ts)]), wins.close_ts.to_numpy(float)
        others = np.column_stack(windows) if len(wins) else np.empty((0, 2))
        for w in wins.itertuples():
            begin, usable = live_window(starts.get(w.match_id, np.nan), w.close_ts, cap_s)
            if not usable:
                counts['dropped_unusable_start'] += 1
                continue
            counts['matches'] += 1
            stage = {size // 2: 'Semifinal', size // 4: 'Quarterfinal', size // 8: 'Round of 16'}.get(w.block, 'Earlier rounds')
            fakes = placebo_windows(begin, w.close_ts, others, CFG['placebo_draws'], CFG['placebo_max_shift_days'])
            counts['no_placebo_window'] += int(not fakes)
            pairs = ((w.winner, w.winner_ticker, w.loser_ticker), (w.loser, w.loser_ticker, w.winner_ticker))
            for pid, own_ticker, other_ticker in pairs:
                ticker = other_ticker if opponent_reading else own_ticker  # match market the match move is read from
                if pid not in out.index:
                    continue
                o = out.loc[pid]
                two, one, none = outright_sidedness(ob.get(o.ticker), o.close_ts, begin, w.close_ts)
                counts['minutes_two_sided'] += two
                counts['minutes_one_sided'] += one
                counts['minutes_no_quote'] += none
                for kind, (b, c) in [('real', (begin, w.close_ts))] + [('placebo', f) for f in fakes]:
                    X, y = rows_fn(mb.get(ticker), ob.get(o.ticker), w.close_ts, o.close_ts, b, c, fresh, max_age, 0 if leads else LAGS, leads)
                    counts['player_windows' if kind == 'real' else 'placebo_windows'] += 1
                    for g in ('All rounds', stage):
                        rows[(kind, g)].append([X, y, np.full(len(y), event)])
    return rows, counts


# Args: chunks (list) of [X, y, event labels] from build_rows; width (int) number of regressor columns.
# Returns: (X, y, events) stacked; empty arrays when there are no chunks.
# Modifies: nothing.
# Goal: one regression sample from the per-window chunks.
def stack(chunks, width):
    if not chunks:
        return np.empty((0, width)), np.empty(0), np.empty(0)
    return np.vstack([c[0] for c in chunks]), np.concatenate([c[1] for c in chunks]), np.concatenate([c[2] for c in chunks])


# Args: X (ndarray n x p); y (ndarray n); clusters (ndarray n) event label per row; reps (int) bootstrap draws; seed (int).
# Returns: (delayed_ci, share_ci, late_ci): 95% percentile intervals (2 floats each) of the delayed part (sum of beta lags 1..p-1), the delayed share (delayed / sum of all beta) and the
#          lags 5-10 part (sum of beta lags LATE..p-1 = cumulative at lag 10 minus at lag 4).
# Modifies: nothing.
# Goal: wild cluster bootstrap by event (unrestricted, Rademacher weight per event on the residuals of the full-sample fit): y* = X beta + w_event * residual, beta re-estimated per draw.
def wild_bootstrap(X, y, clusters, reps, seed):
    bread = np.linalg.pinv(X.T @ X)
    beta = bread @ X.T @ y
    resid = y - X @ beta
    scores = np.array([X[clusters == g].T @ resid[clusters == g] for g in np.unique(clusters)])  # one row per event
    weights = np.random.default_rng(seed).choice([-1.0, 1.0], size=(reps, len(scores)))
    draws = beta + (weights @ scores) @ bread  # beta* for every draw
    delayed, total, late = draws[:, 1:].sum(1), draws.sum(1), draws[:, LATE:].sum(1)
    share = np.where(np.abs(total) > 1e-12, delayed / np.where(total == 0, 1, total), np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')  # an all-NaN share (total always 0) gives NaN bounds
        return np.percentile(delayed, [2.5, 97.5]), np.nanpercentile(share, [2.5, 97.5]), np.percentile(late, [2.5, 97.5])


# Args: rows, lead_rows (dict) from build_rows (leads = 0 and leads = LAGS); variant (str) name; min_rows (int).
# Returns: DataFrame, one row per cell, kind (real, placebo) and lag 0..LAGS: variant, group, kind, lag, beta, se, cum_at_lag, cum_se, cum_lo, cum_hi (cumulative response, 95% t interval),
#          then the same on every lag row of the cell: lag0_effect (beta at lag 0), cum_at_lag10, delayed (sum of beta lags 1..10) with delayed_lo/hi (bootstrap), delayed_share (delayed /
#          cum_at_lag10)
#          with its bootstrap interval, part_5_10 (sum of beta lags 5..10) with bootstrap lo/hi and part_5_10_share (/ cum_at_lag10), lead_sum (sum of the coefficients on match changes 1..LAGS minutes LATER, lag 0 as control) with lead_lo/hi (95% t interval), n_rows, n_events. NaN when a cell  # noqa: E501
#          has fewer than min_rows rows.
# Modifies: nothing.
# Goal: fit every (group, kind) cell: the lag regression, its bootstrap intervals and the lead check.
def fit_all(rows, lead_rows, variant, min_rows):
    out, p = [], LAGS + 1
    for (kind, group), chunks in rows.items():
        X, y, ev = stack(chunks, p)
        enough = len(y) >= min_rows
        beta, cov, n_clusters = cluster_ols(X, y, ev) if enough else (np.full(p, np.nan), np.full((p, p), np.nan), len(np.unique(ev)))
        cell = cumulative_response(beta, cov, n_clusters)
        delayed_ci, share_ci, late_ci = wild_bootstrap(X, y, ev, CFG['bootstrap_reps'], CFG['bootstrap_seed']) if enough and n_clusters > 1 else (np.full(2, np.nan),) * 3
        delayed, late = beta[1:].sum(), beta[LATE:].sum()
        LX, Ly, Lev = stack(lead_rows[(kind, group)], LAGS + 1)  # columns: lag 0, then leads 1..LAGS
        lead_beta, lead_cov, lead_g = cluster_ols(LX, Ly, Lev) if len(Ly) >= min_rows else (np.full(p, np.nan), np.full((p, p), np.nan), 0)
        ones = np.r_[0.0, np.ones(LAGS)]
        lead_sum, lead_se = ones @ lead_beta, np.sqrt(ones @ lead_cov @ ones)
        crit = stats.t.ppf(0.975, lead_g - 1) if lead_g > 1 else np.nan
        out.append(cell.assign(variant=variant, group=group, kind=kind, lag0_effect=beta[0], cum_at_lag10=beta.sum(), delayed=delayed, delayed_lo=delayed_ci[0], delayed_hi=delayed_ci[1],
                               delayed_share=delayed / beta.sum() if beta.sum() != 0 else np.nan, delayed_share_lo=share_ci[0], delayed_share_hi=share_ci[1],
                               part_5_10=late, part_5_10_lo=late_ci[0], part_5_10_hi=late_ci[1], part_5_10_share=late / beta.sum() if beta.sum() != 0 else np.nan,
                               lead_sum=lead_sum, lead_lo=lead_sum - crit * lead_se, lead_hi=lead_sum + crit * lead_se, n_rows=len(y), n_events=len(np.unique(ev))))
    cols = ['variant', 'group', 'kind', 'lag', 'beta', 'se', 'cum_at_lag', 'cum_se', 'cum_lo', 'cum_hi', 'lag0_effect', 'cum_at_lag10', 'delayed', 'delayed_lo', 'delayed_hi',
            'delayed_share', 'delayed_share_lo', 'delayed_share_hi', 'part_5_10', 'part_5_10_lo', 'part_5_10_hi', 'part_5_10_share', 'part_5_10_share_lo', 'part_5_10_share_hi', 'lead_sum', 'lead_lo', 'lead_hi', 'n_rows', 'n_events']  # noqa: E501
    return pd.concat(out, ignore_index=True).reindex(columns=cols)  # part_5_10_share_lo/hi are filled for simulation rows only


# No-delay simulation (the band the observed curve is compared with). Fixed 2026-11-30 from the debugger's check; constants live here because config/default.yaml was not to be edited.
SIM = dict(noise_sd=0.005, tick=0.01, draws=3, seed=7)  # match-price read noise ($), title-price tick ($), repeated draws, rng seed


# Args: slope (float) title price per $1 of true match price; tick (float) title price grid in $ (0 = none); noise_sd (float) sd of the noise added to the match read; rng (Generator).
# Returns: function with the signature of window_rows. It ignores the real outright book and builds, on the same minute grid, a match read (true match mid + normal noise) and a title
#          price = slope * true match mid rounded to the tick (the same minute, so NO true delay), then calls window_rows on them (same freshness and two-sidedness rules).
# Modifies: draws from rng when the returned function is called.
# Goal: the lag regression on data where any lag can only come from read noise and the tick dead zone.
def simulated_rows(slope, tick, noise_sd, rng):
    def rows_fn(b_match, b_out, match_close, out_close, begin, end, fresh, max_age, lags, leads=0):
        times = begin + 60 * np.arange(-(lags + 1), int(np.ceil((end - begin) / 60)))
        times = times[times < end]
        true_mid, _, _ = mf.quote_array(b_match, times, match_close)
        title = slope * true_mid
        if tick:
            title = np.round(title / tick) * tick
        def book_of(x):  # one record per minute; a price outside (0, 1) or missing is a one-sided (unusable) quote
            ok = np.isfinite(x) & (x > 0) & (x < 1)
            return times, np.where(ok, x, 0.0), np.where(ok, x, 1.0)
        return window_rows(book_of(true_mid + rng.normal(0, noise_sd, len(times))), book_of(title), match_close, out_close, begin, end, fresh, max_age, lags, leads)
    return rows_fn


# Args: slope (float) title price per $1 of true match price; tick (float) title grid in $ (0 = none); noise_sd (float) sd of the noise added to the match read; rng (Generator).
# Returns: function with the signature of window_rows. Unlike simulated_rows it keeps the REAL outright quote times: the synthetic title (slope * true match mid at that record's time, rounded
#          to the tick, usable only where the real record is two-sided) changes only at real records and is carried forward over the real gaps, so quote-age and one-sided stretches are real.
#          The match read is true mid + normal noise on the minute grid. Then window_rows (same freshness and two-sidedness rules). Empty arrays when either book is None.
# Modifies: draws from rng when the returned function is called.
#          change_held (bool): False = the synthetic bid and ask are both refreshed at every real record (record-held). True = quote-change variant (sensitivity): each side is refreshed only at a
#          real record where the REAL side changed (or the real record just became two-sided, or is the first); there it is slope * true match mid -/+ the real half-spread (ask - bid) / 2 of
#          that record, rounded to the tick; otherwise the previous synthetic value is carried. Two-sidedness of the real record is still required.
# Goal: the lag regression on data with NO true delay but the real staleness of the title quotes; any lag can only come from stale quotes, read noise and the tick.
def stale_rows(slope, tick, noise_sd, rng, change_held=False):
    def rows_fn(b_match, b_out, match_close, out_close, begin, end, fresh, max_age, lags, leads=0):
        if b_out is None or b_match is None:
            return np.empty((0, lags + 1 + leads)), np.empty(0)
        record_ts = b_out[0]
        true_mid, _, _ = mf.quote_array(b_match, record_ts, match_close)  # true match mid at each real outright record time
        real_two_sided = (b_out[1] > 0) & (b_out[2] < 1)  # real two-sidedness of each record is kept
        if change_held:
            half_spread = (b_out[2] - b_out[1]) / 2
            fake = []
            for side, sign in ((b_out[1], -1), (b_out[2], 1)):
                new_value = slope * true_mid + sign * half_spread
                if tick:
                    new_value = np.round(new_value / tick) * tick
                changed = np.r_[True, side[1:] != side[:-1]] | ~np.r_[True, real_two_sided[:-1]]  # side moved, or record just became two-sided
                last_update = np.maximum.accumulate(np.where(changed & real_two_sided, np.arange(len(side)), -1))  # index of the latest refresh
                fake.append(np.where(last_update >= 0, new_value[np.maximum(last_update, 0)], np.nan))
            fake_bid, fake_ask = fake
            ok = real_two_sided & np.isfinite(fake_bid) & np.isfinite(fake_ask) & (fake_bid > 0) & (fake_ask < 1) & (fake_bid <= fake_ask)
            title_book = (record_ts, np.where(ok, fake_bid, 0.0), np.where(ok, fake_ask, 1.0))
        else:
            title = slope * true_mid
            if tick:
                title = np.round(title / tick) * tick
            ok = np.isfinite(title) & (title > 0) & (title < 1) & real_two_sided
            title_book = (record_ts, np.where(ok, title, 0.0), np.where(ok, title, 1.0))
        times = begin + 60 * np.arange(-(lags + 1), int(np.ceil((end - begin) / 60)))
        times = times[times < end]
        true_minute, _, _ = mf.quote_array(b_match, times, match_close)
        read = true_minute + rng.normal(0, noise_sd, len(times))
        ok_read = np.isfinite(read) & (read > 0) & (read < 1)
        return window_rows((times, np.where(ok_read, read, 0.0), np.where(ok_read, read, 1.0)), title_book, match_close, out_close, begin, end, fresh, max_age, lags, leads)
    return rows_fn


# Args: slope (float) as above.
# Returns: list of (name, maker) where maker(rng) gives a rows function: fresh-quote simulations (floor) and stale-quote simulations (the bar), each with noise + tick.
# Modifies: nothing.
# Goal: the simulation kinds run on every event set. The stale no-noise variant keeps the tick (noise sd 0), so it differs from noise + tick only by the read noise.
def sim_makers(slope):
    sd, tick = SIM['noise_sd'], SIM['tick']
    return [('no-delay simulation: noise + tick', lambda rng: simulated_rows(slope, tick, sd, rng)),
            ('no-delay simulation: noise only', lambda rng: simulated_rows(slope, 0, sd, rng)),
            ('stale-quote no-delay simulation: noise + tick', lambda rng: stale_rows(slope, tick, sd, rng)),
            ('stale-quote no-delay simulation: no noise (tick only)', lambda rng: stale_rows(slope, tick, 0.0, rng)),
            ('quote-change sensitivity: noise + tick', lambda rng: stale_rows(slope, tick, sd, rng, change_held=True))]


# Args: inputs (tuple) make_figures.load_elimination_inputs outputs; ev (DataFrame) events to use; starts (Series); cap_s (float); make_rows_fn (callable) rng -> rows function; variant (str) label.
# Returns: DataFrame in the lag_regression.csv layout (kind 'sim', group 'All rounds', one row per lag): cum_at_lag / delayed / delayed_share / part_5_10 / part_5_10_share = mean over SIM
#          draws; lead_sum = mean of the lead check (sum of the coefficients on match changes 1..LAGS minutes later, as in the real fit); cum_lo / cum_hi, delayed_lo / _hi, delayed_share_lo / _hi, part_5_10_lo / _hi, part_5_10_share_lo / _hi, lead_lo / _hi = min and max over the draws (the band); n_rows = rows of the last draw;  # noqa: E501
#          n_events = events in ev.
# Modifies: nothing.
# Goal: the no-delay band for the primary variant (all rounds), seeds SIM seed + draw number.
def simulate_no_delay(inputs, ev, starts, cap_s, make_rows_fn, variant):
    cums, lead_sums, n_rows = [], [], 0
    for d in range(SIM['draws']):
        rows, _ = build_rows(ev, inputs, starts, cap_s, True, CFG['fresh_max_age_min'], rows_fn=make_rows_fn(np.random.default_rng(SIM['seed'] + d)))
        lead_rows, _ = build_rows(ev, inputs, starts, cap_s, True, CFG['fresh_max_age_min'], leads=LAGS, rows_fn=make_rows_fn(np.random.default_rng(SIM['seed'] + d)))  # same seed: same simulated data
        LX, Ly, Lev = stack(lead_rows[('real', 'All rounds')], LAGS + 1)
        lead_sums.append(cluster_ols(LX, Ly, Lev)[0][1:].sum())  # sum of the coefficients on match changes 1..LAGS minutes later (lag 0 is the control)
        X, y, clusters = stack(rows[('real', 'All rounds')], LAGS + 1)
        beta, _, _ = cluster_ols(X, y, clusters)
        cums.append(np.cumsum(beta))
        n_rows = len(y)
    cums = np.array(cums)
    total, delayed, late = cums[:, -1], cums[:, -1] - cums[:, 0], cums[:, -1] - cums[:, LATE - 1]  # late = lag-10 cumulative minus lag-4 cumulative = lags 5-10
    share, late_share = delayed / total, late / total
    return pd.DataFrame({'variant': variant, 'group': 'All rounds', 'kind': 'sim', 'lag': np.arange(LAGS + 1), 'cum_at_lag': cums.mean(0), 'cum_lo': cums.min(0), 'cum_hi': cums.max(0),
                         'cum_at_lag10': total.mean(), 'delayed': delayed.mean(), 'delayed_lo': delayed.min(), 'delayed_hi': delayed.max(),
                         'delayed_share': share.mean(), 'delayed_share_lo': share.min(), 'delayed_share_hi': share.max(),
                         'part_5_10': late.mean(), 'part_5_10_lo': late.min(), 'part_5_10_hi': late.max(),
                         'part_5_10_share': late_share.mean(), 'part_5_10_share_lo': late_share.min(), 'part_5_10_share_hi': late_share.max(),
                         'lead_sum': np.mean(lead_sums), 'lead_lo': np.min(lead_sums), 'lead_hi': np.max(lead_sums), 'n_rows': n_rows, 'n_events': len(ev)})


# Held-out draw (fixed by the quant researcher 2026-11-30 before any held-out number): 10 whole events, 5 men + 5 women, stratified by tour x level.
HOLDOUT = dict(per_tour=5, seed=20261130)
GRAND_SLAMS = {'KXFOWOMENSINGLES-25', 'KXFOMENSINGLES-25', 'KXWWOMENSINGLES-25', 'KXWMENSINGLES-25', 'KXUSOWOMENSINGLES-25', 'KXUSOMENSINGLES-25', 'KXAOWOMEN-26', 'KXAOMEN-26',
               'KXFOWOMEN-26', 'KXFOMEN-26', 'KXWTA-26WIM', 'KXATP-26WIM', 'KXWTA-26USO', 'KXATP-26USO'}
LIMITATION = ('The 10 held-out events are a subset of the 29 used to set the method, and the bars (the 0.047 cutoff, the 25% level) came from data that includes them; the held-out versus '
              'remaining-19 comparison (delayed part 0.092 vs 0.094; lags 5-10 part 0.024 vs 0.021) shows the effect is not carried by a few events, not replication on unseen data. '
              'It says nothing about the fresh rule, 6-hour window, 0-10 lags or the lags 5-10 criterion, all chosen on all 29.')


# Args: sizes (list of int) stratum sizes within one tour; total (int) events to draw from the tour.
# Returns: list of int, draws per stratum: floor of the proportional share, leftover draws to the largest fractional remainders (ties to the earlier stratum), never above the stratum size.
# Modifies: nothing.
# Goal: proportional allocation of the held-out draw.
def allocate(sizes, total):
    exact = [total * n / sum(sizes) for n in sizes] if sum(sizes) else [0.0] * len(sizes)
    counts = [min(int(e), n) for e, n in zip(exact, sizes)]
    for i in sorted(range(len(sizes)), key=lambda i: (-(exact[i] - int(exact[i])), i)):
        if sum(counts) < total and counts[i] < sizes[i]:
            counts[i] += 1
    return counts


# Args: ev (DataFrame) events (event, tourney_id) of the primary sample; per_tour (int); seed (int).
# Returns: (tickers, strata): tickers = sorted list of the drawn event tickers; strata = DataFrame (tour, level, events, drawn).
# Modifies: nothing.
# Goal: the held-out set: per tour, draws split over Grand Slam / other in proportion to their sizes; tickers sorted inside each stratum, one default_rng(seed) used in the order
#       ATP Grand Slam, ATP other, WTA Grand Slam, WTA other.
def draw_holdout(ev, per_tour=HOLDOUT['per_tour'], seed=HOLDOUT['seed']):
    rng = np.random.default_rng(seed)
    tour = ev.tourney_id.str.split('-').str[1]
    chosen, rows = [], []
    for name in ('ATP', 'WTA'):
        pools = [sorted(ev.event[(tour == name) & (ev.event.isin(GRAND_SLAMS) == slam)]) for slam in (True, False)]
        for level, pool, k in zip(('Grand Slam', 'other'), pools, allocate([len(p) for p in pools], per_tour)):
            chosen += [pool[i] for i in rng.choice(len(pool), size=k, replace=False)] if k else []
            rows.append((name, level, len(pool), k))
    return sorted(chosen), pd.DataFrame(rows, columns=['tour', 'level', 'events', 'drawn'])


# Args: rows (dict) from build_rows; keep (set) event labels; groups (iterable) round groups to keep.
# Returns: dict like rows with only the chunks of events in keep and only the groups in groups (other cells empty lists).
# Modifies: nothing.
# Goal: the same rows restricted to a subset of events (held-out, or the rest) for fit_all.
def subset_rows(rows, keep, groups=('All rounds',)):
    return {(k, g): ([c for c in chunks if len(c[2]) and c[2][0] in keep] if g in groups else []) for (k, g), chunks in rows.items()}


# Args: tickers (list of str); strata (DataFrame) from draw_holdout; excluded (iterable of str) loaded events with no primary rows.
# Returns: list of markdown lines: the held-out section (tickers, draw rule, mix, limitation).
# Modifies: nothing.
# Goal: the held-out tickers as written to the manifest before any held-out fit.
def holdout_lines(tickers, strata, excluded=()):
    return ['## Held-out events (drawn once; written before any held-out fit)', '',
            f'Rule: {HOLDOUT["per_tour"]} men + {HOLDOUT["per_tour"]} women whole events from the primary sample, stratified tour x level (Grand Slam / other), allocation proportional within tour, '
            f'tickers sorted within stratum, numpy.random.default_rng({HOLDOUT["seed"]}). No redraw.', '',
            'Tickers: ' + ', '.join(f'`{t}`' for t in tickers), '',
            *(['Loaded events with no primary rows, so outside the draw: ' + ', '.join(f'`{t}`' for t in excluded), ''] if excluded else []),
            '| tour | level | events in sample | drawn |', '|---|---|---|---|'] + [f'| {r.tour} | {r.level} | {r.events} | {r.drawn} |' for r in strata.itertuples()] + ['', f'Limitation: {LIMITATION}', '']  # noqa: E501


CAVEAT = ('The fake-time comparison does not control the structural slope (the title price depends on the match price by construction); lags 1-3 min'
 ' cannot be told from stale or late 1-minute candles.')


# Args: table (DataFrame) from fit_all for the primary variant.
# Returns: None. Modifies: writes data_visualization/lag_regression/lag_regression.png.
# Goal: one figure: cumulative response by lag, one panel per round group, live matches (blue) against placebo (grey), 95% intervals shaded; panel titles give lag 0, the delayed part (lags 1-10)
#       with its bootstrap interval and the delayed share.
def figure(table):
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, len(GROUPS), figsize=(17, 4.3), sharey=True)
    for ax, group in zip(axes, GROUPS):
        for kind, color, label in (('placebo', '#9a9a9a', 'Placebo (no match in progress)'), ('real', mf.BLUE, 'Live match')):
            d = table[(table.group == group) & (table.kind == kind)]
            ax.fill_between(d.lag, d.cum_lo, d.cum_hi, color=color, alpha=0.2, lw=0)
            ax.plot(d.lag, d.cum_at_lag, color=color, lw=2, label=label)
        r = table[(table.group == group) & (table.kind == 'real')].iloc[0]
        ax.axhline(0, color=mf.INK2, lw=0.8)
        ax.set_title(f'{group}: {int(r.n_rows):,} minutes, {int(r.n_events)} events\nlag 0: {r.lag0_effect:.3f}; cumulative at lag 10: {r.cum_at_lag10:.3f}\n'
                     f'delayed (lags 1-10): {r.delayed:.3f} [{r.delayed_lo:.3f}, {r.delayed_hi:.3f}]\ndelayed share: {100 * r.delayed_share:.0f}%'
                      f' [{100 * r.delayed_share_lo:.0f}, {100 * r.delayed_share_hi:.0f}]',
                     fontsize=8.5)
        ax.set(xlabel='Lag (minutes)', xticks=range(0, LAGS + 1, 2))
    axes[0].set_ylabel('Cumulative response of title price\nto a $1 match-price change')
    axes[0].legend(frameon=False, fontsize=9, loc='upper left')
    fig.tight_layout(rect=(0, 0, 1, 0.80))
    fig.suptitle('Cumulative response of the title price to the match price, by lag', x=0.01, ha='left', fontsize=13, color=mf.INK, y=0.995)
  
    fig.text(0.01, 0.945, ('Title-price change per minute on own match-price change at lags 0-10 min, quotes two-sided and under 5 min old; live matches vs same hours with no match; '
                           'bands = 95% intervals clustered by event.\n'
                           'Brackets = 95% wild cluster bootstrap by event. ' + CAVEAT), ha='left', va='top', fontsize=9, color=mf.INK2)
    fig.savefig(mf.OUT / PNG_OUT, dpi=150, bbox_inches='tight', facecolor='white')
    plt.close(fig)


# Args: held (Series) the held-out fit row (lag 0, real); sims (list of DataFrame) simulation rows, any event set.
# Returns: list of str, markdown lines: the four held-out criteria (the answered held-out rule), each number next to its bar, pass or fail.
# Modifies: nothing.
# Goal: apply the pass rule literally. Bars = maximum over draws of the stale-quote no-delay simulation on the held-out events (both stale variants, the larger).
def verdict_lines(held, sims):
    stale = pd.concat([s.iloc[:1] for s in sims if s.variant.iloc[0].startswith('stale') and 'held-out' in s.variant.iloc[0]])
    bar_part, bar_share = stale.part_5_10_hi.max(), stale.delayed_share_hi.max()
    checks = [('1. lags 5-10 part, lower bound > simulation max', held.part_5_10_lo, bar_part, held.part_5_10_lo > bar_part, '.4f'),
              ('2. delayed share (lags 1-10), lower bound > simulation max', held.delayed_share_lo, bar_share, held.delayed_share_lo > bar_share, '.3f'),
              ('3. delayed part, lower bound > 0', held.delayed_lo, 0.0, held.delayed_lo > 0, '.4f'),
              ('4. delayed part, point estimate >= 0.047', held.delayed, 0.047, held.delayed >= 0.047, '.4f')]
    lines = ['## Held-out verdict (pass rule from NOTES.md applied literally; bar from the 10 held-out events)', '', '| criterion | number | bar | result |', '|---|---|---|---|']
    lines += [f"| {name} | {format(value, fmt)} | {format(bar, fmt)} | {'pass' if ok else 'fail'} |" for name, value, bar, ok, fmt in checks]
    lines += ['', 'Overall: ' + ('all four pass' if all(c[3] for c in checks) else 'did not replicate on held-out events'), '']
    change = [s.iloc[0] for s in sims if s.variant.iloc[0].startswith('quote-change') and 'held-out' in s.variant.iloc[0]]
    if change:  # sensitivity bar (not used for the verdict above): numbers and pass / fail per criterion only
        c_part, c_share = max(r.part_5_10_hi for r in change), max(r.delayed_share_hi for r in change)
        lines += ['Sensitivity: the same held-out numbers against the quote-change simulation bar (max over draws; not the bar used above).', '', '| criterion | number | quote-change bar | result |', '|---|---|---|---|',  # noqa: E501
                  f"| 1. lags 5-10 part, lower bound | {held.part_5_10_lo:.4f} | {c_part:.4f} | {'pass' if held.part_5_10_lo > c_part else 'fail'} |",
                  f"| 2. delayed share, lower bound | {held.delayed_share_lo:.3f} | {c_share:.3f} | {'pass' if held.delayed_share_lo > c_share else 'fail'} |",
                  f"| 3. delayed part, lower bound > 0 | {held.delayed_lo:.4f} | 0.0000 | {'pass' if held.delayed_lo > 0 else 'fail'} |",
                  f"| 4. delayed part, point estimate >= 0.047 | {held.delayed:.4f} | 0.0470 | {'pass' if held.delayed >= 0.047 else 'fail'} |", '']
    return lines


# Args: results (list of (variant, counts, table)); sims (list of DataFrame) simulation rows for every event set; holdout (dict) tickers, strata, fits (list of fit_all tables).
# Returns: None. Modifies: writes reports/lag_regression_manifest.md.
# Goal: what data each variant used and what was dropped, the delayed-part and lead-check numbers, and the interpretation limits.
def write_manifest(results, sims, holdout):
    lines = ['# Lag regression manifest', '', 'Data: data/processed/kalshi 1-minute candles (match and outright), draws, milestones (scheduled'
     ' start). Clean-settled main-draw matches before the final; players with an outright market.',
             f'Lags 0-{LAGS} min, no intercept, event-clustered. Fresh = two-sided and under {CFG["fresh_max_age_min"]} min old at both ends of each change.',
             f'Bootstrap: wild cluster bootstrap by event, {CFG["bootstrap_reps"]} draws, seed {CFG["bootstrap_seed"]}. Lead check: title change on'
              f' match change at lag 0 plus match changes 1-{LAGS} min later.',
             '', CAVEAT,
             'Change-event variants (outright changes only, outright trades only): one row per outright candle / trade price that differs from the previous one '
             '(trades: last trade of each second), previous one at '
             f'most {CFG["change_max_gap_min"]} min earlier; match change cumulated over that stretch; lags 1-{LAGS} count minutes before the previous change. Trade prices include bid-ask bounce. '
             'Lead check as for the others. Their minute counts below are not minutes of two-sided quotes (trades variant: trade records).', '',
             '| variant | matches used | dropped (start missing, after close or over the cap) | player windows | placebo windows | matches with no'
              ' placebo window | real rows | placebo rows | outright minutes two-sided / one-sided / no quote (live windows) |',
             '|---|---|---|---|---|---|---|---|---|']
    for name, counts, table in results:
        n = table[(table.lag == 0) & (table.group == 'All rounds')].set_index('kind').n_rows
        lines.append(f"| {name} | {counts['matches']} | {counts['dropped_unusable_start']} | {counts['player_windows']} | {counts['placebo_windows']}"
         f" | {counts['no_placebo_window']} | {n['real']:,} | {n['placebo']:,} | "
                     f"{counts['minutes_two_sided']:,} / {counts['minutes_one_sided']:,} / {counts['minutes_no_quote']:,} |")
    lines += ['', '## Delayed part, delayed share and lead check (live matches)', '',
              '| variant | group | lag 0 | cumulative at lag 10 | delayed (lags 1-10) [95% bootstrap] | delayed share [95% bootstrap] | lead sum [95%] |', '|---|---|---|---|---|---|---|']
    for name, _, table in results:
        for r in table[(table.lag == 0) & (table.kind == 'real')].itertuples():
            lines.append(f'| {name} | {r.group} | {r.lag0_effect:.3f} | {r.cum_at_lag10:.3f} | {r.delayed:.3f} [{r.delayed_lo:.3f}, {r.delayed_hi:.3f}] | '
                         f'{100 * r.delayed_share:.0f}% [{100 * r.delayed_share_lo:.0f}, {100 * r.delayed_share_hi:.0f}] | {r.lead_sum:.3f} [{r.lead_lo:.3f}, {r.lead_hi:.3f}] |')
    slope = results[0][2].query("group == 'All rounds' and kind == 'real'").cum_at_lag10.iloc[0]
    lines += ['', '## No-delay simulation (primary sample, all rounds)', '',
              f'Real match books (primary windows). Fresh-quote simulation (the floor): the synthetic title is quoted two-sided and fresh every minute, so it has more rows than the real sample; '
              f'title price = {slope:.3f} x the true match mid in the same minute (the real total response), so no true delay. Stale-quote simulation: the title exists only at the real outright '
              f'quote times (and only where the real record is two-sided), equals {slope:.3f} x the true match mid at that time, and is carried forward over the real gaps, so the real staleness is kept. '  # noqa: E501
              f'Match read = true mid + normal noise sd ${SIM["noise_sd"]} (no-noise variant: sd 0, tick kept); title rounded to a ${SIM["tick"]} tick (dead zone) or not (fresh noise only). '
              f'{SIM["draws"]} draws, seeds {SIM["seed"]}+ (same seeds in every simulation). Value = mean over draws, band = min to max. Title prices outside (0, 1) after rounding count as one-sided and '  # noqa: E501
              'drop. The slope is the all-event response for every set, including the held-out one. Lags 5-10 part = cumulative at lag 10 minus at lag 4. Written to the csv as kind `sim`.', '',
              '| simulation | events | delayed (lags 1-10) | delayed share [min, max over draws] | lags 5-10 part [min, max] | lags 5-10 share [min, max] | lead sum [min, max] | cumulative at lag 10 | real rows |', '|---|---|---|---|---|---|---|---|---|']  # noqa: E501
    for sim in sims:
        r = sim.iloc[0]
        lines.append(f'| {r.variant} | {int(r.n_events)} | {r.delayed:.4f} | {100 * r.delayed_share:.1f}% [{100 * r.delayed_share_lo:.1f}, {100 * r.delayed_share_hi:.1f}] | '
                     f'{r.part_5_10:.4f} [{r.part_5_10_lo:.4f}, {r.part_5_10_hi:.4f}] | {100 * r.part_5_10_share:.1f}% [{100 * r.part_5_10_share_lo:.1f}, {100 * r.part_5_10_share_hi:.1f}] | '
                     f'{r.lead_sum:.3f} [{r.lead_lo:.3f}, {r.lead_hi:.3f}] | {r.cum_at_lag10:.3f} | {int(r.n_rows):,} |')
    lines += ['', 'Placebo note: the placebo rows come from 25 events only (10,034 rows vs 88,359 real), so the placebo delayed part is not stable across subsets (0.014 all events, 0.003 held-out, -0.034 remaining 19; the debugger verified no bug).',  # noqa: E501
              ''] + holdout_lines(holdout['tickers'], holdout['strata'], holdout.get('excluded', ()))
    lines += ['### Held-out fit and the other events (same estimator, All rounds, live matches; numbers only)', '',
              f'Estimator: primary variant, lags 0-{LAGS}, fresh rule, {CFG["live_max_hours"]}-hour window, wild cluster bootstrap by event ({CFG["bootstrap_reps"]} draws, seed {CFG["bootstrap_seed"]}), fitted on the rows of the listed events only.', '',  # noqa: E501
              '| events | n events | rows | delayed (lags 1-10) [95% bootstrap] | delayed share [95% bootstrap] | lags 5-10 part [95% bootstrap] | lags 5-10 share | lead sum [95%] | placebo delayed |', '|---|---|---|---|---|---|---|---|---|']  # noqa: E501
    for table in holdout['fits']:
        r = table[(table.lag == 0) & (table.kind == 'real')].iloc[0]
        placebo = table[(table.lag == 0) & (table.kind == 'placebo')].iloc[0].delayed
        lines.append(f'| {r.variant} | {int(r.n_events)} | {int(r.n_rows):,} | {r.delayed:.3f} [{r.delayed_lo:.3f}, {r.delayed_hi:.3f}] | {100 * r.delayed_share:.0f}% [{100 * r.delayed_share_lo:.0f}, {100 * r.delayed_share_hi:.0f}] | '  # noqa: E501
                     f'{r.part_5_10:.4f} [{r.part_5_10_lo:.4f}, {r.part_5_10_hi:.4f}] | {100 * r.part_5_10_share:.1f}% | {r.lead_sum:.3f} [{r.lead_lo:.3f}, {r.lead_hi:.3f}] | {placebo:.3f} |')
    held = holdout['fits'][1].query("lag == 0 and kind == 'real'").iloc[0]
    lines += [''] + verdict_lines(held, sims)
    MANIFEST.write_text('\n'.join(lines) + '\n')


# Args: ev (DataFrame) events; rows (dict) primary-variant rows from build_rows.
# Returns: (used, tickers, strata): events with real rows (the primary sample), the held-out tickers, the strata table. No regression is fitted.
# Modifies: nothing.
# Goal: the held-out draw before any fit.
def holdout_draw(ev, rows):
    used = set(np.concatenate([c[2] for c in rows[('real', 'All rounds')]]))
    tickers, strata = draw_holdout(ev[ev.event.isin(used)])
    return used, tickers, strata


def main():
    inputs = mf.load_elimination_inputs()
    ev = inputs[4]
    ms = pd.read_csv('data/processed/kalshi/kalshi_milestones.csv.gz', usecols=['event_ticker', 'start_date']).dropna().drop_duplicates('event_ticker')
    starts = (pd.to_datetime(ms.start_date, utc=True) - pd.Timestamp('1970', tz='UTC')).dt.total_seconds().set_axis(ms.event_ticker)  # match_id equals the milestone's event ticker
    trades_in = trade_books(pd.read_csv('data/processed/kalshi/kalshi_trades_outright.csv.gz', usecols=['ticker', 'ts', 'price']))
    results, primary_rows = [], None
    for v in CFG['variants']:
        cap_s, fresh = 3600 * v.get('live_max_hours', CFG['live_max_hours']), v.get('fresh', True)
        use = (trades_in, *inputs[1:]) if v.get('trades_only') else inputs
        opp = v.get('opponent_reading', False)
        if opp:
            use = (use[0], flipped_books(use[1]), *use[2:])
        fn = event_rows if v.get('changes_only') or v.get('trades_only') else window_rows
        rows, counts = build_rows(ev, use, starts, cap_s, fresh, CFG['fresh_max_age_min'], rows_fn=fn, opponent_reading=opp)
        lead_rows, _ = build_rows(ev, use, starts, cap_s, fresh, CFG['fresh_max_age_min'], leads=LAGS, rows_fn=fn, opponent_reading=opp)
        results.append((v['name'], counts, fit_all(rows, lead_rows, v['name'], CFG['min_rows'])))
        primary_rows = primary_rows or (rows, lead_rows)
        print(v['name'], counts, flush=True)
    primary = results[0][2]
    # held-out draw: tickers first (no fit yet), then the estimator on the held-out events and on the rest
    rows, lead_rows = primary_rows
    used, tickers, strata = holdout_draw(ev, rows)
    print('held-out tickers', tickers, flush=True)
    rest = used - set(tickers)
    fits = [primary.query("group == 'All rounds'").assign(variant='primary: all events')]
    for name, keep in ((f'held-out {len(tickers)} events', set(tickers)), (f'remaining {len(rest)} events', rest)):
        fits.append(fit_all(subset_rows(rows, keep), subset_rows(lead_rows, keep), name, CFG['min_rows']))
    slope = primary.query("group == 'All rounds' and kind == 'real'").cum_at_lag10.iloc[0]  # the real total response, so the band sits on the observed scale
    cap_s, ev_held = 3600 * CFG['live_max_hours'], ev[ev.event.isin(tickers)]
    sims = [simulate_no_delay(inputs, ev[ev.event.isin(used)], starts, cap_s, maker, name) for name, maker in sim_makers(slope)]
    sims += [simulate_no_delay(inputs, ev_held, starts, cap_s, maker, name + ' [held-out events]') for name, maker in sim_makers(slope)]
    for sim in sims:
        print(sim.variant.iloc[0], sim.delayed_share.iloc[0], sim.part_5_10.iloc[0], flush=True)
    pd.concat([r[2] for r in results] + fits[1:] + sims, ignore_index=True).to_csv(CSV_OUT, index=False)
    figure(results[0][2])
    write_manifest(results, sims, dict(tickers=tickers, strata=strata, fits=fits, excluded=sorted(set(ev.event) - used)))


if __name__ == '__main__':
    main()
