"""Elo-style ratings and three "does the market under-use this?" tests (surface ability, recent form, workload).

Usage: python -m src.ratings -> data/clean/ratings_features.csv and data/clean/hypotheses_winner.csv
Every feature for a match uses only matches from tournaments that FINISHED before its tournament started, plus
earlier rounds of its own tournament (decisions D19). Test: does the feature predict the winner beyond the start price?
"""
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from src.markov import match_win
from src.matches import load_results, norm

CLEAN = Path("data/clean")
ORDER = {"Q1": 0, "Q2": 1, "Q3": 2, "R128": 3, "R64": 4, "RR": 5, "R32": 5, "R16": 6, "QF": 7, "SF": 8, "F": 9, "BR": 9}
K0, POWER, MIN_PRIOR = 250.0, 0.4, 20  # K = K0/(n+5)^POWER (the FiveThirtyEight schedule: big steps for new players); matches needed before a rating is trusted
SURF_RATIOS = (0.0, 0.25, 0.5, 1.0)  # surface-adjustment step size as a share of K; 0 = no surface effect. Chosen on 2023-24 TML matches, before the Kalshi window
FORM_N, FORM_DAYS, FORM_MIN = 5, 120, 3  # last 5 matches within 120 days, at least 3
WORK_DAYS = 7  # workload counts tournaments that ended within this many days before the target tournament started


@lru_cache(maxsize=None)
def deserved(pa, pb):
    """Winner's Markov match-win probability (best-of-3 model) if he wins a share pa of his serve points and the loser pb of his (cached)."""
    return match_win(pa, pb, best_of=3)  # best-of-3 for every match: best-of-5 is ~100x slower and this only ranks performances


def load_tml():
    """All TML tour-level matches (2021 onward, main and qualifying) in a flat table ready for the rating sweep.

    Output columns: tid (tournament id), start (earliest date seen for the tournament), end (start + 14 days for
    Slams and Masters, else 7: a safe upper bound on when the tournament finished), order (round order, qualifying
    first), surface, w / l (normalized names), minutes, perf_w (the winner's Markov win probability given the serve-point
    rates both players achieved), bp_w (winner's break-point luck) and tb_w (winner's tiebreak luck); NaN if the stats are missing. Rows without a known round or surface are dropped.
    """
    s = load_results()
    s = s[s["round"].isin(ORDER) & s.surface.isin(["Hard", "Clay", "Grass"])].copy()
    s["tid"] = s.tourney_id
    g = s.groupby("tid")
    s["start"] = g.date.transform("min")
    s["end"] = s.start + pd.to_timedelta(np.where(g.tourney_level.transform("first").isin(["G", "M"]), 14, 7), unit="D")
    s["order"] = s["round"].map(ORDER)
    # "Deserved" result: the Markov match-win probability for the winner given the serve-point rates both players
    # actually achieved in this match (so a match won narrowly on a few big points scores near 50%).
    pa = ((s.w_1stWon + s.w_2ndWon) / s.w_svpt).round(2)
    pb = ((s.l_1stWon + s.l_2ndWon) / s.l_svpt).round(2)
    s["perf_w"] = [deserved(a, b) if a == a and b == b and 0 < a < 1 and 0 < b < 1 else np.nan for a, b in zip(pa, pb)]
    # Luck markers, from the winner's side (the loser's is the negative). Break points: converted minus expected
    # (tour-average conversion x chances created), minus the same for the opponent. Tiebreaks: won minus half of those played.
    conv = (s.w_bpFaced + s.l_bpFaced - s.w_bpSaved - s.l_bpSaved)[s.start < "2025-01-01"].sum() / (s.w_bpFaced + s.l_bpFaced)[s.start < "2025-01-01"].sum()
    won, lost = s.l_bpFaced - s.l_bpSaved, s.w_bpFaced - s.w_bpSaved
    s["bp_w"] = (won - conv * s.l_bpFaced) - (lost - conv * s.w_bpFaced)
    tb_won, tb_lost = s.score.fillna("").str.count(r"7-6"), s.score.fillna("").str.count(r"6-7")
    s["tb_w"] = np.where(s.score.fillna("").str.contains("RET|W/O|DEF"), np.nan, (tb_won - tb_lost) / 2)
    s["w"], s["l"] = s.w_norm, s.l_norm
    return s.sort_values(["start", "tid", "order", "match_num"], kind="mergesort").reset_index(drop=True)[
        ["tid", "start", "end", "order", "surface", "w", "l", "minutes", "perf_w", "bp_w", "tb_w", "match_num"]]


def elo_p(d):
    """Win probability from a rating difference d (Elo scale: 400 points = 10x odds)."""
    return 1 / (1 + 10 ** (-d / 400))


def form_mean(entries, field, fn):
    """Average of fn(entry) over the entries whose `field` is not NaN; NaN unless at least FORM_MIN entries qualify."""
    vals = [fn(e) for e in entries if e[field] == e[field]]
    return np.mean(vals) if len(vals) >= FORM_MIN else np.nan


def sweep(s, targets, ratio):
    """Run ratings through time and return, for every match in `targets`, the information known when its tournament began.

    s = load_tml(); targets = DataFrame with columns event_ticker, tid, round_order, surface, a, b (player names);
    ratio = surface-adjustment step size as a share of K.
    Each player has an overall rating r and a surface adjustment d per surface; a match is predicted from
    r_a + d_a - r_b - d_b, and after the match both r and d move toward the result (d with `ratio` x the step).
    Time: a tournament is "applied" (its matches update ratings) only once its end date has passed, and a snapshot is
    taken when it starts, so no match sees results from a tournament still in progress. Within a tournament, a
    match also sees its player's EARLIER ROUNDS (form and minutes), never later ones.
    Output: (feat, snaps) - feat has one row per target: ra, rb, da, db, na, nb (matches applied so far), p_elo
    (A wins), and A-minus-B over the last matches of: form (results minus performance), results, perf (performance
    alone), bp_luck, tb_luck, plus work (hours played recently); snaps has p_snap, the snapshot win probability of each TML match (used to tune `ratio`).
    """
    r, d, n, hist, pend = {}, {}, {}, {}, {}
    events = [(t.start, 1, tid) for tid, t in s.groupby("tid").first().iterrows()] + [(t.end, 0, tid) for tid, t in s.groupby("tid").first().iterrows()]
    events.sort(key=lambda e: (e[0], e[1], e[2]))  # at a tie, applying (0) comes before snapshotting (1)
    rows = {tid: g for tid, g in s.groupby("tid", sort=True)}
    tg = {tid: g for tid, g in targets.groupby("tid", sort=True)}
    rat = lambda p, surf: r.get(p, 1500.0) + d.get((p, surf), 0.0)
    feat, snap = [], []

    def recent(p, tid, order):
        """This player's earlier matches known now: applied tournaments plus earlier rounds of tournament `tid`."""
        return hist.get(p, []) + [e for e in pend.get(tid, {}).get(p, []) if e[0] < order]

    for time, kind, tid in events:
        g = rows[tid]
        if kind == 1:  # snapshot: record each match's pre-tournament win probability and surprise values
            pend[tid] = {}
            for m in g.itertuples():
                p = elo_p(rat(m.w, m.surface) - rat(m.l, m.surface))
                snap.append((tid, m.start, m.w, m.l, p, n.get(m.w, 0), n.get(m.l, 0)))
                perf = m.perf_w
                mins = m.minutes if m.minutes == m.minutes else np.nan
                # entry: (round order, tournament start, tournament end, result surprise, performance surprise, minutes)
                # (plus break-point luck and tiebreak luck, signed for each player)
                pend[tid].setdefault(m.w, []).append((m.order, m.start, m.end, 1 - p, perf - p, mins, m.bp_w, m.tb_w))
                pend[tid].setdefault(m.l, []).append((m.order, m.start, m.end, -(1 - p), -(perf - p), mins, -m.bp_w, -m.tb_w))
            for t in (tg.get(tid, pd.DataFrame())).itertuples():
                f = {}
                for who, p in (("a", t.a), ("b", t.b)):
                    h = recent(p, tid, t.round_order)
                    last = [e for e in h if (time - e[1]).days <= FORM_DAYS][-FORM_N:]
                    # entry fields: 3 result surprise, 4 performance surprise, 5 minutes, 6 break-point luck, 7 tiebreak luck
                    f[who] = (form_mean(last, 4, lambda e: e[3] - e[4]), sum(e[5] if e[5] == e[5] else 100.0 for e in h if e[2] >= time - pd.Timedelta(days=WORK_DAYS) and e[1] <= time) / 60,
                              form_mean(last, 4, lambda e: e[3]), form_mean(last, 4, lambda e: e[4]), form_mean(last, 6, lambda e: e[6]), form_mean(last, 7, lambda e: e[7]))
                feat.append(dict(event_ticker=t.event_ticker, ra=r.get(t.a, 1500.0), rb=r.get(t.b, 1500.0), da=d.get((t.a, t.surface), 0.0), db=d.get((t.b, t.surface), 0.0),
                                 na=n.get(t.a, 0), nb=n.get(t.b, 0), p_elo=elo_p(rat(t.a, t.surface) - rat(t.b, t.surface)),
                                 form=f["a"][0] - f["b"][0], work=f["a"][1] - f["b"][1], results=f["a"][2] - f["b"][2], perf=f["a"][3] - f["b"][3],
                                 bp_luck=f["a"][4] - f["b"][4], tb_luck=f["a"][5] - f["b"][5]))
        else:  # apply: update ratings with the tournament's matches in round order
            for m in g.sort_values(["order", "match_num"], kind="mergesort").itertuples():
                p = elo_p(rat(m.w, m.surface) - rat(m.l, m.surface))
                for who, sign in ((m.w, 1), (m.l, -1)):
                    k = K0 / (n.get(who, 0) + 5) ** POWER
                    r[who] = r.get(who, 1500.0) + sign * k * (1 - p)
                    d[(who, m.surface)] = d.get((who, m.surface), 0.0) + sign * ratio * k * (1 - p)
                    n[who] = n.get(who, 0) + 1
            for p, lst in pend.pop(tid, {}).items():
                hist.setdefault(p, []).extend(sorted(lst, key=lambda e: e[0]))
    snaps = pd.DataFrame(snap, columns=["tid", "start", "w", "l", "p_snap", "nw", "nl"])
    return pd.DataFrame(feat), snaps


def tune_ratio(s):
    """Pick the surface step size ratio by Brier score of the snapshot predictions on TML matches in 2023-24 (both players with >= MIN_PRIOR matches)."""
    out = {}
    for ratio in SURF_RATIOS:
        _, sn = sweep(s, pd.DataFrame(columns=["event_ticker", "tid", "round_order", "surface", "a", "b"]), ratio)
        x = sn[(sn.start >= "2023-01-01") & (sn.start < "2025-01-01") & (sn.nw >= MIN_PRIOR) & (sn.nl >= MIN_PRIOR)]
        out[ratio] = ((1 - x.p_snap) ** 2).mean()  # the winner's row: outcome 1
    return out


def logit_fit(X, y, iters=25, ridge=1e-6):
    """Logistic regression with NO intercept (the model is symmetric between players A and B). Returns (coef, standard errors)."""
    b = np.zeros(X.shape[1])
    for _ in range(iters):
        mu = 1 / (1 + np.exp(-np.clip(X @ b, -30, 30)))
        H = X.T @ (X * (mu * (1 - mu))[:, None]) + ridge * np.eye(X.shape[1])
        b = b + np.linalg.solve(H, X.T @ (y - mu))
    return b, np.sqrt(np.diag(np.linalg.inv(H)))


def compare(df, feature, boot=1000, seed=0):
    """Test whether `feature` adds to the start price. df needs q (A's start price), y (1 if A won), start, and the feature.

    Model: logit P(A wins) = b0 * logit(q) + b1 * feature/sd (no intercept; features are A-minus-B so the model is
    symmetric). Fitted on the first half of the dates; the Brier score of base (b0 only) vs full is compared on the
    second half, with a bootstrap over matches for the difference (negative = the feature helps). The coefficient is
    also fitted on all rows. Output: dict with n, coefficient (per 1 sd) with 95% CI, Brier difference x1000 with CI.
    """
    d = df.dropna(subset=[feature, "q", "y"]).sort_values("start", kind="mergesort")
    lq = np.log(np.clip(d.q, 0.02, 0.98) / (1 - np.clip(d.q, 0.02, 0.98))).values
    f = d[feature].values / d[feature].std()
    y, cut = d.y.values.astype(float), len(d) // 2
    b_base, _ = logit_fit(lq[:cut, None], y[:cut])
    b_full, _ = logit_fit(np.c_[lq, f][:cut], y[:cut])
    pb = 1 / (1 + np.exp(-lq[cut:] * b_base[0]))
    pf = 1 / (1 + np.exp(-(np.c_[lq, f][cut:] @ b_full)))
    diff = (pf - y[cut:]) ** 2 - (pb - y[cut:]) ** 2
    rng = np.random.default_rng(seed)
    bs = np.array([diff[rng.integers(0, len(diff), len(diff))].mean() for _ in range(boot)])
    ball, se = logit_fit(np.c_[lq, f], y)
    return {"feature": feature, "matches": len(d), "coef_per_sd": ball[1], "coef_lo": ball[1] - 1.96 * se[1], "coef_hi": ball[1] + 1.96 * se[1],
            "test_matches": len(diff), "brier_base_test": ((pb - y[cut:]) ** 2).mean(), "brier_change_x1000": diff.mean() * 1000,
            "change_lo": np.quantile(bs, .025) * 1000, "change_hi": np.quantile(bs, .975) * 1000}


def run_ratings():
    """Build the rating features for the Phase 1 matches and test surface edge, recent form and workload.

    Writes ratings_features.csv (one row per match with all features) and hypotheses_winner.csv (one row per test).
    Matches need >= MIN_PRIOR prior tour-level matches for both players; round-robin matches are skipped.
    """
    s = load_tml()
    scores = tune_ratio(s)
    ratio = min(scores, key=scores.get)
    print("Brier by surface ratio (2023-24):", {a: round(b, 4) for a, b in scores.items()}, "-> using", ratio)
    m = pd.read_csv(CLEAN / "phase1_matches.csv", parse_dates=["start"])
    m = m[m["round"].isin(ORDER) & (m["round"] != "RR")].dropna(subset=["pre_mid30"])
    a = np.where(m.a_won, m.winner_name, m.loser_name)
    b = np.where(m.a_won, m.loser_name, m.winner_name)
    t = pd.DataFrame({"event_ticker": m.event_ticker, "tid": m.tourney_id, "round_order": m["round"].map(ORDER), "surface": m.surface, "a": [norm(x) for x in a], "b": [norm(x) for x in b]})
    feat, _ = sweep(s, t, ratio)
    df = m[["event_ticker", "start", "pre_mid30", "a_won", "tourney_level"]].rename(columns={"pre_mid30": "q", "a_won": "y"}).merge(feat, on="event_ticker")
    df["surface_edge"] = (df.da - df.db)  # how much better A is on this surface than his overall rating says, minus B's
    df["elo_logit"] = np.log(df.p_elo / (1 - df.p_elo))
    df = df[(df.na >= MIN_PRIOR) & (df.nb >= MIN_PRIOR)]
    df.to_csv(CLEAN / "ratings_features.csv", index=False)
    market_brier = ((df.q - df.y) ** 2).mean(); elo_brier = ((df.p_elo - df.y) ** 2).mean()
    print(f"{len(df)} matches with enough history; Brier: market {market_brier:.4f}, Elo alone {elo_brier:.4f}")
    res = pd.DataFrame([compare(df, f) for f in ("surface_edge", "form", "work", "results", "perf", "bp_luck", "tb_luck")])
    res.to_csv(CLEAN / "hypotheses_winner.csv", index=False)
    print(res.round(2).to_string())
    return df, res


if __name__ == "__main__":
    run_ratings()
