"""Studies 9, 2 and 7 on ATP and WTA from Kalshi data alone (decisions D29).

Usage: python -m src.tours -> writes data/clean/tour_matches.csv (once) and prints three result tables.
9: is the WTA market less well calibrated, or thinner? 2: does the price drift before the match, and does the drift
continue or reverse? 7: does the schedule (rest, minutes recently played) explain outcomes beyond the price?
"""
from pathlib import Path

import numpy as np
import pandas as pd

from src.analysis import RAW, buckets, calib_stats, cluster_ols, combine_event, find_window, read_candles
from src.kalshi import load_markets

CLEAN = Path("data/clean")
SERIES = {"ATP": "KXATPMATCH", "WTA": "KXWTAMATCH"}
HOURS = (12, 3)  # how long before the estimated start the earlier price is read, for the drift study
LIVE_MIN = 60  # minutes into play at which the in-match price is read


def price_at(s, t):
    """Combined A-side mid at time t, using only quotes at or before t (NaN if the market was not yet quoted)."""
    before = s.mid[s.index <= t]
    return before.iloc[-1] if len(before) else np.nan


def tour_events(tour):
    """One row per settled match of a tour: event_ticker, both tickers and names, y (1 if A won).

    A is the first ticker alphabetically. Matches that settled at a fair price (not 0 or 1: walkovers and the like)
    and events without exactly two markets are dropped.
    """
    m = pd.DataFrame(load_markets([SERIES[tour]]))
    m["name"] = m.title.str.removesuffix(" wins")
    rows = []
    for ev, g in m.sort_values("ticker", kind="mergesort").groupby("event_ticker", sort=True):
        if len(g) == 2 and set(g.result) == {"yes", "no"}:
            a, b = g.iloc[0], g.iloc[1]
            rows.append(dict(tour=tour, event_ticker=ev, ticker_a=a.ticker, ticker_b=b.ticker, name_a=a["name"], name_b=b["name"], y=float(a.result == "yes")))
    return pd.DataFrame(rows)


def build_table():
    """Write data/clean/tour_matches.csv: one row per match of either tour with a usable play window.

    Columns: tour, event_ticker, names, y (A won), start, end (estimated from the candles alone, the same detection
    rule as Phase 0: no match length is used so both tours are treated alike), volume (contracts in the window),
    spread (median bid-ask cents in the window), q30 (A mid 30 minutes before start), q12h / q3h (A mid 12 / 3
    hours before start), q_live (A mid LIVE_MIN minutes after start, only if the match was still on). Every price
    uses quotes at or before its time.
    """
    rows = []
    for ev in pd.concat([tour_events(t) for t in SERIES]).itertuples():
        files = [RAW / "candles" / f"{t}.json.gz" for t in (ev.ticker_a, ev.ticker_b)]
        if not all(f.exists() for f in files):
            continue
        a, b = read_candles(ev.ticker_a), read_candles(ev.ticker_b)
        if a.empty or b.empty:  # a market that never traded has no candles
            continue
        s = combine_event(a, b)
        w = find_window(s, np.nan)
        if pd.isna(w["start"]) or pd.isna(w["end"]) or w["start"] >= w["end"]:
            continue
        t0 = w["start"]
        win = s[(s.index > t0) & (s.index <= w["end"])]
        live = price_at(s, t0 + pd.Timedelta(minutes=LIVE_MIN)) if w["end"] > t0 + pd.Timedelta(minutes=LIVE_MIN) else np.nan
        rows.append(dict(ev._asdict(), start=t0, end=w["end"], volume=win.volume.sum(), spread=((win.ask - win.bid).median() * 100),
                         q30=price_at(s, t0 - pd.Timedelta(minutes=30)), q_live=live,
                         **{f"q{h}h": price_at(s, t0 - pd.Timedelta(hours=h)) for h in HOURS}))
    d = pd.DataFrame(rows).drop(columns="Index")
    d.to_csv(CLEAN / "tour_matches.csv", index=False)
    return d


def add_schedule(d):
    """Add each side's workload before the match, from the player's own earlier matches in this table (no look-ahead).

    For A and B: rest = hours since their previous match ended (capped at 72), mins7 = minutes played in matches that
    ended within the 7 days before this start (a match's length is its estimated window), n7 = how many such matches.
    A player's matches are taken from Kalshi only, so tour-level matches before June 2025 and Challengers are unseen.
    Output: d plus d_rest, d_mins7, d_n7 (A minus B).
    """
    games = pd.concat([d.assign(player=d.name_a), d.assign(player=d.name_b)])[["tour", "event_ticker", "player", "start", "end"]]
    games = games.sort_values(["player", "start", "event_ticker"], kind="mergesort")
    feats = {}
    for (_, p), g in games.groupby(["tour", "player"], sort=True):
        for r in g.itertuples():
            prev = g[g.end <= r.start]
            recent = prev[prev.end > r.start - pd.Timedelta(days=7)]
            rest = min((r.start - prev.end.max()).total_seconds() / 3600, 72) if len(prev) else 72.0
            feats[(r.event_ticker, p)] = (rest, ((recent.end - recent.start).dt.total_seconds() / 60).sum(), len(recent))
    fa = np.array([feats[(r.event_ticker, r.name_a)] for r in d.itertuples()])
    fb = np.array([feats[(r.event_ticker, r.name_b)] for r in d.itertuples()])
    return d.assign(**{f"d_{k}": fa[:, i] - fb[:, i] for i, k in enumerate(["rest", "mins7", "n7"])})


def favorite_view(d, col):
    """Orient a price column to the favorite (price >= 0.5): returns a table with q (favorite price), y (1 if the favorite won), event_ticker."""
    q = d[col]
    fav = q >= 0.5
    out = pd.DataFrame({"event_ticker": d.event_ticker, "q": np.where(fav, q, 1 - q), "y": np.where(fav, d.y, 1 - d.y)})
    return out.assign(q0=out.q, pre_q=out.q)


def slope_row(d, x, label, rng, scale=1.0):
    """Regress (y - q30) on x for one group, one row per match. Output: dict with n, coefficient and 95% CI, in cents of outcome per `scale` units of x."""
    X = np.c_[np.ones(len(d)), d[x].to_numpy(float) / scale]
    b, draws = cluster_ols(X, (d.y - d.q30).to_numpy(float) * 100, np.arange(len(d)), rng, boot=500)
    return dict(test=label, n=len(d), coef=b[1], lo=np.quantile(draws[:, 1], .025), hi=np.quantile(draws[:, 1], .975))


def main():
    """Build (if needed) the table and print the idea 9, 2 and 7 results."""
    d = pd.read_csv(CLEAN / "tour_matches.csv", parse_dates=["start", "end"]) if (CLEAN / "tour_matches.csv").exists() else build_table()
    d = add_schedule(d)
    pd.set_option("display.width", 200)
    print("matches by tour:", d.tour.value_counts().to_dict(), "| span", d.start.min().date(), "to", d.start.max().date())
    rng = np.random.default_rng(0)

    print("\n== Idea 9: thinness and calibration ==")
    for tour, g in d.groupby("tour"):
        c = calib_stats(favorite_view(g.dropna(subset=["q30"]), "q30"), "q", seed=1)
        lv = g.dropna(subset=["q_live", "q30"])
        cl = calib_stats(favorite_view(lv, "q_live"), "q", seed=1)
        print(f"{tour}: matches {len(g)}, median volume {g.volume.median():,.0f}, median spread {g.spread.median():.1f}c | start price: gap {100*c['resid']:+.2f}c "
              f"[{100*c['resid_lo']:+.2f},{100*c['resid_hi']:+.2f}], slope {c['slope']:.3f} [{c['slope_lo']:.3f},{c['slope_hi']:.3f}], brier {c['brier']:.4f} "
              f"| {LIVE_MIN} min in (n={len(lv)}): gap {100*cl['resid']:+.2f}c [{100*cl['resid_lo']:+.2f},{100*cl['resid_hi']:+.2f}], slope {cl['slope']:.3f}")
        print((buckets(favorite_view(g.dropna(subset=["q30"]), "q30"), "q", edges=[.5, .6, .7, .8, 1.0], boot=200).assign(resid=lambda x: 100 * x.resid)
               [["bucket", "matches", "mean_q", "win_rate", "resid"]].round(3).to_string(index=False)))

    print("\n== Idea 2: drift before the match. Slope = cents of extra win chance per +10c of drift (positive = drift continues) ==")
    out = []
    for tour, g in d.groupby("tour"):
        for h in HOURS:
            g2 = g.dropna(subset=["q30", f"q{h}h"])
            g2 = g2.assign(drift=g2.q30 - g2[f"q{h}h"])
            row = slope_row(g2, "drift", f"{tour} {h}h before to 30 min before", rng, scale=0.1)
            row["mean_abs_drift_c"] = 100 * g2.drift.abs().mean()
            row["brier_early"], row["brier_late"] = ((g2[f"q{h}h"] - g2.y) ** 2).mean(), ((g2.q30 - g2.y) ** 2).mean()
            out.append(row)
    print(pd.DataFrame(out).round(3).to_string(index=False))

    print("\n== Idea 7: schedule. Coefficient = cents of extra win chance for A per unit of (A minus B) ==")
    out = []
    for tour, g in d.groupby("tour"):
        g = g.dropna(subset=["q30"])
        for x, label, scale in [("d_rest", "rest, per +12 hours", 12), ("d_mins7", "minutes in last 7 days, per +60", 60), ("d_n7", "matches in last 7 days, per +1", 1)]:
            out.append(slope_row(g, x, f"{tour} {label}", rng, scale=scale))
    print(pd.DataFrame(out).round(3).to_string(index=False))


if __name__ == "__main__":
    main()
