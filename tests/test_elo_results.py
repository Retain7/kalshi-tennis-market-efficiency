"""Tests for src/tdm/io/elo_results.py: flags, round order, year-overlap dedupe, name key, Sackmann/TML join, id map, unmapped ids."""
import pandas as pd
import pytest

from tdm.io import elo_results as er


def raw_row(**kw):
    base = dict(tourney_id='2025-1', tourney_date=20250106, match_num=1, winner_id=1, loser_id=2, winner_name='A B', loser_name='C D', round='F',
                score='6-3 6-4', surface='Hard', best_of=3, winner_rank=5, loser_rank=9)
    base.update(kw)
    return base


def test_standardize_flags_rounds_and_missing_round():
    raw = pd.DataFrame([raw_row(score='W/O'), raw_row(match_num=2, score='6-3 2-1 RET', round='Q1'), raw_row(match_num=3, score='7-5 DEF'),
                        raw_row(match_num=4, score=None), raw_row(match_num=5, round=None)])
    out, dropped = er.standardize(raw, 'ATP', 's', '%Y%m%d')
    assert dropped == 1 and len(out) == 4
    assert out['walkover'].tolist() == [True, False, False, False]
    assert out['retirement'].tolist() == [False, True, True, False]
    assert out['round_order'].tolist() == [7, -3, 7, 7]
    assert out['date'].iloc[0] == pd.Timestamp('2025-01-06') and out['winner_id'].iloc[0] == '1'


def test_standardize_unknown_round_raises():
    with pytest.raises(ValueError):
        er.standardize(pd.DataFrame([raw_row(round='ZZ')]), 'ATP', 's', '%Y%m%d')


def test_name_key_ignores_case_hyphen_and_nan():
    assert er.name_key(pd.Series(['Alex De Minaur', 'alex de minaur', 'Jan-Lennard Struff', None])).tolist() == \
        ['alexdeminaur', 'alexdeminaur', 'janlennardstruff', '']


def test_dedupe_keeps_first_copy_of_year_overlap():
    df = pd.DataFrame([raw_row(), raw_row(), raw_row(match_num=2), raw_row(tourney_id='2025-2')])
    kept, removed = er.dedupe(df)
    assert removed == 1 and len(kept) == 3


def make(rows, source):
    return er.standardize(pd.DataFrame(rows), 'ATP', source, '%Y-%m-%d' if source == 'tml' else '%Y%m%d')[0].reset_index(drop=True)


def test_join_duplicate_rule_window_and_id_map():
    sack = make([raw_row(winner_id=11, loser_id=12, winner_name='Alex de Minaur', loser_name='C D', tourney_date=20250106),           # in TML (spelling, +3 days)
                 raw_row(match_num=2, tourney_date=20250106, winner_name='E F', loser_name='G H', winner_id=13, loser_id=14),         # TML copy 30 days away: added
                 raw_row(match_num=3, tourney_date=20250106, winner_name='I J', loser_name='K L', winner_id=15, loser_id=16, tourney_id='T')],  # same event id, 12 days away: in TML
                'sack')
    tml = make([raw_row(winner_id='X1', loser_id='X2', winner_name='Alex De Minaur', loser_name='C D', tourney_date='2025-01-09'),
                raw_row(winner_id='X3', loser_id='X4', winner_name='E F', loser_name='G H', tourney_date='2025-02-05', tourney_id='OTHER'),
                raw_row(winner_id='X5', loser_id='X6', winner_name='I J', loser_name='K L', tourney_date='2025-01-18', tourney_id='T')], 'tml')
    matched = er.join_sack_tml(sack, tml).sort_values('sack_row')
    assert matched['in_tml'].tolist() == [True, False, True]
    assert er.build_id_map(matched, sack) == {'11': 'X1', '12': 'X2', '15': 'X5', '16': 'X6'}
    mapped, unmapped, seen = er.map_ids(sack, {'11': 'X1'})
    assert mapped['winner_id'].iloc[0] == 'X1' and mapped['winner_id'].iloc[1] == 'sack:13'
    assert '11' not in unmapped and '13' in unmapped and len(seen) == 6


def test_id_map_drops_conflicting_ids():
    sack = make([raw_row(winner_id=11, loser_id=12), raw_row(match_num=2, winner_id=11, loser_id=13, winner_name='E F', loser_name='G H')], 'sack')
    tml = make([raw_row(winner_id='X1', loser_id='X2', tourney_date='2025-01-06'),
                raw_row(winner_id='X9', loser_id='X3', winner_name='E F', loser_name='G H', tourney_date='2025-01-06')], 'tml')
    mapping = er.build_id_map(er.join_sack_tml(sack, tml), sack)
    assert '11' not in mapping and mapping == {'12': 'X2', '13': 'X3'}


def test_join_empty_tml_marks_all_added():
    sack = make([raw_row()], 'sack')
    tml = make([raw_row(winner_name='Z Z', tourney_date='2025-01-06')], 'tml')
    assert er.join_sack_tml(sack, tml)['in_tml'].tolist() == [False]
