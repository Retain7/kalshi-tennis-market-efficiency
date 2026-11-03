"""Plain pictures of the data we have. Usage: python -m src.overview -> figures/overview_{counts,paths}.png"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.analysis import COLORS, boot_means, interval

CLEAN, FIG = Path("data/clean"), Path("figures")


def counts(m):
    """Figures/overview_counts.png: six panels on what the matches are (when, which surface, how big, how long, how priced, how liquid)."""
    fig, ax = plt.subplots(2, 3, figsize=(15, 8))
    m.groupby(m.start.dt.to_period("M")).size().plot.bar(ax=ax[0, 0], color=COLORS[0]); ax[0, 0].set_title("Matches per month")
    ax[0, 1].bar(*zip(*m.groupby("surface").size().items()), color=COLORS[0]); ax[0, 1].set_title("Matches by surface")
    m.groupby("tourney_level").size().plot.bar(ax=ax[0, 2], color=COLORS[0]); ax[0, 2].set_title("Matches by tournament level (G=Slam, M=Masters)")
    ax[1, 0].hist(m.minutes.dropna(), bins=40, color=COLORS[0]); ax[1, 0].set_title("Match length (minutes)")
    ax[1, 1].hist(np.maximum(m.pre_mid30, 1 - m.pre_mid30).dropna(), bins=25, color=COLORS[0]); ax[1, 1].set_title("Favorite's price 30 min before play")
    ax[1, 2].hist(np.log10(m.volume.dropna()), bins=40, color=COLORS[0]); ax[1, 2].set_title("Contracts traded per match (log10)")
    for a in ax.flat:
        a.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(FIG / "overview_counts.png", dpi=110); plt.close(fig)


def paths(m, seed=1):
    """Figures/overview_paths.png: the favorite's price through play. Top: 12 random matches. Bottom: 150 matches overlaid, green if the favorite won, red if not."""
    q = pd.read_csv(CLEAN / "match_series.csv.gz", parse_dates=["t"], usecols=["event_ticker", "t", "mid"])
    m = m.dropna(subset=["pre_mid30"]).set_index("event_ticker")
    rng = np.random.default_rng(seed)
    ids = rng.choice(m.index[m.index.isin(q.event_ticker.unique())], 150, replace=False)
    g = {k: d for k, d in q[q.event_ticker.isin(ids)].groupby("event_ticker", sort=True)}

    def line(a, k, **kw):
        r, d = m.loc[k], g[k]
        d = d[(d.t >= r.start) & (d.t <= r.end)]
        fav = r.pre_mid30 >= 0.5
        a.plot((d.t - r.start).dt.total_seconds() / 60, (d.mid if fav else 1 - d.mid), **kw)
        return fav == bool(r.a_won)

    fig = plt.figure(figsize=(15, 11))
    for i, k in enumerate(ids[:12]):
        a = fig.add_subplot(5, 4, i + 1)
        line(a, k, color=COLORS[0], lw=1); a.axhline(.5, color="#888", lw=.6); a.set_ylim(0, 1)
        a.set_title(f"{m.loc[k].winner_name} d. {m.loc[k].loser_name}"[:38], fontsize=7); a.tick_params(labelsize=6)
    a = fig.add_subplot(5, 1, (4, 5))
    for k in ids:
        line(a, k, lw=.7, alpha=.5, color="#2a9d4a" if m.loc[k].a_won == (m.loc[k].pre_mid30 >= .5) else "#d1495b")
    a.axhline(.5, color="#888", lw=1); a.set_xlabel("minutes since estimated start"); a.set_ylabel("favorite's price")
    a.set_title("150 matches overlaid (green = favorite won, red = lost)", fontsize=10); a.spines[["top", "right"]].set_visible(False)
    fig.suptitle("Favorite's price during play, 12 random matches", fontsize=11)
    fig.tight_layout(); fig.savefig(FIG / "overview_paths.png", dpi=110); plt.close(fig)


def points(r, bins):
    """Per price bucket of r.q: average price, win rate with 95% CI (matches resampled whole), player-matches. Output: DataFrame x, y, lo, hi, n (rates 0-1)."""
    out = []
    for _, d in r.groupby(pd.cut(r.q, bins, include_lowest=True), observed=True):
        pt, dr = boot_means(d.assign(resid=d.y), {"m": np.ones(len(d), bool)}, seed=7)
        t = interval(pt, dr).iloc[0]  # interval() returns cents
        out.append({"x": d.q.mean(), "y": t["mean"] / 100, "lo": t.lo / 100, "hi": t.hi / 100, "n": len(d)})
    return pd.DataFrame(out)


def draw(a, r, title, bins=10):
    """Calibration dots with CIs on axis a: price on x, share who won on y, diagonal = perfect."""
    t = points(r, np.linspace(0, 1, bins + 1))
    a.plot([0, 1], [0, 1], color="#888", lw=1)
    a.errorbar(t.x, t.y, yerr=[t.y - t.lo, t.hi - t.y], fmt="o", ms=4, color=COLORS[0], lw=1)
    a.set_title(f"{title} ({t.n.sum()})", fontsize=9); a.tick_params(labelsize=7); a.spines[["top", "right"]].set_visible(False)


def mirrored(m, q):
    """Two rows per match (one per player): event_ticker, q (his price), y (1 if he won). q is the player-A price per match."""
    ya = m.a_won.astype(float).values
    base = m[["event_ticker"]]
    return pd.concat([base.assign(q=q, y=ya), base.assign(q=1 - q, y=1 - ya)], ignore_index=True)


def calibration(m):
    """Three figures. overview_start_calibration: price 30 min before play vs win rate. overview_calibration_time: the same price taken 30, 60, 90 and 120 minutes into play
    (only matches still being played then, which a live trader knows). overview_calibration_groups: start price by surface and tournament level (5 buckets)."""
    m = m.dropna(subset=["pre_mid30"]).reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(6, 6)); draw(ax, mirrored(m, m.pre_mid30), "Start price (30 min before play): player-matches")
    ax.set_xlabel("price"); ax.set_ylabel("share who won"); fig.tight_layout(); fig.savefig(FIG / "overview_start_calibration.png", dpi=110); plt.close(fig)

    q = pd.read_csv(CLEAN / "match_series.csv.gz", parse_dates=["t"], usecols=["event_ticker", "t", "mid"])
    mid = {k: g.drop_duplicates("t", keep="last").set_index("t").mid for k, g in q.groupby("event_ticker", sort=True)}
    fig, axes = plt.subplots(1, 4, figsize=(18, 4.8))
    for a, mins in zip(axes, (30, 60, 90, 120)):
        keep = m[(m.end - m.start).dt.total_seconds() / 60 > mins + 5]
        at = [mid[r.event_ticker].asof(r.start + pd.Timedelta(minutes=mins)) if r.event_ticker in mid else np.nan for r in keep.itertuples()]
        draw(a, mirrored(keep, np.array(at)).dropna(), f"Price {mins} min into play")
    fig.tight_layout(); fig.savefig(FIG / "overview_calibration_time.png", dpi=110); plt.close(fig)

    groups = [("surface", s) for s in ("Hard", "Clay", "Grass")] + [("tourney_level", l) for l in ("G", "M", "500", "250")]
    fig, axes = plt.subplots(2, 4, figsize=(18, 9))
    for a, (col, v) in zip(axes.flat, groups):
        k = m[m[col].astype(str) == v]
        draw(a, mirrored(k, k.pre_mid30), f"{col} = {v}", bins=5)
    axes.flat[-1].axis("off")
    fig.tight_layout(); fig.savefig(FIG / "overview_calibration_groups.png", dpi=110); plt.close(fig)


if __name__ == "__main__":
    m = pd.read_csv(CLEAN / "phase1_matches.csv", parse_dates=["start", "end"])
    counts(m); paths(m); calibration(m)
