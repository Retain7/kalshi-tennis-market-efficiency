"""Spec 6.5 Elo ratings (answered Elo decisions), ATP and WTA kept separate, market-free.
- run_elo: overall + per-surface ratings; a match is predicted only from matches completed strictly before it.
- Pieces fitted on TRAINING years only (each fit function refuses later dates): ranking-to-rating map for new players, best-of-5 factor, seed-only baseline.
- brier_logloss scores winner-oriented probabilities; load_sackmann turns a Sackmann file already on disk into the input table.
- Input table columns: date (datetime), tour, tourney_id, round_order (int, higher = later; qualifying negative), winner_id, loser_id, surface,
  best_of, winner_rank, loser_rank, retirement (bool), walkover (bool, optional, default False); seed baseline also winner_seed, loser_seed, draw_size.
"""
import numpy as np
import pandas as pd

# Round label -> order within an event (qualifying rounds negative so they come before the main draw).
ROUND_ORDER = {'Q1': -3, 'Q2': -2, 'Q3': -1, 'R128': 1, 'R64': 2, 'R32': 3, 'R16': 4, 'QF': 5, 'SF': 6, 'F': 7, 'RR': 1, 'BR': 7}


# Args: x (ndarray) winner-oriented feature (positive favours the winner).
# Returns: float, slope b minimising mean log(1 + exp(-b*x)): a one-feature, no-intercept logistic fit where every row is "winner wins".
# Modifies: nothing.
# Goal: the single shared fit behind the ranking map, the best-of-5 factor and the seed baseline (Newton steps, no extra library).
def fit_slope(x):
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    if len(x) == 0 or not np.any(x != 0):
        raise ValueError('fit_slope needs at least one non-zero feature value')
    b = 0.0
    for _ in range(50):
        p = 1 / (1 + np.exp(b * x))                      # P(loser side) under slope b
        grad = -np.mean(x * p)
        hess = np.mean(x * x * p * (1 - p))
        step = grad / max(hess, 1e-12)
        b -= step
        if abs(step) < 1e-10:
            break
    return float(b)


# Args: df (DataFrame) results table; last_train_date (Timestamp-like) last date allowed in the fit.
# Returns: None. Raises ValueError if any match is dated after last_train_date.
# Modifies: nothing.
# Goal: guard so the fitted pieces (rank map, bo5 factor, seed baseline) can only see training years.
def _check_train(df, last_train_date):
    if len(df) and df['date'].max() > pd.Timestamp(last_train_date):
        raise ValueError(f'fit data runs past the last training date {last_train_date}')


# Args: train (DataFrame) results table, training rows only; last_train_date (Timestamp-like).
# Returns: float, rating points per unit of ln(ranking) (s in rating = 1500 + s*(ln(anchor) - ln(rank))).
# Modifies: nothing.
# Goal: ranking-gap fit: the ranking gap that best explains winners, on the Elo scale (400/ln10 times the logistic slope on ln(loser rank) - ln(winner rank)).
def fit_rank_slope(train, last_train_date):
    _check_train(train, last_train_date)
    ranks = train[['winner_rank', 'loser_rank']].dropna()
    ranks = ranks[(ranks > 0).all(axis=1)]
    slope = fit_slope(np.log(ranks['loser_rank']) - np.log(ranks['winner_rank']))
    return slope * 400 / np.log(10)


# Args: slope (float or None) from fit_rank_slope; anchor (float) ranking that maps to start_rating; start_rating (float).
# Returns: function rank -> rating. NaN, missing or non-positive ranking (or slope None) gives start_rating.
# Modifies: nothing.
# Goal: the map new players start from; default 1500 when no ranking.
def make_rank_map(slope=None, anchor=100.0, start_rating=1500.0):
    def rank_to_rating(rank):
        if slope is None or rank is None or not np.isfinite(rank) or rank <= 0:
            return start_rating
        return start_rating + slope * (np.log(anchor) - np.log(rank))
    return rank_to_rating


# Args: state (dict) one player's state {'overall', 'n', 'surface', 'start'}.
# Returns: dict, an independent copy (surface dict copied).
# Modifies: nothing.
# Goal: private working copy of a player for one event (see run_elo).
def _copy_state(state):
    return {'overall': state['overall'], 'n': state['n'], 'surface': dict(state['surface']), 'start': state['start']}


# Args: shared (dict) player_id -> visible state; overlay (dict) player_id -> {'cur', 'base'} one event's private copies.
# Returns: None.
# Modifies: shared (adds each player's change inside the event: overall, match count, per-surface rating).
# Goal: make an event's results visible to everyone, as differences so other visible events' changes are kept.
def _merge_overlay(shared, overlay):
    for pid, own in overlay.items():
        cur, base, target = own['cur'], own['base'], shared[pid]
        target['overall'] += cur['overall'] - base['overall']
        target['n'] += cur['n'] - base['n']
        for surf, value in cur['surface'].items():
            target['surface'][surf] = target['surface'].get(surf, target['start']) + value - base['surface'].get(surf, base['start'])


# Args: matches (DataFrame) input table (optional draw_size column); params (dict) the config 'elo' section (lag_days, long_event_lag_days,
#   long_event_draw_size: an event with draw_size at or above this uses the long lag; lags default to 0); rank_map (function or None) from make_rank_map.
# Returns: (DataFrame, dict). DataFrame: the matches actually used, in processing order, with rating_winner and rating_loser (blend, before the match) and p_winner.
#   dict: {(tour, player_id): {'overall', 'n', 'surface': {name: rating}}} final state.
# Modifies: nothing (the input is not changed).
# Goal: run Elo per tour with no look-ahead. A match is predicted from (a) results of earlier rounds of its own event and (b) other events only once
#   they started at least their lag (7 days, 14 for big draws) earlier, because files carry only the event start date. Each event works on private
#   copies of its players (overlay) and merges them into the shared ratings at start + lag. Walkovers are dropped; retirements counted unless
#   params['drop_retirements']. Both overall and surface ratings use the player's K. Best-of-5 scales the rating gap by bo5_factor.
def run_elo(matches, params, rank_map=None):
    rank_map = rank_map or make_rank_map(start_rating=params.get('start_rating', 1500.0))
    alpha = params['surface_blend_alpha']
    df = matches.copy()
    walkover = df['walkover'].fillna(False).astype(bool) if 'walkover' in df else pd.Series(False, index=df.index)
    df = df[~walkover]
    if params.get('drop_retirements', False):
        df = df[~df['retirement'].fillna(False).astype(bool)]
    if 'draw_size' not in df:
        df['draw_size'] = np.nan
    out, state = [], {}
    for tour, tour_df in df.groupby('tour', sort=False):
        players = {}                                              # player_id -> visible {'overall', 'n', 'surface', 'start'}
        overlays, visible_from = {}, {}                           # event -> {pid: {'cur','base'}}; event -> date its results become visible
        big = tour_df.groupby('tourney_id')['draw_size'].max() >= params.get('long_event_draw_size', np.inf)
        start = tour_df.groupby('tourney_id')['date'].min()
        for event in start.index:
            lag = params.get('long_event_lag_days', 0) if big[event] else params.get('lag_days', 0)
            visible_from[event] = start[event] + pd.Timedelta(days=lag)
        tour_df = tour_df.sort_values(['date', 'round_order'], kind='stable')
        for (batch_date, _, event), batch in tour_df.groupby(['date', 'round_order', 'tourney_id'], sort=True):
            for other in sorted((e for e in overlays if e != event and visible_from[e] <= batch_date), key=visible_from.get):
                _merge_overlay(players, overlays.pop(other))      # that event's results are old enough to use
            overlay = overlays.setdefault(event, {})

            def view(pid):                                        # this event's private copy of a player (made on first use)
                if pid not in overlay:  # noqa: B023 (view is only called within this batch iteration)
                    overlay[pid] = {'cur': _copy_state(players[pid]), 'base': _copy_state(players[pid])}  # noqa: B023
                return overlay[pid]['cur']  # noqa: B023
            updates = []
            for m in batch.itertuples(index=False):
                for pid, rank in ((m.winner_id, m.winner_rank), (m.loser_id, m.loser_rank)):
                    if pid not in players:                        # new player: start from the ranking on entry
                        first = rank_map(rank)
                        players[pid] = {'overall': first, 'n': 0, 'surface': {}, 'start': first}
                w, l = view(m.winner_id), view(m.loser_id)
                has_surface = isinstance(m.surface, str) and m.surface != ''
                factor = params.get('bo5_factor', 1.0) if m.best_of == 5 else 1.0
                w_surf = w['surface'].get(m.surface, w['start']) if has_surface else w['overall']
                l_surf = l['surface'].get(m.surface, l['start']) if has_surface else l['overall']
                blend_w = alpha * w['overall'] + (1 - alpha) * w_surf
                blend_l = alpha * l['overall'] + (1 - alpha) * l_surf
                out.append((m.date, tour, m.tourney_id, m.round_order, m.winner_id, m.loser_id, m.surface, m.best_of,
                            blend_w, blend_l, expected(blend_w, blend_l, factor)))
                updates.append((m, has_surface, factor, w, l))
            for m, has_surface, factor, w, l in updates:
                exp_overall = expected(w['overall'], l['overall'], factor)
                k_w, k_l = k_factor(w['n'], params), k_factor(l['n'], params)
                if has_surface:                                   # current surface ratings: a player may appear twice in a round-robin batch
                    w_surf, l_surf = w['surface'].get(m.surface, w['start']), l['surface'].get(m.surface, l['start'])
                    exp_surface = expected(w_surf, l_surf, factor)
                    w['surface'][m.surface] = w_surf + k_w * (1 - exp_surface)
                    l['surface'][m.surface] = l_surf - k_l * (1 - exp_surface)
                w['overall'] += k_w * (1 - exp_overall)
                l['overall'] -= k_l * (1 - exp_overall)
                w['n'] += 1
                l['n'] += 1
        for event in sorted(overlays, key=visible_from.get):      # end of data: everything becomes visible
            _merge_overlay(players, overlays[event])
        for pid, p in players.items():
            state[(tour, pid)] = {'overall': p['overall'], 'n': p['n'], 'surface': p['surface']}
    cols = ['date', 'tour', 'tourney_id', 'round_order', 'winner_id', 'loser_id', 'surface', 'best_of', 'rating_winner', 'rating_loser', 'p_winner']
    return pd.DataFrame(out, columns=cols), state


# Args: rating_a, rating_b (float); factor (float) multiplier on the rating gap (1.0 = best-of-3).
# Returns: float, probability that A beats B: 1/(1+10^((R_b-R_a)*factor/400)).
# Modifies: nothing.
# Goal: the Elo win probability.
def expected(rating_a, rating_b, factor=1.0):
    return 1 / (1 + 10 ** ((rating_b - rating_a) * factor / 400))


# Args: n (int) career matches played before this one; params (dict) k_numerator, k_offset, k_exponent, k_scale (default 1).
# Returns: float, K = k_scale * k_numerator / (n + k_offset)^k_exponent.
# Modifies: nothing.
# Goal: the decaying update size (spec 6.5.2), with the tunable scale.
def k_factor(n, params):
    return params.get('k_scale', 1.0) * params['k_numerator'] / (n + params['k_offset']) ** params['k_exponent']


# Args: train_preds (DataFrame) run_elo output (run with bo5_factor 1.0) on training rows only; last_train_date (Timestamp-like).
# Returns: float, best-of-5 factor: slope of the winner's win on the Elo gap (ln10/400 scale) in best-of-5 matches; 1.0 would mean no change.
# Modifies: nothing.
# Goal: best-of-5 fit on historical results only, no market input.
def fit_bo5_factor(train_preds, last_train_date):
    _check_train(train_preds, last_train_date)
    bo5 = train_preds[train_preds['best_of'] == 5]
    return fit_slope((bo5['rating_winner'] - bo5['rating_loser']) * np.log(10) / 400)


# Args: train, test (DataFrame) results tables with winner_seed, loser_seed, draw_size; last_train_date (Timestamp-like).
# Returns: Series (index of test), baseline probability that the winner wins. NaN where draw_size is missing for an unseeded player.
# Modifies: nothing.
# Goal: the seed-only baseline: logistic fit on (loser seed - winner seed) over training rows; an unseeded player counts as seed draw_size/4 + 1.
def seed_baseline(train, test, last_train_date):
    _check_train(train, last_train_date)
    slope = fit_slope(_seed_gap(train))
    return 1 / (1 + np.exp(-slope * _seed_gap(test)))


# Args: df (DataFrame) with winner_seed, loser_seed, draw_size.
# Returns: Series, loser seed minus winner seed (unseeded = draw_size/4 + 1).
# Modifies: nothing.
# Goal: the baseline's one feature.
def _seed_gap(df):
    unseeded = df['draw_size'] / 4 + 1
    return df['loser_seed'].fillna(unseeded) - df['winner_seed'].fillna(unseeded)


# Args: p_winner (array-like) predicted probability of the actual winner.
# Returns: dict brier (mean (1-p)^2), log_loss (mean -ln p, p clipped to [1e-15, 1-1e-15]), n (rows scored); NaN predictions are dropped.
# Modifies: nothing.
# Goal: score predictions in winner orientation (equal to the usual two-sided score because the loser's side mirrors it).
def brier_logloss(p_winner):
    p = np.asarray(p_winner, dtype=float)
    p = p[~np.isnan(p)]
    if len(p) == 0:
        return {'brier': np.nan, 'log_loss': np.nan, 'n': 0}
    p = np.clip(p, 1e-15, 1 - 1e-15)
    return {'brier': float(np.mean((1 - p) ** 2)), 'log_loss': float(np.mean(-np.log(p))), 'n': int(len(p))}


# Args: train (DataFrame) results table, training rows only; last_train_date, score_from (Timestamp-like); params (dict) config 'elo' section;
#   rank_map (function or None); k_scales, alphas (lists of float) the grid.
# Returns: DataFrame, one row per (k_scale, surface_blend_alpha) with the Brier score and log loss of its predictions dated score_from or later (earlier years are burn-in).
# Modifies: nothing. Raises ValueError if train runs past last_train_date.
# Goal: tune the K scale and surface blend on training years only (no later results, no market input).
def tune_elo(train, last_train_date, score_from, params, rank_map, k_scales, alphas):
    _check_train(train, last_train_date)
    rows = []
    for k_scale in k_scales:
        for alpha in alphas:
            preds, _ = run_elo(train, {**params, 'k_scale': k_scale, 'surface_blend_alpha': alpha}, rank_map)
            score = brier_logloss(preds.loc[preds['date'] >= pd.Timestamp(score_from), 'p_winner'])
            rows.append((k_scale, alpha, score['brier'], score['log_loss'], score['n']))
    return pd.DataFrame(rows, columns=['k_scale', 'surface_blend_alpha', 'brier', 'log_loss', 'n'])


# Args: values (array-like) one number per match; clusters (array-like) cluster label per match (e.g. tournament id); reps (int) draws; seed (int).
# Returns: (float, float, float): mean of values, and the 2.5% and 97.5% percentiles of the mean over clusters resampled with replacement. NaN values are dropped first.
# Modifies: nothing.
# Goal: cluster (tournament) bootstrap interval for a mean difference of scores.
def cluster_bootstrap_mean(values, clusters, reps=2000, seed=42):
    frame = pd.DataFrame({'v': np.asarray(values, dtype=float), 'c': np.asarray(clusters)}).dropna(subset=['v'])
    if frame.empty:
        return np.nan, np.nan, np.nan
    per = frame.groupby('c')['v'].agg(['sum', 'count'])
    draws = np.random.default_rng(seed).integers(0, len(per), (reps, len(per)))
    means = per['sum'].to_numpy()[draws].sum(axis=1) / per['count'].to_numpy()[draws].sum(axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return float(frame['v'].mean()), float(lo), float(hi)


# Args: path (str or Path) a Sackmann *_matches*.csv; tour (str) 'ATP' or 'WTA'.
# Returns: DataFrame in the input-table format (plus winner_seed, loser_seed, draw_size). Raises ValueError on an unknown round label.
# Modifies: nothing (reads the file).
# Goal: adapter for Sackmann files already on disk. Walkover = score contains 'W/O'; retirement = 'RET' or 'DEF' in the score.
def load_sackmann(path, tour):
    raw = pd.read_csv(path, low_memory=False)
    unknown = set(raw['round'].dropna()) - set(ROUND_ORDER)
    if unknown or raw['round'].isna().any():
        raise ValueError(f'unknown or missing round labels: {unknown}')
    score = raw['score'].fillna('')
    return pd.DataFrame({
        'date': pd.to_datetime(raw['tourney_date'].astype(int).astype(str), format='%Y%m%d'),
        'tour': tour, 'tourney_id': raw['tourney_id'], 'round_order': raw['round'].map(ROUND_ORDER),
        'winner_id': raw['winner_id'], 'loser_id': raw['loser_id'], 'surface': raw['surface'], 'best_of': raw['best_of'],
        'winner_rank': raw['winner_rank'], 'loser_rank': raw['loser_rank'],
        'retirement': score.str.contains('RET|DEF'), 'walkover': score.str.contains('W/O'),
        'winner_seed': raw['winner_seed'], 'loser_seed': raw['loser_seed'], 'draw_size': raw['draw_size']})
