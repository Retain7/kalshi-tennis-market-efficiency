"""Deep dive on "reversal" jumps: a jump against the previous jump of the same match within 12 minutes.

Usage: python -m src.reversals -> data/clean/reversal_{sweep,splits,economics}.csv
Finding so far (docs/phase1.md): after a reversal 3-12 minutes after the previous jump, the player who just gained is
over-priced by about 1.4 cents at 60 s; the gap closes by 180 s.
"""
import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.analysis import PRIMARY, boot_means, fee, interval
from src.kalshi import RAW

CLEAN = Path("data/clean")
MAX_SPREAD = 0.03  # trade only when the combined book at order time is at most 3 cents wide (median is 1 cent)
CLASSES = ("reversal", "reversal_3plus", "same", "fresh")


def reversal_events():
    """All jump events (every setting) labelled by what came before them in the same match and setting.

    prev = "reversal" (previous jump opposite direction within 12 min), "same" (same direction within 12 min) or
    "fresh" (none within 12 min); prev_class additionally separates "reversal_3plus" (previous jump 3+ minutes
    earlier; closest to a break-back) from quick wobbles. Adds r<delay> = y - q<delay>, gap_min, a first/second
    half-of-dates label `half` (train / test) and a match-volume tercile `vol`. The 3-minute cut was chosen after
    seeing the data (decisions D3).
    """
    m = pd.read_csv(CLEAN / "phase1_matches.csv", parse_dates=["start"])[["event_ticker", "start", "surface", "best_of", "win_volume"]]
    j = pd.read_csv(CLEAN / "jump_events.csv.gz", parse_dates=["t"]).merge(m, on="event_ticker")
    j = j.sort_values(["size_cut", "window", "event_ticker", "t"], kind="mergesort")
    g = j.groupby(["size_cut", "window", "event_ticker"], sort=False)
    j["gap_min"] = g.t.diff().dt.total_seconds() / 60
    j["prev"] = np.where(j.gap_min.isna() | (j.gap_min > 12), "fresh", np.where(j.up != g.up.shift(), "reversal", "same"))
    j["prev_class"] = np.where((j.prev == "reversal") & (j.gap_min >= 3), "reversal_3plus", j.prev)
    for d in (30, 60, 120, 180):
        j[f"r{d}"] = j.y - j[f"q{d}"]
    j["half"] = np.where(j.start < j.start.median(), "train (first half of dates)", "test (second half)")
    j["vol"] = pd.qcut(j.win_volume, 3, labels=["low volume", "mid volume", "high volume"])
    return j


def mean_ci(x, col):
    """Mean of `col` over events x in cents with a match-clustered 95% CI. Output: (mean, lo, hi)."""
    pt, dr = boot_means(x, {"m": np.ones(len(x), bool)}, seed=3, col=col)
    t = interval(pt, dr).iloc[0]
    return t["mean"], t.lo, t.hi


def run_reversals():
    """Write the three reversal tables and print the headline numbers.

    sweep: mean(y - price) by jump class at every (size, window, delay). splits: the 3-12-minute reversals at the
    primary setting by date half, time in match, price level, volume, surface and format. economics: gross edge
    of betting against the gainer vs the taker and maker fee (large order, no one-cent rounding), plus the
    buy-at-30 s / sell-at-180 s version.
    """
    j = reversal_events()
    sweep = []
    for (s, w), d in j.groupby(["size_cut", "window"]):
        for delay in (30, 60, 120, 180):
            x = d.assign(resid=d[f"r{delay}"])
            masks = {c: (x.prev_class == c if c == "reversal_3plus" else x.prev == c).values for c in CLASSES}
            pt, dr = boot_means(x, masks, boot=300, seed=2)
            sweep.append(interval(pt, dr).reset_index(names="prev").assign(size_cut=s, window=w, delay=delay, n=[int(masks[c].sum()) for c in CLASSES]))
    sweep = pd.concat(sweep, ignore_index=True)
    sweep.to_csv(CLEAN / "reversal_sweep.csv", index=False)
    for c in CLASSES:
        v = sweep[sweep.prev == c]
        print(f"{c}: CI below 0 in {int((v.hi < 0).sum())} of {len(v)} settings, above 0 in {int((v.lo > 0).sum())}")

    delay = PRIMARY["delay"]
    p = j[(j.size_cut == PRIMARY["size_cut"]) & (j.window == PRIMARY["window"])]
    r = p[p.prev_class == "reversal_3plus"].assign(resid=lambda d: d[f"r{delay}"])
    splits = {"date half": r.half, "minutes into match": pd.cut(r.mins_in, [0, 30, 60, 90, 1e4], labels=["0-30", "30-60", "60-90", "90+"]),
              "price before jump": pd.cut(r.q0, [0, .35, .5, .65, 1], labels=["<35", "35-50", "50-65", ">65"]),
              "volume": r.vol, "surface": r.surface, "format": "best-of-" + r.best_of.astype(int).astype(str)}
    rows = []
    for name, lab in splits.items():
        for lv in pd.Series(lab).dropna().unique():
            x = r[(lab == lv).values]
            rows.append({"split": name, "level": str(lv), "n": len(x), "matches": x.event_ticker.nunique(), **dict(zip(("mean_cents", "lo", "hi"), mean_ci(x, "resid")))})
    pd.DataFrame(rows).to_csv(CLEAN / "reversal_splits.csv", index=False)

    # Betting against the gainer = buying the other side at 1-q: profit per contract = q - y.
    q = r[f"q{delay}"]
    ex, lo, hi = mean_ci(r.assign(resid=r.q30 - r.q180), "resid")  # price-only version: buy at 30 s, sell at 180 s
    gross = -r.resid.mean() * 100
    taker, maker = (np.mean([fee(100, 1 - x, maker=m) / 100 for x in q]) * 100 for m in (False, True))
    eco = pd.DataFrame([{"events": len(r), "gross_cents": gross, "taker_fee_cents": taker, "maker_fee_cents": maker, "net_taker_cents": gross - taker,
                         "net_maker_cents_if_filled": gross - maker, "exit_gross_cents": ex, "exit_lo": lo, "exit_hi": hi,
                         "exit_taker_fees_cents": np.mean([(fee(100, 1 - a) + fee(100, 1 - b)) / 100 for a, b in zip(r.q30, r.q180)]) * 100}])
    eco.to_csv(CLEAN / "reversal_economics.csv", index=False)
    print(pd.DataFrame(rows).round(2).to_string()); print(eco.round(2).T.to_string())


def backtest_trades(j, size, window, entry, exit_, cls="reversal_3plus"):
    """Simulate one strategy on the jump events: bet AGAINST the player who just gained, paying the real ask.

    Inputs: j (reversal_events), the jump size and window, entry = seconds after detection at which we buy,
    exit_ = "settle" (hold to the result) or seconds after detection at which we sell, cls = which jump class to trade.
    Prices: the combined candle quotes (D5) at the last minute ending at or before the order time, so nothing later
    is used. Buying the other side costs 1 - combined bid (if A gained) or the combined ask (if B gained); selling
    gets 1 - ask or the bid. Taker fees on every fill (`fee()` on a 100-contract order, so no one-cent rounding
    penalty); no fee at settlement. Trades are skipped when the combined book is crossed or wider than MAX_SPREAD. Output: DataFrame, one row per trade: event_ticker, half, gross_cents (before
    fees), fee_cents, net_cents (all per contract).
    """
    x = j[(j.size_cut == size) & (j.window == window) & (j.prev_class == cls)][["event_ticker", "t", "up", "y", "half"]]
    q = pd.read_csv(CLEAN / "match_series.csv.gz", parse_dates=["t"], usecols=["event_ticker", "t", "bid", "ask"]).sort_values("t", kind="mergesort")
    at = lambda secs: pd.merge_asof(x.assign(ts=x.t + pd.Timedelta(seconds=secs)).sort_values("ts", kind="mergesort"), q, left_on="ts", right_on="t",
                                   by="event_ticker", direction="backward", suffixes=("", "_q")).set_index(["event_ticker", "t"])[["bid", "ask"]]
    e = at(entry)
    cost = np.where(x.set_index(["event_ticker", "t"]).up.reindex(e.index), 1 - e.bid, e.ask)
    t = e.assign(cost=cost).join(x.set_index(["event_ticker", "t"])[["up", "y", "half"]])
    if exit_ == "settle":
        t["got"], t["exit_fee"] = 1 - t.y, 0.0
    else:
        o = at(exit_)
        t["got"] = np.where(t.up, 1 - o.ask.reindex(t.index), o.bid.reindex(t.index))
        t["exit_fee"] = [fee(100, g) / 100 if g == g else np.nan for g in t.got]
    t["fee"] = np.array([fee(100, c) / 100 if c == c else np.nan for c in t.cost]) + t.exit_fee
    t = t.dropna(subset=["cost", "got", "fee"])
    t = t[(e.ask - e.bid).reindex(t.index).between(0, MAX_SPREAD)]  # skip crossed or wide books (stale or thin quotes), known at order time
    return t.assign(gross_cents=(t.got - t.cost) * 100, fee_cents=t.fee * 100, net_cents=(t.got - t.cost - t.fee) * 100).reset_index()[
        ["event_ticker", "half", "gross_cents", "fee_cents", "net_cents"]]


def run_backtest():
    """Backtest the reversal strategies with taker fees; writes reversal_backtest.csv and prints it.

    Strategies are fixed in advance (decisions D17): jump size 8 or 15 cents, window 2 minutes, entry 30 or 60 s after
    detection, exit at settlement or 180 s after detection, on 3-12-minute reversals; plus two controls (same rule
    on "fresh" jumps and on "same"-direction jumps) that should lose roughly the fee. Each is reported on the first
    half of the dates (where the reversal idea was found) and the second half (check). Intervals resample matches.
    """
    j = reversal_events()
    rows = []
    for size in (8, 15):
        for entry in (30, 60):
            for ex in ("settle", 180):
                for cls in (("reversal_3plus", "fresh", "same") if size == 8 and entry == 60 else ("reversal_3plus",)):
                    t = backtest_trades(j, size, 2, entry, ex, cls)
                    for half, d in [("all", t)] + list(t.groupby("half")):
                        out = {"jump_size": size, "entry_s": entry, "exit": ex, "class": cls, "dates": half, "trades": len(d), "matches": d.event_ticker.nunique(),
                               "gross_cents": d.gross_cents.mean(), "fee_cents": d.fee_cents.mean()}
                        out["net_cents"], out["lo"], out["hi"] = mean_ci(d.assign(net=d.net_cents / 100), "net")
                        rows.append(out)
    res = pd.DataFrame(rows)
    res.to_csv(CLEAN / "reversal_backtest.csv", index=False)
    print(res.round(2).to_string())
    return res


def tape_a_frame(ta, tb):
    """One match's trades in player A's frame. Output: DataFrame t (UTC, naive), s (price of A's Yes), buy (True if the taker bought A, False if sold A).

    A taker buying A's Yes, or buying B's No, buys A; a trade in B's market at price p is a trade in A at 1 - p.
    """
    rows = []
    for tk, flip in ((ta, False), (tb, True)):
        d = json.loads(gzip.decompress((RAW / "trades" / f"{tk}.json.gz").read_bytes()))
        for r in d:
            p, yes = float(r["yes_price_dollars"]), r["taker_side"] == "yes"
            rows.append((r["created_time"], 1 - p if flip else p, yes != flip))
    x = pd.DataFrame(rows, columns=["t", "s", "buy"])
    x["t"] = pd.to_datetime(x.t, format="ISO8601").dt.tz_localize(None)
    return x.sort_values("t", kind="mergesort")


def maker_backtest(j, size=8, window=2, entry=60, wait=120, cls="reversal_3plus"):
    """Replay the reversal strategy as a RESTING order, filled only by real trades from the tape.

    At `entry` seconds after detection, rest a one-contract order at the combined quote on the side that bets AGAINST
    the player who just gained (if A gained: offer A at the combined ask; if B gained: bid A at the combined bid;
    quotes from the last candle at or before the order time, books wider than MAX_SPREAD skipped). It is cancelled
    after `wait` seconds. Fill rules: "through" = a trade at a strictly better price for the taker than ours
    (certainly ahead of us in the queue), "touch" = a trade at our price or better (we may have been last in line).
    A filled order is held to the result and pays the maker fee (no fee at settlement; fee() on 100 contracts).
    Output: DataFrame, one row per order: event_ticker, half, touch / through (filled?), net_cents (profit if filled,
    per contract, after fee).
    """
    x = j[(j.size_cut == size) & (j.window == window) & (j.prev_class == cls)][["event_ticker", "t", "up", "y", "half"]]
    m = pd.read_csv(CLEAN / "phase1_matches.csv").set_index("event_ticker")[["ticker_a", "ticker_b"]]
    q = pd.read_csv(CLEAN / "match_series.csv.gz", parse_dates=["t"], usecols=["event_ticker", "t", "bid", "ask"]).sort_values("t", kind="mergesort")
    x = pd.merge_asof(x.assign(ts=x.t + pd.Timedelta(seconds=entry)).sort_values("ts", kind="mergesort"), q, left_on="ts", right_on="t", by="event_ticker",
                      direction="backward", suffixes=("", "_q")).dropna(subset=["bid", "ask"])
    x = x[(x.ask - x.bid).between(0, MAX_SPREAD)]
    out = []
    for ev, g in x.groupby("event_ticker", sort=True):
        tp = tape_a_frame(m.at[ev, "ticker_a"], m.at[ev, "ticker_b"])
        for r in g.itertuples():
            w = tp[(tp.t > r.ts) & (tp.t <= r.ts + pd.Timedelta(seconds=wait))]
            price = r.ask if r.up else r.bid
            hit = w[w.buy] if r.up else w[~w.buy]  # our offer is lifted by a buy; our bid is hit by a sell
            ok = (lambda s, strict: (s > price) if strict else (s >= price)) if r.up else (lambda s, strict: (s < price) if strict else (s <= price))
            touch, through = ok(hit.s, False).any(), ok(hit.s, True).any()
            profit = (price - r.y) if r.up else ((1 - r.y) - price)  # y is the gainer's result: sold A at price (A gained), or bought A at price (B gained)
            out.append({"event_ticker": ev, "half": r.half, "touch": touch, "through": through, "net_cents": (profit - fee(100, price, maker=True) / 100) * 100})
    return pd.DataFrame(out)


def run_maker():
    """Resting-order replay at the primary setting (8 cents, 2 min window, order 60 s after detection, cancel after 2 minutes).

    Writes reversal_maker.csv: per fill rule and date half, orders, fills, fill rate, net per FILLED order (the number
    that matters if fills are real) and per order placed (unfilled = 0), cents with match-clustered 95% CI.
    """
    t = maker_backtest(reversal_events())
    rows = []
    for rule in ("touch", "through"):
        for half, d in [("all", t)] + list(t.groupby("half")):
            f = d[d[rule]]
            row = {"fill_rule": rule, "dates": half, "orders": len(d), "fills": len(f), "fill_rate": len(f) / len(d)}
            row["net_per_fill"], row["lo"], row["hi"] = mean_ci(f.assign(net=f.net_cents / 100), "net")
            row["net_per_order"] = f.net_cents.sum() / len(d)
            rows.append(row)
    res = pd.DataFrame(rows)
    res.to_csv(CLEAN / "reversal_maker.csv", index=False)
    print(res.round(2).to_string())


if __name__ == "__main__":
    run_reversals()
    run_backtest()
    run_maker()
