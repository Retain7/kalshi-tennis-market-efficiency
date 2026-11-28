"""Analysis A, P1 version: coverage manifest of tennis outright events (from hourly candles) and the go/no-go check.

Run from the project root: python3 -m tdm.analysis.a_coverage   (with PYTHONPATH=src). Writes reports/coverage_manifest.md and reports/coverage_events.csv.
Usable outright event: at least MIN_MARKETS markets that each trade in at least MIN_HOURS distinct hours (thresholds are reported at several levels).
Match counts are by date window only (any tournament), not tournament-matched; tournament matching is a P3 task.
"""
import gzip
import json
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from tdm.io import kalshi_ingest as ki

REPORTS = Path('reports')
SLAMS = ('Australian Open', 'French Open', 'Wimbledon', 'US Open')
# Tier by place keyword and tour (ATP and WTA calendars 2025-26, en.wikipedia.org "2025/2026 ATP/WTA Tour"). Any non-Slam, non-Finals event not listed is a 250.
SEASON_FINALS = ('WTA Finals', 'ATP Finals', 'World Tour Finals', 'ATP Singles Finals')  # renamed titles like 'ATP Hamburg Finals: X vs Y' are not these
ATP_1000 = ('Madrid', 'Monte', 'Cincinnati', 'Montreal', 'Shanghai', 'Paris', 'Indian Wells', 'Miami', 'Rome')
ATP_500 = ('Doha', 'Rio', 'Dubai', 'Halle', 'London', 'Washington', 'Beijing', 'Tokyo', 'Vienna', 'Basel', 'Hamburg')
WTA_1000 = ('Qatar', 'Doha', 'Dubai', 'Indian Wells', 'Miami', 'Madrid', 'Rome', 'Toronto', 'Montreal', 'Cincinnati', 'Beijing', 'Wuhan')
WTA_500 = ('Strasbourg', 'Stuttgart', 'London', 'Berlin', 'Bad Homburg', 'Washington', 'Monterrey', 'Guadalajara', 'Ningbo', 'Tokyo', 'Singapore')
LEVELS = [(1, 8), (8, 24), (16, 24), (8, 5)]  # (MIN_MARKETS, MIN_HOURS) variants for the sensitivity table
PRIMARY = (8, 24)


def val(c, obj, f):
    """Read a candle field under either schema (live: *_dollars, *_fp; historical: plain)."""
    x = c[obj].get(f + '_dollars') if f + '_dollars' in c[obj] else c[obj].get(f)
    return None if x is None else float(x)


def market_stats(ticker):
    c = json.loads(gzip.decompress((ki.RAW / 'candles_60m' / f'{ticker}.json.gz').read_bytes()))
    vol = np.array([float(x.get('volume_fp', x.get('volume', 0)) or 0) for x in c])
    bid = np.array([val(x, 'yes_bid', 'close') if val(x, 'yes_bid', 'close') is not None else np.nan for x in c])
    ask = np.array([val(x, 'yes_ask', 'close') if val(x, 'yes_ask', 'close') is not None else np.nan for x in c])
    ok = (bid > 0) & (ask < 1) & (ask > bid)  # a two-sided, non-crossed quote
    return dict(candles=len(c), hours_traded=int((vol > 0).sum()), contracts=float(vol.sum()), quoted_hours=int(ok.sum()),
                median_spread=float(np.median((ask - bid)[ok])) if ok.any() else np.nan)


def tour_level(title, series):
    """Tour from the series ticker (renamed final-stage titles no longer say 'Women'); level is from the place keyword sets above."""
    tour = 'WTA' if re.search(r'WTA|WOMEN', series) else 'ATP'
    t1000, t500 = (WTA_1000, WTA_500) if tour == 'WTA' else (ATP_1000, ATP_500)
    has = lambda ks: any(k in title for k in ks)
    level = 'Slam' if has(SLAMS) else '1000' if has(t1000) else 'Finals' if has(SEASON_FINALS) else '500' if has(t500) else '250'
    return tour, level


def match_dates():
    """Dates of match events: ATP from the saved raw lists, WTA from the new list. Ticker date, e.g. KXATPMATCH-26AUG25VANKOV -> 2026-08-25."""
    out = {}
    for tour, files in (('ATP', [Path('data/raw/kalshi/markets_KXATPMATCH_historical.json'), Path('data/raw/kalshi/markets_KXATPMATCH_live.json')]),
                        ('WTA', [ki.RAW / 'match_lists' / 'KXWTAMATCH_hist.jsonl', ki.RAW / 'match_lists' / 'KXWTAMATCH_live.jsonl'])):
        ms = []
        for f in files:
            ms += json.load(open(f)) if f.suffix == '.json' else ki.load_pages(f, 'markets')
        ev = {m['event_ticker'] for m in ms}
        out[tour] = pd.Series(sorted(datetime.strptime(re.search(r'-(\d\d[A-Z]{3}\d\d)', e).group(1), '%y%b%d') for e in ev))
    return out


def main():
    ms = ki.outright_markets()
    ev = {e['event_ticker']: e for e in ki.outright_events()}
    rows = [{'event': m['event_ticker'], 'ticker': m['ticker'], 'tier': m['_tier'], 'open': m['open_time'], 'close': m['close_time'], **market_stats(m['ticker'])}
            for m in ms]
    d = pd.DataFrame(rows)
    g = d.groupby('event').agg(markets=('ticker', 'count'), open=('open', 'min'), close=('close', 'max'), contracts=('contracts', 'sum'),
                               traded_markets=('hours_traded', lambda x: int((x > 0).sum())), median_hours_traded=('hours_traded', 'median'),
                               median_spread=('median_spread', 'median'))
    for lo, hi in LEVELS:
        g[f'usable_{lo}x{hi}'] = d.groupby('event').hours_traded.apply(lambda x: int((x >= hi).sum()) >= lo)
    g['title'] = [ev[i]['title'] for i in g.index]
    g[['tour', 'level']] = [tour_level(t, ev[i]['series_ticker']) for i, t in zip(g.index, g.title)]
    g['close_date'] = pd.to_datetime(g.close, format='ISO8601', utc=True).dt.tz_localize(None).dt.normalize()
    md = match_dates()
    for tour in ('ATP', 'WTA'):  # match events in the 16 days before the outright closed (any tournament), as a date-window proxy
        g[f'{tour}_match_events_window'] = [int(((md[tour] <= c) & (md[tour] >= c - pd.Timedelta(days=16))).sum()) for c in g.close_date]
    g = g.sort_values('close')
    REPORTS.mkdir(exist_ok=True)
    g.drop(columns=['close_date']).to_csv(REPORTS / 'coverage_events.csv')

    settled = g[g.close_date <= pd.Timestamp('2026-11-26')]
    L = ['# Coverage manifest: tennis outright events', '', f'Generated from hourly candles; {len(g)} outright events, {len(d)} markets. Raw data: `data/raw/kalshi_tdm/`.', '',
         'Match counts are by date window (16 days before the outright closed, any tournament), not tournament-matched.', '']
    L += ['## Events by tour, level and year (settled or closed)', '', '| Tour | Level | Year | Events | With usable outright (8 markets x 24 hours) |', '|---|---|---|---|---|']
    s = settled.assign(year=settled.close_date.dt.year)
    for (t, lv, y), x in s.groupby(['tour', 'level', 'year']):
        L.append(f'| {t} | {lv} | {y} | {len(x)} | {int(x["usable_8x24"].sum())} |')
    L += ['', '## Usable events at several thresholds (markets with at least N traded hours)', '', '| Threshold | All | ATP | WTA | With match events in window (tour-matched) |', '|---|---|---|---|---|']
    for lo, hi in LEVELS:
        u = settled[settled[f'usable_{lo}x{hi}']]
        both = int(((u.tour == 'ATP') & (u.ATP_match_events_window > 0) | (u.tour == 'WTA') & (u.WTA_match_events_window > 0)).sum())
        L.append(f'| {lo} markets x {hi} hours | {len(u)} | {int((u.tour == "ATP").sum())} | {int((u.tour == "WTA").sum())} | {both} |')
    L += ['', '## Events', '', '| Event | Title | Tier | Markets | Traded markets | Median traded hours | Contracts | Median spread | Open | Close |', '|---|---|---|---|---|---|---|---|---|---|']
    tier = d.groupby('event').tier.agg(lambda x: '/'.join(sorted(set(x))))
    for i, r in g.iterrows():
        L.append(f'| {i} | {r.title} | {tier[i]} | {r.markets} | {r.traded_markets} | {r.median_hours_traded:.0f} | {r.contracts:,.0f} | '
                 f'{r.median_spread:.3f} | {r.open[:10]} | {r.close[:10]} |')
    (REPORTS / 'coverage_manifest.md').write_text('\n'.join(L) + '\n')
    print('\n'.join(L[:40]))


if __name__ == '__main__':
    main()
