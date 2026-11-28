"""Download Kalshi ATP Challenger candles and trades (markets opened 2025-01-01 or later) into data/raw/kalshi/.

Usage (from the project root): python3 src/download_challenger.py
Reads the saved market lists markets_KXATPCHALLENGERMATCH_{live,historical}.json. Writes candles/<ticker>.json.gz and
trades/<ticker>.json.gz (same layout as the ATP files). Existing files are never downloaded again.
Endpoints (checked against docs.kalshi.com, 2026-11-17): GET /markets/trades and /historical/trades (ticker, min_ts, max_ts,
limit<=1000, cursor); candles as in the ATP download.
"""
import calendar
import gzip
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

BASE = "https://external-api.kalshi.com/trade-api/v2"
RAW = Path("data/raw/kalshi")
SERIES = "KXATPCHALLENGERMATCH"
CHUNK = 3000 * 60  # seconds per candle request (longer windows return HTTP 400)
ts = lambda s: calendar.timegm(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S"))


def get(path, **params):
    for attempt in range(12):
        try:
            r = requests.get(BASE + path, params=params, timeout=30)
        except requests.ConnectionError:
            time.sleep(min(2 ** attempt, 60))
            continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(min(2 ** attempt, 60))
            continue
        r.raise_for_status()
        time.sleep(0.1)
        return r.json()
    raise RuntimeError(f"giving up on {path}")


def one(m):
    t, hist = m["ticker"], m["source"] == "historical"
    start = ts(m["open_time"])
    end = ts(m["settlement_ts"] if m.get("settlement_ts") else m["close_time"]) + 3600
    out = RAW / "candles" / f"{t}.json.gz"
    if not out.exists():
        path = f"/historical/markets/{t}/candlesticks" if hist else f"/series/{SERIES}/markets/{t}/candlesticks"
        c = []
        for a in range(start, end, CHUNK):
            c += get(path, start_ts=a, end_ts=min(a + CHUNK, end), period_interval=1)["candlesticks"]
        out.write_bytes(gzip.compress(json.dumps(c).encode()))
    out = RAW / "trades" / f"{t}.json.gz"
    if not out.exists():
        trades, cursor = [], None
        while True:
            p = get("/historical/trades" if hist else "/markets/trades", ticker=t, min_ts=start, max_ts=end, limit=1000,
                    cursor=cursor)
            trades += p["trades"]
            cursor = p.get("cursor")
            if not cursor:
                break
        out.write_bytes(gzip.compress(json.dumps(trades).encode()))


if __name__ == "__main__":
    (RAW / "candles").mkdir(exist_ok=True)
    (RAW / "trades").mkdir(exist_ok=True)
    seen, markets = set(), []
    for source in ["historical", "live"]:  # a ticker in both lists keeps the historical copy
        for m in json.loads((RAW / f"markets_{SERIES}_{source}.json").read_text()):
            if m["ticker"] not in seen and m["open_time"] >= "2025-01-01":
                seen.add(m["ticker"])
                markets.append({**m, "source": source})
    print(len(markets), "markets")
    with ThreadPoolExecutor(3) as pool:  # 8 threads hit HTTP 429 on the historical endpoint
        list(pool.map(one, markets))
