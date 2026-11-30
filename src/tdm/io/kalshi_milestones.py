"""Kalshi milestones (public GET /milestones, no login): tournament, round and scheduled start of each match event.
- Downloads one record per match event (the linked main-draw events plus the Aug 2025 'originally scheduled' events), paced and resumable.
- Raw responses are saved unmodified under data/raw/kalshi_milestones/ and never redownloaded.
- Builds the flat table data/processed/kalshi/kalshi_milestones.csv.gz.
Run: python -m src.tdm.io.kalshi_milestones [--plan | --run]
"""
import gzip
import json
import sys
import time
from pathlib import Path

import pandas as pd

from tdm.io import kalshi_client as kc

RAW = Path('data/raw/kalshi_milestones')
FETCHED = RAW / 'fetched_events.jsonl'  # files written by this module: one {"e": event, "ms": milestones list} per line
OUT = Path('data/processed/kalshi/kalshi_milestones.csv.gz')
MATCH_MARKETS = Path('data/processed/kalshi/kalshi_markets_match.csv.gz')
WINDOW = ('2025-07-28', '2025-09-03')  # market close in [28 Jul, 3 Sep) 2025: the 'originally scheduled for' wording period
PACE_SECONDS = 1.0


# Args: path (Path) a saved file, .jsonl (one {"e","ms"} per line) or .json (list of such objects).
# Returns: list[dict], the {"e": event_ticker, "ms": list or None} records in the file.
# Modifies: nothing.
# Goal: read either saved format; blank lines are skipped.
def read_records(path):
    text = Path(path).read_text()
    if path.suffix == '.json':
        return json.loads(text)
    return [json.loads(line) for line in text.splitlines() if line.strip()]


# Args: root (Path|None) folder with the saved raw files; None means RAW.
# Returns: dict[str, list|None], event_ticker -> milestones list (None or [] if the API returned none); a later file wins a duplicate.
# Modifies: nothing.
# Goal: one lookup of everything already downloaded.
def load_saved(root=None):
    root = RAW if root is None else root  # looked up at call time so tests can redirect RAW
    saved = {}
    for path in sorted(Path(root).glob('*.json*')):
        for rec in read_records(path):
            saved[rec['e']] = rec['ms']
    return saved


# Args: event_ticker (str), milestones (list[dict]|None) the API's milestones for that event.
# Returns: dict, one flat row: event_ticker, milestone_id, tournament_name, round, start_date, last_updated, title, players; None fields if no milestone.
# Modifies: nothing.
# Goal: flatten one milestone; players is the title ('A vs B') split on ' vs '. The first milestone is used (all saved events have exactly one).
def parse_milestone(event_ticker, milestones):
    row = dict(event_ticker=event_ticker, milestone_id=None, tournament_name=None, tour=None, round=None, start_date=None, last_updated=None, title=None, players=None)
    if not milestones:
        return row
    ms = milestones[0]
    details = ms.get('details') or {}
    row.update(milestone_id=ms.get('id'), tournament_name=details.get('tournament_name'), tour=details.get('tour'), round=details.get('round'),
               start_date=ms.get('start_date'), last_updated=ms.get('last_updated_ts'), title=ms.get('title'))
    if ms.get('title') and ' vs ' in ms['title']:
        row['players'] = ms['title']
    return row


# Args: nothing.
# Returns: list[str], sorted event tickers to download: linked main-draw match events plus window events with the 'originally scheduled' wording.
# Modifies: nothing.
# Goal: the download list (reads the saved market tables, no network).
def target_events():
    from tdm.io.kalshi_match import match_market_lists  # local import: pulls in pandas-heavy analysis code only when planning
    linked = set(pd.read_csv(MATCH_MARKETS, usecols=['event_ticker']).event_ticker)
    window = set()
    for m in match_market_lists().values():
        close = pd.Timestamp(m['close_time'])
        if pd.Timestamp(WINDOW[0], tz='UTC') <= close < pd.Timestamp(WINDOW[1], tz='UTC') and 'originally scheduled' in (m.get('rules_primary') or '').lower():
            window.add(m['event_ticker'])
    return sorted(linked | window)


# Args: nothing.
# Returns: tuple (list[str] events still to download, int total targets, float estimated seconds).
# Modifies: nothing.
# Goal: the request-count and time estimate made before any download (1 request per event).
def plan():
    targets = target_events()
    saved = load_saved()
    todo = [e for e in targets if e not in saved]
    return todo, len(targets), len(todo) * (PACE_SECONDS + 0.2)


# Args: todo (list[str]) events to download, max_requests (int) refuse above this, max_seconds (float) refuse above this estimate.
# Returns: int, number of events downloaded.
# Modifies: appends one line per event to FETCHED (raw 'milestones' body unmodified); network calls at 1 per second, backoff on 429 in kalshi_client.get.
# Goal: resumable paced download; each event is written as soon as it arrives, so an interruption loses nothing.
def download(todo, max_requests=6000, max_seconds=7200):
    if len(todo) > max_requests or len(todo) * (PACE_SECONDS + 0.2) > max_seconds:
        raise RuntimeError(f'{len(todo)} requests exceeds the limit; not running')
    RAW.mkdir(parents=True, exist_ok=True)
    with open(FETCHED, 'a') as f:
        for event in todo:
            body = kc.get('/milestones', limit=5, related_event_ticker=event)
            f.write(json.dumps({'e': event, 'ms': body.get('milestones')}) + '\n')
            f.flush()
            time.sleep(PACE_SECONDS)
    return len(todo)


# Args: targets (list[str]) event tickers to include.
# Returns: DataFrame, one row per target event (parse_milestone fields); events with no saved record are omitted.
# Modifies: writes OUT (gzip CSV) when write=True.
# Goal: the flat milestone table.
def build_table(targets, write=True):
    saved = load_saved()
    table = pd.DataFrame([parse_milestone(e, saved[e]) for e in targets if e in saved])
    if write:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(OUT, 'wt') as f:
            table.to_csv(f, index=False)
    return table


# Args: table (DataFrame) from build_table, path (Path|None) CSV to write.
# Returns: DataFrame, event_ticker, tour, round, players, start_date for milestones named 'US Open Singles' starting 15 Aug-12 Sep 2025 (the 2025 tournament; later or earlier years excluded).
# Modifies: writes path when given.
# Goal: preview of the US Open 2025 matches the milestone link would add (preview only; the linking rule is not changed).
def us_open_2025_preview(table, path=None):
    start = pd.to_datetime(table.start_date, format='ISO8601', utc=True)
    keep = table.tournament_name.fillna('').eq('US Open Singles') & (start >= pd.Timestamp('2025-08-15', tz='UTC')) & (start < pd.Timestamp('2025-09-12', tz='UTC'))
    preview = table.loc[keep, ['event_ticker', 'tour', 'round', 'players', 'start_date']].sort_values(['tour', 'start_date']).reset_index(drop=True)
    if path is not None:
        preview.to_csv(path, index=False)
    return preview


if __name__ == '__main__':
    todo, total, seconds = plan()
    print(f'targets {total}, to download {len(todo)}, estimated {seconds / 60:.0f} min')
    if '--run' in sys.argv:
        download(todo)
        us_open_2025_preview(build_table(target_events()), Path('reports/milestone_us_open_2025_preview.csv'))
