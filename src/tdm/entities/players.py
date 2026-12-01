"""Spec 6.6 entity resolution (entity resolution): map player names of the in-scope draws (Wikipedia) and outright markets (Kalshi) to Sackmann player ids.
- Order: manual override, exact normalized name, rotated (surname first), initials (J.J. Wolf), prefix-tolerant name, rapidfuzz at a high threshold.
- ATP ids from data/raw/sackmann; WTA ids from the mirror github.com/Aneeshers/tennis-sackmann-archive (data/raw/sackmann_wta; Sackmann data, CC BY-NC-SA 4.0).
- Writes data/processed/player_map.csv (every name with method and score, fuzzy rows for review) and fills player_id in data/processed/draws/*.json.
Run from the project root after tdm.io.wikipedia_draws: PYTHONPATH=src python3 -m tdm.entities.players.
"""
import csv
import json
from pathlib import Path

import pandas as pd
from rapidfuzz import fuzz, process

from tdm.io import kalshi_ingest as ki
from tdm.io.wikipedia_draws import normalize, same_name

SACKMANN = {'ATP': Path('data/raw/sackmann'), 'WTA': Path('data/raw/sackmann_wta')}  # per-tour folder with {tour}_players.csv and {tour}_matches*202[56].csv
OVERRIDES = Path('data/manual/player_overrides.csv')  # columns: tour, name, player_id (name as written in the draw or the Kalshi market)
DRAWS = Path('data/processed/draws')
FUZZY_MIN = 93  # rapidfuzz ratio (0-100) on normalized full names; matches below it stay unmatched


# Args: tour (str) 'ATP' or 'WTA'.
# Returns: DataFrame, one row per player of that tour seen in the 2025-26 Sackmann match files (main, qualifying and lower-level), columns player_id (int), norm (str), first (list[str]), last (str).
# Modifies: nothing (reads data/raw/sackmann).
# Goal: the candidate list. Restricting to recent players removes most same-name clashes among the 66,912 historic players.
def candidates(tour):
    players = pd.read_csv(SACKMANN[tour] / f'{tour.lower()}_players.csv', low_memory=False)
    seen = set()
    for f in SACKMANN[tour].glob(f'{tour.lower()}_matches*202[56].csv'):
        m = pd.read_csv(f, usecols=['winner_id', 'loser_id'])
        seen |= set(m.winner_id) | set(m.loser_id)
    p = players[players.player_id.isin(seen)].copy()
    p['norm'] = (p.name_first.fillna('') + ' ' + p.name_last.fillna('')).map(normalize)
    p['first'] = p.name_first.fillna('').map(lambda s: normalize(s).split())
    p['last'] = p.name_last.fillna('').map(normalize)
    return p[['player_id', 'norm', 'first', 'last']].reset_index(drop=True)


# Args: name (str) player name as written in a draw or market; cands (DataFrame) from candidates(tour).
# Returns: tuple (player_id (int or None), method (str), score (float)); method is exact, rotated, initials, prefix, fuzzy or unmatched / ambiguous.
# Modifies: nothing.
# Goal: resolve one name; any rule with more than one candidate returns None ("ambiguous") rather than picking one.
def resolve(name, cands):
    norm = normalize(name)
    tokens = norm.split()
    hit = cands[cands.norm == norm]
    if len(hit) == 1:
        return int(hit.player_id.iloc[0]), 'exact', 100.0
    if len(hit) > 1:
        return None, 'ambiguous', 100.0
    hit = cands[cands.norm == ' '.join(tokens[1:] + tokens[:1])]  # surname-first order ("wu yibing" = "yibing wu"); one-token rotation, the common East Asian case
    if len(hit) == 1:
        return int(hit.player_id.iloc[0]), 'rotated', 100.0
    if len(tokens) >= 2 and len(tokens[0]) <= 3:  # initials: "jj wolf" = Jeffrey John Wolf (all letters of the first token are first-name initials, in order)
        rest = ' '.join(tokens[1:])
        hit = cands[(cands.last == rest) & cands['first'].map(lambda f: ''.join(t[0] for t in f) == tokens[0] and len(f) > 1)]
        if len(hit) == 1:
            return int(hit.player_id.iloc[0]), 'initials', 100.0
    hit = cands[cands.norm.map(lambda c: same_name(norm, c))]  # "daniel vallejo" ~ "adolfo daniel vallejo", "dan evans" ~ "daniel evans"
    if len(hit) == 1:
        return int(hit.player_id.iloc[0]), 'prefix', 100.0
    if len(hit) > 1:
        return None, 'ambiguous', 100.0
    best = process.extract(norm, cands.norm, scorer=fuzz.ratio, limit=2)
    if best and best[0][1] >= FUZZY_MIN and (len(best) == 1 or best[1][1] < best[0][1]):
        return int(cands.player_id.iloc[best[0][2]]), 'fuzzy', float(best[0][1])
    return None, 'unmatched', best[0][1] if best else 0.0


# Args: none.
# Returns: dict, (tour, name) -> player_id for the manual overrides (empty if the file does not exist).
# Modifies: nothing.
# Goal: hard cases listed by hand take priority over every automatic rule.
def load_overrides():
    if not OVERRIDES.exists():
        return {}
    with OVERRIDES.open() as f:
        return {(r['tour'], r['name']): int(r['player_id']) for r in csv.DictReader(f)}


# Args: names (list[tuple]) of (tour, source, event, name); cands (dict) tour -> DataFrame from candidates(); overrides (dict).
# Returns: DataFrame, one row per distinct (tour, name) with player_id (Int64), method, score; rows repeat per source and event.
# Modifies: nothing.
# Goal: resolve every name once.
def map_names(names, cands, overrides):
    cache, rows = {}, []
    for tour, source, event, name in names:
        if (tour, name) not in cache:
            if (tour, name) in overrides:
                cache[tour, name] = (overrides[tour, name], 'override', 100.0)
            else:
                cache[tour, name] = resolve(name, cands[tour])
        pid, method, score = cache[tour, name]
        rows.append(dict(tour=tour, source=source, event=event, name=name, player_id=pid, method=method, score=score))
    return pd.DataFrame(rows, columns=['tour', 'source', 'event', 'name', 'player_id', 'method', 'score']).astype({'player_id': 'Int64'})


# Args: none.
# Returns: DataFrame, the player map.
# Modifies: data/processed/player_map.csv (written), data/processed/draws/*.json (player_id filled for matched slots).
# Goal: entity resolution for all 33 in-scope draws and their Kalshi outright markets; prints unmatched counts per tour and tournament.
def main():
    draws = [json.loads(p.read_text()) for p in sorted(DRAWS.glob('*.json'))]
    scope = {d['event'] for d in draws}
    names = [(d['tourney_id'].split('-')[1], 'draw', d['event'], s['player']) for d in draws for s in d['slots'] if not s['bye'] and s['player']]
    names += [('WTA' if 'WTA' in m['_series'] or 'WOMEN' in m['_series'] else 'ATP', 'kalshi', m['event_ticker'], m['yes_sub_title'])
              for m in ki.outright_markets() if m['event_ticker'] in scope and m.get('yes_sub_title')]
    table = map_names(names, {t: candidates(t) for t in SACKMANN}, load_overrides())
    table.to_csv('data/processed/player_map.csv', index=False)
    lookup = {(r.tour, r.name): r.player_id for r in table.itertuples() if pd.notna(r.player_id)}
    for d in draws:
        tour = d['tourney_id'].split('-')[1]
        for s in d['slots']:
            s['player_id'] = int(lookup[tour, s['player']]) if (tour, s['player']) in lookup else None
        (DRAWS / f"{d['tourney_id']}.json").write_text(json.dumps(d, indent=1, ensure_ascii=False))
    print(table.groupby(['tour', 'method']).name.nunique().to_string())
    unmatched = table[table.player_id.isna()].drop_duplicates(['event', 'name'])
    print(unmatched[['tour', 'source', 'event', 'name', 'method', 'score']].to_string())  # unmatched per tournament
    print(table[table.method == 'fuzzy'].drop_duplicates(['tour', 'name'])[['tour', 'name', 'score']].to_string())  # fuzzy matches to review
    return table


if __name__ == '__main__':
    main()
