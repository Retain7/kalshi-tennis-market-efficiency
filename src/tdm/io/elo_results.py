"""Builds data/clean/elo_results.csv: one normalized results table (main tour, both tours) for the Elo ratings.
- WTA: Sackmann mirror files, start year to 2026-05-25. ATP: Sackmann start year to 2020, TML (data/clean/tml_matches.csv) 2021 to 2026-10-26.
- ATP ids: Sackmann and TML ids differ. One join on (name_key of winner and loser, round, and date within 7 days or same tourney_id) between Sackmann 2025-26 and TML gives
  a Sackmann-id -> TML-id map. Sackmann ids with no (or conflicting) match stay as 'sack:<id>' (never guessed).
- Sackmann ATP 2025-26 rows are added only when the same join finds no TML row (duplicate rule); their players are mapped with the same id map.
- Flags from score: 'W/O' walkover; 'RET' or 'DEF' retirement. Run: PYTHONPATH=src python3 -m tdm.io.elo_results [start_year]
"""
import sys
from pathlib import Path

import pandas as pd

from tdm.entities.elo import ROUND_ORDER

SACK_ATP, SACK_WTA, TML_FILE = Path('data/raw/sackmann'), Path('data/raw/sackmann_wta'), Path('data/clean/tml_matches.csv')
OUT, REPORT = Path('data/clean/elo_results.csv'), Path('reports/elo_results_manifest.md')
TWIN_DAYS = 14  # a two-week event: Sackmann start date vs a TML match day (Indian Wells 2026 differs by up to 11 days)
JOIN_DAYS = 7  # Sackmann gives the tournament start, TML its own date; same event rows differ by a few days
COLUMNS = ['date', 'tour', 'tourney_id', 'round_order', 'winner_id', 'loser_id', 'surface', 'best_of', 'winner_rank', 'loser_rank',
           'walkover', 'retirement', 'source', 'winner_seed', 'loser_seed', 'draw_size']


# Args: names (Series) player names.
# Returns: Series, lowercase names with everything but letters and digits removed ('Alex De Minaur' and 'Alex de Minaur' agree; hyphens vanish).
# Modifies: nothing.
# Goal: spelling-proof join key for names (the two sources differ in case and hyphens for the same player).
def name_key(names):
    return names.fillna('').str.lower().str.replace(r'[^a-z0-9]', '', regex=True)


# Args: raw (DataFrame) a Sackmann- or TML-format match table; tour (str); source (str) label; date_format (str or None) for tourney_date.
# Returns: (DataFrame, int). Table with COLUMNS plus winner_name, loser_name (as name_key), round, match_num; and the number of rows dropped for a missing round.
# Modifies: nothing.
# Goal: one conversion for both file formats (same column names). Round label -> round_order; walkover = 'W/O' in score; retirement = 'RET' or 'DEF'.
def standardize(raw, tour, source, date_format=None):
    has_round = raw['round'].notna()
    dropped = int((~has_round).sum())
    raw = raw[has_round]
    unknown = set(raw['round']) - set(ROUND_ORDER)
    if unknown:
        raise ValueError(f'unknown round labels: {unknown}')
    score = raw['score'].fillna('')
    out = pd.DataFrame({
        'date': pd.to_datetime(raw['tourney_date'].astype(str), format=date_format), 'tour': tour, 'tourney_id': raw['tourney_id'].astype(str),
        'round_order': raw['round'].map(ROUND_ORDER), 'winner_id': raw['winner_id'].astype(str), 'loser_id': raw['loser_id'].astype(str),
        'surface': raw['surface'], 'best_of': raw['best_of'], 'winner_rank': raw['winner_rank'], 'loser_rank': raw['loser_rank'],
        'walkover': score.str.contains('W/O'), 'retirement': score.str.contains('RET|DEF'), 'source': source,
        'winner_seed': pd.to_numeric(raw['winner_seed'], errors='coerce'), 'loser_seed': pd.to_numeric(raw['loser_seed'], errors='coerce'),
        'draw_size': pd.to_numeric(raw['draw_size'], errors='coerce'),
        'winner_name': name_key(raw['winner_name']), 'loser_name': name_key(raw['loser_name']), 'round': raw['round'], 'match_num': raw['match_num']})
    return out, dropped


# Args: df (DataFrame) standardized rows.
# Returns: (DataFrame, int). Rows with the first copy of each (tourney_id, match_num) kept; and the number removed.
# Modifies: nothing.
# Goal: remove year-file overlap (a season's first week sits in the previous year's file, and again in its own).
def dedupe(df):
    kept = df.drop_duplicates(['tourney_id', 'match_num'], keep='first')
    return kept, len(df) - len(kept)


# Args: sack (DataFrame) Sackmann ATP rows; tml (DataFrame) TML rows; both standardized.
# Returns: DataFrame with one row per sack row: sack index 'sack_row', and 'in_tml' (bool): a TML row has the same winner name, loser name and round
#   with date within JOIN_DAYS or the same tourney_id. Also 'winner_tml', 'loser_tml' (TML ids of the matched row, NaN when not matched).
# Modifies: nothing.
# Goal: the one documented join (name + round + date window) used for both the duplicate rule and the id map.
def join_sack_tml(sack, tml):
    left = sack[['winner_name', 'loser_name', 'round', 'date', 'tourney_id']].reset_index(names='sack_row')
    right = tml[['winner_name', 'loser_name', 'round', 'date', 'tourney_id', 'winner_id', 'loser_id']].rename(
        columns={'date': 'tml_date', 'tourney_id': 'tml_event', 'winner_id': 'winner_tml', 'loser_id': 'loser_tml'})
    both = left.merge(right, on=['winner_name', 'loser_name', 'round'], how='left')
    near = (both['date'] - both['tml_date']).abs() <= pd.Timedelta(days=JOIN_DAYS)
    both = both[both['tml_date'].isna() | near | (both['tourney_id'] == both['tml_event'])]  # same event id also counts (a Slam spans two weeks)
    both['in_tml'] = both['tml_date'].notna()
    both = both.drop_duplicates('sack_row')  # a sack row matching two TML rows keeps the first
    missing = ~left['sack_row'].isin(both['sack_row'])  # rows whose only candidates were outside the window
    extra = pd.DataFrame({'sack_row': left.loc[missing, 'sack_row'], 'in_tml': False})
    return pd.concat([both[['sack_row', 'in_tml', 'winner_tml', 'loser_tml']], extra], ignore_index=True)


# Args: matched (DataFrame) join_sack_tml output; sack (DataFrame) the Sackmann rows it was built from.
# Returns: dict[str, str], Sackmann id -> TML id, only where every matched row for that Sackmann id gives one TML id.
# Modifies: nothing.
# Goal: the id bridge. Conflicting ids (one Sackmann id with two TML ids, or two Sackmann ids to one TML id) are left out, not guessed.
def build_id_map(matched, sack):
    hit = matched[matched['in_tml']].set_index('sack_row')
    pairs = pd.concat([
        pd.DataFrame({'sack': sack.loc[hit.index, 'winner_id'].values, 'tml': hit['winner_tml'].values}),
        pd.DataFrame({'sack': sack.loc[hit.index, 'loser_id'].values, 'tml': hit['loser_tml'].values})]).drop_duplicates()
    pairs = pairs[~pairs['sack'].duplicated(keep=False) & ~pairs['tml'].duplicated(keep=False)]
    return dict(zip(pairs['sack'], pairs['tml']))


# Args: sack (DataFrame) Sackmann ATP rows (standardized, with names); tml (DataFrame) TML rows; id_map (dict) from build_id_map.
# Returns: dict[str, str], extra Sackmann id -> TML id links for ids not in id_map: the name (name_key) belongs to exactly one Sackmann id and exactly one TML id,
#   and that TML id is not already the target of id_map or of another link.
# Modifies: nothing.
# Goal: decision D51: link players by unique identical name so a player does not get two Elo histories (before and after 2021).
def name_links(sack, tml, id_map):
    def names_ids(frame):
        pairs = pd.concat([frame[['winner_name', 'winner_id']].set_axis(['name', 'id'], axis=1),
                           frame[['loser_name', 'loser_id']].set_axis(['name', 'id'], axis=1)]).drop_duplicates()
        return pairs[pairs['name'] != ''].groupby('name')['id'].agg(list)
    sack_ids, tml_ids = names_ids(sack), names_ids(tml)
    taken = set(id_map.values())
    links = {}
    for name, ids in sack_ids.items():
        if len(ids) == 1 and ids[0] not in id_map and name in tml_ids.index and len(tml_ids[name]) == 1 and tml_ids[name][0] not in taken:
            links[ids[0]] = tml_ids[name][0]
    return links


# Args: added (DataFrame) Sackmann rows kept after the join (standardized, with names); tml (DataFrame) TML rows (standardized, with names).
# Returns: DataFrame, `added` without the rows that have a TML twin: same winner name and loser name, and either the same tourney_id, or the same round_order
#   with dates within TWIN_DAYS. (Rule fixed 2026-11-30 before any new Elo number: the same two players cannot meet twice in one event.)
# Modifies: nothing.
# Goal: remove duplicates the join missed (different tourney id such as '2026-0404' vs '2026-404', Sackmann tournament-start date far from the TML match day, differing round label).
def drop_tml_twins(added, tml):
    keys = ['winner_name', 'loser_name']
    left = added[keys + ['tourney_id', 'round_order', 'date']].reset_index(names='added_row')
    right = tml[keys + ['tourney_id', 'round_order', 'date']].rename(columns={'tourney_id': 'tml_event', 'round_order': 'tml_round', 'date': 'tml_date'})
    both = left.merge(right, on=keys)
    same_event = (both['tourney_id'] == both['tml_event']) | ((both['round_order'] == both['tml_round']) & ((both['date'] - both['tml_date']).abs() <= pd.Timedelta(days=TWIN_DAYS)))
    return added.drop(index=both.loc[same_event, 'added_row'].unique())


# Args: df (DataFrame) Sackmann ATP rows; id_map (dict) from build_id_map.
# Returns: (DataFrame, set, set). Rows with ids mapped to TML ids (unmapped -> 'sack:<id>'), the unmapped Sackmann ids, all Sackmann ids seen.
# Modifies: nothing.
# Goal: put every ATP row in one id space; unmapped players are visible by their prefix.
def map_ids(df, id_map):
    df = df.copy()
    seen = set(df['winner_id']) | set(df['loser_id'])
    for col in ['winner_id', 'loser_id']:
        df[col] = df[col].map(lambda i: id_map.get(i, 'sack:' + i))
    return df, {i for i in seen if i not in id_map}, seen


# Args: start_year (int) first season to include (default 2015, open decision).
# Returns: (DataFrame, dict). The results table (COLUMNS) and counts for the manifest (plus 'id_map': Sackmann id -> TML id, all ATP links).
# Modifies: nothing (reads files only).
# Goal: assemble WTA, ATP Sackmann, TML and the non-duplicate Sackmann 2025-26 ATP rows into one table.
def build(start_year=2015):
    info = {}
    wta_files = [SACK_WTA / f'wta_matches_{y}.csv' for y in range(start_year, 2027)]
    wta, wta_drop = standardize(pd.concat(pd.read_csv(f, low_memory=False) for f in wta_files if f.exists()), 'WTA', 'sackmann_wta', '%Y%m%d')
    wta, info['wta_dupes'] = dedupe(wta)
    info['wta_missing_round'] = wta_drop

    old_files = [SACK_ATP / f'atp_matches_{y}.csv' for y in range(start_year, 2021)]
    old = [pd.read_csv(f, low_memory=False) for f in old_files if f.exists()]
    sack_old, old_drop = standardize(pd.concat(old), 'ATP', 'sackmann_atp', '%Y%m%d') if old else (None, 0)
    if sack_old is not None:
        sack_old, info['atp_old_dupes'] = dedupe(sack_old)

    tml_raw = pd.read_csv(TML_FILE, low_memory=False)
    tml_raw = tml_raw[(tml_raw['draw'] == 'main') & (pd.to_datetime(tml_raw['tourney_date']) >= f'{start_year}-01-01')]
    tml, tml_drop = standardize(tml_raw, 'ATP', 'tml', '%Y-%m-%d')
    tml, info['tml_dupes'] = dedupe(tml)

    new_raw = pd.concat(pd.read_csv(SACK_ATP / f'atp_matches_{y}.csv', low_memory=False) for y in (2025, 2026))
    sack_new, new_drop = standardize(new_raw, 'ATP', 'sackmann_atp_added', '%Y%m%d')
    sack_new, info['atp_new_dupes'] = dedupe(sack_new)
    sack_new = sack_new.reset_index(drop=True)
    matched = join_sack_tml(sack_new, tml).sort_values('sack_row')
    id_map = build_id_map(matched, sack_new)
    info['sack_new_rows'], info['sack_new_in_tml'] = len(sack_new), int(matched['in_tml'].sum())
    info['id_map_size'] = len(id_map)
    added = sack_new.loc[matched.loc[~matched['in_tml'], 'sack_row']]
    kept = drop_tml_twins(added, tml)
    info['twins_removed'] = len(added) - len(kept)
    info['twins_removed_by_year'] = added.loc[added.index.difference(kept.index), 'date'].dt.year.value_counts().sort_index().to_dict()
    added = kept

    parts = [added] + ([sack_old] if sack_old is not None else [])
    links = name_links(pd.concat(parts), tml, id_map)               # D51: unique identical names
    info['name_links'] = len(links)
    id_map = {**id_map, **links}
    info['id_map'] = id_map                                         # Sackmann id -> TML id (used by elo_match_table; left out of the manifest)
    mapped, unmapped, seen = map_ids(pd.concat(parts), id_map)
    added_n = len(added)
    info['added_rows'] = added_n
    info['sack_players_seen'], info['sack_players_unmapped'] = len(seen), len(unmapped)
    # Unmapped players that still share an identical full name with TML (ambiguous or already taken; left unlinked).
    names = pd.concat([pd.concat(parts)[['winner_id', 'winner_name']].set_axis(['id', 'name'], axis=1),
                       pd.concat(parts)[['loser_id', 'loser_name']].set_axis(['id', 'name'], axis=1)]).drop_duplicates()
    tml_names = set(tml['winner_name']) | set(tml['loser_name'])
    info['unmapped_name_in_tml'] = int(names[names['id'].isin(unmapped) & names['name'].isin(tml_names)]['id'].nunique())
    unmapped_rows = mapped['winner_id'].str.startswith('sack:') | mapped['loser_id'].str.startswith('sack:')
    info['rows_with_unmapped'] = {s: int(unmapped_rows[mapped['source'] == s].sum()) for s in mapped['source'].unique()}
    info['tml_missing_round'], info['atp_old_missing_round'], info['new_missing_round'] = tml_drop, old_drop, new_drop

    table = pd.concat([wta, tml, mapped], ignore_index=True)
    table = table.sort_values(['tour', 'date', 'tourney_id', 'round_order']).reset_index(drop=True)
    return table[COLUMNS], info


# Args: frame (DataFrame) small table.
# Returns: str, the table as markdown (index as first column).
# Modifies: nothing.
# Goal: markdown tables without the optional tabulate package.
def md(frame):
    head = [str(frame.index.name or '')] + [str(c) for c in frame.columns]
    rows = [[str(i)] + [str(v) for v in r] for i, r in zip(frame.index, frame.values)]
    return '\n'.join(['| ' + ' | '.join(r) + ' |' for r in [head, ['---'] * len(head)] + rows])


# Args: table (DataFrame) output of build; info (dict) its counts.
# Returns: None.
# Modifies: writes REPORT (markdown file).
# Goal: short data report: rows per tour/source/year, unmapped counts, flags, best-of-5 rows.
def write_report(table, info):
    year = table['date'].dt.year
    per = table.groupby(['tour', 'source', year]).size().unstack(0).fillna(0).astype(int)
    lines = ['# Elo results manifest', '', f'Built by `src/tdm/io/elo_results.py` into `data/clean/elo_results.csv` ({len(table):,} rows). Start year {int(year.min())}.',
             'Sources: WTA Sackmann mirror main; ATP Sackmann (start year-2020); ATP TML main draw 2021 on; Sackmann ATP 2025-26 rows with no TML match.',
             'Date ranges: ' + '; '.join(f'{s} {g.date.min():%Y-%m-%d} to {g.date.max():%Y-%m-%d}' for s, g in table.groupby('source')) + '.', '',
             '## Rules',
             f'- Duplicate/id join: Sackmann row = TML row if winner name, loser name and round are equal and dates within {JOIN_DAYS} days '
             f'(Sackmann has the tournament start date) or tourney_id equal.',
             '- Sackmann id -> TML id map built from those matched rows; an id with two partners is left out. Then (D51) '
             'unmapped ids whose name is identical and unique on both sides are linked (`name_links`). Unmapped ids are written `sack:<id>`.',
             '- Twin rule (`drop_tml_twins`): a remaining Sackmann row is dropped if a TML row has the same winner and loser and the same tourney_id, or the same round with dates within 14 days.',
             '- Year-file overlap removed on (tourney_id, match_num), first copy kept. TML qualifying rows excluded. Rows with no round label dropped.', '',
             '## Counts']
    lines += [f'- {k}: {v}' for k, v in info.items() if k != 'id_map']
    lines += ['', '## Rows per tour, source and year', '', md(per), '', '## Flags per tour']
    flags = table.groupby('tour')[['walkover', 'retirement']].sum().astype(int)
    lines += ['', md(flags), '', '## Best-of-5 rows per year and tour', '']
    bo5 = table[table['best_of'] == 5].groupby([year[table['best_of'] == 5], 'tour']).size().unstack(1).fillna(0).astype(int)
    lines += [md(bo5), '']
    REPORT.write_text('\n'.join(lines))


if __name__ == '__main__':
    years = int(sys.argv[1]) if len(sys.argv) > 1 else 2015
    result, counts = build(years)
    result.to_csv(OUT, index=False)
    write_report(result, counts)
    print(len(result), {k: v for k, v in counts.items() if k != 'id_map'})
