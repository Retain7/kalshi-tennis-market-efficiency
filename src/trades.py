"""Pull Kalshi's public trade tape (individual trades with timestamps) for tour-level markets.

Usage: python -m src.trades   # pull every tour-level market (~2 hours; re-run until it reports 0 failures)
Raw output: data/raw/kalshi/trades/<ticker>.json.gz (all pages concatenated, content unchanged).
"""
import gzip
import json
from concurrent.futures import ThreadPoolExecutor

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


if __name__ == "__main__":
    pull_trades(load_markets())
