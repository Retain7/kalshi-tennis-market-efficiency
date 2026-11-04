"""Phase 2: how much does the price swing during a match, and what explains it? (description only, no strategy)

Usage: python -m src.swings -> data/clean/swings.csv, figures/phase2_swings.png; prints the explanatory models.
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.analysis import COLORS, load_matches, minute_mid
from src.matches import load_results

CLEAN, FIG = Path("data/clean"), Path("figures")
CROSS = 5  # cents the price must travel past 0.50 before a crossing counts (the brief's setting)


def crossings(p, cents=CROSS):
    """Count 0.50 crossings in a price series: a crossing counts only once the price is `cents` past 0.50 on the other side.

    Inputs: array of prices (0-1). Output: number of times the price moved from one side (at least `cents` away) to the other.
    Small wiggles around 0.50 are ignored; the first side reached is not a crossing.
    """
    side = n = 0
    for v in p:
        new = 1 if v >= 0.5 + cents / 100 else -1 if v <= 0.5 - cents / 100 else 0
        if new and side and new != side:
            n += 1
        side = new or side
    return n


def swing_table():
    """One row per Phase 1 match: swing measures of the PRE-MATCH FAVORITE's price while the match is still contested.

    Window: play start to the last minute the combined mid is between 0.05 and 0.95 (afterwards the match is decided and
    the price just runs to 0 or 1). Columns: fav_price (pre-match, 30 min before start), closeness (|fav_price - 0.5|),
    share_above (share of minutes above 0.50), max, min, range (cents), crossings, minutes, plus surface, format and the
    match's average serve-point win rate (from TML; known only afterwards, used as an explanation).
    """
    m, mid = load_matches().dropna(subset=["pre_mid30"]), minute_mid()
    rows = []
    for r in m.itertuples():
        q = mid.get(r.event_ticker)
        if q is None:
            continue
        p = q.mid.reindex(pd.date_range(r.start.ceil("min"), r.end, freq="min"), method="ffill").values
        live = np.flatnonzero((p > 0.05) & (p < 0.95))
        if len(live) < 30:
            continue
        p = p[:live[-1] + 1]
        fav_is_a = r.pre_mid30 >= 0.5
        p = p if fav_is_a else 1 - p
        rows.append(dict(event_ticker=r.event_ticker, fav_price=max(r.pre_mid30, 1 - r.pre_mid30), minutes=len(p), share_above=(p > 0.5).mean(), max=p.max() * 100, min=p.min() * 100,
                         range=(p.max() - p.min()) * 100, crossings=crossings(p), tourney_id=r.tourney_id, winner_name=r.winner_name, loser_name=r.loser_name,
                         surface=r.surface, best5=int(r.best_of == 5), start=r.start))
    d = pd.DataFrame(rows)
    d["closeness"] = d.fav_price - 0.5
    s = load_results()
    s["serve_rate"] = (s.w_1stWon + s.w_2ndWon + s.l_1stWon + s.l_2ndWon) / (s.w_svpt + s.l_svpt)
    d = d.merge(s[["tourney_id", "winner_name", "loser_name", "serve_rate"]].drop_duplicates(["tourney_id", "winner_name", "loser_name"]), on=["tourney_id", "winner_name", "loser_name"], how="left")
    f = pd.read_csv(CLEAN / "ratings_features.csv")
    d = d.merge(f.assign(elo_gap=((f.ra + f.da) - (f.rb + f.db)).abs())[["event_ticker", "elo_gap"]], on="event_ticker", how="left")
    d.to_csv(CLEAN / "swings.csv", index=False)
    return d


def ols(X, y):
    """Least squares with intercept. Returns (coefficients, standard errors, R-squared); X is a DataFrame."""
    A = np.c_[np.ones(len(X)), X.values.astype(float)]
    b = np.linalg.lstsq(A, y, rcond=None)[0]
    res = y - A @ b
    se = np.sqrt(np.diag(np.linalg.inv(A.T @ A)) * (res @ res) / (len(y) - A.shape[1]))
    return pd.Series(b, ["const"] + list(X.columns)), pd.Series(se, ["const"] + list(X.columns)), 1 - (res @ res) / ((y - y.mean()) @ (y - y.mean()))


def explain(d, outcome):
    """Add explanations one block at a time for `outcome`: closeness only, + surface and format, + rating gap, + serve rate. Prints coefficients (per SD) and R-squared.

    Rows are matches with every variable. Returns the residuals of the full model (for the player check).
    """
    d = d.dropna(subset=["elo_gap", "serve_rate"]).copy()
    d["clay"], d["grass"] = (d.surface == "Clay").astype(float), (d.surface == "Grass").astype(float)
    for c in ("closeness", "elo_gap", "serve_rate"):
        d[c + "_sd"] = (d[c] - d[c].mean()) / d[c].std()
    blocks = [["closeness_sd"], ["clay", "grass", "best5"], ["elo_gap_sd"], ["serve_rate_sd"]]
    cols, out = [], []
    y = d[outcome].values.astype(float)
    for b in blocks:
        cols += b
        coef, se, r2 = ols(d[cols], y)
        out.append((", ".join(cols), r2))
    print(f"\n{outcome}: n={len(d)}, mean {y.mean():.2f}, sd {y.std():.2f}")
    print(pd.DataFrame(out, columns=["variables", "R2"]).round(3).to_string(index=False))
    print(pd.DataFrame({"coef": coef, "se": se}).round(3).T.to_string())
    return d.assign(resid=y - np.c_[np.ones(len(d)), d[cols].values] @ coef)


def players(d, perms=2000):
    """Do individual players add to the explanation? Compare the spread of player-average residuals (players with >= 15 matches) with shuffled residuals."""
    names = pd.concat([d.winner_name, d.loser_name]).value_counts()
    ps = list(names[names >= 15].index)
    P = np.array([[float(p in (w, l)) for p in ps] for w, l in zip(d.winner_name, d.loser_name)])
    cnt = P.sum(0)
    spread = lambda r: np.std(P.T @ r / cnt)
    rng = np.random.default_rng(0)
    obs, null = spread(d.resid.values), np.array([spread(rng.permutation(d.resid.values)) for _ in range(perms)])
    top = pd.Series(P.T @ d.resid.values / cnt, ps).sort_values(kind="mergesort")
    print(f"players (>= 15 matches): {len(ps)}; spread {obs:.3f} vs {np.median(null):.3f} if no player effect; p = {(null >= obs).mean():.3f}")
    print("lowest:", top.head(3).round(2).to_dict(), "| highest:", top.tail(3).round(2).to_dict())


if __name__ == "__main__":
    d = swing_table()
    print(len(d), "matches"); print(d[["share_above", "max", "min", "range", "crossings", "minutes"]].describe().round(2).T.to_string())
    for o in ("crossings", "range"):
        r = explain(d, o); players(r)
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.3))
    ax[0].hist(d.crossings, bins=range(0, int(d.crossings.max()) + 2), color=COLORS[0], rwidth=0.85); ax[0].set_xlabel("0.50 crossings (5-cent rule)"); ax[0].set_ylabel("matches")
    ax[1].scatter(d.fav_price, d.range, s=5, alpha=0.4, color=COLORS[0]); ax[1].set_xlabel("favorite's pre-match price"); ax[1].set_ylabel("range of favorite's price, cents")
    g = d.groupby(pd.cut(d.fav_price, [.5, .55, .6, .65, .7, .8, 1.0], include_lowest=True), observed=True).crossings.mean()
    ax[2].bar(range(len(g)), g.values, color=COLORS[0]); ax[2].set_xticks(range(len(g)), [str(i) for i in g.index], rotation=30, fontsize=8)
    ax[2].set_ylabel("average crossings"); ax[2].set_xlabel("favorite's pre-match price")
    for a in ax:
        a.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(FIG / "phase2_swings.png", dpi=120)
