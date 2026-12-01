"""Analysis A, P1 close-out: coverage of tennis outright events, tournament-matched match markets, and the draw-release record.

Run from the project root: PYTHONPATH=src python3 -m tdm.analysis.a_coverage.
Writes reports/coverage_events.csv + coverage_manifest.md (every outright event, no usability screen, Slam/1000 scope as a column),
reports/match_link.csv (A6: match markets linked to each outright event by tournament name, not dates) and reports/draw_release.csv (A7).
Kill criterion 1 is restated as a count of in-scope (ATP+WTA Slam or 1000) events with candles. No treatment rule or filter is chosen here.
"""
import gzip
import json
import re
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
WTA_500 = ('Strasbourg', 'Stuttgart', 'London', 'Berlin', 'Eastbourne', 'Bad Homburg', 'Washington', 'Monterrey', 'Guadalajara', 'Ningbo', 'Tokyo', 'Singapore')
AS_OF = pd.Timestamp('2026-11-27')  # events closing on or before this date count as settled or closed
MIN_TOURNAMENTS = 10  # kill criterion 1 (config/default.yaml kill.min_tournaments)
SLAM_DRAW = 128  # singles draw size of a Slam, both tours; other tiers vary by tournament and year, so they are left blank (not guessed)
SLAM_NAMES = ('australian open', 'french open', 'us open', 'wimbledon')
# Words removed from a tournament name so outright titles ("2026 ATP Madrid Open") and match rules ("2026 ATP Madrid") reduce to the same place key.
NAME_NOISE = {'atp', 'wta', 'nitto', 'men', 'mens', 'women', 'womens', 'singles', 'tennis', 'winner', 'champion', 'championship', 'bnp', 'paribas', 'masters'}
ROUND_WORDS = re.compile(r'\b(round of \d+|round \d|quarterfinal|semifinal|semi finals|final|group [ab]|group stage|round)\b.*$|\bqualif.*$', re.I)


# Args: c (dict), one candle; obj (str), 'yes_bid' or 'yes_ask'; f (str), 'close'.
# Returns: float or None, the price in dollars, None if the field is null.
# Modifies: nothing.
# Goal: read a candle price under both schemas (live: *_dollars, historical: plain).
def val(c, obj, f):
    x = c[obj].get(f + '_dollars') if f + '_dollars' in c[obj] else c[obj].get(f)
    return None if x is None else float(x)


# Args: ticker (str), market ticker with a saved hourly candle file.
# Returns: dict, candle count, hours with volume, contracts, hours with a two-sided quote, median bid-ask spread (NaN if never quoted).
# Modifies: nothing (reads data/raw/kalshi_tdm/candles_60m).
# Goal: per-market liquidity summary used as event-level columns.
def market_stats(ticker):
    c = json.loads(gzip.decompress((ki.RAW / 'candles_60m' / f'{ticker}.json.gz').read_bytes()))
    vol = np.array([float(x.get('volume_fp', x.get('volume', 0)) or 0) for x in c])
    bid = np.array([val(x, 'yes_bid', 'close') if val(x, 'yes_bid', 'close') is not None else np.nan for x in c])
    ask = np.array([val(x, 'yes_ask', 'close') if val(x, 'yes_ask', 'close') is not None else np.nan for x in c])
    ok = (bid > 0) & (ask < 1) & (ask > bid)  # a two-sided, non-crossed quote
    return dict(candles=len(c), hours_traded=int((vol > 0).sum()), contracts=float(vol.sum()), quoted_hours=int(ok.sum()),
                median_spread=float(np.median((ask - bid)[ok])) if ok.any() else np.nan)


# Args: title (str), outright event title; series (str), series ticker.
# Returns: tuple (tour, level), tour 'ATP'/'WTA', level one of Slam, 1000, Finals, 500, 250.
# Modifies: nothing.
# Goal: label an outright event by tour (from the series ticker) and tier (from place keywords above).
def tour_level(title, series):
    tour = 'WTA' if re.search(r'WTA|WOMEN', series) else 'ATP'
    t1000, t500 = (WTA_1000, WTA_500) if tour == 'WTA' else (ATP_1000, ATP_500)
    has = lambda ks: any(k in title for k in ks)  # noqa: E731
    level = 'Slam' if has(SLAMS) else '1000' if has(t1000) else 'Finals' if has(SEASON_FINALS) else '500' if has(t500) else '250'
    return tour, level


# Args: name (str), a tournament name, e.g. '2026 ATP Madrid Open' or 'ATP Almaty round of 32'; may be empty or None.
# Returns: str, lower-case place key without year, tour, gender, round words, e.g. 'madrid'; 'season finals' for the tour finals; '' if empty.
# Modifies: nothing.
# Goal: make outright event names and match-market rule names comparable.
def place_key(name):
    t = ROUND_WORDS.sub('', (name or '').replace('-', ' ')).lower()
    t = re.sub(r"[^a-z0-9' ]", ' ', t).replace("'s", '')
    if 'finals' in t and not any(x in t for x in ('next gen', 'qualif')):
        return 'season finals'
    words = [w for w in t.split() if w not in NAME_NOISE and not re.fullmatch(r'20\d\d', w)]
    if not any(x in ' '.join(words) for x in SLAM_NAMES):
        words = [w for w in words if w != 'open']  # 'Madrid Open' = 'Madrid'; 'US Open' keeps its name
    return ' '.join(words)


# Args: market (dict), a match market with rules_secondary and rules_primary text.
# Returns: tuple (year (str), key (str)) or None if the rules do not name a main-draw tournament (qualifying rounds, undated reschedules).
# Modifies: nothing.
# Goal: the tournament a match market belongs to, read from its rules text. Main series: rules_secondary 'the match ... in the 2026 Wimbledon Men Singles Semifinal after a
# ball'. Rules_primary is the fallback for the lists that have no rules_secondary: French Open 'advances past the round of 128 in the 2025 French Open Men Singles, then',
# Dubai 'is a 2025 winner of the semifinal of WTA Dubai, then'.
def match_tournament(market):
    tries = ((market.get('rules_secondary'), r'in the (20\d\d) (.*?) (?:after a ball|professional tennis tournament)'),
             (market.get('rules_primary'), r'in the (20\d\d) (.*?), then'), (market.get('rules_primary'), r'a (20\d\d) winner of the \w+ of (.*?), then'))
    for text, pattern in tries:
        r = re.search(pattern, text or '')
        if r:
            return None if re.search('qualif', r.group(2), re.I) else (r.group(1), place_key(r.group(2)))
    return None


# Args: mt (DataFrame) match table with columns event, year, key (None when the rules name no tournament); us_open_events (set[str]) match event tickers whose Kalshi
#       milestone is tournament 'US Open Singles' in 2025.
# Returns: DataFrame, copy of mt in which (a) markets without a tournament in a US Open 2025 milestone event get year '2025' and key 'us open' (the August 2025 rules say
#          'originally scheduled for <date>' instead of the tournament), and (b) a market without a tournament takes the tournament of the other market of its event.
# Modifies: nothing.
# Goal: link at event level and by milestone: one named market is enough to place both markets of a match, and the milestone places the August 2025 US Open matches.
def link_by_event_and_milestone(mt, us_open_events):
    mt = mt.copy()
    mt.loc[mt.key.isna() & mt.event.isin(us_open_events), ['year', 'key']] = ('2025', 'us open')
    mt[['year', 'key']] = mt.groupby('event')[['year', 'key']].transform('first')  # 'first' skips nulls
    return mt


# Args: none.
# Returns: DataFrame, one row per match market (ticker) with tour, player (yes_sub_title), year, key (or None), match_date (from the event ticker, e.g. 26AUG25; the
#          French Open tickers carry no date, so the close date is used), event.
# Modifies: nothing (reads the saved match lists via kalshi_match.match_market_lists and the milestone table data/processed/kalshi/kalshi_milestones.csv.gz).
# Goal: all ATP and WTA match markets on disk in one table for tournament linking.
def match_table():
    from tdm.io import kalshi_milestones as kms  # local imports: kalshi_match imports this module
    from tdm.io.kalshi_match import match_market_lists
    rows = []
    for m in match_market_lists().values():
        year_key = match_tournament(m)
        date = re.search(r'-(\d\d[A-Z]{3}\d\d)', m['event_ticker'])
        rows.append(dict(ticker=m['ticker'], event=m['event_ticker'], player=m.get('yes_sub_title'), tour=m['_tour'], year=year_key and year_key[0], key=year_key and year_key[1],
                         match_date=pd.to_datetime(date.group(1), format='%y%b%d') if date else pd.Timestamp(m['close_time'][:10])))
    us_open = set(kms.us_open_2025_preview(pd.read_csv(kms.OUT)).event_ticker)
    return link_by_event_and_milestone(pd.DataFrame(rows), us_open)


# Args: g (DataFrame), event table indexed by event ticker with columns tour, title, sub_title, close_date; mt (DataFrame), from match_table().
# Returns: DataFrame, per outright event: place key, match events and markets with the same tour, year and place key, first and last match date, unmatched reason.
# Modifies: nothing.
# Goal: A6, link each outright event to its match markets by tournament identity (name and year), not by date window.
def link_matches(g, mt):
    out = []
    for ev, r in g.iterrows():
        key = place_key(r.sub_title if re.match(r'20\d\d ', r.sub_title) else r.title)  # 2025 events have a date ('On Feb 22, 2025') in sub_title, so use the title
        year = str(r.close_date.year)
        hit = mt[(mt.tour == r.tour) & (mt.year == year) & (mt.key == key)] if key else mt.iloc[0:0]
        reason = ''
        if hit.empty:
            reason = ('no place key' if not key else 'no match markets on disk before 2025-06-18' if r.close_date < pd.Timestamp('2025-06-18')
                      else 'event not yet closed' if r.close_date > AS_OF else 'no match market names this tournament and year')
        out.append(dict(event=ev, tour=r.tour, level=r.level, year=year, place_key=key, match_events=hit.event.nunique(), match_markets=len(hit),
                        first_match=hit.match_date.min(), last_match=hit.match_date.max(), unmatched_reason=reason))
    return pd.DataFrame(out)


# Args: d (DataFrame), one row per outright market with columns event, ticker, open (ISO time); g (DataFrame), event table (index event, column level).
# Returns: DataFrame, per event: first market open time (draw-release proxy), markets opened that UTC day, total markets, draw size (Slams only), blank draw-release and listing-round columns.
# Modifies: nothing.
# Goal: A7, record when each event first opened and how many markets existed then, without choosing a treatment rule.
def draw_release(d, g):
    d = d.assign(open_ts=pd.to_datetime(d.open, format='ISO8601', utc=True))
    out = []
    for ev, x in d.groupby('event'):
        first = x.open_ts.min()
        out.append(dict(event=ev, first_open=first.isoformat(), markets_open_first_day=int((x.open_ts < first.normalize() + pd.Timedelta(days=1)).sum()),
                        markets_total=len(x), draw_size=SLAM_DRAW if g.level[ev] == 'Slam' else pd.NA, draw_release_date=pd.NA, listing_round=pd.NA))
    return pd.DataFrame(out).astype({'draw_size': 'Int64'})


def main():
    ms = ki.outright_markets()
    ev = {e['event_ticker']: e for e in ki.outright_events()}
    d = pd.DataFrame([{'event': m['event_ticker'], 'ticker': m['ticker'], 'open': m['open_time'], 'close': m['close_time'], **market_stats(m['ticker'])} for m in ms])
    g = d.groupby('event').agg(markets=('ticker', 'count'), open=('open', 'min'), close=('close', 'max'), contracts=('contracts', 'sum'),
                               markets_with_candles=('candles', lambda x: int((x > 0).sum())), traded_markets=('hours_traded', lambda x: int((x > 0).sum())),
                               median_hours_traded=('hours_traded', 'median'), median_spread=('median_spread', 'median'))
    g['title'] = [ev[i]['title'] for i in g.index]
    g['sub_title'] = [ev[i].get('sub_title') or '' for i in g.index]
    g[['tour', 'level']] = [tour_level(t, ev[i]['series_ticker']) for i, t in zip(g.index, g.title)]
    g['close_date'] = pd.to_datetime(g.close, format='ISO8601', utc=True).dt.tz_localize(None).dt.normalize()
    g['in_scope'] = g.level.isin(['Slam', '1000'])  # Slam/1000 scope flag, not a filter
    g['settled_or_closed'] = g.close_date <= AS_OF
    g = g.sort_values('close')
    REPORTS.mkdir(exist_ok=True)
    cols = ['tour', 'level', 'in_scope', 'settled_or_closed', 'title', 'markets', 'markets_with_candles', 'traded_markets', 'median_hours_traded', 'contracts', 'median_spread', 'open', 'close']
    g[cols].to_csv(REPORTS / 'coverage_events.csv')
    link = link_matches(g, match_table())
    link.to_csv(REPORTS / 'match_link.csv', index=False)
    draw_release(d, g).to_csv(REPORTS / 'draw_release.csv', index=False)

    done = g[g.settled_or_closed]
    n_scope = int((done.in_scope & (done.markets_with_candles > 0)).sum())
    L = ['# Coverage manifest: tennis outright events', '', f'{len(g)} outright events, {len(d)} markets from hourly candles (`data/raw/kalshi_tdm/`); no usability screen. '
         f'"Settled or closed" means close date on or before {AS_OF.date()} ({len(done)} events). In scope (D3) = ATP or WTA Slam or 1000 level; 250, 500 and Finals are kept and labelled.', '',
         f'Kill criterion 1: {n_scope} in-scope settled or closed events with candles (ATP {int(((done.tour == "ATP") & done.in_scope & (done.markets_with_candles > 0)).sum())}, '
         f'WTA {int(((done.tour == "WTA") & done.in_scope & (done.markets_with_candles > 0)).sum())}) against a minimum of {MIN_TOURNAMENTS}.', '',
         '## Events by tour, level and year (settled or closed)', '', '| Tour | Level | Year | Events | Markets | Contracts |', '|---|---|---|---|---|---|']
    for (t, lv, y), x in done.groupby(['tour', 'level', done.close_date.dt.year]):
        L.append(f'| {t} | {lv} | {y} | {len(x)} | {int(x.markets.sum())} | {x.contracts.sum():,.0f} |')
    L += ['', 'Per-event volume, markets and distinct traded hours are columns of `reports/coverage_events.csv`. Match links: `reports/match_link.csv`; draw record: `reports/draw_release.csv`.']
    (REPORTS / 'coverage_manifest.md').write_text('\n'.join(L) + '\n')
    print('\n'.join(L[:12]))
    print(link[link.match_markets == 0].unmatched_reason.value_counts().to_string())


if __name__ == '__main__':
    main()
