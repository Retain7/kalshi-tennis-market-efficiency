"""Buying pressure: does net taker buying predict the winner beyond the price, or the next price move?

Usage: python -m src.flow -> data/clean/flow_5min.csv.gz, hypotheses_movement.csv, and a `pressure` row in hypotheses_winner.csv
Pressure = (contracts bought by takers - contracts sold by takers) / contracts traded, from player A's point of view
(a taker buying B's Yes counts as selling A). Windows are 5 minutes (decisions D19).
"""
import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.kalshi import RAW
from src.ratings import compare

CLEAN = Path("data/clean")
PRE_MIN = 500  # contracts needed in the 30 minutes before the anchor for the winner test
BIN_MIN = 100  # contracts needed in a 5-minute bin to measure pressure for the movement test
LIVE_LO, LIVE_HI = 0.03, 0.97  # skip times when the price is already this extreme (known live)


def read_flow(ticker, sign):
    """One market's trades as (time, signed contracts, contracts), in player A's frame.

    sign = +1 for A's own market, -1 for B's market. A taker buying Yes counts +contracts (before sign), buying No
    counts -contracts. Output: DataFrame with t (UTC, naive), signed, n.
    """
    d = json.loads(gzip.decompress((RAW / "trades" / f"{ticker}.json.gz").read_bytes()))
    n = np.array([float(r["count_fp"]) for r in d])
    side = np.array([1.0 if r["taker_side"] == "yes" else -1.0 for r in d])
    t = pd.to_datetime([r["created_time"] for r in d], format="ISO8601").tz_localize(None)
    return pd.DataFrame({"t": t, "signed": sign * side * n, "n": n})


def build_flow():
    """Write data/clean/flow_5min.csv.gz: per match and 5-minute bin (labelled by its END), signed and total contracts.

    Covers 2 hours before the estimated start to 10 minutes after the end. Columns: event_ticker, t, signed, total.
    """
    m = pd.read_csv(CLEAN / "phase1_matches.csv", parse_dates=["start", "end"])
    parts = []
    for r in m.itertuples():
        x = pd.concat([read_flow(r.ticker_a, 1), read_flow(r.ticker_b, -1)])
        x = x[(x.t > r.start - pd.Timedelta(hours=2)) & (x.t <= r.end + pd.Timedelta(minutes=10))]
        g = x.groupby(x.t.dt.ceil("5min")).agg(signed=("signed", "sum"), total=("n", "sum"))
        parts.append(g.rename_axis("t").reset_index().assign(event_ticker=r.event_ticker))
    out = pd.concat(parts, ignore_index=True)[["event_ticker", "t", "signed", "total"]]
    out.to_csv(CLEAN / "flow_5min.csv.gz", index=False)
    return out


def winner_test(m, flow):
    """Does pressure in the 30 minutes up to the start-price time predict the winner beyond that price?

    The price is the combined mid 30 minutes before the estimated start; pressure uses only trades up to that time
    (5-minute bins ending at or before it). Uses `compare` from ratings.py. Output: result dict for feature "pressure".
    """
    a5 = (m.set_index("event_ticker").start - pd.Timedelta(minutes=30)).dt.floor("5min")
    f = flow.join(a5.rename("anchor"), on="event_ticker")
    f = f[(f.t > f.anchor - pd.Timedelta(minutes=30)) & (f.t <= f.anchor)].groupby("event_ticker")[["signed", "total"]].sum()
    f = f[f.total >= PRE_MIN]
    df = m.set_index("event_ticker")[["start", "pre_mid30", "a_won"]].rename(columns={"pre_mid30": "q", "a_won": "y"}).join((f.signed / f.total).rename("pressure")).reset_index()
    return compare(df, "pressure")


def movement_table(m, flow):
    """One row per (match, 5-minute time t): pressure in (t-5, t], the previous 5-minute price move, and the next 5 and 15 minutes' moves.

    Price = the combined candle mid (forward-filled, last candle at or before the time). Times run from 90 minutes
    before the estimated start; each is labelled pre (t+15 min <= start) or play (t >= start); the ones straddling
    the start are dropped. Skipped when fewer than BIN_MIN contracts traded in the bin or the price is already below
    LIVE_LO or above LIVE_HI. Moves are in cents. Columns: event_ticker, t, phase, imb, vol (contracts in the bin), p0 (mid at t), past5, fwd5, fwd15, start.
    """
    q = pd.read_csv(CLEAN / "match_series.csv.gz", parse_dates=["t"], usecols=["event_ticker", "t", "mid"])
    mid = {k: g.set_index("t").mid for k, g in q.groupby("event_ticker", sort=True)}
    rows = []
    for r in m.itertuples():
        s = mid.get(r.event_ticker)
        if s is None:
            continue
        s = s[~s.index.duplicated(keep="last")]
        grid = pd.date_range((r.start - pd.Timedelta(minutes=90)).ceil("5min"), r.end.floor("5min"), freq="5min")
        at = lambda off: s.reindex(s.index.union(grid + pd.Timedelta(minutes=off))).ffill().reindex(grid + pd.Timedelta(minutes=off)).values
        p0, pm5, p5, p15 = at(0), at(-5), at(5), at(15)
        f = flow[flow.event_ticker == r.event_ticker].set_index("t").reindex(grid)
        phase = np.where(grid + pd.Timedelta(minutes=15) <= r.start, "pre", np.where(grid >= r.start, "play", ""))
        keep = (phase != "") & (f.total.fillna(0).values >= BIN_MIN) & (p0 > LIVE_LO) & (p0 < LIVE_HI)
        rows.append(pd.DataFrame({"event_ticker": r.event_ticker, "t": grid, "phase": phase, "imb": (f.signed / f.total).values, "vol": f.total.values, "p0": p0, "past5": (p0 - pm5) * 100,
                                  "fwd5": (p5 - p0) * 100, "fwd15": (p15 - p0) * 100, "start": r.start})[keep])
    return pd.concat(rows, ignore_index=True).dropna()


def ols_boot(d, y, boot=500, seed=0):
    """Regress move `y` (cents) on pressure and the previous 5-minute move; resample whole matches for the intervals.

    Output: dict with n, matches, the pressure coefficient in cents per 1 standard deviation of pressure with 95% CI,
    and the previous-move coefficient. (Controlling for the previous move keeps this from just re-finding momentum.)
    """
    sd = d.imb.std()
    X = np.c_[np.ones(len(d)), d.imb.values / sd, d.past5.values]
    codes = pd.factorize(d.event_ticker)[0]
    k = codes.max() + 1
    xtx = np.zeros((k, 3, 3)); xty = np.zeros((k, 3))
    np.add.at(xtx, codes, X[:, :, None] * X[:, None, :]); np.add.at(xty, codes, X * d[y].values[:, None])
    solve = lambda w: np.linalg.solve((xtx * w[:, None, None]).sum(0), (xty * w[:, None]).sum(0))
    b = solve(np.ones(k))
    rng = np.random.default_rng(seed)
    bs = np.array([solve(np.bincount(rng.integers(0, k, k), minlength=k).astype(float)) for _ in range(boot)])
    return {"n": len(d), "matches": k, "pressure_cents_per_sd": b[1], "lo": np.quantile(bs[:, 1], .025), "hi": np.quantile(bs[:, 1], .975), "past_move_coef": b[2]}


def run_flow():
    """Build the flow table (once), run the winner test and the movement regressions, write the CSVs and print them."""
    m = pd.read_csv(CLEAN / "phase1_matches.csv", parse_dates=["start", "end"]).dropna(subset=["pre_mid30"])
    flow = pd.read_csv(CLEAN / "flow_5min.csv.gz", parse_dates=["t"]) if (CLEAN / "flow_5min.csv.gz").exists() else build_flow()
    w = winner_test(m, flow)
    prev = pd.read_csv(CLEAN / "hypotheses_winner.csv")
    pd.concat([prev[prev.feature != "pressure"], pd.DataFrame([w])], ignore_index=True).to_csv(CLEAN / "hypotheses_winner.csv", index=False)
    print(pd.DataFrame([w]).round(3).to_string())
    mv = movement_table(m, flow)
    cut = mv.start.median()
    res = []
    for phase in ("pre", "play"):
        for y in ("fwd5", "fwd15"):
            for name, d in (("all dates", mv), ("first half", mv[mv.start < cut]), ("second half", mv[mv.start >= cut])):
                x = d[d.phase == phase]
                res.append({"phase": phase, "horizon": y, "dates": name, "sd_pressure": x.imb.std(), **ols_boot(x, y)})
    res = pd.DataFrame(res)
    res.to_csv(CLEAN / "hypotheses_movement.csv", index=False)
    print(res.round(3).to_string())


if __name__ == "__main__":
    run_flow()
