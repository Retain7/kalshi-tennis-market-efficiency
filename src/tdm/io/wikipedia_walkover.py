"""Time at which Wikipedia's draw page first marks a middle-value (scalar) Kalshi match as walkover / retired (walkover removal rule).
- For each match market settled at a middle value: find the first draw-page revision whose wikitext has 'w/o' or 'ret.' on that match.
- Few requests: list revisions (ids only) in a window around the Kalshi close, then bisect on single-revision wikitext.
- Raw API responses saved unmodified in data/raw/wikipedia_revisions/ (never redownloaded); 1 request per 2 s, one at a time.
- Output data/processed/wikipedia_walkover_times.csv. Applies no removal rule; that is a later step.
"""
import csv
import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from tdm.io.wikipedia_draws import API, player_name, same_name

USER_AGENT = 'TennisDrawResearch/0.1 (academic research client)'  # generic; Wikimedia asks for contact details, none given on purpose
RAW = Path('data/raw/wikipedia_revisions')
MARKETS = Path('data/processed/kalshi/kalshi_markets_match.csv.gz')
DRAWS = Path('data/processed/draws')
OUT = Path('data/processed/wikipedia_walkover_times.csv')
PAUSE_SECONDS = 2.0  # between network requests (serial)
WINDOW = timedelta(days=7)  # revisions searched: Kalshi close minus 7 days to plus 7 days
MARK = re.compile(r'w/o|\bret\b', re.I)  # walkover or retired marker in a score cell, e.g. "<small>w/o</small>", "ret."
COLUMNS = ['event', 'match_market', 'player_a', 'player_b', 'marked_player', 'other_player', 'first_revision_utc', 'revision_id', 'close_utc', 'settle_utc', 'hours_after_close', 'status', 'note']


# Args: params (dict) MediaWiki query parameters.
# Returns: dict, decoded JSON response.
# Modifies: writes RAW/{hash}.json once per distinct params (the response text, unmodified); sleeps PAUSE_SECONDS after each network call.
# Goal: single polite, resumable API call: saved responses are read, never refetched; 429 / maxlag / ratelimited -> exponential backoff.
def api_get(params):
    params = {**params, 'format': 'json', 'formatversion': 2, 'maxlag': 5}
    path = RAW / (hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest() + '.json')
    if path.exists():
        return json.loads(path.read_text())
    request = urllib.request.Request(f'{API}?{urllib.parse.urlencode(params)}', headers={'User-Agent': USER_AGENT, 'Accept-Encoding': 'identity'})
    wait = 30
    for _ in range(8):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                text = response.read().decode()
            body = json.loads(text)
            time.sleep(PAUSE_SECONDS)
            if 'error' not in body:
                RAW.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
                return body
            if body['error'].get('code') not in ('maxlag', 'ratelimited'):
                raise RuntimeError(f"API error {body['error']}")
        except urllib.error.HTTPError as error:
            if error.code != 429:
                raise
            wait = max(wait, int(error.headers.get('Retry-After', 0)) + 1)
        time.sleep(wait)
        wait = min(wait * 2, 600)
    raise RuntimeError('rate limited after 8 tries')


# Args: ts (datetime) timezone-aware.
# Returns: str, MediaWiki timestamp "YYYY-MM-DDTHH:MM:SSZ".
# Modifies: nothing.
# Goal: format query bounds.
def iso(ts):
    return ts.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


# Args: page (str) page title; start, end (datetime) window bounds.
# Returns: list of dict(revid, timestamp) ascending by time: the revision in force at `start` (if any) plus all revisions up to `end`.
# Modifies: API cache files only.
# Goal: revision ids without content (500 per request) so only a handful of full texts need fetching.
def list_revisions(page, start, end):
    base = {'action': 'query', 'prop': 'revisions', 'titles': page, 'redirects': 1, 'rvprop': 'ids|timestamp'}
    before = api_get({**base, 'rvdir': 'older', 'rvstart': iso(start), 'rvlimit': 1})['query']['pages'][0].get('revisions', [])
    revisions = list(before)
    extra = {}
    while True:
        body = api_get({**base, 'rvdir': 'newer', 'rvstart': iso(start), 'rvend': iso(end), 'rvlimit': 500, **extra})
        revisions += body['query']['pages'][0].get('revisions', [])
        if 'continue' not in body:
            break
        extra = {'rvcontinue': body['continue']['rvcontinue']}
    unique = {r['revid']: {'revid': r['revid'], 'timestamp': r['timestamp']} for r in revisions}  # the base revision can repeat inside the window
    return sorted(unique.values(), key=lambda r: r['timestamp'])


# Args: revid (int) revision id.
# Returns: str, wikitext of that revision ('' if hidden or empty).
# Modifies: API cache file only.
# Goal: fetch one revision's source.
def revision_text(revid):
    body = api_get({'action': 'query', 'prop': 'revisions', 'revids': revid, 'rvprop': 'content|ids|timestamp', 'rvslots': 'main'})
    revisions = body['query']['pages'][0].get('revisions', [])
    return revisions[0]['slots']['main'].get('content', '') if revisions else ''


# Args: wikitext (str) draw page source.
# Returns: dict {frozenset({name, name}): [marked names]}: every bracket match (two adjacent slots of one round) with a w/o or ret. score cell, naming the entry that carries it.
# Modifies: nothing.
# Goal: locate walkover marks. Wikipedia puts the mark on the advancing entry's row, so the other entry is the one who left.
def pair_marks(wikitext):
    starts = [m.start() for m in re.finditer(r'\{\{\s*\d+\s*Team\w*Bracket', wikitext, re.I)]
    marks = {}
    for begin, finish in zip(starts, starts[1:] + [len(wikitext)]):
        chunk = wikitext[begin:finish]
        teams = {(int(r), int(n)): player_name(v) for r, n, v in re.findall(r'\|\s*RD(\d+)-team(\d+)\s*=([^\n]*)', chunk)}
        for r, n, value in re.findall(r'\|\s*RD(\d+)-score(\d+)-\d+\s*=([^\n]*)', chunk):
            round_number, slot = int(r), int(n)
            if not MARK.search(value) or (round_number, slot) not in teams:
                continue
            partner = slot + 1 if slot % 2 else slot - 1  # slots 1-2, 3-4, ... meet each other
            if (round_number, partner) in teams:
                pair = frozenset((teams[(round_number, slot)], teams[(round_number, partner)]))
                marks.setdefault(pair, [])
                if teams[(round_number, slot)] not in marks[pair]:
                    marks[pair].append(teams[(round_number, slot)])
    return marks


# Args: wikitext (str); name_a, name_b (str) Kalshi player names.
# Returns: str or None, the Wikipedia name carrying the mark in the match of a and b (None if no mark or no such match).
# Modifies: nothing.
# Goal: apply pair_marks to one Kalshi match, tolerating name spelling differences.
def marked_player(wikitext, name_a, name_b):
    for pair, names in pair_marks(wikitext).items():
        first, second = tuple(pair) if len(pair) == 2 else (None, None)
        if first and ((same_name(first, name_a) and same_name(second, name_b)) or (same_name(first, name_b) and same_name(second, name_a))):
            return names[0]
    return None


# Args: revisions (list) ascending; has_mark (callable revision -> bool).
# Returns: int or None, index of the first revision with the mark, assuming it stays once added; None if the last revision lacks it.
# Modifies: nothing (calls has_mark, which may fetch).
# Goal: binary search, about log2(n) fetches instead of n.
def first_marked_index(revisions, has_mark):
    if not revisions or not has_mark(revisions[-1]):
        return None
    low, high = 0, len(revisions) - 1  # invariant: revisions[high] has the mark
    while low < high:
        middle = (low + high) // 2
        if has_mark(revisions[middle]):
            high = middle
        else:
            low = middle + 1
    return low


# Args: markets (DataFrame) all match-market rows (Kalshi table); two (DataFrame) the two rows of one middle-value match.
# Returns: bool, True if both players have another match market in the same event closing after this match's close.
# Modifies: nothing.
# Goal: detect 'pairing listed, never played, nobody left'.
def both_play_later(markets, two):
    close_ts = two.close_ts.iloc[0]
    later = markets[(markets.tourney_id == two.tourney_id.iloc[0]) & (markets.close_ts > close_ts) & (markets.match_id != two.match_id.iloc[0])]
    return all(player in set(later.player_id) for player in two.player_id)


# Args: markets (DataFrame) Kalshi match table; match_id (str).
# Returns: dict, one output row (COLUMNS) for the match; makes the API calls needed.
# Modifies: API cache files only.
# Goal: classify the match and, unless both players play later, time the first walkover mark.
def walkover_row(markets, match_id):
    two = markets[markets.match_id == match_id]
    names = list(two.player_name)
    close = datetime.fromtimestamp(int(two.close_ts.iloc[0]), timezone.utc)
    row = dict.fromkeys(COLUMNS, '')
    row.update(event=two.tourney_id.iloc[0], match_market=match_id, player_a=names[0], player_b=names[1], close_utc=iso(close),
               settle_utc=iso(datetime.fromtimestamp(int(two.settle_ts.iloc[0]), timezone.utc)))
    if both_play_later(markets, two):
        row['status'] = 'both play later (nobody left)'
        return row
    page = json.loads((DRAWS / f'{row["event"]}.json').read_text())['page']
    revisions = list_revisions(page, close - WINDOW, close + WINDOW)
    first = first_marked_index(revisions, lambda r: marked_player(revision_text(r['revid']), names[0], names[1]) is not None)
    if first is None:
        row['status'] = 'not found'
        row['note'] = f'{len(revisions)} revisions searched; none marks this match'
        return row
    revision = revisions[first]
    marked = marked_player(revision_text(revision['revid']), names[0], names[1])
    first_ts = datetime.fromisoformat(revision['timestamp'].replace('Z', '+00:00'))
    row.update(status='found', marked_player=marked, other_player=names[1] if same_name(marked, names[0]) else names[0], first_revision_utc=revision['timestamp'],
               revision_id=revision['revid'], hours_after_close=round((first_ts - close).total_seconds() / 3600, 2))
    if first == 0:
        row['note'] = 'mark already present in the first revision of the window (true time may be earlier)'
    return row


# Args: none.
# Returns: nothing.
# Modifies: API cache files in RAW and OUT (csv).
# Goal: run all middle-value matches in table order; rows already collected are cheap on rerun (responses cached).
def main():
    markets = pd.read_csv(MARKETS)
    scalar_ids = sorted(markets[markets.result == 'scalar'].match_id.unique())
    rows = [walkover_row(markets, match_id) for match_id in scalar_ids]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == '__main__':
    main()
