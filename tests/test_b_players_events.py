"""Tests for match-list extension, entity resolution (tdm.entities.players) and event-list and match-link helpers (tdm.analysis.b_events)."""
import json

import pandas as pd

from tdm.analysis import b_events as be
from tdm.entities import players as pl
from tdm.io import kalshi_ingest as ki


def cands():
    rows = [(1, 'Jeffrey John', 'Wolf'), (2, 'Yibing', 'Wu'), (3, 'Daniel', 'Evans'), (4, 'Adolfo Daniel', 'Vallejo'), (5, 'Elmer', 'Moller'),
            (6, 'Alex', 'Smith'), (7, 'Alex', 'Smith'), (8, 'Soon Woo', 'Kwon')]
    df = pd.DataFrame(rows, columns=['player_id', 'name_first', 'name_last'])
    df['norm'] = (df.name_first + ' ' + df.name_last).map(pl.normalize)
    df['first'] = df.name_first.map(lambda s: pl.normalize(s).split())
    df['last'] = df.name_last.map(pl.normalize)
    return df


def test_resolve_each_rule():
    c = cands()
    assert pl.resolve('Yibing Wu', c) == (2, 'exact', 100.0)
    assert pl.resolve('Wu Yibing', c)[:2] == (2, 'rotated')
    assert pl.resolve('Kwon Soon-woo', c)[:2] == (8, 'rotated')  # hyphen becomes a space
    assert pl.resolve('J.J. Wolf', c)[:2] == (1, 'initials')
    assert pl.resolve('Dan Evans', c)[:2] == (3, 'prefix')
    assert pl.resolve('Daniel Vallejo', c)[:2] == (4, 'prefix')
    assert pl.resolve('Elmer Møller', c)[:2] == (5, 'exact')  # accent stripped by normalize
    assert pl.resolve('Elmer Moler', c)[:2] == (5, 'fuzzy')


def test_resolve_refuses_to_guess():
    c = cands()
    assert pl.resolve('Alex Smith', c)[:2] == (None, 'ambiguous')  # two players with the same name
    assert pl.resolve('Zzz Qqq', c)[:2] == (None, 'unmatched')
    assert pl.resolve('', c)[:2] == (None, 'unmatched')  # empty name: no crash, no match


def test_map_names_override_wta_and_cache():
    c = cands()
    names = [('ATP', 'draw', 'E1', 'Zzz Qqq'), ('ATP', 'kalshi', 'E1', 'Zzz Qqq'), ('WTA', 'draw', 'E2', 'Iga Swiatek'), ('ATP', 'draw', 'E1', 'Yibing Wu')]
    wta = pd.DataFrame({'player_id': [7], 'norm': ['iga swiatek'], 'first': [['iga']], 'last': ['swiatek']})
    t = pl.map_names(names, {'ATP': c, 'WTA': wta}, {('ATP', 'Zzz Qqq'): 99})
    assert list(t.player_id) == [99, 99, 7, 2] and list(t.method) == ['override', 'override', 'exact', 'exact']
    assert pl.map_names([('WTA', 'draw', 'E2', 'Nobody Here')], {'WTA': wta}, {}).method.iloc[0] == 'unmatched'
    assert pl.map_names([], {}, {}).empty


def test_candidates_reads_tour_folder_and_recent_players(tmp_path, monkeypatch):
    (tmp_path / 'wta_players.csv').write_text('player_id,name_first,name_last\n1,Iga,Swiatek\n2,Old,Timer\n3,Mirra,Andreeva\n')
    (tmp_path / 'wta_matches_2025.csv').write_text('winner_id,loser_id\n1,3\n')
    (tmp_path / 'wta_matches_2019.csv').write_text('winner_id,loser_id\n2,2\n')  # outside 2025-26: ignored
    monkeypatch.setitem(pl.SACKMANN, 'WTA', tmp_path)
    c = pl.candidates('WTA')
    assert sorted(c.player_id) == [1, 3] and set(c.columns) == {'player_id', 'norm', 'first', 'last'}


def test_same_player_and_is_listed():
    assert be.same_player('Wu Yibing', 'Yibing Wu') and be.same_player('Dan Evans', 'Daniel Evans') and be.same_player('Daniel Evans', 'Dan Evans')
    assert not be.same_player('Alex Smith', 'Alex Jones')
    assert be.is_listed('Yibing Wu', ['Carlos Alcaraz', 'Wu Yibing']) and not be.is_listed('Yibing Wu', [])


def wikitext(names16):
    """One 16-team section (RD1-RD4) plus an 8-team finals bracket (RD1-RD3), enough to test the round grouping."""
    sec = '{{16TeamBracket\n' + ''.join(f'| RD1-team{i:02d}=[[{n}]]\n' for i, n in enumerate(names16, 1))
    sec += ''.join(f'| RD2-team{i:02d}=[[{n}]]\n' for i, n in enumerate(names16[::2], 1))
    sec += ''.join(f'| RD3-team{i:02d}=[[{n}]]\n' for i, n in enumerate(names16[::4], 1))
    sec += ''.join(f'| RD4-team{i:02d}=[[{n}]]\n' for i, n in enumerate(names16[::8], 1))
    fin = '{{8TeamBracket\n' + ''.join(f'| RD1-team{i:02d}=[[{n}]]\n' for i, n in enumerate(names16[::2], 1))
    fin += ''.join(f'| RD2-team{i:02d}=[[{n}]]\n' for i, n in enumerate(names16[::4], 1))
    fin += ''.join(f'| RD3-team{i:02d}=[[{n}]]\n' for i, n in enumerate(names16[::8], 1))
    return fin + sec


def test_round_participants_counts_and_listing_round():
    names = [f'Player {chr(97 + i) * 3}' for i in range(16)]  # letters only: normalize drops digits
    rounds = be.round_participants(wikitext(names), names)
    # 16-player draw: R1 (16), R2 (8 from RD2 and the finals RD1, merged), R3 (4), R4 (2)
    assert [len(r) for r in rounds] == [16, 8, 4, 2]
    assert be.listing_round(rounds, names) == 1  # everyone listed
    assert be.listing_round(rounds, [names[0], names[8]]) == 4  # only the two finalists listed
    assert be.listing_round(rounds, []) is None  # nobody listed: no valid round
    assert be.round_participants('no brackets here', ['A', 'B']) == [['A', 'B']]


def test_main_draw_link_drops_qualifying(tmp_path, monkeypatch):
    monkeypatch.setattr(be, 'DRAWS', tmp_path)
    monkeypatch.setattr(be, 'REPORTS', tmp_path)
    slots = [{'player': n, 'bye': False} for n in ('Aaa Aaa', 'Bbb Bbb', 'Ccc Ccc', 'Ddd Ddd')] + [{'player': 'Bye', 'bye': True}]
    (tmp_path / 'd.json').write_text(json.dumps({'slots': slots}))
    mt = pd.DataFrame([dict(event='M1', player='Aaa Aaa', tour='ATP', year='2026', key='k', match_date=pd.Timestamp('2026-01-20')),
                       dict(event='M1', player='Bbb Bbb', tour='ATP', year='2026', key='k', match_date=pd.Timestamp('2026-01-20')),
                       dict(event='Q1', player='Aaa Aaa', tour='ATP', year='2026', key='k', match_date=pd.Timestamp('2026-01-10')),  # qualifying: opponent not in draw
                       dict(event='Q1', player='Zzz Zzz', tour='ATP', year='2026', key='k', match_date=pd.Timestamp('2026-01-10')),
                       dict(event='N1', player=None, tour='ATP', year='2026', key='k', match_date=pd.Timestamp('2026-01-21'))])  # missing name
    events = pd.DataFrame([dict(event='E', tour='ATP', level='Slam', year=2026, draw_file='d.json')])
    link = pd.DataFrame([dict(event='E', place_key='k', match_events=3, match_markets=5, unmatched_reason='')])
    out = be.main_draw_link(events, mt, link).iloc[0]
    assert (out.linked_events, out.main_events, out.max_draw_matches, out.main_minus_max) == (3, 1, 3, -2)
    assert out.first_main == out.last_main == pd.Timestamp('2026-01-20')


def test_main_draw_link_keeps_override_spelling(tmp_path, monkeypatch):
    monkeypatch.setattr(be, 'DRAWS', tmp_path)
    monkeypatch.setattr(be, 'REPORTS', tmp_path)
    monkeypatch.setattr(be, 'load_overrides', lambda: {('ATP', 'Jeffrey John Wolf'): 9})
    slots = [{'player': 'J.J. Wolf', 'bye': False, 'player_id': 9}, {'player': 'Bbb Bbb', 'bye': False, 'player_id': None}]
    (tmp_path / 'd.json').write_text(json.dumps({'slots': slots}))
    mt = pd.DataFrame([dict(event='M1', player=n, tour='ATP', year='2026', key='k', match_date=pd.Timestamp('2026-01-20')) for n in ('Jeffrey John Wolf', 'Bbb Bbb')])
    events = pd.DataFrame([dict(event='E', tour='ATP', level='Slam', year=2026, draw_file='d.json')])
    link = pd.DataFrame([dict(event='E', place_key='k', match_events=1, match_markets=2, unmatched_reason='')])
    assert be.main_draw_link(events, mt, link).iloc[0].main_events == 1


def test_main_draw_link_unlinked_event(tmp_path, monkeypatch):
    monkeypatch.setattr(be, 'DRAWS', tmp_path)
    monkeypatch.setattr(be, 'REPORTS', tmp_path)
    (tmp_path / 'd.json').write_text(json.dumps({'slots': [{'player': 'Aaa Aaa', 'bye': False}, {'player': 'Bbb Bbb', 'bye': False}]}))
    events = pd.DataFrame([dict(event='E', tour='ATP', level='Slam', year=2025, draw_file='d.json')])
    link = pd.DataFrame([dict(event='E', place_key='k', match_events=0, match_markets=0, unmatched_reason='no match markets on disk')])
    mt = pd.DataFrame(columns=['event', 'player', 'tour', 'year', 'key', 'match_date'])
    out = be.main_draw_link(events, mt, link).iloc[0]
    assert out.main_events == 0 and out.reason == 'no match markets on disk'


def test_save_match_extension_dedupes_and_never_overwrites(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'data/raw/kalshi').mkdir(parents=True)
    known = tmp_path / 'known.json'
    known.write_text(json.dumps([{'ticker': 'A'}]))
    pages = [({}, [{'ticker': 'A'}, {'ticker': 'B'}]), ({}, [{'ticker': 'B'}, {'ticker': 'C'}])]  # A already saved; B repeated across pages
    monkeypatch.setattr(ki.k, 'pages', lambda *a, **kw: iter(pages))
    assert ki.save_match_extension('S', '2026-10-25T00:00:00Z', [known]) == 2
    saved = tmp_path / 'data/raw/kalshi/markets_S_since_2026-10-25.json'
    assert sorted(m['ticker'] for m in json.loads(saved.read_text())) == ['B', 'C']
    monkeypatch.setattr(ki.k, 'pages', lambda *a, **kw: iter([]))  # second call must not refetch or overwrite
    assert ki.save_match_extension('S', '2026-10-25T00:00:00Z', [known]) == 2
