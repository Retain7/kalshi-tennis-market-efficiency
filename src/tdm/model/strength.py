"""Spec 5.5.3 anchored strength fit, as registered in NOTES.md ("Quant researcher (2026-12-01): bracket engine and strength fit pre-registration"). No Kalshi number is fitted here.
- fit_strengths / predict_target: ridge fit of player strengths to match-price logits, anchored on Elo; per-player prior weight (registered) or one lambda for all (variant).
- choose lambda by leave-one-event-out (loeo_errors) over the registered 9-value grid.
- wild_cluster_test: wild cluster bootstrap (Rademacher, null imposed for p, percentile-t interval) for the mean of per-match differences D, clustered by event.
"""
import numpy as np
import pandas as pd

SPREAD_FLOOR, CLIP = 0.01, (0.01, 0.99)            # spread (dollars) floor for the weights; mids clipped to this range before the logit
PRIOR_EXPONENT, PRIOR_OFFSET, PRIOR_SCALE = 0.4, 5, 105   # lambda_i = lambda * ((n_i + 5) / 105)^0.4: exponent and offset from the frozen Elo K rule, 105 only sets the scale
LAMBDA_GRID = 10.0 ** np.arange(-1.5, 2.51, 0.5)    # 9 values, 10^-1.5 ... 10^2.5
ELO_TO_LOGIT = np.log(10) / 400                      # rating points -> logit scale (best-of-3)
BO5_FACTOR = 1.0673882677050384                      # frozen config value (elo.bo5_factor); a best-of-5 logit is this times the best-of-3 gap
REPS, SEED = 9999, 42                                # registered bootstrap draws and seed


# Args: p (array-like) probabilities.
# Returns: ndarray, ln(p / (1 - p)) after clipping p to CLIP.
# Modifies: nothing.
# Goal: the logit of a mid, clipped so a 0 or 1 quote stays finite.
def clipped_logit(p):
    p = np.clip(np.asarray(p, dtype=float), *CLIP)
    return np.log(p / (1 - p))


# Args: spread (array-like) bid-ask spread in dollars.
# Returns: ndarray, (0.01 / max(spread, 0.01))^2.
# Modifies: nothing.
# Goal: the inverse-squared-spread liquidity weight (before rescaling to mean 1 inside the fit).
def spread_weight(spread):
    return (SPREAD_FLOOR / np.maximum(np.asarray(spread, dtype=float), SPREAD_FLOOR)) ** 2


# Args: n (array-like) career matches the Elo has counted per player; lam (float) lambda; per_player (bool).
# Returns: ndarray, lam * ((n + 5) / 105)^0.4 per player; if per_player is False, lam for every player (the single-lambda variant).
# Modifies: nothing.
# Goal: the prior weight each player gets: new players (small n) are anchored less, so the market can move them more.
def prior_weights(n, lam, per_player=True):
    n = np.asarray(n, dtype=float)
    return lam * ((n + PRIOR_OFFSET) / PRIOR_SCALE) ** PRIOR_EXPONENT if per_player else np.full(len(n), float(lam))


# Args: pairs (int array, m x 2) player indices (a, b) per match; y (array, m) logit of P(a beats b) on the best-of-3 scale; weight (array, m) match weights (rescaled here to mean 1);
#       theta0 (array, k) prior strengths; prior_weight (array, k) per-player prior weight.
# Returns: ndarray (k), argmin of sum w (y - (theta_a - theta_b))^2 + sum prior_weight (theta - theta0)^2. If every prior weight is 0: the minimum-norm least-squares solution.
# Modifies: nothing.
# Goal: the closed-form ridge fit (dense normal equations; at most ~128 players per event).
def fit_strengths(pairs, y, weight, theta0, prior_weight):
    pairs, y, theta0, prior_weight = np.asarray(pairs, dtype=int).reshape(-1, 2), np.asarray(y, dtype=float), np.asarray(theta0, dtype=float), np.asarray(prior_weight, dtype=float)
    k, m = len(theta0), len(y)
    design = np.zeros((m, k))
    design[np.arange(m), pairs[:, 0]], design[np.arange(m), pairs[:, 1]] = 1.0, -1.0
    w = np.asarray(weight, dtype=float)
    w = w / w.mean() if m else w
    if not prior_weight.any():
        root = np.sqrt(w)[:, None]
        return np.linalg.lstsq(root * design, root[:, 0] * y, rcond=None)[0] if m else np.zeros(k)
    return np.linalg.solve(design.T @ (w[:, None] * design) + np.diag(prior_weight), design.T @ (w * y) + prior_weight * theta0)


# Args: group (DataFrame) the rows of one target match from the fit-time table (roles 'target', 'input', 'player'; columns a, b, y, weight, bo5, rating, n);
#       lam (float); per_player (bool); factor (float) best-of-5 factor.
# Returns: float, the fitted logit that the target's winner side (a) beats b, scaled by factor if the target is best-of-5.
# Modifies: nothing.
# Goal: one prediction from inputs that are all before the fit time (the group holds nothing else): best-of-5 input logits are divided by the factor, the prior is Elo * ln10/400.
def predict_target(group, lam, per_player, factor=BO5_FACTOR):
    target, inputs, players = (group[group.role == r] for r in ('target', 'input', 'player'))
    index = {p: i for i, p in enumerate(players.a)}
    pairs = np.array([[index[a], index[b]] for a, b in zip(inputs.a, inputs.b)], dtype=int)
    y = inputs.y.to_numpy(dtype=float) / np.where(inputs.bo5.astype(bool), factor, 1.0)
    theta0 = players.rating.to_numpy(dtype=float) * ELO_TO_LOGIT
    theta = fit_strengths(pairs, y, inputs.weight.to_numpy(dtype=float), theta0, prior_weights(players.n.to_numpy(dtype=float), lam, per_player))
    t = target.iloc[0]
    return float((theta[index[t.a]] - theta[index[t.b]]) * (factor if t.bo5 else 1.0))


# Args: sq_err (array, rows x grid) squared logit error of each target match under each lambda of the grid; events (array, rows) event label per row.
# Returns: (dict, ndarray): event -> index of the lambda chosen with that event held out; per-row squared error at the lambda chosen for the row's own event.
# Modifies: nothing. Raises ValueError for fewer than 2 events or any NaN.
# Goal: leave-one-event-out lambda choice: for each event, the lambda with the smallest pooled mean squared error on the OTHER events (ties: smallest lambda), scored on the held-out event.
def loeo_errors(sq_err, events):
    sq_err, events = np.asarray(sq_err, dtype=float), np.asarray(events)
    labels = pd.unique(events)
    if len(labels) < 2 or np.isnan(sq_err).any():
        raise ValueError('need at least 2 events and no NaN errors')
    chosen, held_out = {}, np.empty(len(sq_err))
    for event in labels:
        mine = events == event
        chosen[event] = int(np.argmin(sq_err[~mine].mean(axis=0)))
        held_out[mine] = sq_err[mine, chosen[event]]
    return chosen, held_out


# Args: values (array-like) one D per match (NaN dropped); clusters (array-like) event per match; reps (int); seed (int); side ('below' tests mean < 0, 'above' mean > 0).
# Returns: dict mean, se (event-clustered, no small-sample correction), t, p (one-sided, null imposed), low, high (95% percentile-t interval, null not imposed); NaN p and interval if
#          fewer than 2 events or se is 0.
# Modifies: nothing.
# Goal: the registered test of mean D: each event's sum is multiplied by a random +1/-1 (Rademacher); the p-value uses draws with mean 0 imposed, the interval uses draws around the observed mean.
def wild_cluster_test(values, clusters, reps=REPS, seed=SEED, side='below'):
    frame = pd.DataFrame({'v': np.asarray(values, dtype=float), 'c': np.asarray(clusters)}).dropna(subset=['v'])
    per = frame.groupby('c')['v'].agg(['sum', 'count'])
    sums, counts, total = per['sum'].to_numpy(), per['count'].to_numpy(dtype=float), float(len(frame))
    out = dict(mean=np.nan, se=np.nan, t=np.nan, p=np.nan, low=np.nan, high=np.nan)
    if total == 0:
        return out
    mean = sums.sum() / total
    se = np.sqrt(((sums - counts * mean) ** 2).sum()) / total
    out.update(mean=float(mean), se=float(se))
    if len(per) < 2 or se == 0:
        return out
    t_obs = mean / se
    signs = np.random.default_rng(seed).choice([-1.0, 1.0], size=(reps, len(per)))

    def t_draws(boot_sums, centre):                      # studentized mean of each draw around `centre`
        boot_mean = boot_sums.sum(axis=1) / total
        boot_se = np.sqrt(((boot_sums - counts * boot_mean[:, None]) ** 2).sum(axis=1)) / total
        with np.errstate(divide='ignore', invalid='ignore'):
            return (boot_mean - centre) / boot_se
    null_t = t_draws(signs * sums, 0.0)
    extreme = (null_t <= t_obs) if side == 'below' else (null_t >= t_obs)
    free_t = t_draws(counts * mean + signs * (sums - counts * mean), mean)
    q_low, q_high = np.nanpercentile(free_t, [2.5, 97.5])
    out.update(t=float(t_obs), p=float((1 + extreme.sum()) / (reps + 1)), low=float(mean - q_high * se), high=float(mean - q_low * se))
    return out
