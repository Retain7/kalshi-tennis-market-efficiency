"""Pull Kalshi's public trade tape (individual trades with timestamps) for tour-level markets.

Usage: python -m src.trades sample   # pull a seeded 50-event test sample
       python -m src.trades all      # pull every tour-level market (~2 hours; re-run until it reports 0 failures)
Raw output: data/raw/kalshi/trades/<ticker>.json.gz (all pages concatenated, content unchanged).
"""
import gzip
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from src.kalshi import RAW, get, load_markets


def pull_trades(markets):
    """Download every trade for each market and save it gzip-compressed.

    Inputs: list of market dicts from load_markets() (need `ticker` and `source`).
    Output: data/raw/kalshi/trades/<ticker>.json.gz holding one list of trade dicts.
    Markets that settled before Kalshi's trade cutoff live only under /historical/trades,
    newer ones only under /markets/trades; `source` picks the right one (the market and
    trade cutoffs were identical when checked). Skips files that exist; prints and counts failures instead of stopping. 3 workers, and
    get() already pauses and backs off on 429s. Pages hold up to 1000 trades.
    """
    (RAW / "trades").mkdir(parents=True, exist_ok=True)

    def one(m):
        try:
            fetch(m)
        except Exception as err:  # keep going; a re-run picks up the markets that failed
            print("FAILED", m["ticker"], str(err)[:100], flush=True)
            failed.append(m["ticker"])

    def fetch(m):
        out = RAW / "trades" / f"{m['ticker']}.json.gz"
        if out.exists():
            return
        path = "/historical/trades" if m["source"] == "historical" else "/markets/trades"
        trades, cursor = [], None
        while True:
            page = get(path, ticker=m["ticker"], limit=1000, cursor=cursor)
            trades += page["trades"]
            cursor = page.get("cursor")
            if not cursor:
                break
        tmp = out.with_suffix(".tmp")  # write then rename so a crash never leaves a half-written file
        tmp.write_bytes(gzip.compress(json.dumps(trades).encode()))
        tmp.rename(out)

    failed = []
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(one, markets))
    print("failures:", len(failed))


def sample_markets(n_events=50, seed=0, n_live=10):
    """Pick both markets of a seeded random sample of clean tour-level events.

    `n_live` events come from the live source (recent) and the rest from the historical
    source, so the sample tests both trade endpoints; a plain random draw would give ~13% live.
    """
    ev = pd.read_csv("data/clean/events.csv")
    ev = ev[ev.matched & ~ev.fair_price_settle & ~ev.retirement & ~ev.walkover & ~ev.winner_mismatch]
    ev = ev.sort_values("event_ticker", kind="mergesort")
    ms = [m for m in load_markets() if m["event_ticker"] in set(ev.event_ticker)]
    src = pd.Series({m["event_ticker"]: m["source"] for m in ms})
    keep = set()
    for s, k in [("live", n_live), ("historical", n_events - n_live)]:
        keep |= set(src[src == s].sort_index().sample(k, random_state=seed).index)
    return [m for m in ms if m["event_ticker"] in keep]


if __name__ == "__main__":
    pull_trades(load_markets() if sys.argv[1:] == ["all"] else sample_markets())
