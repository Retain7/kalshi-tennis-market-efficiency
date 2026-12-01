"""In-scope event list, match links without Slam qualifying markets, and draw-release / listing-round columns.
- reports/in_scope_events.csv, the settled or closed ATP and WTA Slam and 1000 events (Slam/1000 scope, no usability gate) with their draw file.
- reports/match_link_main.csv, match markets per in-scope event whose two players are both in the main draw (drops qualifying markets that
  Kalshi labels "Round Of 128"); compared with the largest possible number of main-draw matches.
- fills draw_release_date and listing_round of reports/draw_release.csv (answered rule: sum rules only from the round where every remaining player is listed).
Run from the project root after a_coverage and entities.players: PYTHONPATH=src python3 -m tdm.analysis.b_events.
"""
import json
import re
from pathlib import Path

import pandas as pd

from tdm.analysis import a_coverage as ac
from tdm.entities.players import load_overrides
from tdm.io import kalshi_ingest as ki
from tdm.io.wikipedia_draws import RAW as DRAWS_RAW, normalize, player_name, same_name, tourney_id

REPORTS = Path('reports')
DRAWS = Path('data/processed/draws')


# Args: a, b (str) player names.
# Returns: bool, True if the names are the same player: normalized equal, one-token rotation (surname first), or same_name prefix tolerance.
# Modifies: nothing.
# Goal: compare names across Wikipedia and Kalshi.
def same_player(a, b):
    ta, tb = normalize(a).split(), normalize(b).split()
    return ta == tb or ta[1:] + ta[:1] == tb or tb[1:] + tb[:1] == ta or same_name(a, b)


# Args: name (str); names (list[str]) a set of player names.
# Returns: bool, True if `name` is one of `names` by same_player (exact normalized lookup first, scan for the misses).
# Modifies: nothing.
# Goal: membership test for names that differ in spelling between sources.
def is_listed(name, names):
    return normalize(name) in {normalize(n) for n in names} or any(same_player(name, n) for n in names)


# Args: wikitext (str) page source; r1_players (list[str]) non-bye draw names (round 1 players).
# Returns: list[list[str]], player names alive at the start of each round, round 1 first. Rounds 2 onward come from the RDk-team fields of the 16- and
#          8-team brackets (RD2-RD4 of the 16-team sections, RD1-RD3 of the finals bracket), grouped by the number of players alive (bracket size / 2^(k-1), summed over brackets of that size).
# Modifies: nothing.
# Goal: alive players per round (byes handled: a seed with a bye is in RD2, so it is alive in round 2 and in round 1 through r1_players).
def round_participants(wikitext, r1_players):
    starts = [m.start() for m in re.finditer(r'\{\{\s*\d+\s*Team\w*Bracket', wikitext, re.I)]
    chunks = [(int(re.match(r'\{\{\s*(\d+)', wikitext[a:b]).group(1)), wikitext[a:b]) for a, b in zip(starts, starts[1:] + [len(wikitext)])]
    chunks = [(size, c) for size, c in chunks if size >= 8]
    n_per_size = {size: sum(s == size for s, _ in chunks) for size, _ in chunks}
    alive = {}  # players alive -> set of names
    for size, chunk in chunks:
        for rd in range(1 if size == 8 else 2, 5):  # the 8-team bracket is the quarterfinals onward, so its RD1 is a real round
            teams = [player_name(v) for v in re.findall(rf'\|\s*RD{rd}-team\d+\s*=([^\n]*)', chunk)]
            if teams:
                alive.setdefault(n_per_size[size] * size // 2 ** (rd - 1), set()).update(t for t in teams if t and t != 'Bye')
    return [list(r1_players)] + [sorted(alive[k]) for k in sorted(alive, reverse=True) if k < len(r1_players) and k >= 2]


# Args: rounds (list[list[str]]) from round_participants; listed (list[str]) player names with a Kalshi outright market.
# Returns: int or None, the first round (1 = first round) in which every alive player is listed; None if no round qualifies.
# Modifies: nothing.
# Goal: answered listing rule, the earliest round from which the sum-to-100% rules are valid.
def listing_round(rounds, listed):
    for i, players in enumerate(rounds, start=1):
        if all(is_listed(p, listed) for p in players):
            return i
    return None


# Args: none.
# Returns: DataFrame, the settled or closed in-scope events with columns event, tour, level, year, tourney_id, draw_file, draw_status.
# Modifies: writes reports/in_scope_events.csv.
# Goal: every event has a draw file or the reason it has none.
def in_scope_events():
    cov = pd.read_csv(REPORTS / 'coverage_events.csv')
    cov = cov[cov.in_scope & cov.settled_or_closed]
    rows = []
    for r in cov.itertuples():
        tid = tourney_id(r.event)
        has_draw = (DRAWS / f'{tid}.json').exists()
        rows.append(dict(event=r.event, tour=r.tour, level=r.level, year=int(r.close[:4]), tourney_id=tid, draw_file=f'{tid}.json' if has_draw else '',
                         draw_status='ok' if has_draw else 'no draw file (no Wikipedia page parsed)'))
    out = pd.DataFrame(rows)
    out.to_csv(REPORTS / 'in_scope_events.csv', index=False)
    return out


# Args: e (namedtuple) one row of in_scope_events (tour, year, draw_file); row (Series) its match_link.csv row (place_key, match_markets); mt (DataFrame) from match_table().
# Returns: tuple[DataFrame, list[str] or None], match-market rows of main-draw matches (both players in the draw), and the draw's player names (None if no draw file).
# Modifies: nothing.
# Goal: one place that decides which linked match markets are main draw (a qualifying match has a player who is not in the draw); used by the match-link and match-download steps.
def main_draw_markets(e, row, mt):
    draw = json.loads((DRAWS / e.draw_file).read_text()) if e.draw_file else None
    hit = mt[(mt.tour == e.tour) & (mt.year == str(e.year)) & (mt.key == row.place_key)] if row.match_markets > 0 else mt.iloc[0:0]
    names = [s['player'] for s in draw['slots'] if not s['bye'] and s['player']] if draw else []
    ids = {s['player_id'] for s in draw['slots'] if s.get('player_id')} if draw else set()
    overrides = load_overrides()  # a match-market spelling listed in the manual overrides is in the draw if its player id is
    in_draw = {p: is_listed(p, names) or overrides.get((e.tour, p)) in ids for p in set(hit.player.dropna())}
    hit = hit[hit.player.map(in_draw).fillna(False).astype(bool)]
    ok = hit.groupby('event').player.count() == 2  # both markets of the event are draw players
    return hit[hit.event.isin(ok[ok].index)], (names or None)


# Args: events (DataFrame) from in_scope_events; mt (DataFrame) from a_coverage.match_table(); link (DataFrame) reports/match_link.csv.
# Returns: DataFrame, per in-scope event: all-linked and main-draw match events, first and last main-draw match date, largest possible main-draw matches, difference.
# Modifies: writes reports/match_link_main.csv.
# Goal: qualifying separation; counts the events chosen by main_draw_markets.
def main_draw_link(events, mt, link):
    out = []
    for e in events.itertuples():
        row = link[link.event == e.event].iloc[0]
        main, names = main_draw_markets(e, row, mt)
        most = len(names) - 1 if names else None
        out.append(dict(event=e.event, tour=e.tour, level=e.level, year=e.year, linked_events=int(row.match_events), main_events=main.event.nunique(),
                        first_main=main.match_date.min(), last_main=main.match_date.max(), max_draw_matches=most,
                        main_minus_max=main.event.nunique() - most if most is not None else None, reason=row.unmatched_reason))
    out = pd.DataFrame(out)
    out.to_csv(REPORTS / 'match_link_main.csv', index=False)
    return out


# Args: events (DataFrame) from in_scope_events.
# Returns: DataFrame, reports/draw_release.csv with draw_release_date and listing_round filled for in-scope events (others unchanged).
# Modifies: rewrites reports/draw_release.csv.
# Goal: draw_release_date = UTC date of first outright market open (proxy; Wikipedia gives no release time),
# listing_round from the draw and the Kalshi names listed by that date (NA if no round is fully listed).
def fill_draw_release(events):
    rel = pd.read_csv(REPORTS / 'draw_release.csv').set_index('event')
    rel['listing_round'] = rel.listing_round.astype('Int64')
    rel['draw_release_date'] = rel.draw_release_date.astype('object')
    listed = {}  # event -> {market open date: names}; only markets open by the release date count (no later additions)
    for m in ki.outright_markets():
        listed.setdefault(m['event_ticker'], {}).setdefault(m['open_time'][:10], []).append(m['yes_sub_title'])
    for e in events.itertuples():
        if not e.draw_file:
            continue
        draw = json.loads((DRAWS / e.draw_file).read_text())
        wikitext = json.loads((DRAWS_RAW / f'{e.event}.json').read_text())['parse']['wikitext']
        r1 = [s['player'] for s in draw['slots'] if not s['bye'] and s['player']]
        release = rel.first_open[e.event][:10]
        at_release = [n for d, names in listed.get(e.event, {}).items() if d <= release for n in names]
        found = listing_round(round_participants(wikitext, r1), at_release)
        rel.loc[e.event, 'draw_release_date'] = release
        rel.loc[e.event, 'listing_round'] = found if found is not None else pd.NA
    rel.reset_index().to_csv(REPORTS / 'draw_release.csv', index=False)
    return rel


def main():
    events = in_scope_events()
    link = pd.read_csv(REPORTS / 'match_link.csv')
    main_link = main_draw_link(events, ac.match_table(), link)
    rel = fill_draw_release(events)
    print(events.groupby(['tour', 'level']).size().to_string(), '\nno draw:', int((events.draw_file == '').sum()))
    print(main_link.to_string())
    print(rel.loc[events.event, ['draw_size', 'markets_total', 'listing_round']].to_string())


if __name__ == '__main__':
    main()
