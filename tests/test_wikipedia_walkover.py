"""Tests for tdm.io.wikipedia_walkover: mark parsing, name matching, bisect search, both-play-later rule, API caching (no network)."""
import json

import pandas as pd
import pytest

from tdm.io import wikipedia_walkover as ww


def bracket(rows, template='16TeamBracket-Compact-Tennis3'):
    """Wikitext bracket from (round, slot, name, score_cell) rows."""
    lines = [f'{{{{{template}']
    for r, n, name, score in rows:
        lines += [f'|RD{r}-seed{n:02d}=', f'|RD{r}-team{n:02d}={{{{flagicon|X}}}} [[{name}|Abbr]]', f'|RD{r}-score{n:02d}-1={score}']
    return '\n'.join(lines) + '\n}}\n'


def test_pair_marks_w_o_on_advancing_entry():
    text = bracket([(2, 1, 'Matteo Arnaldi', ''), (2, 2, 'Flavio Cobolli', '<small>w/o</small>')])
    assert ww.pair_marks(text) == {frozenset(('Matteo Arnaldi', 'Flavio Cobolli')): ['Flavio Cobolli']}


def test_pair_marks_ret_and_case_and_odd_slot():
    text = bracket([(1, 3, 'A One', 'ret.'), (1, 4, 'B Two', '3'), (1, 5, 'C Three', 'RET'), (1, 6, 'D Four', '')])
    marks = ww.pair_marks(text)
    assert marks[frozenset(('A One', 'B Two'))] == ['A One']  # slot 3 pairs with 4
    assert marks[frozenset(('C Three', 'D Four'))] == ['C Three']  # slot 5 pairs with 6


def test_pair_marks_ignores_normal_scores_empty_and_names_containing_ret():
    text = bracket([(1, 1, 'Ret Player', '6'), (1, 2, 'Other', ''), (1, 3, 'Retief X', '7<sup>3</sup>'), (1, 4, 'Z', '')])
    assert ww.pair_marks(text) == {}
    assert ww.pair_marks('') == {}


def test_pair_marks_same_slot_in_different_brackets_not_mixed():
    text = bracket([(1, 1, 'A', 'w/o'), (1, 2, 'B', '')]) + bracket([(1, 1, 'C', ''), (1, 2, 'D', '')])
    assert list(ww.pair_marks(text)) == [frozenset(('A', 'B'))]


def test_pair_marks_missing_partner_skipped():
    assert ww.pair_marks(bracket([(1, 1, 'A', 'w/o')])) == {}


def test_marked_player_matches_kalshi_names_either_order():
    text = bracket([(2, 1, 'Markéta Vondroušová', ''), (2, 2, 'Aryna Sabalenka', 'w/o')])
    assert ww.marked_player(text, 'Marketa Vondrousova', 'Aryna Sabalenka') == 'Aryna Sabalenka'
    assert ww.marked_player(text, 'Aryna Sabalenka', 'Marketa Vondrousova') == 'Aryna Sabalenka'
    assert ww.marked_player(text, 'Aryna Sabalenka', 'Someone Else') is None
    assert ww.marked_player('', 'a b', 'c d') is None


@pytest.mark.parametrize('flags, expected', [
    ([False, False, True, True, True], 2),
    ([True, True, True], 0),
    ([False, False, False, True], 3),
    ([False, False], None),
    ([], None),
])
def test_first_marked_index(flags, expected):
    revisions = list(range(len(flags)))
    assert ww.first_marked_index(revisions, lambda r: flags[r]) == expected


def test_first_marked_index_fetch_count_is_logarithmic():
    calls = []
    flags = [i >= 700 for i in range(1000)]
    assert ww.first_marked_index(list(range(1000)), lambda r: calls.append(r) or flags[r]) == 700
    assert len(calls) <= 12


def markets_table():
    rows = []
    for match, close, a, b in [('M1', 100, 1, 2), ('M2', 200, 1, 3), ('M3', 300, 2, 4), ('M4', 50, 5, 6)]:
        for player in (a, b):
            rows.append(dict(tourney_id='T', match_id=match, close_ts=close, player_id=player))
    return pd.DataFrame(rows)


def test_both_play_later():
    markets = markets_table()
    assert ww.both_play_later(markets, markets[markets.match_id == 'M1'])  # player 1 in M2, player 2 in M3
    assert not ww.both_play_later(markets, markets[markets.match_id == 'M4'])  # nobody plays after
    assert not ww.both_play_later(markets, markets[markets.match_id == 'M2'])  # player 3 never plays again


def test_both_play_later_other_tournament_and_earlier_do_not_count():
    markets = markets_table()
    markets.loc[markets.match_id == 'M3', 'tourney_id'] = 'OTHER'
    assert not ww.both_play_later(markets, markets[markets.match_id == 'M1'])


def test_api_get_reads_saved_file_without_network(tmp_path, monkeypatch):
    monkeypatch.setattr(ww, 'RAW', tmp_path)
    params = {'action': 'query', 'x': 1}
    full = {**params, 'format': 'json', 'formatversion': 2, 'maxlag': 5}
    import hashlib
    (tmp_path / (hashlib.sha1(json.dumps(full, sort_keys=True).encode()).hexdigest() + '.json')).write_text('{"saved": true}')
    monkeypatch.setattr(ww.urllib.request, 'urlopen', lambda *a, **k: pytest.fail('network used'))
    assert ww.api_get(params) == {'saved': True}


def test_list_revisions_dedups_base_and_sorts(monkeypatch):
    responses = [
        {'query': {'pages': [{'revisions': [{'revid': 5, 'timestamp': '2025-01-01T00:00:00Z'}]}]}},
        {'query': {'pages': [{'revisions': [{'revid': 7, 'timestamp': '2025-01-03T00:00:00Z'}, {'revid': 5, 'timestamp': '2025-01-01T00:00:00Z'}]}]}, 'continue': {'rvcontinue': 'x'}},
        {'query': {'pages': [{'revisions': [{'revid': 6, 'timestamp': '2025-01-02T00:00:00Z'}]}]}},
    ]
    monkeypatch.setattr(ww, 'api_get', lambda params: responses.pop(0))
    from datetime import datetime, timezone
    revisions = ww.list_revisions('P', datetime(2025, 1, 1, tzinfo=timezone.utc), datetime(2025, 1, 9, tzinfo=timezone.utc))
    assert [r['revid'] for r in revisions] == [5, 6, 7]


def test_list_revisions_empty_page(monkeypatch):
    monkeypatch.setattr(ww, 'api_get', lambda params: {'query': {'pages': [{'missing': True}]}})
    from datetime import datetime, timezone
    assert ww.list_revisions('P', datetime(2025, 1, 1, tzinfo=timezone.utc), datetime(2025, 1, 9, tzinfo=timezone.utc)) == []
