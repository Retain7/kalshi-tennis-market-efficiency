"""Per-player calibration of the start-of-match price: do players priced at X% win about X% of the time?

Usage: python -m src.players -> data/clean/start_price_{buckets,players}.csv and figures/start_price_players.png
"""
import glob
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.analysis import COLORS, load_matches, mean_ci

CLEAN, FIG = Path("data/clean"), Path("figures")
TOP_RANK, MIN_MATCHES = 40, 15  # "top 40" = median ATP rank since 2025-06; a player needs this many matches in the data


def ranks():
    """Median ATP rank of each player over TML matches since 2025-06. Output: Series indexed by player name."""
    t = pd.concat([pd.read_csv(f, usecols=["winner_name", "loser_name", "winner_rank", "loser_rank", "tourney_date"])
                   for f in sorted(glob.glob("data/raw/tml/202[56].csv"))])
    r = pd.concat([t[["winner_name", "winner_rank", "tourney_date"]].set_axis(["n", "rk", "d"], axis=1),
                   t[["loser_name", "loser_rank", "tourney_date"]].set_axis(["n", "rk", "d"], axis=1)])
    return r[r.d >= 20250601].groupby("n").rk.median()


def player_matches():
    """One row per (match, player): the player's price 30 minutes before play and whether he won.

    Output columns: event_ticker, date, player, q (his price), y (1 if he won), resid = y - q. The price is known
    live (no look-ahead). Each match gives two rows, one per player, with mirror-image numbers.
    """
    m = load_matches().dropna(subset=["pre_mid30"])
    a = np.where(m.a_won, m.winner_name, m.loser_name)
    b = np.where(m.a_won, m.loser_name, m.winner_name)
    base = m[["event_ticker"]].assign(date=m.start.dt.floor("D"))
    ya = m.a_won.astype(float)
    rows = pd.concat([base.assign(player=a, q=m.pre_mid30, y=ya), base.assign(player=b, q=1 - m.pre_mid30, y=1 - ya)], ignore_index=True)
    rows["resid"] = rows.y - rows.q
    return rows.sort_values(["player", "date", "event_ticker"], kind="mergesort").reset_index(drop=True)


def pooled_buckets(rows):
    """Favorite side only (price >= 50%), by price bucket: matches, average price, win rate, gap in cents with 95% CI."""
    f = rows[rows.q >= 0.5]
    out = []
    for b, d in f.groupby(pd.cut(f.q, [.5, .6, .7, .8, .9, 1.0]), observed=True):
        gap, lo, hi = mean_ci(d, "resid", seed=5)
        out.append({"favorite_price": str(b), "matches": len(d), "avg_price": d.q.mean(), "win_rate": d.y.mean(), "gap_cents": gap, "lo": lo, "hi": hi})
    return pd.DataFrame(out)


def player_table(rows, top, rk):
    """Per top player: matches, average price, win rate and gap (win rate minus price) in cents with 95% CI."""
    out = []
    for p in top:
        r = rows[rows.player == p]
        gap, lo, hi = mean_ci(r, "resid", seed=6)
        out.append({"player": p, "rank": rk[p], "matches": len(r), "avg_price": r.q.mean(), "win_rate": r.y.mean(), "gap_cents": gap, "lo": lo, "hi": hi})
    return pd.DataFrame(out).sort_values(["rank", "player"], kind="mergesort").reset_index(drop=True)


def heterogeneity(rows, top, perms=2000, seed=0):
    """Do players differ in calibration more than chance allows?

    Statistic: sum over players of (mean gap / its standard error)^2 and the spread of player gaps. Null: no player
    effect; each match gets a random sign flip (both players flip together, their gaps are exact opposites).
    Output: dict with the observed statistics and permutation p-values.
    """
    r = rows[rows.player.isin(top)]
    mi, pi = pd.factorize(r.event_ticker)[0], pd.factorize(r.player)[0]
    onehot, n = np.eye(pi.max() + 1)[pi], r.resid.values
    N = onehot.sum(0)

    def stat(flip):
        s = flip * n
        mean = (s @ onehot) / N
        se = np.sqrt(((s - mean[pi]) ** 2) @ onehot) / N
        return np.array([np.nansum((mean / se) ** 2), np.std(mean)])
    obs, rng = stat(np.ones(len(n))), np.random.default_rng(seed)
    null = np.array([stat(rng.choice([-1.0, 1.0], mi.max() + 1)[mi]) for _ in range(perms)])
    return {"players": len(top), "spread_cents": obs[1] * 100, "spread_if_chance_cents": np.median(null[:, 1]) * 100, "p_value": (null[:, 0] >= obs[0]).mean()}


def plot(tab):
    """Write figures/start_price_players.png: per top player, win rate minus average start price with a 95% CI."""
    fig, ax = plt.subplots(figsize=(8, 11))
    y = np.arange(len(tab))[::-1]
    ax.errorbar(tab.gap_cents, y, xerr=[tab.gap_cents - tab.lo, tab.hi - tab.gap_cents], fmt="o", ms=4, lw=1, color=COLORS[0])
    ax.axvline(0, color="#888", lw=1)
    ax.set_yticks(y, [f"{p} ({int(r)}, {m} matches)" for p, r, m in zip(tab.player, tab["rank"], tab.matches)], fontsize=8)
    ax.set_xlabel("win rate minus average start price, cents (right = won more often than the price implied)", fontsize=9)
    ax.set_title("Do the opening odds match how often each player wins? 95% CI", fontsize=10)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(FIG / "start_price_players.png", dpi=130); plt.close(fig)


def run_players():
    """Pooled and per-player calibration of the start price. Writes the two CSVs and two figures; prints the summary."""
    rk, rows = ranks(), player_matches()
    n = rows.groupby("player").size()
    top = sorted(p for p in n.index if n[p] >= MIN_MATCHES and rk.get(p, 999) <= TOP_RANK)
    pool, tab = pooled_buckets(rows), player_table(rows, top, rk)
    pool.to_csv(CLEAN / "start_price_buckets.csv", index=False)
    tab.to_csv(CLEAN / "start_price_players.csv", index=False)
    plot(tab)
    print(pool.round(3).to_string()); print(heterogeneity(rows, top))
    print("players with CI excluding 0:", int(((tab.lo > 0) | (tab.hi < 0)).sum()), "of", len(tab), "| median CI half-width (cents):", round(((tab.hi - tab.lo) / 2).median(), 1))


if __name__ == "__main__":
    run_players()
