"""Live order-book collector. Read-only: polls public order books and writes raw snapshots; never calls a trading or portfolio endpoint.

Run from the project root: PYTHONPATH=src python3 -m tdm.io.collector [--window-days 10] [--interval 30] [--idle 300] [--max-minutes N]
Every `interval` seconds it polls GET /markets/orderbooks (<= 100 tickers per call) for every open outright market whose event closes within
`window_days`, and every open match market closing within 2 days. With nothing to poll it sleeps `idle` seconds and rediscovers.
Raw snapshots: data/raw/kalshi_book/<UTC date>.jsonl, one line per call: {"ts": epoch seconds, "response": raw response}. Gaps and restarts: collector.log.
"""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from tdm.io import kalshi_client as k

OUT = Path('data/raw/kalshi_book')
OUTRIGHT = ['KXATP', 'KXWTA']
MATCH = ['KXATPMATCH', 'KXWTAMATCH']
ts = lambda x: datetime.fromisoformat(x.replace('Z', '+00:00')).timestamp()


def log(msg):
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / 'collector.log').open('a') as f:
        f.write(f'{datetime.now(timezone.utc).isoformat()} {msg}\n')


def targets(window_days):
    """Tickers to poll now: open outright markets closing within window_days and open match markets closing within 2 days."""
    now, tickers = time.time(), []
    for series, days in [(s, window_days) for s in OUTRIGHT] + [(s, 2) for s in MATCH]:
        for _, ms in k.pages('/markets', 'markets', series_ticker=series, status='open', limit=1000):
            tickers += [m['ticker'] for m in ms if ts(m['close_time']) - now <= days * 86400]
    return tickers


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--window-days', type=float, default=10)
    a.add_argument('--interval', type=float, default=30)
    a.add_argument('--idle', type=float, default=300)
    a.add_argument('--max-minutes', type=float, default=None)
    a = a.parse_args()
    log(f'start window_days={a.window_days} interval={a.interval} idle={a.idle}')
    t_end = time.time() + a.max_minutes * 60 if a.max_minutes else None
    tickers, refreshed = [], 0
    while t_end is None or time.time() < t_end:
        t0 = time.time()
        try:
            if t0 - refreshed > 600 or not tickers:  # rediscover the open markets every 10 minutes
                tickers, refreshed = targets(a.window_days), t0
                log(f'discovered {len(tickers)} tickers')
            if not tickers:
                time.sleep(a.idle)
                continue
            path = OUT / f'{datetime.now(timezone.utc):%Y-%m-%d}.jsonl'
            with path.open('a') as f:
                for i in range(0, len(tickers), 100):
                    r = k.get('/markets/orderbooks', tickers=tickers[i:i + 100])
                    f.write(json.dumps({'ts': time.time(), 'response': r}) + '\n')
        except Exception as e:  # keep running; the gap is visible in the log
            log(f'error {type(e).__name__}: {e}')
            time.sleep(a.interval)
        time.sleep(max(0, a.interval - (time.time() - t0)))
    log('stop')


if __name__ == '__main__':
    main()
