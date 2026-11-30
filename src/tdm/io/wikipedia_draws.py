"""Spec 6.4: draws of in-scope tournaments (settled ATP/WTA Slams and 1000s with a Kalshi outright) from Wikipedia.
- Fetch each singles page once via the MediaWiki API (raw JSON saved to data/raw/wikipedia_draws/, never redownloaded).
- Parse first-round slots (order, seed, entry type Q/LL/WC/PR, byes) into data/processed/draws/{tourney_id}.json.
- Validate: size is a power of 2, no duplicate players, first-round pairs found among Kalshi match markets.
- player_id is null here: names are Wikipedia article titles; mapping to Sackmann ids is the entity-resolution step (6.6).
"""
import csv
import json
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from tdm.io import kalshi_ingest as ki

API = 'https://en.wikipedia.org/w/api.php'
USER_AGENT = 'TennisDrawResearch/0.1 (academic research client)'  # generic, per Wikimedia etiquette (descriptive UA, serial requests, maxlag)
RAW = Path('data/raw/wikipedia_draws')
OUT = Path('data/processed/draws')
PAUSE_SECONDS = 1.0  # serial requests with a pause between them
ENTRY_TYPES = {'Q', 'LL', 'WC', 'PR'}

# Kalshi outright event -> (tour, year, Wikipedia title stems tried in order). Settled Slam/1000 events of reports/coverage_events.csv.
EVENTS = {
    'KXQOWOMENSINGLES-25': ('WTA', 2025, ['Qatar TotalEnergies Open', 'Qatar Open']),
    'KXDDFWOMENSINGLES-25': ('WTA', 2025, ['Dubai Tennis Championships']),
    'KXFOWOMENSINGLES-25': ('WTA', 2025, ['French Open']),
    'KXFOMENSINGLES-25': ('ATP', 2025, ['French Open']),
    'KXWWOMENSINGLES-25': ('WTA', 2025, ['Wimbledon Championships']),
    'KXWMENSINGLES-25': ('ATP', 2025, ['Wimbledon Championships']),
    'KXUSOWOMENSINGLES-25': ('WTA', 2025, ['US Open']),
    'KXUSOMENSINGLES-25': ('ATP', 2025, ['US Open']),
    'KXAOWOMEN-26': ('WTA', 2026, ['Australian Open']),
    'KXAOMEN-26': ('ATP', 2026, ['Australian Open']),
    'KXIWWOMEN-26': ('WTA', 2026, ['BNP Paribas Open', 'Indian Wells Open']),
    'KXIWMEN-26': ('ATP', 2026, ['BNP Paribas Open', 'Indian Wells Open']),
    'KXMOWOMEN-26': ('WTA', 2026, ['Miami Open']),
    'KXMOMEN-26': ('ATP', 2026, ['Miami Open']),
    'KXMCMMEN-26': ('ATP', 2026, ['Monte-Carlo Masters', 'Monte-Carlo Rolex Masters']),
    'KXMADWOMEN-26': ('WTA', 2026, ['Madrid Open', 'Mutua Madrid Open']),
    'KXMADMEN-26': ('ATP', 2026, ['Madrid Open', 'Mutua Madrid Open']),
    'KXWTA-26ROME': ('WTA', 2026, ['Italian Open']),
    'KXATP-26ROME': ('ATP', 2026, ['Italian Open']),
    'KXFOWOMEN-26': ('WTA', 2026, ['French Open']),
    'KXFOMEN-26': ('ATP', 2026, ['French Open']),
    'KXWTA-26WIM': ('WTA', 2026, ['Wimbledon Championships']),
    'KXATP-26WIM': ('ATP', 2026, ['Wimbledon Championships']),
    'KXWTA-26TORONT': ('WTA', 2026, ['Canadian Open', 'National Bank Open']),
    'KXATP-26MONTRE': ('ATP', 2026, ['Canadian Open', 'National Bank Open']),
    'KXATP-26CINCIN': ('ATP', 2026, ['Cincinnati Open']),
    'KXWTA-26CINCIN': ('WTA', 2026, ['Cincinnati Open']),
    'KXWTA-26USO': ('WTA', 2026, ['US Open']),
    'KXATP-26USO': ('ATP', 2026, ['US Open']),
    'KXWTA-26BEIJIN': ('WTA', 2026, ['China Open']),
    'KXATP-26SHANGH': ('ATP', 2026, ['Rolex Shanghai Masters', 'Shanghai Masters']),
    'KXWTA-26WUHAN': ('WTA', 2026, ['Wuhan Open']),
    'KXATP-26PARIS': ('ATP', 2026, ['Paris Masters']),
}


# Args: event (str) Kalshi outright event ticker.
# Returns: str, tournament id like "2026-ATP-KXATP-26ROME" (unique per tour, year and event).
# Modifies: nothing.
# Goal: stable file key for a draw.
def tourney_id(event):
    tour, year, _ = EVENTS[event]
    return f'{year}-{tour}-{event}'


# Args: params (dict) MediaWiki query parameters.
# Returns: dict, decoded JSON response.
# Modifies: nothing (one HTTP GET, then sleeps PAUSE_SECONDS).
# Goal: single polite API call (User-Agent, maxlag=5, serial).
def api_get(params):
    query = urllib.parse.urlencode({**params, 'format': 'json', 'formatversion': 2, 'maxlag': 5})
    request = urllib.request.Request(f'{API}?{query}', headers={'User-Agent': USER_AGENT})
    for _ in range(5):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                body = json.load(response)
            time.sleep(PAUSE_SECONDS)
            return body
        except urllib.error.HTTPError as error:
            if error.code != 429:
                raise
            time.sleep(int(error.headers.get('Retry-After', 60)) + 1)  # rate limited: wait as told, then retry
    raise RuntimeError('still rate limited after 5 tries')


# Args: event (str) Kalshi outright event ticker.
# Returns: dict or None, raw API response of the first candidate title that exists (None if none exists).
# Modifies: writes data/raw/wikipedia_draws/{event}.json once; a saved file is read, never refetched.
# Goal: obtain the page wikitext with a minimum number of requests.
def fetch_raw(event):
    path = RAW / f'{event}.json'
    if path.exists():
        return json.loads(path.read_text())
    tour, year, stems = EVENTS[event]
    gender = "Men's singles" if tour == 'ATP' else "Women's singles"
    for stem in stems:
        for suffix in (gender, 'Singles'):
            body = api_get({'action': 'parse', 'page': f'{year} {stem} – {suffix}', 'prop': 'wikitext', 'redirects': 1})
            if 'parse' in body:
                RAW.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(body))
                return body
    return None


# Args: text (str) the RD1-teamNN value, e.g. "'''{{flagicon|ITA}} [[Jannik Sinner|J Sinner]]'''".
# Returns: str, article title of the first wiki link ("Bye" for a bye), else the cleaned plain text.
# Modifies: nothing.
# Goal: canonical player name independent of the abbreviated display text.
def player_name(text):
    link = re.search(r'\[\[([^\]|]+)', text)
    if link:
        return re.sub(r'\s*\(.*?\)$', '', link.group(1)).strip()  # drop "(tennis)" style disambiguation
    cleaned = re.sub(r"\{\{[^}]*\}\}|'''|<[^>]*>", '', text).strip()
    return 'Bye' if cleaned.lower() == 'bye' or re.search(r'\{\{\s*bye', text, re.I) else cleaned


# Args: wikitext (str) page source.
# Returns: list of dict(slot, player, player_id, seed, entry_type, bye); slot is 1-based in draw order.
# Modifies: nothing.
# Goal: read the first-round column (RD1) of every section bracket (16 or more slots; the 8-team finals and the 2-/4-team qualifier
#       brackets are skipped). In "Byes" templates an RD1 slot that is absent is a bye: the seed who skips round 1 is read from RD2
#       and placed first in that pair, followed by a Bye slot (order inside a pair does not change the bracket).
def parse_draw(wikitext):
    starts = [m.start() for m in re.finditer(r'\{\{\s*\d+\s*Team\w*Bracket', wikitext, re.I)]
    chunks = [wikitext[a:b] for a, b in zip(starts, starts[1:] + [len(wikitext)])]
    slots = []

    def add(name, seed_text):
        seed_text = re.sub(r'<[^>]*>|\{\{[^}]*\}\}|&nbsp;', '', seed_text).strip()
        parts = seed_text.split('/')  # "20/WC" is seed 20 and wildcard
        slots.append({'slot': len(slots) + 1, 'player': name or None, 'player_id': None, 'seed': next((int(x) for x in parts if x.isdigit()), None),
                      'entry_type': next((x for x in parts if x in ENTRY_TYPES), None), 'bye': name == 'Bye'})

    for chunk in chunks:
        bracket_size = int(re.match(r'\{\{\s*(\d+)', chunk).group(1))
        if bracket_size < 16:
            continue
        rounds = {rd: ({int(n): v for n, v in re.findall(rf'\|\s*RD{rd}-seed(\d+)\s*=([^\n]*)', chunk)},
                       {int(n): v for n, v in re.findall(rf'\|\s*RD{rd}-team(\d+)\s*=([^\n]*)', chunk)}) for rd in (1, 2)}
        (seeds1, teams1), (seeds2, teams2) = rounds[1], rounds[2]
        for n in range(1, bracket_size + 1):
            if n in teams1:
                add(player_name(teams1[n]), seeds1.get(n, ''))
            elif n % 2 == 1 and n + 1 not in teams1 and (n + 1) // 2 in teams2:  # both slots of the pair absent: seed with a first-round bye
                add(player_name(teams2[(n + 1) // 2]), seeds2.get((n + 1) // 2, ''))
            else:
                add('Bye', '')
    return slots


# Args: text (str) a player name.
# Returns: str, lowercase ASCII letters and spaces, e.g. "Iga Świątek" -> "iga swiatek"; "(tennis)" and hyphens removed.
# Modifies: nothing.
# Goal: compare Wikipedia and Kalshi names.
def normalize(text):
    text = text.translate(str.maketrans({'ø': 'o', 'Ø': 'O', 'æ': 'ae', 'Æ': 'AE', 'ł': 'l', 'Ł': 'L', 'đ': 'd', 'Đ': 'D', 'ß': 'ss'}))  # letters NFKD cannot split
    ascii_text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode()
    no_brackets = re.sub(r'\(.*?\)', '', ascii_text.lower().replace('-', ' '))
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z ]', '', no_brackets)).strip()


# Args: a, b (str) player names.
# Returns: bool, True if the normalized names are equal or every token of the shorter is a prefix of a token of the longer, in order
#          ("daniel vallejo" ~ "adolfo daniel vallejo", "dan evans" ~ "daniel evans").
# Modifies: nothing.
# Goal: tolerate middle names and short first names between Wikipedia and Kalshi.
def same_name(a, b):
    ta, tb = normalize(a).split(), normalize(b).split()

    def covers(short, long_):
        tokens = iter(long_)
        return bool(short) and all(any(t.startswith(s) for t in tokens) for s in short)
    return any(covers(x, y) for x, y in ((ta, tb), (tb, ta)) if len(x) <= len(y))  # equal length: either name may be the abbreviated one


# Args: a, b (str) player names; kalshi_pairs (set[frozenset[str]]) normalized name pairs.
# Returns: bool, True if some Kalshi pair matches (a, b) exactly or by same_name.
# Modifies: nothing.
# Goal: exact lookup first (fast), name-tolerant scan only for the misses.
def has_market(a, b, kalshi_pairs):
    if frozenset((normalize(a), normalize(b))) in kalshi_pairs:
        return True
    return any(len(pair) == 2 and (same_name(a, x) and same_name(b, y) or same_name(a, y) and same_name(b, x)) for pair in kalshi_pairs for x, y in [tuple(pair)])


# Args: slots (list[dict]) from parse_draw; kalshi_pairs (set[frozenset[str]] or None) normalized name pairs of Kalshi match markets.
# Returns: dict(size, size_ok, n_byes, duplicates, bye_vs_bye, r1_pairs, kalshi_found, kalshi_missing, kalshi_status).
# Modifies: nothing.
# Goal: spec 6.4 checks; kalshi_status is "no_kalshi_data" when none of the draw's pairs has a Kalshi market.
def validate(slots, kalshi_pairs):
    size = len(slots)
    names = [s['player'] for s in slots if not s['bye'] and s['player']]
    duplicates = sorted({n for n in names if names.count(n) > 1})
    pairs = [(slots[i], slots[i + 1]) for i in range(0, size - 1, 2)]
    played = [(a['player'], b['player']) for a, b in pairs if not a['bye'] and not b['bye']]
    result = {'size': size, 'size_ok': size > 0 and size & (size - 1) == 0, 'n_byes': sum(s['bye'] for s in slots), 'duplicates': duplicates,
              'bye_vs_bye': sum(a['bye'] and b['bye'] for a, b in pairs), 'r1_pairs': len(played)}
    if not kalshi_pairs:
        return {**result, 'kalshi_found': 0, 'kalshi_missing': [], 'kalshi_status': 'no_kalshi_data'}
    missing = [f'{a} vs {b}' for a, b in played if not has_market(a, b, kalshi_pairs)]
    found = len(played) - len(missing)
    status = 'checked' if found else 'no_kalshi_data'  # pairs of other tournaments in the window, none of this draw's
    return {**result, 'kalshi_found': found, 'kalshi_missing': missing, 'kalshi_status': status}


# Args: tour (str) "ATP" or "WTA"; start, end (datetime) inclusive window of Kalshi match-event dates.
# Returns: set[frozenset[str]], normalized name pair of each Kalshi match event dated inside the window.
# Modifies: nothing (reads saved raw match lists).
# Goal: the Kalshi pairs to check a draw against; event date comes from the ticker, e.g. KXATPMATCH-26AUG25VANKOV -> 2026-08-25.
def kalshi_match_pairs(tour, start, end):
    if tour == 'ATP':
        markets = []
        for f in sorted(Path('data/raw/kalshi').glob('markets_KXATPMATCH_*.json')):  # historical, live and B0 extension
            markets += json.loads(f.read_text())
    else:
        markets = ki.load_pages(ki.RAW / 'match_lists' / 'KXWTAMATCH_hist.jsonl', 'markets') + ki.load_pages(ki.RAW / 'match_lists' / 'KXWTAMATCH_live.jsonl', 'markets')
    players_by_event = {}
    for market in markets:
        date = datetime.strptime(re.search(r'-(\d\d[A-Z]{3}\d\d)', market['event_ticker']).group(1), '%y%b%d')
        if start <= date <= end and market.get('yes_sub_title'):
            players_by_event.setdefault(market['event_ticker'], set()).add(normalize(market['yes_sub_title']))
    return {frozenset(p) for p in players_by_event.values() if len(p) == 2}


# Args: none.
# Returns: dict, event -> validation summary (or {"error": ...} when no page was found).
# Modifies: data/raw/wikipedia_draws/*.json (new fetches only), data/processed/draws/*.json, reports/draws_validation.json.
# Goal: run the whole step for all in-scope events.
def main():
    with open('reports/coverage_events.csv') as f:
        close_dates = {r['event']: r['close'][:10] for r in csv.DictReader(f)}
    OUT.mkdir(parents=True, exist_ok=True)
    summary = {}
    for event, (tour, _, _) in EVENTS.items():
        body = fetch_raw(event)
        if body is None:
            summary[event] = {'error': 'no Wikipedia page found'}
            continue
        slots = parse_draw(body['parse']['wikitext'])
        close = datetime.strptime(close_dates[event], '%Y-%m-%d')
        checks = validate(slots, kalshi_match_pairs(tour, close - timedelta(days=21), close))
        draw = {'tourney_id': tourney_id(event), 'event': event, 'page': body['parse']['title'], 'slots': slots, 'checks': checks}
        (OUT / f'{tourney_id(event)}.json').write_text(json.dumps(draw, indent=1, ensure_ascii=False))
        summary[event] = checks
    Path('reports/draws_validation.json').write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    return summary


if __name__ == '__main__':
    main()
