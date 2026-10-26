"""Find big price moves ("jumps") in the trade tape and read the price a fixed time afterwards.

Usage: python -m src.events  -> writes data/clean/tape_10s.csv.gz (once) and data/clean/jump_events.csv.gz
Events are defined by the price alone (no tennis label): see decisions D18 and D21.
"""
import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.kalshi import RAW

CLEAN = Path("data/clean")
STEP = 10  # seconds per grid cell of the cleaned price series
SIZES = (5, 8, 10, 15)  # jump sizes in cents (the sweep)
WINDOWS = (1, 2, 3, 5, 8)  # minutes over which the move must happen; 5 and 8 are about one game (D23)
DELAYS = (30, 60, 120, 180)  # seconds after the jump is first detected at which the price is read
SMOOTH = 6  # cells (= 60 s): trailing median applied before detection, because 24% of big 10-second tape moves revert at once (D21)
LIVE_LO, LIVE_HI = 0.02, 0.98  # ignore jumps that start or end with the A-side price already this extreme (match effectively decided; known live)
REVERSAL_MIN = 12  # a jump against the previous jump within this many minutes is flagged a reversal


def read_trades(ticker):
    """Load one market's saved trade tape.

    Output: DataFrame with columns t (UTC, naive), yes (yes price, dollars), n (contracts), sorted by
    (t, trade id) so ties keep a fixed order.
    """
    d = json.loads(gzip.decompress((RAW / "trades" / f"{ticker}.json.gz").read_bytes()))
    x = pd.DataFrame({"t": pd.to_datetime([r["created_time"] for r in d], format="ISO8601").tz_localize(None),
                      "yes": [float(r["yes_price_dollars"]) for r in d], "n": [float(r["count_fp"]) for r in d],
                      "id": [r["trade_id"] for r in d]})
    return x.sort_values(["t", "id"], kind="mergesort").drop(columns="id")


def cell_median(t, p, lo, hi):
    """Median price per 10-second cell, labelled by the cell's END time, on a regular grid from lo to hi.

    Inputs: trade times t and prices p (Series), grid limits. A trade at 12:00:07 belongs to the cell
    labelled 12:00:10, so the value at label T only uses trades at or before T (labelling cells by their
    start would leak up to 10 seconds of future trades into the price "at T"). Quiet cells carry the last
    price forward; cells before the first trade are dropped.
    """
    g = p.groupby(t.dt.ceil(f"{STEP}s")).median()
    return g.reindex(pd.date_range(lo.ceil(f"{STEP}s"), hi.floor(f"{STEP}s"), freq=f"{STEP}s")).ffill().dropna()


def a_price_series(ticker_a, ticker_b, start, end):
    """Combine both markets' trades into one price series for player A on a 10-second grid.

    Inputs: the two tickers and the play window [start, end]. A trade in B's market at yes price y is a
    trade at 1-y for A. Output: Series indexed by grid time from 10 minutes before start to 10 minutes
    after end: the median A-side trade price in each 10-second cell, carried forward through quiet
    cells (the median damps the one-cent bid/ask bounce). Empty before the first trade.
    """
    a, b = read_trades(ticker_a), read_trades(ticker_b)
    t = pd.concat([a.assign(p=a.yes), b.assign(p=1 - b.yes)]).sort_values("t", kind="mergesort")
    lo, hi = start - pd.Timedelta(minutes=10), end + pd.Timedelta(minutes=10)
    t = t[(t.t >= lo) & (t.t <= hi)]
    return cell_median(t.t, t.p, lo, hi)


def find_jumps(p, size, window, end=None):
    """Detect jumps in a price series and read the price at each delay afterwards.

    Inputs: p = Series on a 10-second grid (A-side probability); size = smallest move in cents; window =
    minutes the move must take; end = last time at which an event may start so the longest delay is still
    inside play (None = no limit). The move at time t is p[t] - p[t - window]. Times where its size is at
    least `size` form a cluster with the nearby ones (gaps up to one window, same direction).
    The event time is the FIRST time of the cluster, the first moment a live observer could have known
    (using the cluster's peak would use future prices, which is look-ahead); `pre` is the price one window
    before that time; `peak_size` is the cluster's largest move, for description only and never used to
    choose events or prices.
    Output: DataFrame, one row per jump: t (detection time), up (True if A gained), peak_size (cents), pre,
    p0 (price at detection) and p<delay> for each delay, all as A-side probabilities.
    """
    lag = window * 60 // STEP
    d = (p - p.shift(lag)).values
    hit = np.flatnonzero(np.abs(np.nan_to_num(d)) >= size / 100)
    cols = ["t", "up", "peak_size", "pre", "p0"] + [f"p{k}" for k in DELAYS]
    if len(hit) == 0:
        return pd.DataFrame(columns=cols)
    cut = np.flatnonzero((np.diff(hit) > lag) | (np.diff(np.sign(d[hit])) != 0)) + 1
    rows = []
    for c in np.split(hit, cut):
        i = c[0]
        t = p.index[i]
        if end is not None and t > end:
            continue
        at = lambda secs: p.iloc[min(i + secs // STEP, len(p) - 1)]
        rows.append([t, d[i] > 0, np.abs(d[c]).max() * 100, p.iloc[i - lag], p.iloc[i]] + [at(k) for k in DELAYS])
    return pd.DataFrame(rows, columns=cols)


def build_tape_table(matches):
    """Write data/clean/tape_10s.csv.gz: the cleaned A-side price series for every Phase 1 match.

    Input: phase1 matches table with ticker_a, ticker_b, start, end. Output columns: event_ticker, t, p.
    """
    parts = [a_price_series(r.ticker_a, r.ticker_b, r.start, r.end).rename("p").rename_axis("t").reset_index().assign(event_ticker=r.event_ticker)
             for r in matches.itertuples()]
    out = pd.concat(parts, ignore_index=True)[["event_ticker", "t", "p"]]
    out.to_csv(CLEAN / "tape_10s.csv.gz", index=False)
    return out


def build_jump_events(smooth=SMOOTH, sizes=SIZES, windows=WINDOWS, write=True, start_shift_min=0, drop_near_end=False):
    """Detect jumps for every Phase 1 match at every (size, window); by default write data/clean/jump_events.csv.gz.

    smooth = cells of trailing median applied to the 10-second series first (1 = none; trailing means only
    past prices are used, so there is no look-ahead). sizes / windows / write let the analysis rerun a
    single setting as a sensitivity check without overwriting the file. start_shift_min moves the earliest allowed
    event time relative to the estimated play start (the start estimate uses information only known after the
    match; shifting it shows whether that matters). drop_near_end=True reproduces the old rule of dropping jumps
    detected within 3 minutes of the match end: that rule uses the (future) end of the match, so it is off by
    default and only used as a sensitivity check.

    Output columns: event_ticker, size_cut, window, t, mins_in (minutes since the estimated play start), near_end (True
    if the jump was detected within 3 minutes of the match end: known only afterwards, so used for checks only), up, peak_size, kind ("move" or "reversal"), pre_q, q0, q30..q180 and y. Prices are oriented
    to the player who GAINED (q = p if A gained else 1-p) and y = 1 if that player won the match, so a
    calibrated market has E[y] = q. Only jumps that start at least 3 minutes before play ends are kept
    (so every delay is read inside play) and not before play starts.
    """
    m = pd.read_csv(CLEAN / "phase1_matches.csv", parse_dates=["start", "end"])
    if not (CLEAN / "tape_10s.csv.gz").exists():
        build_tape_table(m)
    tape = pd.read_csv(CLEAN / "tape_10s.csv.gz", parse_dates=["t"])
    series = {k: g.set_index("t").p for k, g in tape.groupby("event_ticker", sort=True)}
    out = []
    for r in m.itertuples():
        p = series.get(r.event_ticker)
        if p is None or len(p) < 100:
            continue
        p = p.rolling(smooth).median().dropna() if smooth > 1 else p
        for size in sizes:
            for w in windows:
                j = find_jumps(p, size, w)
                j = j[(j.t >= r.start + pd.Timedelta(minutes=start_shift_min)) & j.pre.between(LIVE_LO, LIVE_HI) & j.p0.between(LIVE_LO, LIVE_HI)]
                j = j.assign(near_end=j.t > r.end - pd.Timedelta(seconds=max(DELAYS)))
                if drop_near_end:
                    j = j[~j.near_end]
                if j.empty:
                    continue
                flip = lambda col: np.where(j.up, j[col], 1 - j[col])
                j = j.assign(event_ticker=r.event_ticker, size_cut=size, window=w, mins_in=(j.t - r.start).dt.total_seconds() / 60, pre_q=flip("pre"), q0=flip("p0"),
                             y=np.where(j.up, float(r.a_won), 1 - float(r.a_won)),
                             **{f"q{k}": flip(f"p{k}") for k in DELAYS})
                gap = (j.t.diff().dt.total_seconds() / 60 <= REVERSAL_MIN) & (j.up != j.up.shift())
                out.append(j.assign(kind=np.where(gap, "reversal", "move")))
    cols = ["event_ticker", "size_cut", "window", "t", "mins_in", "near_end", "up", "peak_size", "kind", "pre_q", "q0"] + [f"q{k}" for k in DELAYS] + ["y"]
    res = pd.concat(out, ignore_index=True)[cols]
    if write:
        res.to_csv(CLEAN / "jump_events.csv.gz", index=False)
    return res


if __name__ == "__main__":
    ev = build_jump_events()
    print(ev.groupby(["size_cut", "window"]).agg(events=("y", "size"), matches=("event_ticker", "nunique")))
