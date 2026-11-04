"""Live logger: record the full order book and every trade of chosen ATP matches while they are played.

Usage:
    python -m src.live list                 # open matches with last price and volume
    python -m src.live all                  # log every match that is trading (Ctrl-C to stop)
    python -m src.live SHEKOV HANSTR        # log only open matches whose ticker contains one of these
    python -m src.live note "break, Sheng"  # add a timestamped note (e.g. a score event) to today's log
Scores: a background thread polls ESPN's free scoreboard every SCORE_EVERY seconds and logs each change to scores.jsonl (decisions D24).
Output: data/raw/kalshi/live/<UTC date>/<event>.jsonl, one line per snapshot or batch of new trades, plus notes.txt.
Uses Kalshi's public order-book and trade endpoints (no key). The book is polled every CYCLE seconds, which is
inside the ~20 requests/s read limit: 3 threads give about 10 requests/s, so with many markets a cycle simply takes
longer than CYCLE (each line records the time its request was sent, so the real spacing is visible). In "all" mode
a market is polled while its volume rose in the last LIVE_MIN minutes (checked every 30 s from one list request,
which is also logged as _market_list.jsonl). Markets not trading yet but dated today, yesterday or tomorrow get a
full book snapshot every REFRESH seconds, so pre-match books are recorded without any input. Raw logs are never edited.
"""
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests

from src.kalshi import get

LIVE = Path("data/raw/kalshi/live")
CYCLE = 2.0  # target seconds between polls of each market
LIVE_MIN = 10  # "all" mode: keep polling a market this many minutes after its volume last rose
SCORE_URL = "https://site.api.espn.com/apis/site/v2/sports/tennis/atp/scoreboard"  # ESPN's public, undocumented score feed
SCORE_EVERY = 5  # seconds between score polls
REFRESH = 30  # "all" mode: seconds between market-list refreshes and pre-match book snapshots


def now():
    """Current UTC time as an ISO string with microseconds."""
    return datetime.now(timezone.utc).isoformat()


def open_markets():
    """All open tour-level ATP match-winner markets (list of dicts). Output includes ticker, event_ticker, bid/ask, volume."""
    out, cursor = [], None
    while True:
        p = get("/markets", series_ticker="KXATPMATCH", status="open", limit=1000, cursor=cursor)
        out += p["markets"]
        cursor = p.get("cursor")
        if not cursor:
            return out


def log_dir():
    """Today's (UTC) log folder, created if needed."""
    d = LIVE / datetime.now(timezone.utc).strftime("%Y-%m-%d")
    d.mkdir(parents=True, exist_ok=True)
    return d


def near_today(ticker):
    """True if the match date in the ticker (e.g. 26OCT27) is within a day of today (UTC)."""
    try:
        day = datetime.strptime(ticker.split("-")[1][:7], "%y%b%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    return abs((day - datetime.now(timezone.utc)).days) <= 1


def poll(m, seen, since):
    """One poll of one market: the full order book and any trades newer than `since` (unix seconds).

    Returns a list of log records. `seen` is the set of trade ids already logged (so a trade is stored once).
    """
    t0 = now()
    recs = [{"ts": t0, "ticker": m, "book": get(f"/markets/{m}/orderbook")["orderbook_fp"]}]
    new = [t for t in get("/markets/trades", ticker=m, min_ts=int(since), limit=1000)["trades"] if t["trade_id"] not in seen]
    seen.update(t["trade_id"] for t in new)
    if new:
        recs.append({"ts": now(), "ticker": m, "trades": new})
    return recs


def scores():
    """Forever: poll the ESPN scoreboard and append each match whose data changed to <today>/scores.jsonl (time we saw it + raw match record).

    The score time is when WE saw the change, so it includes ESPN's own delay (unknown; check against a match you watch).
    Runs in a background thread; a failed request is skipped. Only men's singles matches are kept.
    """
    last = {}
    while True:
        try:
            ev = requests.get(SCORE_URL, timeout=10).json().get("events", [])
            t = now()
            with open(log_dir() / "scores.jsonl", "a") as f:
                for e in ev:
                    for g in e.get("groupings", []):
                        if "Men's Singles" not in g["grouping"]["displayName"]:
                            continue
                        for c in g["competitions"]:
                            blob = json.dumps(c, sort_keys=True)
                            if last.get(c["id"]) != blob and c["status"]["type"]["state"] != "pre":
                                f.write(json.dumps({"ts": t, "tournament": e["name"], "match": c}) + "\n")
                            last[c["id"]] = blob
        except Exception as err:
            print("score poll failed:", err, flush=True)
        time.sleep(SCORE_EVERY)


def run(patterns):
    """Log markets until interrupted: those matching `patterns`, or every trading market if patterns == ["all"]."""
    allmode = patterns == ["all"]
    pick = lambda ms: [m for m in ms if allmode or any(p.upper() in m["ticker"] for p in patterns)]
    mk = pick(open_markets())
    if not mk:
        sys.exit("no open markets match " + " ".join(patterns))
    vol, last_up, seen, since, files, listed = {}, {}, {}, {}, {}, 0.0

    def write(ev, r):
        """Append one record to today's log file for the event. A file is opened once and kept open (flushed every cycle); keyed by path so a new UTC day starts a new file."""
        path = log_dir() / f"{ev}.jsonl"
        if path not in files:
            files[path] = open(path, "a")  # noqa: SIM115  (long-lived on purpose: one handle per match and day)
        files[path].write(json.dumps(r) + "\n")

    threading.Thread(target=scores, daemon=True).start()
    with ThreadPoolExecutor(3) as pool:
        while True:
            start = time.time()
            if start - listed >= REFRESH:  # one request lists every open market: use it to see who is trading
                listed, mk = start, pick(open_markets())
                snap = {m["ticker"]: [m.get("yes_bid_dollars"), m.get("yes_ask_dollars"), m.get("last_price_dollars"), m.get("volume_fp")] for m in mk}
                write("_market_list", {"ts": now(), "markets": snap})
                for m in mk:
                    v = float(m.get("volume_fp") or 0)
                    if v > vol.get(m["ticker"], v):
                        last_up[m["ticker"]] = start
                    vol[m["ticker"]] = v
                if allmode:  # pre-match snapshots: books of markets that are not being polled every cycle
                    idle = [m["ticker"] for m in mk if start - last_up.get(m["ticker"], 0) >= LIVE_MIN * 60 and near_today(m["ticker"])]
                    for r in pool.map(lambda t: {"ts": now(), "ticker": t, "book": get(f"/markets/{t}/orderbook")["orderbook_fp"]}, idle):
                        write(r["ticker"].rsplit("-", 1)[0], r)
            tickers = [m["ticker"] for m in mk if not allmode or start - last_up.get(m["ticker"], 0) < LIVE_MIN * 60]
            for t in tickers:
                seen.setdefault(t, set()); since.setdefault(t, start - 60)
            # trades are requested from 5 s before the last poll so none are missed; duplicates are skipped by id
            for recs in pool.map(lambda t: poll(t, seen[t], since[t] - 5), tickers):
                for r in recs:
                    write(r["ticker"].rsplit("-", 1)[0], r)
            for f in files.values():
                f.flush()
            for t in tickers:
                since[t] = start
            if tickers:
                print(f"{now()[11:19]} polled {len(tickers)} markets in {time.time() - start:.1f}s", flush=True)
            time.sleep(max(0.0, CYCLE - (time.time() - start)))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["list"]:
        for m in sorted(open_markets(), key=lambda m: m["ticker"]):
            print(m["ticker"], m.get("yes_bid_dollars"), m.get("yes_ask_dollars"), "vol", m.get("volume_fp"))
    elif a[:1] == ["note"]:
        with open(log_dir() / "notes.txt", "a") as f:
            f.write(f"{now()}\t{' '.join(a[1:])}\n")
    elif a:
        run(a)
    else:
        sys.exit(__doc__)
