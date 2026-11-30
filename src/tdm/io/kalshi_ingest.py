"""P1 discovery: save raw Kalshi responses for tennis series, events and markets. Raw files are written once and never overwritten.

Layout under data/raw/kalshi_tdm/: series_all.json (one response), events/<series>.jsonl and markets_live/<series>.jsonl and
markets_hist/<series>.jsonl (one raw response page per line, exactly as received).
"""
import gzip
import json
import re
from datetime import datetime
from pathlib import Path

from tdm.io import kalshi_client as k

RAW = Path('data/raw/kalshi_tdm')
TENNIS = re.compile(r'tennis|atp|wta|itf|challenger|wimbledon|roland|us open|australian open|davis|grand slam|masters|french open', re.I)
NOT_OUTRIGHT = re.compile(r'MATCH|SETWINNER|GTOTAL|GSPREAD|GAMETOTAL|GAMESPREAD|DOUBLES|EXACT|TOTALSETS|SSPREAD|SWEEP|ACES|^KXTT|TABLE|ITTF|PICKLE|'
                          r'NEWTAYLOR|NEWTAIPEI|PGA|GOLF|CHALLENGERS$|VALORANT|FREESTYLE|SAGRANDSLAM|FCSOUTH|CHCUTS|MUSK|TARIFF|TAX|BEZEL|HONEY|ATTEND|PRICE|'
                          r'ESPY|MENTION|RETIRE|RETURN|COMPETE|RANK|PLAYERDEAL|COACH|FIRST|SCOTTIE|SIXKINGS|DEAL|USOPENCUP|TRUMP|KITKAT|BUCKMASTER|LOW|SINNERFINISH', re.I)


def save_pages(out, path, key, **params):
    """Write every page of a cursor-paginated endpoint to a JSONL file (skip if it exists). Returns the number of items."""
    out = Path(out)
    if out.exists():
        return sum(len(json.loads(line)[key]) for line in out.open())
    out.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with out.open('w') as f:
        for raw, items in k.pages(path, key, **params):
            f.write(json.dumps(raw) + '\n')
            n += len(items)
    return n


def load_pages(path, key):
    return [x for line in Path(path).open() for x in json.loads(line)[key]]


def tennis_series():
    """Series whose ticker, title, tags or categories look like tennis, in the Sports category, with a nonzero traded volume."""
    s = json.loads((RAW / 'series_all.json').read_text())['series']
    return [x for x in s if x['category'] == 'Sports' and float(x.get('volume_fp') or 0) > 0 and TENNIS.search(
        x['ticker'] + ' ' + x['title'] + ' ' + ' '.join(x.get('tags') or []) + ' ' + ' '.join(x.get('categories') or []))]


def outright_candidates():
    return [x for x in tennis_series() if not NOT_OUTRIGHT.search(x['ticker'])]


def save_events(series):
    return save_pages(RAW / 'events' / f'{series}.jsonl', '/events', 'events', series_ticker=series, limit=200)


# Kalshi renames a tournament-winner event once the final is set ("Men's French Open Final: Zverev vs Cobolli"), so titles cannot identify outrights.
# Candidates are all events that are not match, set, game or qualifier props; an outright is then chosen by structure (see outright_events).
MATCHLIKE = re.compile(r' or .* (advances?|wins)\?$|set \d|game \d|qualif', re.I)
NOT_TOURNAMENT = ('KXDAVISCUP', 'KXLAVERCUP', 'KXUNITEDCUP', 'KXGRANDSLAM', 'KXATPGRANDSLAM', 'KXWTAGRANDSLAM', 'KXATPNATWINNER', 'KXATPNATSTAGE',
                  'KXWTANATSTAGE', 'KXWEISSENHAUS', 'KXPGLBUCH', 'KXMASTERS', 'KXUSOPEN', 'KXMASTERSCUT', 'KXTENNISEXHIBITION', 'KXEXHIBITIONMEN',
                  'KXBATTLEOFSEXES', 'KXBELCHALLGAME', 'KXATPGRANDSLAMFIELD', 'KXATPWTA', 'KXWTAROE', 'KXWTATOURNWIN', 'KXATPNOVAK25', 'KXTENNISMAJORDJOKOVIC',
                  'KXGRANDSLAMJFONSECA', 'KXCALCFO', 'KXWTASERENA', 'KXATPFINALSQUAL', 'KXWTAFINALSQUAL', 'KXDAVISCUPADVANCE')


def candidate_events():
    """Events under the candidate series that are not match-like props, excluding team, golf, chess and prop series."""
    rows = []
    for p in sorted((RAW / 'events').glob('*.jsonl')):
        rows += [e for e in load_pages(p, 'events') if not MATCHLIKE.search(e['title']) and e['series_ticker'] not in NOT_TOURNAMENT]
    return rows


def outright_events(min_markets=6):
    """Outright (tournament winner) events: mutually exclusive with at least `min_markets` player markets. Needs save_markets run for every candidate."""
    rows = []
    for e in candidate_events():
        n = sum(len(load_pages(RAW / d / f"{e['event_ticker']}.jsonl", 'markets')) for d in ('markets_live', 'markets_hist'))
        if e['mutually_exclusive'] and n >= min_markets:
            rows.append({**e, 'n_markets': n})
    return rows


def save_markets(event):
    """All markets of one event from both tiers. Markets settled before the historical cutoff exist only under /historical."""
    live = save_pages(RAW / 'markets_live' / f'{event}.jsonl', '/markets', 'markets', event_ticker=event)
    hist = save_pages(RAW / 'markets_hist' / f'{event}.jsonl', '/historical/markets', 'markets', event_ticker=event)
    return live, hist


def ts(x):
    return int(datetime.fromisoformat(x.replace('Z', '+00:00')).timestamp())


def save_candles_60(m, series):
    """Hourly candles for one market from open to close + 1h, routed by tier (a market listed under /historical/markets uses the historical endpoint).
    Each request spans at most 5,000 periods. Raw candles are saved as received, one gzip file per ticker."""
    out = RAW / 'candles_60m' / f"{m['ticker']}.json.gz"
    if out.exists():
        return
    path = (f"/historical/markets/{m['ticker']}/candlesticks" if m['_tier'] == 'hist'
            else f"/series/{series}/markets/{m['ticker']}/candlesticks")
    t0, t1, c = ts(m['open_time']), ts(m['close_time']) + 3600, []
    for a in range(t0, t1, 5000 * 3600):
        c += k.get(path, start_ts=a, end_ts=min(a + 5000 * 3600, t1), period_interval=60)['candlesticks']
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(gzip.compress(json.dumps(c).encode()))


def outright_markets():
    """Every market of every outright event, tagged with its tier and series. A ticker found in both tiers keeps the historical copy."""
    seen, rows = set(), []
    for e in outright_events():
        for tier, d in (('hist', 'markets_hist'), ('live', 'markets_live')):
            for m in load_pages(RAW / d / f"{e['event_ticker']}.jsonl", 'markets'):
                if m['ticker'] not in seen:
                    seen.add(m['ticker'])
                    rows.append({**m, '_tier': tier, '_series': e['series_ticker']})
    return rows


def save_match_list(series):
    """Market list (no candles) of a match series from both tiers, to check which dates have match markets."""
    live = save_pages(RAW / 'match_lists' / f'{series}_live.jsonl', '/markets', 'markets', series_ticker=series, status='settled', limit=1000)
    hist = save_pages(RAW / 'match_lists' / f'{series}_hist.jsonl', '/historical/markets', 'markets', series_ticker=series, limit=1000)
    return live, hist


# Args: series (str) match series ticker; since (str) ISO time, markets closing after it are fetched; known_files (list[Path]) saved JSON lists of markets.
# Returns: int, number of new markets saved.
# Modifies: writes data/raw/kalshi/markets_<series>_since_<date>.json once (skipped if it exists); the known files are only read.
# Goal: B0, extend a saved match-market list past its end date; tickers already in the known files are dropped so the lists never overlap.
def save_match_extension(series, since, known_files):
    out = Path('data/raw/kalshi') / f"markets_{series}_since_{since[:10]}.json"
    if out.exists():
        return len(json.loads(out.read_text()))
    known = {m['ticker'] for f in known_files for m in json.loads(Path(f).read_text())}
    fresh = {}
    for _, items in k.pages('/markets', 'markets', series_ticker=series, min_close_ts=ts(since), limit=1000):
        fresh.update({m['ticker']: m for m in items if m['ticker'] not in known})  # dedupe: paging can repeat a market
    out.write_text(json.dumps(list(fresh.values())))
    return len(fresh)
