"""Win-probability model: point -> game -> set -> match, from each player's serve-point win probability.

Inputs everywhere: pa, pb = probability that A (resp. B) wins a point on their OWN serve.
Points are assumed independent. Every function returns the probability that A wins.
Format knobs: best_of (3 or 5) and final_set ("tb7": tiebreak to 7 at 6-6, "tb10": tiebreak to 10 at
6-6, "adv": no tiebreak, win by two games). Verified 2026-10-25: all four Slams use tb10 in the final
set (men's fifth); every other ATP event uses tb7 in every set (see decisions D13).
"""
from functools import lru_cache

import pandas as pd
from scipy.optimize import brentq


def final_set_rule(tourney_level):
    """Final-set rule for an ATP tourney_level code: Slams ("G") use the 10-point tiebreak, all else 7-point."""
    return "tb10" if tourney_level == "G" else "tb7"


@lru_cache(None)
def game_win(p, a=0, b=0):
    """Probability the server wins a game, from point score (a, b) in points won by server, receiver.

    Input: p = server's point-win probability. Scores are raw point counts (0, 1, 2, 3 = 0, 15, 30, 40).
    Deuce and advantage are solved in closed form (win-by-two), so there is no endless recursion.
    """
    if min(a, b) >= 3:  # only the lead matters from deuce on
        a, b = 3 + max(a - b, 0), 3 + max(b - a, 0)
    if a >= 4 and a - b >= 2:
        return 1.0
    if b >= 4 and b - a >= 2:
        return 0.0
    if (a, b) == (3, 3):
        return p * p / (p * p + (1 - p) ** 2)
    if (a, b) == (4, 3):
        return p + (1 - p) * game_win(p, 3, 3)
    if (a, b) == (3, 4):
        return p * game_win(p, 3, 3)
    return p * game_win(p, a + 1, b) + (1 - p) * game_win(p, a, b + 1)


@lru_cache(None)
def tiebreak_win(pa, pb, a=0, b=0, a_serves_first=True, to=7):
    """Probability A wins a tiebreak to `to` points (win by two), from score (a, b).

    The first server serves one point, then servers alternate every two points. At 6+ points each
    the tiebreak is capped at 40 points played, then treated as a coin flip (error under 1e-6).
    """
    if a >= to and a - b >= 2:
        return 1.0
    if b >= to and b - a >= 2:
        return 0.0
    n = a + b
    if n >= 40:
        return 0.5
    a_serves = a_serves_first == (((n + 1) // 2) % 2 == 0)
    p = pa if a_serves else 1 - pb
    return p * tiebreak_win(pa, pb, a + 1, b, a_serves_first, to) + (1 - p) * tiebreak_win(pa, pb, a, b + 1, a_serves_first, to)


def set_winner(ga, gb, tb_to):
    """Who has won the set at game score (ga, gb): True (A), False (B) or None (still being played).

    A set goes to the first player with 6 games and a 2-game lead. With a tiebreak (tb_to not None) 7-6 also ends it;
    in an advantage set (tb_to None) 7-6 does not, play continues until someone leads by two.
    """
    if (ga >= 6 and ga - gb >= 2) or (tb_to is not None and ga == 7):
        return True
    if (gb >= 6 and gb - ga >= 2) or (tb_to is not None and gb == 7):
        return False
    return None


@lru_cache(None)
def set_win(pa, pb, ga=0, gb=0, a_serves=True, tb_to=7):
    """Probability A wins a set from game score (ga, gb), with `a_serves` = A serves the next game.

    tb_to = tiebreak length at 6-6 (7 or 10), or None for an advantage set (win by two games, capped
    at 30 games each and then a coin flip).
    """
    over = set_winner(ga, gb, tb_to)
    if over is not None:
        return float(over)
    if tb_to is not None and ga == 6 and gb == 6:
        return tiebreak_win(pa, pb, 0, 0, a_serves, tb_to)
    if tb_to is None and ga + gb >= 60:
        return 0.5
    if a_serves:
        h = game_win(pa)
        return h * set_win(pa, pb, ga + 1, gb, False, tb_to) + (1 - h) * set_win(pa, pb, ga, gb + 1, False, tb_to)
    h = game_win(pb)
    return (1 - h) * set_win(pa, pb, ga + 1, gb, True, tb_to) + h * set_win(pa, pb, ga, gb + 1, True, tb_to)


def _next_server_after_set(a_serves, tiebreak):
    """Who serves the first game of the next set. Service alternates every game (a tiebreak counts as one game) and keeps alternating across sets.

    `a_serves` is the server of the next game in that sequence: for an ordinary set that is already the answer (the set's last
    game has been played and the server toggled); for a tiebreak it is the player who served the tiebreak's first point, so the
    other player serves next (the tiebreak's first server receives first in the new set).
    """
    return (not a_serves) if tiebreak else a_serves


def match_win(pa, pb, sa=0, sb=0, best_of=3, final_set="tb7", a_serves_first=None):
    """Probability A wins the match from the set score (sa, sb), at the start of a set.

    a_serves_first: True/False if known who serves the first game of the current set; None averages
    the two cases (pre-match the server is unknown, so equal inputs give exactly 0.5).
    """
    if a_serves_first is None:
        return 0.5 * match_win(pa, pb, sa, sb, best_of, final_set, True) + 0.5 * match_win(pa, pb, sa, sb, best_of, final_set, False)
    need = best_of // 2 + 1
    if sa == need:
        return 1.0
    if sb == need:
        return 0.0
    deciding = sa == need - 1 and sb == need - 1
    tb_to = {"tb7": 7, "tb10": 10, "adv": None}[final_set] if deciding else 7
    # Game-by-game recursion inside the current set; the next set's server is tracked so it is right at every set start.
    @lru_cache(None)
    def play(ga, gb, a_serves):
        won = set_winner(ga, gb, tb_to)
        if won is not None:
            return match_win(pa, pb, sa + won, sb + (not won), best_of, final_set, _next_server_after_set(a_serves, False))
        if tb_to is not None and ga == 6 and gb == 6:  # tiebreak: A wins the set 7-6 or loses it 6-7
            w = tiebreak_win(pa, pb, 0, 0, a_serves, tb_to)
            nxt = _next_server_after_set(a_serves, True)
            return w * match_win(pa, pb, sa + 1, sb, best_of, final_set, nxt) + (1 - w) * match_win(pa, pb, sa, sb + 1, best_of, final_set, nxt)
        if tb_to is None and ga + gb >= 60:
            return 0.5
        if a_serves:
            h = game_win(pa)
            return h * play(ga + 1, gb, False) + (1 - h) * play(ga, gb + 1, False)
        h = game_win(pb)
        return (1 - h) * play(ga + 1, gb, True) + h * play(ga, gb + 1, True)
    return play(0, 0, a_serves_first)


def serve_probs_from_price(price, mean_serve, best_of=3, final_set="tb7"):
    """Estimation method 2: find (pa, pb) whose pre-match win probability equals a market price.

    Inputs: pre-match price (probability A wins), mean_serve = (pa + pb) / 2 to hold fixed (taken
    from method 1 so the total serving strength is the data's, and only the A-B gap is solved for).
    Output: (pa, pb) with pa = mean_serve + d, pb = mean_serve - d, d found by root-finding.
    """
    f = lambda d: match_win(mean_serve + d, mean_serve - d, 0, 0, best_of, final_set) - price
    d = brentq(f, -0.2, 0.2) if f(-0.2) < 0 < f(0.2) else (0.2 if price > 0.5 else -0.2)  # clamp extreme prices
    return mean_serve + d, mean_serve - d


def serve_probs_from_stats(hist, a, b, surface, date, tourney_id=None, k=300, buffer_days=5):
    """Estimation method 1: serve-point probabilities from each player's earlier matches on this surface.

    Inputs: `hist` = one row per player per past match with columns player, date, surface, sp (serve
    points played), sw (serve points won), rp (return points played), rw (return points won), tourney_id;
    the two player names; surface; date of the match. Only rows dated more than `buffer_days` before
    `date` and from a different tournament are used (no look-ahead: TML dates are approximate, and most
    files date every match of a tournament by its start, so same-tournament rows could be later rounds). Each rate is pulled toward the tour
    average with `k` pseudo-points, so a player with little history gets the average.
    Output: (pa, pb, n_a, n_b) where n_* are the serve points of history used.
    Formula: p_A = avg + (serve_A - avg) - (return_B - (1 - avg)), the usual additive serve/return model.
    """
    h = hist[(hist.surface == surface) & (hist.date < date - pd.Timedelta(days=buffer_days)) & (hist.tourney_id != tourney_id)]
    avg = h.sw.sum() / h.sp.sum()
    def rates(p):
        x = h[h.player == p]
        return (x.sw.sum() + k * avg) / (x.sp.sum() + k), (x.rw.sum() + k * (1 - avg)) / (x.rp.sum() + k), x.sp.sum()
    sa, ra, na = rates(a)
    sb, rb, nb = rates(b)
    clip = lambda p: min(max(p, 0.4), 0.85)
    return clip(avg + (sa - avg) - (rb - (1 - avg))), clip(avg + (sb - avg) - (ra - (1 - avg))), na, nb
