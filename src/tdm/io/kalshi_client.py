"""Read-only Kalshi market-data client (public endpoints only). Never calls a trading or portfolio endpoint.

Endpoints checked against docs.kalshi.com on 2026-11-26: GET /series, /events, /markets, /markets/{ticker}/orderbook,
/series/{series}/markets/{ticker}/candlesticks (<= 5,000 periods per request, period_interval 1, 60 or 1440),
/historical/cutoff, /historical/markets, /historical/markets/{ticker}/candlesticks, /historical/trades.
The docs do not state whether a key is needed for these; every call here is unauthenticated.
"""
import random
import time

import requests

BASE = 'https://external-api.kalshi.com/trade-api/v2'
SESSION = requests.Session()
PACE_S = 0.05  # pause after each successful request; a caller that must stay at 1 request per second sets this to 1.0


def get(path, retries=8, base_s=1.0, **params):
    """GET one endpoint and return parsed JSON. Exponential backoff with jitter on 429, 5xx and dropped connections."""
    params = {k: v for k, v in params.items() if v is not None}
    for attempt in range(retries):
        try:
            r = SESSION.get(BASE + path, params=params, timeout=30)
        except requests.ConnectionError:
            r = None
        if r is not None and r.status_code != 429 and r.status_code < 500:
            r.raise_for_status()
            time.sleep(PACE_S)
            return r.json()
        time.sleep(min(base_s * 2 ** attempt, 60) * (0.5 + random.random()))  # 429 may carry no Retry-After header
    raise RuntimeError(f'giving up on {path} {params}')


def pages(path, key, **params):
    """Yield (raw response, items) for every page of a cursor-paginated list endpoint."""
    cursor = None
    while True:
        r = get(path, cursor=cursor, **params)
        yield r, r[key]
        cursor = r.get('cursor')
        if not cursor:
            return


def cutoff():
    """Historical cutoff timestamps. Settled markets and candlesticks older than market_settled_ts are served only under /historical."""
    return get('/historical/cutoff')
