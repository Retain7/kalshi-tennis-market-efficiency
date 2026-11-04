"""Shared measurement code: the fee formula, the combined price series and play windows, the Phase 0 audit,
the Phase 1 calibration statistics, and the bootstrap helpers every other analysis module reuses.

Usage: python -m src.analysis [audit|phase1]   (default audit)
audit  -> builds data/clean/{candles.csv.gz, match_series.csv.gz,
match_windows.csv, phase1_matches.csv} (skipping ones that exist), prints the Phase 0 audit
numbers and writes figures/phase0_*.png
phase1 -> calibration after price jumps (sweep, buckets, splits, bootstrap CIs), the pre-match Markov comparison,
writes data/clean/{calibration_*.csv, pre_match_model.csv} and figures/phase1_*.png
"""
import gzip
import json
import math
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.events import DELAYS, WINDOWS, build_jump_events
from src.kalshi import RAW, load_markets
from src.markov import final_set_rule, match_win, serve_probs_from_price, serve_probs_from_stats
from src.matches import load_results, norm

CLEAN, FIG = Path("data/clean"), Path("figures")
EXTREME = 0.99  # match is "over" once the combined price is >= 0.99 or <= 0.01 and stays there (decisions D8)
LOOKBACK = 10  # minutes in the rolling windows used to detect a start when TML has no match length
PEAK_FRAC = 0.1  # detected start = first sustained time rolling volume AND price movement reach this share of their in-match peak
PRIMARY = dict(size_cut=8, window=2, delay=60)  # chosen BEFORE looking at any calibration result (decisions D12)
COLORS = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4']  # one per window, in the validated palette order
BOOT = 300  # bootstrap resamples of whole matches for confidence intervals
DRAWS_KEPT = {"main"}  # TML draw types in the Phase 1 dataset; qualifying dropped for thin player history (decisions D9)


def fee(contracts, price, maker=False, multiplier=1.0, round_to=0.01):
    """Kalshi trading fee in dollars for one fill.

    Inputs: number of contracts, price in dollars (0-1), whether the order was a resting
    (maker) order, the series fee multiplier (1.0 for ATP match markets), and the rounding unit.
    Output: fee = ceil(multiplier x coeff x contracts x P x (1-P)) rounded UP to `round_to`.
    coeff is 0.07 for takers and 0.0175 for makers (user-supplied formula, decisions D7): the
    ATP maximum per contract at P=0.50 is 1.75 cents taker and 0.44 cents maker.
    Assumes the order fills at a single price. Kalshi's API docs describe sub-cent rounding
    with rebates across the fills of one order; this function ignores that and charges whole cents.
    """
    raw = multiplier * (0.0175 if maker else 0.07) * contracts * price * (1 - price)
    return math.ceil(round(raw / round_to, 9)) * round_to  # round() first so 1.75 is not read as 1.7500000001


def fee_per_contract(price, maker=False):
    """Fee in dollars per contract for a large order (fee() on 100 contracts, so the one-cent rounding is spread out).

    Input: a price or an array/Series of prices (0-1, no NaN). Output: the same shape, in dollars. Used wherever a
    trade's size is not the point (backtests report cents per contract); a single small fill should use fee() itself.
    """
    one = lambda p: fee(100, p, maker=maker) / 100
    return one(price) if np.isscalar(price) else np.vectorize(one, otypes=[float])(price)


def load_matches():
    """The Phase 1 matches table (data/clean/phase1_matches.csv) with `start` and `end` parsed as times. One row per match."""
    return pd.read_csv(CLEAN / "phase1_matches.csv", parse_dates=["start", "end"])


def minute_mid():
    """Per match, the combined bid, ask and mid on the candle minutes (forward-filled by the builder). Output: dict event_ticker -> DataFrame indexed by time."""
    q = pd.read_csv(CLEAN / "match_series.csv.gz", parse_dates=["t"], usecols=["event_ticker", "t", "bid", "ask", "mid"])
    return {k: g.drop_duplicates("t", keep="last").set_index("t")[["bid", "ask", "mid"]] for k, g in q.groupby("event_ticker", sort=True)}


def read_candles(ticker):
    """Load one market's saved 1-minute candles as a tidy table.

    Input: market ticker. Output: DataFrame indexed by candle end time (UTC) with columns
    bid, ask (closing yes bid/ask), price (last trade price in the minute, NaN if none) and
    volume (contracts traded). Handles both Kalshi schemas: the historical endpoint names
    fields `close`/`volume`, the live one `close_dollars`/`volume_fp`.
    """
    f = lambda d, k: d.get(k, d.get(k + "_dollars"))
    rows = [(pd.to_datetime(c["end_period_ts"], unit="s"), f(c["yes_bid"], "close"),
             f(c["yes_ask"], "close"), f(c["price"], "close"), c.get("volume_fp", c.get("volume")))
            for c in json.loads(gzip.decompress((RAW / "candles" / f"{ticker}.json.gz").read_bytes()))]
    d = pd.DataFrame(rows, columns=["t", "bid", "ask", "price", "volume"]).set_index("t")
    # Chunked downloads can repeat the candle that sits exactly on a chunk boundary.
    return d[~d.index.duplicated()].astype(float).sort_index(kind="mergesort")


def build_candle_table():
    """Combine every raw candle file into one table, data/clean/candles.csv.gz.

    Output: columns ticker, t (UTC candle end), bid, ask (closing yes bid/ask, dollars),
    price (last trade price in the minute, blank if none), volume (contracts). Sorted by
    (ticker, t). Later phases should read this instead of the ~10,000 raw files. Only markets of the
    series in scope (kalshi.SERIES) are read: the candle folder also holds other series that are not part of this table.
    """
    tickers = sorted(m["ticker"] for m in load_markets())
    parts = [read_candles(t).reset_index().assign(ticker=t) for t in tickers if (RAW / "candles" / f"{t}.json.gz").exists()]
    d = pd.concat(parts, ignore_index=True)[["ticker", "t", "bid", "ask", "price", "volume"]]
    d.sort_values(["ticker", "t"], kind="mergesort").to_csv(CLEAN / "candles.csv.gz", index=False)
    return d


def combine_event(a, b):
    """Merge the two players' markets of one match into one price series.

    Inputs: candle tables (index t; bid, ask, volume) for player A's and player B's "Will win"
    markets. Output: DataFrame on the union of candle minutes with both markets' quotes
    carried forward (bid_a, ask_a, bid_b, ask_b), `volume` (both markets added), and the
    combined A-side book: a bid on B at b is an offer of A at 1-b, so
    bid = max(bid_a, 1-ask_b) and ask = min(ask_a, 1-bid_b); mid = (bid+ask)/2, carried forward
    when neither side quotes (bid 0 and ask 1). Both markets' own quotes are kept because the gap
    between them (ask_a + ask_b - 1) is the cost of trading either side.
    Assumes a candle's closing bid/ask is still the live quote until the next candle.
    """
    idx = a.index.union(b.index)
    out = pd.DataFrame({"bid_a": a.bid.reindex(idx), "ask_a": a.ask.reindex(idx),
                        "bid_b": b.bid.reindex(idx), "ask_b": b.ask.reindex(idx)}).ffill()
    out["volume"] = a.volume.reindex(idx).fillna(0) + b.volume.reindex(idx).fillna(0)
    out["bid"] = np.maximum(out.bid_a, 1 - out.ask_b)
    out["ask"] = np.minimum(out.ask_a, 1 - out.bid_b)
    out["mid"] = ((out.bid + out.ask) / 2).where((out.bid > 0) | (out.ask < 1)).ffill()
    return out


def find_window(s, minutes):
    """Find when play starts and ends in one match's combined series.

    Inputs: combined series from combine_event, and the match length in minutes from TML (NaN if
    missing). Output: dict with `end`, `start`, `start_method` ("minutes" or "detected"),
    `detected_start` (always computed, for checking) and `final_mid`.
    End = first minute after the last time the mid was NOT in the extreme zone on the winning
    side (>= EXTREME, or <= 1-EXTREME, and staying there). Start = end - minutes; if minutes is
    missing, the first minute where the 10-minute volume and 10-minute mean absolute price move
    both reach PEAK_FRAC of their own peak before the end, and stay there for at least 5 of the
    next 10 minutes (tuned on 300 matches with a known length: median error 1 minute, decisions D8).
    Returns NaT for anything that cannot be found.
    """
    g = s.mid.resample("1min").last().ffill()
    final = g.iloc[-1]
    extreme = (g >= EXTREME) if final >= 0.5 else (g <= 1 - EXTREME)
    inside = g.index[~extreme]
    end = inside[-1] + pd.Timedelta(minutes=1) if len(inside) and inside[-1] != g.index[-1] else pd.NaT
    det = pd.NaT
    if pd.notna(end):
        v = s.volume.resample("1min").sum().reindex(g.index, fill_value=0)[:end].rolling(LOOKBACK).sum()
        mv = g.diff().abs()[:end].rolling(LOOKBACK).mean()
        hot = (v >= PEAK_FRAC * v.max()) & (mv >= PEAK_FRAC * mv.max())
        hot &= hot[::-1].rolling(10, min_periods=1).sum()[::-1] >= 5
        if hot.any():
            det = hot.idxmax() - pd.Timedelta(minutes=LOOKBACK)  # the rolling window ends at the first hot minute
    has = pd.notna(minutes) and pd.notna(end)
    return dict(end=end, start=end - pd.Timedelta(minutes=minutes) if has else det,
                start_method="minutes" if has else "detected", detected_start=det, final_mid=final)


def build_series_and_windows():
    """Build the combined series and match windows for every event with candles on both markets.

    Output files: data/clean/match_series.csv.gz (event_ticker plus combine_event's columns),
    data/clean/match_windows.csv (one row per event: start, end, how the start was found,
    pre-match mid, window volume/spread/gap/coverage). Returns the windows table.
    """
    ev = pd.read_csv(CLEAN / "events.csv").sort_values("event_ticker", kind="mergesort")
    c = pd.read_csv(CLEAN / "candles.csv.gz", parse_dates=["t"]).set_index("t")
    by = {k: g for k, g in c.groupby("ticker", sort=True)}
    series, rows = [], []
    for e in ev.itertuples():
        if e.ticker_a not in by or e.ticker_b not in by:
            continue
        s = combine_event(by[e.ticker_a], by[e.ticker_b])
        w = find_window(s, e.minutes)
        r = dict(event_ticker=e.event_ticker, **w)
        if pd.notna(w["start"]) and pd.notna(w["end"]) and w["start"] < w["end"]:
            win, pre = s[(s.index > w["start"]) & (s.index <= w["end"])], s[s.index <= w["start"]]
            two = win[(win.bid_a > 0) & (win.ask_a < 1) & (win.bid_b > 0) & (win.ask_b < 1)]
            # pre_mid30: the price 30 minutes before the estimated start. The start estimate can be a few
            # minutes late (and uses information only known after the match), so the price right at "start"
            # may already include early play; 30 minutes earlier is safely pre-match.
            pre30 = s[s.index <= w["start"] - pd.Timedelta(minutes=30)]
            r.update(pre_mid=pre.mid.iloc[-1] if len(pre) else np.nan, pre_mid30=pre30.mid.iloc[-1] if len(pre30) else np.nan, win_volume=win.volume.sum(),
                     coverage=len(win) / max((w["end"] - w["start"]) / pd.Timedelta(minutes=1), 1),
                     two_sided=len(two) / max(len(win), 1),
                     med_spread=((two.ask - two.bid).median() * 100) if len(two) else np.nan,
                     med_gap=((two.ask_a + two.ask_b - 1).median() * 100) if len(two) else np.nan)
        rows.append(r)
        series.append(s.reset_index().assign(event_ticker=e.event_ticker))
    pd.concat(series, ignore_index=True)[["event_ticker", "t", "bid_a", "ask_a", "bid_b", "ask_b", "bid", "ask", "mid",
                                          "volume"]].to_csv(CLEAN / "match_series.csv.gz", index=False)
    w = pd.DataFrame(rows)
    w.to_csv(CLEAN / "match_windows.csv", index=False)
    return w


def build_phase1_dataset():
    """Write data/clean/phase1_matches.csv: the matches Phase 1 may use.

    A match is kept if it matched a TML result, settled 0/1 (not fair price), was not a
    retirement or walkover (labelled from the TML score), had Kalshi's winner agree with TML's,
    has a valid start/end window, and comes from a draw type in DRAWS_KEPT. Output columns are the
    event row, its window and the A-side outcome (`a_won`). Also adds `exclusion` to the full table
    data/clean/phase1_exclusions.csv so every drop is traceable.
    """
    ev = pd.read_csv(CLEAN / "events.csv").merge(pd.read_csv(CLEAN / "match_windows.csv", parse_dates=["start", "end", "detected_start"]),
                                                  on="event_ticker", how="left")
    reasons = [("no_tml_match", ~ev.matched), ("fair_price_settle", ev.fair_price_settle), ("retirement", ev.retirement),
               ("walkover", ev.walkover), ("winner_mismatch", ev.winner_mismatch),
               ("no_window", ev.end.isna() | ev.start.isna() | (ev.start >= ev.end)),
               ("draw_excluded", ~ev.draw.isin(DRAWS_KEPT))]
    ev["exclusion"] = ""
    for name, mask in reversed(reasons):  # earliest reason in the list wins
        ev.loc[mask, "exclusion"] = name
    ev[["event_ticker", "exclusion"]].to_csv(CLEAN / "phase1_exclusions.csv", index=False)
    keep = ev[ev.exclusion == ""].drop(columns="exclusion")
    keep.to_csv(CLEAN / "phase1_matches.csv", index=False)
    return ev


def plot_windows(n=20, seed=0):
    """Save figures/phase0_windows.png: price and volume with the detected window for n random matches.

    Each panel: combined mid price (line) over time with play start (green) and end (red) lines,
    the volume-detected start as a dashed orange line when TML gave the match length (so the two
    start estimates can be compared), and per-minute volume below. Matches drawn at random (seed)
    from those with a valid window.
    """
    w = pd.read_csv(CLEAN / "match_windows.csv", parse_dates=["start", "end", "detected_start"]).dropna(subset=["start", "end"])
    pick = w.sample(n, random_state=seed).sort_values("event_ticker", kind="mergesort")
    s = pd.read_csv(CLEAN / "match_series.csv.gz", parse_dates=["t"])
    s = s[s.event_ticker.isin(pick.event_ticker)].set_index("t")
    fig = plt.figure(figsize=(18, 17))
    grid = fig.add_gridspec(8, 5, height_ratios=[3, 1] * 4, hspace=1.0, wspace=0.25)
    for i, r in enumerate(pick.itertuples()):
        d = s[s.event_ticker == r.event_ticker]
        d = d[(d.index >= r.start - pd.Timedelta(hours=3)) & (d.index <= r.end + pd.Timedelta(hours=1))]
        top, bot = fig.add_subplot(grid[2 * (i // 5), i % 5]), fig.add_subplot(grid[2 * (i // 5) + 1, i % 5])
        top.plot(d.index, d.mid, color="#2a78d6", lw=1.4)
        bot.bar(d.index, d.volume, width=1 / 1440, color="#c8c7c0")
        for ax in (top, bot):
            ax.axvline(r.start, color="#008300", lw=1.2)
            ax.axvline(r.end, color="#e34948", lw=1.2)
            if r.start_method == "minutes" and pd.notna(r.detected_start):
                ax.axvline(r.detected_start, color="#eb6834", lw=1.2, ls="--")
            ax.spines[["top", "right"]].set_visible(False)
        top.set(ylim=(0, 1), xticklabels=[], title=f"{r.event_ticker[11:]}  ({r.start_method})", ylabel="price")
        top.title.set_fontsize(9)
        bot.tick_params(axis="x", labelsize=7, rotation=30)
        bot.set_ylabel("vol", fontsize=8)
    fig.suptitle("Combined price (blue) and volume per minute; green = play start, red = play end, "
                 "dashed orange = start found from volume/price activity (only shown when TML gave the match length)", fontsize=11)
    fig.savefig(FIG / "phase0_windows.png", dpi=110, bbox_inches="tight")


def audit():
    """Print the Phase 0 audit numbers and save the charts (builds the clean tables if missing).

    Reports market/match counts, date range, TML match rate (overall and by month), retirement /
    walkover / fair-price / winner-mismatch counts, how matches drop out of the Phase 1 dataset,
    window-detection quality, and volume, spread and gap per match measured inside the detected
    play window (main draw vs qualifying shown separately).
    """
    CLEAN.mkdir(exist_ok=True)
    if not (CLEAN / "candles.csv.gz").exists():
        build_candle_table()
    if not (CLEAN / "match_windows.csv").exists():
        build_series_and_windows()
    ev = build_phase1_dataset()
    ev["month"] = ev.date.str[:7]
    print(f"events={len(ev)} markets={ev.n_markets.sum()} dates={ev.date.min()}..{ev.date.max()}; events with n_markets != 2: {(ev.n_markets != 2).sum()}")
    nf = ev[~ev.fair_price_settle]
    print(f"TML match rate overall {ev.matched.mean():.3f}; excluding never-started matches {nf.matched.mean():.3f}; unmatched and played: {(~nf.matched).sum()}")
    print("match rate by month:", ev.groupby("month").matched.mean().round(3).to_dict())
    print("by draw:", ev[ev.matched].draw.value_counts().to_dict(), "| tourney_level:", ev[ev.matched].tourney_level.value_counts().to_dict())
    print(f"fair-price settled {ev.fair_price_settle.sum()}; retirements {ev.retirement.sum()} (Kalshi paid quitter No: "
          f"{(ev.retirement & ~ev.fair_price_settle).sum()}); walkovers {ev.walkover.sum()}; winner mismatches {ev.winner_mismatch.sum()}")
    print("phase 1 exclusions:", ev.exclusion.replace("", "KEPT").value_counts().to_dict())
    p1 = ev[ev.exclusion == ""]
    print("kept by draw:", p1.draw.value_counts().to_dict(), "| best_of:", p1.best_of.value_counts().to_dict(), "| surface:", p1.surface.value_counts().to_dict())
    print(f"minutes missing among kept: main {p1[p1.draw == 'main'].minutes.isna().mean():.3f}, quali {p1[p1.draw == 'quali'].minutes.isna().mean():.3f}")
    chk = p1[(p1.start_method == "minutes") & p1.detected_start.notna()]
    d = (pd.to_datetime(chk.detected_start) - pd.to_datetime(chk.start)).dt.total_seconds() / 60
    print(f"detected start minus TML-based start (minutes), n={len(d)}: quantiles 10/25/50/75/90 = {d.quantile([.1, .25, .5, .75, .9]).round(1).tolist()}")
    print("candle coverage in window median:", p1.coverage.median().round(3), "| two-sided book share median:", p1.two_sided.median().round(3))
    for draw, g in ev[ev.matched & ev.win_volume.notna()].groupby("draw"):
        print(f"[{draw}] n={len(g)} window volume quantiles 10/25/50/75/90 = {g.win_volume.quantile([.1, .25, .5, .75, .9]).round(0).tolist()}; "
              f"spread cents 25/50/75/90 = {g.med_spread.quantile([.25, .5, .75, .9]).round(1).tolist()}; gap cents 25/50/75/90 = {g.med_gap.quantile([.25, .5, .75, .9]).round(1).tolist()}")
    fig, ax = plt.subplots(1, 3, figsize=(14, 3.5))
    for a, col, title in zip(ax, ["win_volume", "med_spread", "med_gap"],
                             ["Contracts traded in play window (log scale)", "Median spread of combined book (cents, top 1% not shown)",
                              "Median gap: ask A + ask B - 1 (cents, top 1% not shown)"]):
        x = p1[col].dropna()
        if col == "win_volume":  # volume spans 3+ orders of magnitude, so use log-spaced bins on a log axis
            a.hist(x[x > 0], bins=np.logspace(np.log10(x[x > 0].min()), np.log10(x.max()), 40), color="#2a78d6")
            a.set_xscale("log")
        else:
            a.hist(x[x <= x.quantile(.99)], bins=40, color="#2a78d6")  # the top 1% is cut, not piled onto the last bar
        a.set(title=title, xlabel="", ylabel="matches")
        a.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG / "phase0_volume_spread.png", dpi=120)
    plot_windows()


def fit_logit(x, y, w, iters=30):
    """Weighted logistic regression y ~ a + b*x by Newton steps (IRLS). Returns (a, b).

    Inputs: x (log-odds of the price), y (0/1 outcome), w (case weights; bootstrap multiplicities).
    Starts from a=0, b=1 (the "calibrated" answer) and adds a tiny ridge so it never blows up.
    """
    X = np.column_stack([np.ones_like(x), x])
    b = np.array([0.0, 1.0])
    for _ in range(iters):
        mu = 1 / (1 + np.exp(-X @ b))
        step = np.linalg.solve(X.T @ (X * (w * mu * (1 - mu) + 1e-9)[:, None]) + 1e-8 * np.eye(2), X.T @ (w * (y - mu)))
        b += step
        if np.abs(step).max() < 1e-9:
            break
    return b[0], b[1]


def calib_stats(d, q, boot=BOOT, seed=0):
    """Calibration measures for one set of jump events, with confidence intervals from a match-clustered bootstrap.

    Inputs: d = events table with y (1 if the player who gained the jump won), q0 (price right after the jump),
    pre_q (price before it), event_ticker, and the column named `q` (the price read after the delay).
    Output: dict with n, matches, mean_q, mean_y, resid = mean(y - q) (positive = the market underprices the
    gainer), brier, brier_pre (same score using the pre-jump price: the jump should have improved it),
    drift = mean(q - q0) (positive = the move continues, negative = it partly reverses), and the logistic
    intercept and slope of y on logit(q) (slope below 1 = prices too extreme = overreaction; above 1 =
    underreaction). Each has `_lo`/`_hi` = 2.5/97.5 percentiles over `boot` resamples of WHOLE matches (events from
    one match share one outcome, so single events are not independent).
    """
    y, qq, q0, pre = (d[c].to_numpy(float) for c in ("y", q, "q0", "pre_q"))
    x = np.log(np.clip(qq, 0.02, 0.98) / (1 - np.clip(qq, 0.02, 0.98)))
    codes = pd.factorize(d.event_ticker)[0]
    m = codes.max() + 1

    def stats(w):
        a, b = fit_logit(x, y, w)
        sw = w.sum()
        return dict(resid=(w * (y - qq)).sum() / sw, brier=(w * (qq - y) ** 2).sum() / sw, brier_pre=(w * (pre - y) ** 2).sum() / sw,
                    drift=(w * (qq - q0)).sum() / sw, intercept=a, slope=b)
    out = dict(n=len(d), matches=m, mean_q=qq.mean(), mean_y=y.mean(), **stats(np.ones(len(d))))
    if boot:
        rng = np.random.default_rng(seed)
        bs = pd.DataFrame([stats(np.bincount(rng.integers(0, m, m), minlength=m)[codes].astype(float)) for _ in range(boot)])
        for c in bs:
            out[c + "_lo"], out[c + "_hi"] = bs[c].quantile([0.025, 0.975])
    return out


def buckets(d, q, edges=None, boot=BOOT, seed=0):
    """Calibration table by price bucket (default: ten equal buckets from 0 to 1): events, matches, mean price, win rate, mean(y - q) with bootstrap CI."""
    edges = np.linspace(0, 1, 11) if edges is None else edges
    rows = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        g = d[(d[q] >= lo) & ((d[q] < hi) | (hi == 1))]
        if len(g) < 30:
            continue
        r = calib_stats(g, q, boot=boot, seed=seed)
        rows.append(dict(bucket=f"{lo:.1f}-{hi:.1f}", n=r["n"], matches=r["matches"], mean_q=r["mean_q"], win_rate=r["mean_y"],
                         resid=r["resid"], resid_lo=r["resid_lo"], resid_hi=r["resid_hi"]))
    return pd.DataFrame(rows)


def boot_means(rows, parts, boot=1000, seed=0, col="resid"):
    """Mean of a column for named subsets of rows, with match-clustered bootstrap draws.

    Inputs: rows (needs event_ticker and `col`); parts = {name: boolean mask over rows}. Whole matches are
    resampled (a match has one result, so its rows are not independent). Output: (point, draws): a dict of
    means and a DataFrame (boot x parts) of resampled means, so differences between parts keep valid intervals.
    """
    ids, codes = np.unique(rows.event_ticker.values, return_inverse=True)
    k, rng = len(ids), np.random.default_rng(seed)
    s = {n: np.bincount(codes, rows[col].values * mk, k) for n, mk in parts.items()}
    c = {n: np.bincount(codes, mk.astype(float), k) for n, mk in parts.items()}
    idx = rng.integers(0, k, (boot, k))
    with np.errstate(invalid="ignore", divide="ignore"):
        draws = pd.DataFrame({n: s[n][idx].sum(1) / c[n][idx].sum(1) for n in parts})
        point = {n: s[n].sum() / c[n].sum() for n in parts}
    return point, draws


def interval(point, draws):
    """Turn boot_means output into a table with the mean and 95% CI per part, in cents."""
    return pd.DataFrame({"mean": pd.Series(point) * 100, "lo": draws.quantile(.025) * 100, "hi": draws.quantile(.975) * 100})


def mean_ci(rows, col, boot=1000, seed=0, scale=100.0):
    """Mean of one column with a match-clustered 95% interval. Output: (mean, lo, hi), each multiplied by `scale`.

    Inputs: rows (needs event_ticker and `col`), the bootstrap size and seed, and `scale` (100 turns a 0-1 quantity
    into cents; use 1 when the column is already in cents). Whole matches are resampled (see boot_means).
    """
    point, draws = boot_means(rows, {"m": np.ones(len(rows), bool)}, boot=boot, seed=seed, col=col)
    return point["m"] * scale, draws["m"].quantile(.025) * scale, draws["m"].quantile(.975) * scale


def cluster_ols(X, y, codes, rng, boot=300):
    """Least-squares coefficients of y on the columns of X, with bootstrap draws that resample whole clusters (matches).

    Inputs: X (n x p array, include a column of ones for an intercept), y (n), codes (cluster number of each row, 0..k-1),
    rng (numpy Generator: passed in so callers control the random stream), boot (resamples).
    Output: (coefficients, draws) where draws is a (boot x p) array. Per-cluster sums are built once, so each resample
    is a small p x p solve rather than a pass over every row.
    """
    k = codes.max() + 1
    xtx, xty = np.zeros((k, X.shape[1], X.shape[1])), np.zeros((k, X.shape[1]))
    np.add.at(xtx, codes, X[:, :, None] * X[:, None, :])
    np.add.at(xty, codes, X * y[:, None])
    solve = lambda w: np.linalg.solve((xtx * w[:, None, None]).sum(0), (xty * w[:, None]).sum(0))
    return solve(np.ones(k)), np.array([solve(np.bincount(rng.integers(0, k, k), minlength=k).astype(float)) for _ in range(boot)])


def pre_match_model():
    """Compare the market's pre-match price with the Markov model built from past serve statistics.

    For each Phase 1 match: method 1 (player history on this surface, shrunk to the tour average, using only
    earlier matches) gives serve probabilities and a pre-match win probability; method 2 solves for serve
    probabilities that reproduce the market's pre-match price with the same average serve strength. Writes
    data/clean/pre_match_model.csv (one row per match) and returns it.
    """
    m = pd.read_csv(CLEAN / "phase1_matches.csv", parse_dates=["tml_date", "date"])
    r = load_results()
    r = r[r.w_svpt.notna() & r.l_svpt.notna()]
    one = lambda a, b: pd.DataFrame(dict(player=r[a + "_norm"], date=r.date, surface=r.surface, tourney_id=r.tourney_id, sp=r[a[0] + "_svpt"],
                                         sw=r[a[0] + "_1stWon"] + r[a[0] + "_2ndWon"], rp=r[b[0] + "_svpt"], rw=r[b[0] + "_svpt"] - r[b[0] + "_1stWon"] - r[b[0] + "_2ndWon"]))
    hist = pd.concat([one("w", "l"), one("l", "w")], ignore_index=True)
    rows = []
    for e in m.itertuples():
        a_name, b_name = (e.winner_name, e.loser_name) if e.a_won else (e.loser_name, e.winner_name)
        pa, pb, na, nb = serve_probs_from_stats(hist, norm(a_name), norm(b_name), e.surface, e.date, e.tourney_id)
        bo, fs = int(e.best_of), final_set_rule(e.tourney_level)
        p1 = match_win(pa, pb, 0, 0, bo, fs)
        pa2, pb2 = serve_probs_from_price(float(np.clip(e.pre_mid30, 0.02, 0.98)), (pa + pb) / 2, bo, fs) if pd.notna(e.pre_mid30) else (np.nan, np.nan)
        rows.append(dict(event_ticker=e.event_ticker, best_of=bo, surface=e.surface, pa1=pa, pb1=pb, n_a=na, n_b=nb, model1=p1,
                         pa2=pa2, pb2=pb2, pre_mid=e.pre_mid30, a_won=float(e.a_won)))
    out = pd.DataFrame(rows)
    out.to_csv(CLEAN / "pre_match_model.csv", index=False)
    return out


def run_phase1():
    """Phase 1: calibration after price jumps. Prints the numbers and writes tables and figures (see module doc)."""
    j = pd.read_csv(CLEAN / "jump_events.csv.gz")
    m = pd.read_csv(CLEAN / "phase1_matches.csv").set_index("event_ticker")
    for c in ("surface", "best_of", "tourney_level", "pre_mid30"):
        j[c] = j.event_ticker.map(m[c])
    # Pre-match price (30 minutes before the estimated start) of the player who gained the jump, and whether it was close to a coin flip.
    j["fav"] = np.where(j.up, j.pre_mid30, 1 - j.pre_mid30) > 0.5
    j["close"] = (j.pre_mid30 - 0.5).abs() < 0.1
    # 1. The sweep: every (jump size, window, delay).
    rows = []
    for (x, w), g in j.groupby(["size_cut", "window"]):
        for dl in DELAYS:
            rows.append(dict(size_cut=x, window=w, delay=dl, **calib_stats(g, f"q{dl}", boot=BOOT)))
    sw = pd.DataFrame(rows)
    sw.to_csv(CLEAN / "calibration_sweep.csv", index=False)
    pd.set_option("display.width", 250, "display.max_columns", 30)
    print(sw[["size_cut", "window", "delay", "n", "matches", "resid", "resid_lo", "resid_hi", "drift", "slope", "slope_lo", "slope_hi", "brier", "brier_pre"]].round(4).to_string(index=False))
    # 2. Primary setting: buckets and splits.
    pr = j[(j.size_cut == PRIMARY["size_cut"]) & (j.window == PRIMARY["window"])]
    q = f"q{PRIMARY['delay']}"
    b = buckets(pr, q, boot=1000)
    b.to_csv(CLEAN / "calibration_buckets.csv", index=False)
    print("\nPrimary buckets:\n", b.round(4).to_string(index=False))
    pr = pr.assign(tier=pr.tourney_level.map({"G": "Slam", "M": "Masters", "500": "500", "250": "250"}).fillna("other"),
                   bo=pr.best_of.map({3.0: "best-of-3", 5.0: "best-of-5"}), fav_s=np.select([pr.pre_mid30.isna(), pr.fav], [None, "gainer was favorite"], "gainer was underdog"),
                   close_s=np.select([pr.pre_mid30.isna(), pr.close], [None, "pre-match within 10c of 50%"], "pre-match further from 50%"), up_s=np.where(pr.up, "A side gained", "B side gained"))
    sp = []
    for col in ("surface", "bo", "fav_s", "close_s", "tier", "kind", "up_s"):
        for lvl, g in pr.groupby(col):
            if len(g) >= 200:
                sp.append(dict(split=col, level=lvl, **calib_stats(g, q, boot=1000)))
    sp = pd.DataFrame(sp)
    sp.to_csv(CLEAN / "calibration_splits.csv", index=False)
    print("\nSplits:\n", sp[["split", "level", "n", "matches", "resid", "resid_lo", "resid_hi", "drift", "slope", "slope_lo", "slope_hi"]].round(4).to_string(index=False))
    # 3. Sensitivity of the primary setting to price smoothing (rerun detection).
    sens = []
    for k in (1, 3, 6, 9):
        g = build_jump_events(smooth=k, sizes=(PRIMARY["size_cut"],), windows=(PRIMARY["window"],), write=False)
        sens.append(dict(smooth_cells=k, **calib_stats(g, q, boot=BOOT)))
    sens = pd.DataFrame(sens)
    sens.to_csv(CLEAN / "calibration_smoothing.csv", index=False)
    print("\nSmoothing sensitivity:\n", sens[["smooth_cells", "n", "matches", "resid", "resid_lo", "resid_hi", "drift", "slope", "slope_lo", "slope_hi"]].round(4).to_string(index=False))
    # 3b. Look-ahead checks (decisions D14): does anything that uses information known only after the event matter?
    kw = dict(sizes=(PRIMARY["size_cut"],), windows=(PRIMARY["window"],), write=False)
    lk = []
    for name, g in [("baseline", build_jump_events(**kw)), ("start 20 min earlier", build_jump_events(start_shift_min=-20, **kw)),
                    ("start 20 min later", build_jump_events(start_shift_min=20, **kw)),
                    ("drop jumps within 3 min of the end (uses the future end)", build_jump_events(drop_near_end=True, **kw))]:
        lk.append(dict(variant=name, **calib_stats(g, q, boot=BOOT)))
    base = build_jump_events(**kw)
    lk.append(dict(variant="only jumps within 3 min of the end", **calib_stats(base[base.near_end], q, boot=BOOT)))
    lk = pd.DataFrame(lk)
    lk.to_csv(CLEAN / "calibration_lookahead_checks.csv", index=False)
    print("\nLook-ahead checks:\n", lk[["variant", "n", "matches", "resid", "resid_lo", "resid_hi", "drift", "slope", "slope_lo", "slope_hi"]].round(4).to_string(index=False))
    # 4. Diagnostics: do event counts follow match length? (The set-count check is not possible, see D11.)
    cnt = pr.groupby("event_ticker").size().rename("events").to_frame().join(m[["score", "date"]])
    cnt["sets"] = cnt.score.map(lambda s: sum("-" in t for t in str(s).split()))
    cnt["games"] = cnt.score.map(lambda s: sum(int(x) for t in str(s).split() if "-" in t for x in t.split("(")[0].split("-")))
    print("\nevents per match (primary): mean", round(cnt.events.mean(), 2), "| Spearman vs games played", round(cnt.events.corr(cnt.games, method="spearman"), 3),
          "| vs sets", round(cnt.events.corr(cnt.sets, method="spearman"), 3))
    # 5. Pre-match comparison of market and Markov model.
    pm = pre_match_model()
    ok = pm.dropna(subset=["pre_mid", "model1"])
    br = lambda p: ((p - ok.a_won) ** 2).mean()
    print(f"\npre-match (n={len(ok)}): Brier market {br(ok.pre_mid):.4f}, Markov from stats {br(ok.model1):.4f}, coin flip 0.2500; "
          f"corr(market, model) {ok.pre_mid.corr(ok.model1):.3f}; serve-gap pa-pb: method1 vs method2 corr {(ok.pa1 - ok.pb1).corr(ok.pa2 - ok.pb2):.3f}; "
          f"mean |p_market - p_model| {abs(ok.pre_mid - ok.model1).mean():.3f}")
    # Figures.
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.5))
    ax[0].plot([0, 1], [0, 1], color="#c3c2b7", lw=1)
    ax[0].errorbar(b.mean_q, b.win_rate, yerr=[b.resid - b.resid_lo, b.resid_hi - b.resid],  # win rate = mean price + resid
                   fmt="o", color="#2a78d6", capsize=3, ms=6)
    ax[0].set(xlabel="price of the player who gained the jump, 60 s later", ylabel="share of those players who won the match", xlim=(0, 1), ylim=(0, 1),
              title="Calibration after jumps (8 cents in 2 minutes)")
    ax[1].axhline(1, color="#c3c2b7", lw=1)
    for k, (w, colr) in enumerate(zip(WINDOWS, COLORS)):
        s_ = sw[(sw.window == w) & (sw.delay == PRIMARY["delay"])]
        ax[1].errorbar(s_.size_cut + (k - 2) * 0.2, s_.slope, yerr=[s_.slope - s_.slope_lo, s_.slope_hi - s_.slope], fmt="o-", color=colr, capsize=3, label=f"{w}-minute window")
    ax[1].set(xlabel="jump size (cents)", ylabel="logistic slope of outcome on price log-odds", title="Slope across the sweep (delay 60 s); 1 = calibrated")
    ax[1].legend(frameon=False)
    for a_ in ax:
        a_.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(FIG / "phase1_calibration.png", dpi=120)
    fig, ax = plt.subplots(1, 4, figsize=(15, 3.6), sharey=True)
    for a_, dl in zip(ax, DELAYS):
        a_.axhline(0, color="#c3c2b7", lw=1)
        for k, (w, colr) in enumerate(zip(WINDOWS, COLORS)):
            s_ = sw[(sw.window == w) & (sw.delay == dl)]
            a_.errorbar(s_.size_cut + (k - 2) * 0.2, s_.resid * 100, yerr=[(s_.resid - s_.resid_lo) * 100, (s_.resid_hi - s_.resid) * 100], fmt="o-", color=colr, capsize=3, label=f"{w} min")
        a_.set(title=f"price read {dl} s after the jump", xlabel="jump size (cents)")
        a_.spines[["top", "right"]].set_visible(False)
    ax[0].set_ylabel("mean(outcome - price), cents")
    ax[0].legend(frameon=False)
    fig.tight_layout()
    fig.savefig(FIG / "phase1_sweep_residual.png", dpi=120)


if __name__ == "__main__":
    {"audit": audit, "phase1": run_phase1}[sys.argv[1] if len(sys.argv) > 1 else "audit"]()
