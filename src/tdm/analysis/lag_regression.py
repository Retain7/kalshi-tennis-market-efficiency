"""Lag regression (PROJECT_SPEC.md I.1 items 1-2): does a player's title (outright) price follow his match price with a delay?
- Per live match and per player: title-price change per minute regressed on the player's own match-price change at lags 0..10 minutes (no intercept), errors clustered by event.
- Quotes: two-sided and under fresh_max_age_min old at both ends of every change (variant: any age). Live window = scheduled start (milestones) to the match close.
- Placebo: same players, same clock hours shifted by whole days, no match window of the event overlapping; same regression, for comparison.
- Variants (config): windows 4 / 8 h, any quote age, and two change-event versions (outright candles whose bid or ask changed; outright trade prices that changed) with the match change cumulated
  since the outright's previous change (event_rows, trade_books).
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
#          CFG; rows_fn = window_rows (minute grid) or event_rows; leads (int) 0 = the lag regression, > 0 = the lead check (lag 0 plus `leads` future match changes).
# Returns: (rows, counts): rows = dict (kind, group) -> [X, y, event labels] lists of chunks, kind 'real' or 'placebo'; counts = dict of matches and windows used and dropped.
# Modifies: nothing.
# Goal: every regression row of one variant. Matches: clean-settled main-draw matches before the final with a usable start; players: those with an outright market.
def build_rows(ev, inputs, starts, cap_s, fresh, max_age, leads=0, rows_fn=window_rows):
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
            for pid, ticker in ((w.winner, w.winner_ticker), (w.loser, w.loser_ticker)):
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
# Returns: (delayed_ci, share_ci): 95% percentile intervals (2 floats each) of the delayed part (sum of beta lags 1..p-1) and the delayed share (delayed / sum of all beta).
# Modifies: nothing.
# Goal: wild cluster bootstrap by event (unrestricted, Rademacher weight per event on the residuals of the full-sample fit): y* = X beta + w_event * residual, beta re-estimated per draw.
def wild_bootstrap(X, y, clusters, reps, seed):
    bread = np.linalg.pinv(X.T @ X)
    beta = bread @ X.T @ y
    resid = y - X @ beta
    scores = np.array([X[clusters == g].T @ resid[clusters == g] for g in np.unique(clusters)])  # one row per event
    weights = np.random.default_rng(seed).choice([-1.0, 1.0], size=(reps, len(scores)))
    draws = beta + (weights @ scores) @ bread  # beta* for every draw
    delayed, total = draws[:, 1:].sum(1), draws.sum(1)
    share = np.where(np.abs(total) > 1e-12, delayed / np.where(total == 0, 1, total), np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')  # an all-NaN share (total always 0) gives NaN bounds
        return np.percentile(delayed, [2.5, 97.5]), np.nanpercentile(share, [2.5, 97.5])


# Args: rows, lead_rows (dict) from build_rows (leads = 0 and leads = LAGS); variant (str) name; min_rows (int).
# Returns: DataFrame, one row per cell, kind (real, placebo) and lag 0..LAGS: variant, group, kind, lag, beta, se, cum_at_lag, cum_se, cum_lo, cum_hi (cumulative response, 95% t interval),
#          then the same on every lag row of the cell: lag0_effect (beta at lag 0), cum_at_lag10, delayed (sum of beta lags 1..10) with delayed_lo/hi (bootstrap), delayed_share (delayed /
#          cum_at_lag10)
#          with its bootstrap interval, lead_sum (sum of the coefficients on match changes 1..LAGS minutes LATER, lag 0 as control) with lead_lo/hi (95% t interval), n_rows, n_events. NaN when a cell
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
        delayed_ci, share_ci = wild_bootstrap(X, y, ev, CFG['bootstrap_reps'], CFG['bootstrap_seed']) if enough and n_clusters > 1 else (np.full(2, np.nan), np.full(2, np.nan))
        delayed = beta[1:].sum()
        LX, Ly, Lev = stack(lead_rows[(kind, group)], LAGS + 1)  # columns: lag 0, then leads 1..LAGS
        lead_beta, lead_cov, lead_g = cluster_ols(LX, Ly, Lev) if len(Ly) >= min_rows else (np.full(p, np.nan), np.full((p, p), np.nan), 0)
        ones = np.r_[0.0, np.ones(LAGS)]
        lead_sum, lead_se = ones @ lead_beta, np.sqrt(ones @ lead_cov @ ones)
        crit = stats.t.ppf(0.975, lead_g - 1) if lead_g > 1 else np.nan
        out.append(cell.assign(variant=variant, group=group, kind=kind, lag0_effect=beta[0], cum_at_lag10=beta.sum(), delayed=delayed, delayed_lo=delayed_ci[0], delayed_hi=delayed_ci[1],
                               delayed_share=delayed / beta.sum() if beta.sum() != 0 else np.nan, delayed_share_lo=share_ci[0], delayed_share_hi=share_ci[1],
                               lead_sum=lead_sum, lead_lo=lead_sum - crit * lead_se, lead_hi=lead_sum + crit * lead_se, n_rows=len(y), n_events=len(np.unique(ev))))
    cols = ['variant', 'group', 'kind', 'lag', 'beta', 'se', 'cum_at_lag', 'cum_se', 'cum_lo', 'cum_hi', 'lag0_effect', 'cum_at_lag10', 'delayed', 'delayed_lo', 'delayed_hi',
            'delayed_share', 'delayed_share_lo', 'delayed_share_hi', 'lead_sum', 'lead_lo', 'lead_hi', 'n_rows', 'n_events']
    return pd.concat(out, ignore_index=True)[cols]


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


# Args: results (list of (variant, counts, table)).
# Returns: None. Modifies: writes reports/lag_regression_manifest.md.
# Goal: what data each variant used and what was dropped, the delayed-part and lead-check numbers, and the interpretation limits.
def write_manifest(results):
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
    MANIFEST.write_text('\n'.join(lines) + '\n')


def main():
    inputs = mf.load_elimination_inputs()
    ev = inputs[4]
    ms = pd.read_csv('data/processed/kalshi/kalshi_milestones.csv.gz', usecols=['event_ticker', 'start_date']).dropna().drop_duplicates('event_ticker')
    starts = (pd.to_datetime(ms.start_date, utc=True) - pd.Timestamp('1970', tz='UTC')).dt.total_seconds().set_axis(ms.event_ticker)  # match_id equals the milestone's event ticker
    trades_in = trade_books(pd.read_csv('data/processed/kalshi/kalshi_trades_outright.csv.gz', usecols=['ticker', 'ts', 'price']))
    results = []
    for v in CFG['variants']:
        cap_s, fresh = 3600 * v.get('live_max_hours', CFG['live_max_hours']), v.get('fresh', True)
        use = (trades_in, *inputs[1:]) if v.get('trades_only') else inputs
        fn = event_rows if v.get('changes_only') or v.get('trades_only') else window_rows
        rows, counts = build_rows(ev, use, starts, cap_s, fresh, CFG['fresh_max_age_min'], rows_fn=fn)
        lead_rows, _ = build_rows(ev, use, starts, cap_s, fresh, CFG['fresh_max_age_min'], leads=LAGS, rows_fn=fn)
        results.append((v['name'], counts, fit_all(rows, lead_rows, v['name'], CFG['min_rows'])))
        print(v['name'], counts, flush=True)
    pd.concat([r[2] for r in results], ignore_index=True).to_csv(CSV_OUT, index=False)
    figure(results[0][2])
    write_manifest(results)


if __name__ == '__main__':
    main()
