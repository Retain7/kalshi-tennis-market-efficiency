"""Tests for src/tdm/io/kalshi_milestones.py: record reading, parsing, resume, request cap, table and US Open preview (no network)."""
import json

import pandas as pd
import pytest

from tdm.io import kalshi_milestones as km

MS = {'id': 'm1', 'start_date': '2025-08-30T15:00:00Z', 'last_updated_ts': '2026-03-26T07:00:00Z', 'title': 'Sabalenka vs Vondrousova',
      'details': {'tournament_name': 'US Open Singles', 'round': 'Quarterfinal', 'tour': 'WTA'}}


def test_parse_milestone_full_missing_and_no_vs():
    row = km.parse_milestone('E1', [MS, {'id': 'second'}])
    assert (row['milestone_id'], row['tournament_name'], row['round'], row['tour'], row['players']) == ('m1', 'US Open Singles', 'Quarterfinal', 'WTA', 'Sabalenka vs Vondrousova')
    assert row['start_date'] == '2025-08-30T15:00:00Z'
    for empty in (None, []):
        r = km.parse_milestone('E2', empty)
        assert r['event_ticker'] == 'E2' and r['milestone_id'] is None and r['start_date'] is None
    no_vs = km.parse_milestone('E3', [{**MS, 'title': 'Doubles final'}])
    assert no_vs['players'] is None
    no_details = km.parse_milestone('E4', [{'id': 'x', 'details': None}])
    assert no_details['milestone_id'] == 'x' and no_details['round'] is None


def test_load_saved_reads_both_formats_blank_lines_and_later_file_wins(tmp_path):
    (tmp_path / 'a.jsonl').write_text(json.dumps({'e': 'A', 'ms': [MS]}) + '\n\n' + json.dumps({'e': 'B', 'ms': None}) + '\n')
    (tmp_path / 'b.json').write_text(json.dumps([{'e': 'C', 'ms': [MS]}, {'e': 'A', 'ms': []}]))
    saved = km.load_saved(tmp_path)
    assert set(saved) == {'A', 'B', 'C'} and saved['A'] == [] and saved['B'] is None
    assert km.load_saved(tmp_path / 'missing') == {}


def test_download_cap_refuses_before_any_request(monkeypatch, tmp_path):
    monkeypatch.setattr(km.kc, 'get', lambda *a, **k: pytest.fail('network called'))
    with pytest.raises(RuntimeError):
        km.download(['E'] * 3, max_requests=2)
    with pytest.raises(RuntimeError):
        km.download(['E'] * 3, max_seconds=1)


def test_download_appends_raw_body_and_resume_skips_saved(monkeypatch, tmp_path):
    monkeypatch.setattr(km, 'RAW', tmp_path)
    monkeypatch.setattr(km, 'FETCHED', tmp_path / 'f.jsonl')
    monkeypatch.setattr(km, 'PACE_SECONDS', 0)
    calls = []
    monkeypatch.setattr(km.kc, 'get', lambda path, **p: calls.append((path, p)) or {'milestones': [MS], 'cursor': ''})
    assert km.download(['E1', 'E2']) == 2
    assert calls[0] == ('/milestones', {'limit': 5, 'related_event_ticker': 'E1'})
    assert km.load_saved(tmp_path) == {'E1': [MS], 'E2': [MS]}
    assert km.download([]) == 0 and len(calls) == 2


def test_build_table_skips_unsaved_and_writes(monkeypatch, tmp_path):
    (tmp_path / 'a.jsonl').write_text(json.dumps({'e': 'A', 'ms': [MS]}) + '\n' + json.dumps({'e': 'B', 'ms': []}) + '\n')
    monkeypatch.setattr(km, 'RAW', tmp_path)
    monkeypatch.setattr(km, 'OUT', tmp_path / 'out' / 't.csv.gz')
    table = km.build_table(['A', 'B', 'NOT_SAVED'])
    assert list(table.event_ticker) == ['A', 'B'] and pd.isna(table.milestone_id[1])
    assert pd.read_csv(km.OUT).shape[0] == 2


def test_us_open_preview_filters_name_and_dates(tmp_path):
    rows = [dict(event_ticker=e, tournament_name=n, tour='ATP', round='Round Of 128', start_date=d, players='A vs B')
            for e, n, d in [('in', 'US Open Singles', '2025-08-25T15:00:00Z'), ('boundary_start', 'US Open Singles', '2025-08-15T00:00:00Z'),
                            ('boundary_end', 'US Open Singles', '2025-09-12T00:00:00Z'), ('old', 'US Open Singles', '2024-08-27T15:00:00Z'), ('other', 'ATP Toronto', '2025-08-05T15:00:00Z'),
                            ('no_name', None, '2025-08-25T15:00:00Z'), ('no_date', 'US Open Singles', None)]]
    out = km.us_open_2025_preview(pd.DataFrame(rows), tmp_path / 'p.csv')
    assert list(out.event_ticker) == ['boundary_start', 'in'] and (tmp_path / 'p.csv').exists()
