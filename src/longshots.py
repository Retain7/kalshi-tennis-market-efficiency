"""Longshot bias: do very cheap contracts win less often than their price says, and do very dear ones win more?

Usage: python -m src.longshots -> data/clean/longshots.csv (printed too)
Samples: every 5 minutes during play (start to estimated end), both players of every match, plus the start price
(30 minutes before play). For each price bucket: win rate minus mid price, and the net result of buying that player
at the real ask, holding to settlement, paying the taker fee. Intervals resample whole matches.
"""
from pathlib import Path

import numpy as np
import pandas as pd

from src.analysis import boot_means, fee, interval

CLEAN = Path("data/clean")
BINS = [0, .02, .04, .06, .08, .12, .2, .8, .88, .92, .94, .96, .98, 1]
FEE = np.vectorize(lambda p: fee(100, p) / 100)


def samples(m):
    """One row per (match, time, player): event_ticker, when ('start' or 'play'), q (his mid), ask (his ask), y (1 if he won).

    Play times are a 5-minute grid from the estimated start to the estimated end, using the last candle at or before
    each time. Rows without a two-sided quote are dropped. Each match gives mirror rows for both players.
    """
    s = pd.read_csv(CLEAN / "match_series.csv.gz", parse_dates=["t"], usecols=["event_ticker", "t", "mid", "ask_a", "ask_b"])
    series = {k: g.drop_duplicates("t", keep="last").set_index("t") for k, g in s.groupby("event_ticker", sort=True)}
    out = []
    for r in m.itertuples():
        if r.event_ticker not in series:
            continue
        g = series[r.event_ticker]
        grid = pd.date_range(r.start.ceil("5min"), r.end, freq="5min")
        x = g.reindex(g.index.union(grid)).ffill().reindex(grid)
        x = x.assign(when="play")
        out.append(x.assign(event_ticker=r.event_ticker, a_won=float(r.a_won)))
    p = pd.concat(out).dropna(subset=["mid", "ask_a", "ask_b"])
    a = pd.DataFrame({"event_ticker": p.event_ticker.values, "when": p.when.values, "q": p.mid.values, "ask": p.ask_a.values, "y": p.a_won.values})
    b = pd.DataFrame({"event_ticker": p.event_ticker.values, "when": p.when.values, "q": 1 - p.mid.values, "ask": p.ask_b.values, "y": 1 - p.a_won.values})
    return pd.concat([a, b], ignore_index=True)


def start_rows(m):
    """Mirror rows for the start price (pre_mid30); the ask is approximated by mid + half the match's median spread."""
    m = m.dropna(subset=["pre_mid30"])
    h = m.med_spread.values / 200
    a = pd.DataFrame({"event_ticker": m.event_ticker.values, "when": "start", "q": m.pre_mid30.values, "ask": m.pre_mid30.values + h, "y": m.a_won.astype(float).values})
    b = pd.DataFrame({"event_ticker": m.event_ticker.values, "when": "start", "q": 1 - m.pre_mid30.values, "ask": 1 - m.pre_mid30.values + h, "y": 1 - m.a_won.astype(float).values})
    return pd.concat([a, b], ignore_index=True)


def table(r, when):
    """Per price bucket: rows, matches, average price, win rate, gap (win rate - mid) and net (buy at ask, hold, taker fee), all in cents with 95% CI."""
    r = r[(r.when == when) & r.ask.notna()].copy()
    r["gap"] = r.y - r.q
    r["net"] = r.y - r.ask - FEE(r.ask.clip(0, 1))
    r["bucket"] = pd.cut(r.q, BINS, include_lowest=True)
    out = []
    for b, d in r.groupby("bucket", observed=True):
        row = {"when": when, "bucket": str(b), "rows": len(d), "matches": d.event_ticker.nunique(), "avg_price_c": d.q.mean() * 100, "win_rate_c": d.y.mean() * 100}
        for col in ("gap", "net"):
            pt, dr = boot_means(d, {"m": np.ones(len(d), bool)}, seed=3, col=col)
            t = interval(pt, dr).iloc[0]
            row.update({f"{col}_c": t["mean"], f"{col}_lo": t.lo, f"{col}_hi": t.hi})
        out.append(row)
    return pd.DataFrame(out)


if __name__ == "__main__":
    m = pd.read_csv(CLEAN / "phase1_matches.csv", parse_dates=["start", "end"])
    r = pd.concat([samples(m), start_rows(m)], ignore_index=True)
    t = pd.concat([table(r, "start"), table(r, "play")], ignore_index=True)
    t.to_csv(CLEAN / "longshots.csv", index=False)
    print(t.round(2).to_string())
