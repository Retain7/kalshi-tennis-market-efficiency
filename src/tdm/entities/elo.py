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


# Args: matches (DataFrame) input table; params (dict) the config 'elo' section; rank_map (function or None) from make_rank_map.
# Returns: (DataFrame, dict). DataFrame: the matches actually used, in processing order, with rating_winner and rating_loser (blend, before the match) and p_winner.
#   dict: {(tour, player_id): {'overall', 'n', 'surface': {name: rating}}} final state.
# Modifies: nothing (the input is not changed).
# Goal: run Elo per tour. All matches with the same (date, round_order) are predicted from the state before that batch, then applied, so nothing from
#   the same or a later round of an event, or a later date, is used. Walkovers are dropped; retirements counted unless params['drop_retirements'].
#   Each rating (overall, surface) is updated against its own expected score; both use the player's K. Best-of-5 scales the rating gap by bo5_factor in prediction and update.
def run_elo(matches, params, rank_map=None):
    rank_map = rank_map or make_rank_map(start_rating=params.get('start_rating', 1500.0))
    alpha = params['surface_blend_alpha']
    df = matches.copy()
    walkover = df['walkover'].fillna(False).astype(bool) if 'walkover' in df else pd.Series(False, index=df.index)
    df = df[~walkover]
    if params.get('drop_retirements', False):
        df = df[~df['retirement'].fillna(False).astype(bool)]
    out, state = [], {}
    for tour, tour_df in df.groupby('tour', sort=False):
        players = {}                                              # player_id -> {'overall', 'n', 'surface'}
        tour_df = tour_df.sort_values(['date', 'round_order'], kind='stable')
        for _, batch in tour_df.groupby(['date', 'round_order'], sort=True):
            updates = []
            for m in batch.itertuples(index=False):
                for pid, rank in ((m.winner_id, m.winner_rank), (m.loser_id, m.loser_rank)):
                    if pid not in players:                        # new player: start from the ranking on entry
                        start = rank_map(rank)
                        players[pid] = {'overall': start, 'n': 0, 'surface': {}, 'start': start}
                w, l = players[m.winner_id], players[m.loser_id]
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
