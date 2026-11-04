"""Pull and save Kalshi ATP match-winner markets and their 1-minute price history.

Usage (from the project root):
    python -m src.kalshi markets [SERIES ...]   # list every settled market of each series, save raw JSON
    python -m src.kalshi candles [SERIES ...]   # pull 1-minute candles for each market
With no series given, the ATP tour-level series in SERIES is used. Naming a series (for example KXWTAMATCH) downloads that one
instead and does not change what the analysis code reads.

Everything is saved untouched under data/raw/kalshi/. Files that already exist are
never downloaded again. The trade tape is pulled by src/trades.py; `load_trades` here reads it back.
"""
import calendar
import gzip
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

BASE = "https://external-api.kalshi.com/trade-api/v2"
RAW = Path("data/raw/kalshi")
# KXATPMATCH = tour-level. Each match has TWO markets (one per player, "Will X win"), whose
# prices should sum to about 1. Challenger (KXATPCHALLENGERMATCH) is out of scope (decisions D1);
# its raw market lists from Phase 0 stay in data/raw/kalshi but are never loaded.
SERIES = ["KXATPMATCH"]
# Reads are limited to ~20 requests/s on the free Basic tier; stay well below it.
PAUSE = 0.1
CHUNK = 3000 * 60  # seconds per candle request


def get(path, **params):
    """GET a Kalshi endpoint and return parsed JSON.

    Inputs: URL path under the API base, query parameters.
    Output: decoded JSON dict. Retries up to 12 times (exponential backoff, capped at 60 s) on rate limits (429),
    server errors and dropped connections; raises RuntimeError if all attempts fail.
    Assumes the endpoint is public (no key needed for market data, as verified in docs).
    """
    for attempt in range(12):
        try:
            r = requests.get(BASE + path, params=params, timeout=30)
        except requests.ConnectionError:  # dropped connection: wait and retry like a 429
            time.sleep(min(2 ** attempt, 60))
            continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(min(2 ** attempt, 60))
            continue
        r.raise_for_status()
        time.sleep(PAUSE)
        return r.json()
    raise RuntimeError(f"giving up on {path}")


def pull_markets(series_list=None):
    """Download every settled market for each series in `series_list` (default: SERIES).

    Output: data/raw/kalshi/markets_<series>_<source>.json, one list of market dicts per
    file. Two sources are needed: Kalshi moves markets settled before a cutoff date (see
    /historical/cutoff) to /historical/markets, so recent ones come from /markets and
    older ones from /historical/markets. Skips files that already exist.
    """
    RAW.mkdir(parents=True, exist_ok=True)
    for series in series_list or SERIES:
        for source, path, extra in [("live", "/markets", {"status": "settled"}),
                                    ("historical", "/historical/markets", {})]:
            out = RAW / f"markets_{series}_{source}.json"
            if out.exists():
                continue
            markets, cursor = [], None
            while True:
                page = get(path, series_ticker=series, limit=1000, cursor=cursor, **extra)
                markets += page["markets"]
                cursor = page.get("cursor")
                if not cursor:
                    break
            out.write_text(json.dumps(markets))
            print(out, len(markets))


def load_markets(series_list=None):
    """Load the saved raw market files of the given series (default: SERIES) into one list of dicts.

    Output: list of market dicts, each with extra keys `series` and `source` ("live" or "historical").
    Files are read in name order, so a ticker found in both sources keeps the historical copy; the two copies are
    identical except for `open_interest` (checked on all 244 ATP tickers that appear in both).
    """
    seen, rows = set(), []
    for f in sorted(RAW.glob("markets_*.json")):
        _, series, source = f.stem.split("_")
        if series not in (series_list or SERIES):
            continue
        for m in json.loads(f.read_text()):
            if m["ticker"] not in seen:
                seen.add(m["ticker"])
                rows.append({**m, "series": series, "source": source})
    return rows


def load_trades(ticker):
    """Load one market's saved trade tape.

    Input: market ticker. Output: DataFrame with columns t (UTC, naive), yes (price of the Yes contract, dollars),
    n (contracts), taker_yes (True if the taker bought Yes, False if the taker bought No; a No buy is a sale of Yes).
    Sorted by (t, trade id) so trades with the same timestamp always keep the same order.
    """
    d = json.loads(gzip.decompress((RAW / "trades" / f"{ticker}.json.gz").read_bytes()))
    x = pd.DataFrame({"t": pd.to_datetime([r["created_time"] for r in d], format="ISO8601").tz_localize(None),
                      "yes": [float(r["yes_price_dollars"]) for r in d], "n": [float(r["count_fp"]) for r in d],
                      "taker_yes": [r["taker_side"] == "yes" for r in d], "id": [r["trade_id"] for r in d]})
    return x.sort_values(["t", "id"], kind="mergesort").drop(columns="id").reset_index(drop=True)


def pull_candles(series_list=None):
    """Download 1-minute candles (yes bid/ask OHLC, trade price, volume) for every market of the given series (default: SERIES).

    Output: data/raw/kalshi/candles/<ticker>.json.gz (gzip-compressed API response, content unchanged). The window runs from market open to one
    hour after settlement. Kalshi only emits a candle for minutes with a change, so the
    series is sparse. Skips tickers already saved. Uses the historical endpoint for
    markets that came from the historical list, otherwise the live endpoint (the two
    return different field names; see docs/data.md).
    """
    (RAW / "candles").mkdir(parents=True, exist_ok=True)
    iso = lambda s: calendar.timegm(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S"))

    def one(m):
        out = RAW / "candles" / f"{m['ticker']}.json.gz"
        if out.exists() or out.with_suffix("").exists():  # plain .json = pre-gzip download
            return
        end = iso(m["settlement_ts"] if m.get("settlement_ts") else m["close_time"]) + 3600
        path = (f"/historical/markets/{m['ticker']}/candlesticks" if m["source"] == "historical"
                else f"/series/{m['series']}/markets/{m['ticker']}/candlesticks")
        # A single request fails (HTTP 400) when it spans too many candles (a ~6,000-minute
        # window failed), so ask in chunks of CHUNK seconds.
        candles = []
        for a in range(iso(m["open_time"]), end, CHUNK):
            candles += get(path, start_ts=a, end_ts=min(a + CHUNK, end), period_interval=1)["candlesticks"]
        out.write_bytes(gzip.compress(json.dumps(candles).encode()))

    # 8 threads hit HTTP 429 on the historical endpoint, so use 3.
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(one, load_markets(series_list)))


if __name__ == "__main__":
    {"markets": pull_markets, "candles": pull_candles}[sys.argv[1]](sys.argv[2:] or None)
