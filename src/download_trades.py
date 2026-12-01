"""Download Kalshi trade tapes (no candles) for Challenger (2026+) and WTA (2025-06+) match markets.

- Output: data/raw/kalshi/trades_challenger/<ticker>.json.gz and trades_wta/<ticker>.json.gz (raw trade list as returned).
- Events (both markets of a match) are shuffled with a fixed seed, so a partial download is an unbiased sample.
- Existing files (also in data/raw/kalshi/trades/) are skipped; writes are atomic; 3 threads; retries via download_challenger.get.
Usage (project root): nohup python3 src/download_trades.py >> /tmp/dl.log 2>&1 &
"""
import gzip
import json
import random
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from download_challenger import RAW, get, ts

LISTS = RAW.parent / "kalshi_tdm" / "match_lists"


# Args: path (str), series (str).  Returns: list[dict] of market dicts, source added ("historical"/"live").
# Modifies: nothing.  Goal: read a saved market list (json list or jsonl of pages) into a flat list of markets.
def read_markets(series, source):
    f = RAW / f"markets_{series}_{source}.json"
    if f.exists():
        ms = json.loads(f.read_text())
    else:
        short = "hist" if source == "historical" else "live"
        with open(LISTS / f"{series}_{short}.jsonl") as list_file:
            ms = [m for line in list_file for m in json.loads(line)["markets"]]
    return [{**m, "source": source} for m in ms]


# Args: m (dict) market with ticker, open_time, source, settlement_ts/close_time; folder (Path) output dir.
# Returns: None.  Modifies: writes folder/<ticker>.json.gz atomically (tmp file then rename).
# Goal: page through the trades of one market and save them raw.
def fetch(m, folder):
    t = m["ticker"]
    out = folder / f"{t}.json.gz"
    start = ts(m["open_time"])
    end = ts(m.get("settlement_ts") or m["close_time"]) + 3600
    trades, cursor = [], None
    while True:
        p = get("/historical/trades" if m["source"] == "historical" else "/markets/trades", ticker=t, min_ts=start,
                max_ts=end, limit=1000, cursor=cursor)
        trades += p["trades"]
        cursor = p.get("cursor")
        if not cursor:
            break
    tmp = out.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(json.dumps(trades).encode()))
    tmp.rename(out)


# Args: series (str), since (str ISO date), folder (Path).  Returns: list[dict] markets to download, event-grouped, events shuffled.
# Modifies: creates folder.  Goal: filter (open_time>=since, result yes/no, not on disk), dedupe (historical wins), shuffle events.
def plan(series, since, folder):
    folder.mkdir(exist_ok=True)
    seen, events = set(), defaultdict(list)
    for source in ["historical", "live"]:
        for m in read_markets(series, source):
            t = m["ticker"]
            if t in seen or m["open_time"] < since or m["result"] not in ("yes", "no"):
                continue
            seen.add(t)
            if not (folder / f"{t}.json.gz").exists() and not (RAW / "trades" / f"{t}.json.gz").exists():
                events[m["event_ticker"]].append(m)
    keys = sorted(events)
    random.Random(0).shuffle(keys)
    return [m for k in keys for m in events[k]]


if __name__ == "__main__":
    jobs = []
    for series, since, name in [("KXATPCHALLENGERMATCH", "2026-01-01", "trades_challenger"),
                                ("KXWTAMATCH", "2025-06-01", "trades_wta")]:
        folder = RAW / name
        todo = plan(series, since, folder)
        print(series, len(todo), "markets to download", flush=True)
        jobs += [(m, folder) for m in todo]
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda j: fetch(*j), jobs))
    print("done")
