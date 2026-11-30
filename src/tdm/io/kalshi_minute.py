"""B4: 1-minute candles and trades for the in-scope outright markets (reports/in_scope_events.csv), saved raw.
- Candles: data/raw/kalshi_tdm/candles_1m/<ticker>.json.gz; trades: data/raw/kalshi_tdm/trades/<ticker>.json.gz.
- Window per market: open_time to close_time + 1h (same as the hourly files). Files are written once, never overwritten.
- Tier routing: a market in the historical list uses /historical endpoints, otherwise live. Live markets must open after the cutoff.
- A market that cannot be fetched is logged with a reason in reports/b4_minute_gaps.csv (and gets no file, so a rerun retries it).
Run from the project root: PYTHONPATH=src python3 -m tdm.io.kalshi_minute
"""
import csv
import gzip
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from tdm.io import kalshi_client as k
from tdm.io import kalshi_ingest as ki

CANDLES = ki.RAW / 'candles_1m'
TRADES = ki.RAW / 'trades'
GAPS = Path('reports/b4_minute_gaps.csv')
CHUNK_MIN = 4000  # minutes per candle request; the API limit is 5,000 periods


# Args: start_ts (int) unix seconds; end_ts (int) unix seconds; chunk_min (int) minutes per request.
# Returns: list[tuple[int, int]], inclusive (start, end) second pairs, contiguous and non-overlapping.
# Modifies: nothing.
# Goal: split a time span into candle requests under the period limit. end_period_ts is minute-aligned and both ends are inclusive on the API
# (tested 2026-11-28), so each chunk ends 1 s before the next starts; no candle is returned twice.
def chunk_ranges(start_ts, end_ts, chunk_min=CHUNK_MIN):
    step = chunk_min * 60
    return [(a, min(a + step - 1, end_ts)) for a in range(start_ts, end_ts + 1, step)]


# Args: market (dict) raw market with '_tier' ('hist'/'live'), '_series', 'ticker', 'open_time', 'close_time'.
# Returns: tuple[int, int], (start_ts, end_ts) unix seconds of the download window.
# Modifies: nothing.
# Goal: one window for candles and trades: open_time to close_time + 1 hour (as the hourly files).
def window(market):
    return ki.ts(market['open_time']), ki.ts(market['close_time']) + 3600


# Args: market (dict) as in window().
# Returns: str, candle endpoint path for the market's tier.
# Modifies: nothing.
# Goal: route to /historical or the live series endpoint.
def candle_path(market):
    if market['_tier'] == 'hist':
        return f"/historical/markets/{market['ticker']}/candlesticks"
    return f"/series/{market['_series']}/markets/{market['ticker']}/candlesticks"


# Args: market (dict) as in window().
# Returns: str, one of 'saved', 'exists'.
# Modifies: writes CANDLES/<ticker>.json.gz (list of candlesticks exactly as received; [] if the market never traded).
# Goal: download all 1-minute candles of one market in chunks under 5,000 periods.
def save_candles(market):
    out = CANDLES / f"{market['ticker']}.json.gz"
    if out.exists():
        return 'exists'
    start_ts, end_ts = window(market)
    candles = []
    for a, b in chunk_ranges(start_ts, end_ts):
        candles += k.get(candle_path(market), start_ts=a, end_ts=b, period_interval=1)['candlesticks']
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(gzip.compress(json.dumps(candles).encode()))
    return 'saved'


# Args: market (dict) as in window().
# Returns: str, one of 'saved', 'exists'.
# Modifies: writes TRADES/<ticker>.json.gz (list of trades exactly as received, deduplicated pages are not altered; [] if none).
# Goal: download every trade of one market (pages of 1,000) from the endpoint of its tier.
def save_trades(market):
    out = TRADES / f"{market['ticker']}.json.gz"
    if out.exists():
        return 'exists'
    start_ts, end_ts = window(market)
    path = '/historical/trades' if market['_tier'] == 'hist' else '/markets/trades'
    trades = [t for _, items in k.pages(path, 'trades', ticker=market['ticker'], min_ts=start_ts - 1, max_ts=end_ts, limit=1000) for t in items]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(gzip.compress(json.dumps(trades).encode()))
    return 'saved'


# Args: events_csv (str) path of in_scope_events.csv.
# Returns: list[dict], raw markets (with '_tier', '_series') of the in-scope events, one per ticker.
# Modifies: nothing.
# Goal: select the markets to download from the saved market lists.
def in_scope_markets(events_csv='reports/in_scope_events.csv'):
    with open(events_csv) as f:
        events = {r['event'] for r in csv.DictReader(f)}
    return [m for m in ki.outright_markets() if m['event_ticker'] in events]


# Args: market (dict) as in window(); cutoff_ts (int) unix seconds of the historical trades cutoff.
# Returns: list[tuple[str, str, str]], (ticker, kind, reason) gap rows (empty when fetched or already saved).
# Modifies: writes candle and trade files (see save_candles, save_trades).
# Goal: fetch one market; a live market opening before the cutoff, or an HTTP/retry error, is logged instead of fetched or crashing the run.
def fetch_market(market, cutoff_ts):
    ticker = market['ticker']
    if market['_tier'] == 'live' and ki.ts(market['open_time']) < cutoff_ts:
        return [(ticker, 'both', 'live market opened before the historical cutoff: data split across tiers')]
    gaps = []
    for kind, save in (('candles', save_candles), ('trades', save_trades)):
        try:
            save(market)
        except (requests.HTTPError, RuntimeError) as e:
            gaps.append((ticker, kind, str(e)[:200]))
    return gaps


if __name__ == '__main__':
    markets = in_scope_markets()
    cutoff_ts = ki.ts(k.cutoff()['trades_created_ts'])
    with ThreadPoolExecutor(3) as pool:  # 8 threads hit HTTP 429 on the historical endpoint (download_challenger.py)
        results = list(pool.map(lambda m: fetch_market(m, cutoff_ts), markets))
    gaps = [g for r in results for g in r]
    GAPS.parent.mkdir(parents=True, exist_ok=True)
    with GAPS.open('w', newline='') as f:
        csv.writer(f).writerows([('ticker', 'kind', 'reason'), *gaps])
    print(len(markets), 'markets,', len(gaps), 'gaps', file=sys.stderr)
