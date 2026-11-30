"""Tests for src/tdm/io/kalshi_match.py: market lists, saved-file lookup, skip-if-saved, per-market and per-event tables (no network)."""
import gzip
import json

import pandas as pd

from tdm.io import kalshi_match as kmatch
from tdm.io import kalshi_minute as km


def mk(ticker, tier='hist'):
    return {'ticker': ticker, 'event_ticker': 'EV-' + ticker, 'yes_sub_title': 'P', '_tier': tier, '_series': 'S', 'result': 'yes', 'status': 'finalized',
            'open_time': '2026-01-01T00:00:00Z', 'close_time': '2026-01-01T02:00:00Z', 'settlement_ts': '2026-01-01T02:05:00Z'}


def test_saved_file_finds_old_and_new_and_none(tmp_path, monkeypatch):
    monkeypatch.setattr(kmatch, 'OLD', tmp_path / 'old')
    monkeypatch.setattr(km, 'CANDLES', tmp_path / 'c')
    monkeypatch.setattr(km, 'TRADES', tmp_path / 't')
    (tmp_path / 'old' / 'candles').mkdir(parents=True)
    (tmp_path / 'old' / 'candles' / 'A.json.gz').write_bytes(gzip.compress(b'[]'))
    (tmp_path / 't').mkdir()
    (tmp_path / 't' / 'B.json.gz').write_bytes(gzip.compress(b'[]'))
    assert kmatch.saved_file('A', 'candles').endswith('old/candles/A.json.gz')
    assert kmatch.saved_file('B', 'trades').endswith('t/B.json.gz')
    assert kmatch.saved_file('A', 'trades') == '' and kmatch.saved_file('Z', 'candles') == ''


def test_fetch_missing_skips_when_both_saved_and_delegates_otherwise(monkeypatch):
    calls = []
    monkeypatch.setattr(km, 'fetch_market', lambda m, c: calls.append((m['ticker'], c)) or [('X', 'trades', 'boom')])
    monkeypatch.setattr(kmatch, 'saved_file', lambda t, kind: 'f' if t == 'DONE' else ('f' if kind == 'candles' else ''))
    assert kmatch.fetch_missing(mk('DONE', 'live')) == [] and calls == []
    assert kmatch.fetch_missing(mk('HALF', 'live')) == [('X', 'trades', 'boom')] and calls == [('HALF', 0)]  # trades missing: still delegated


def test_market_lists_tier_and_hist_wins_duplicate(tmp_path, monkeypatch):
    (tmp_path / 'markets_KXATPMATCH_historical.json').write_text(json.dumps([{'ticker': 'A', 'v': 'h'}]))
    (tmp_path / 'markets_KXATPMATCH_live.json').write_text(json.dumps([{'ticker': 'A', 'v': 'l'}, {'ticker': 'B'}]))
    (tmp_path / 'markets_KXATPMATCH_since_2026-10-25.json').write_text(json.dumps([{'ticker': 'C'}]))
    wta = tmp_path / 'match_lists'
    wta.mkdir()
    (wta / 'KXWTAMATCH_hist.jsonl').write_text(json.dumps({'markets': [{'ticker': 'W1'}]}) + '\n')
    (wta / 'KXWTAMATCH_live.jsonl').write_text(json.dumps({'markets': [{'ticker': 'W2'}]}) + '\n')
    monkeypatch.setattr(kmatch.ki, 'RAW', tmp_path)
    out = kmatch.match_market_lists(tmp_path)
    assert out['A']['v'] == 'h' and out['A']['_tier'] == 'hist'
    assert out['B']['_tier'] == 'live' and out['C']['_tier'] == 'live'
    assert out['W1']['_tier'] == 'hist' and out['W2']['_series'] == 'KXWTAMATCH' and len(out) == 5


def test_market_table_times_and_gap_reasons(monkeypatch):
    monkeypatch.setattr(kmatch, 'saved_file', lambda t, kind: 'f' if t == 'A' else '')
    targets = pd.DataFrame({'ticker': ['A', 'B', 'C'], 'outright': ['E1', 'E1', 'E2'], 'tour': ['ATP', 'ATP', 'WTA']})
    gaps = pd.DataFrame({'ticker': ['B'], 'kind': ['trades'], 'reason': ['429']})
    t = kmatch.market_table(targets, {'A': mk('A'), 'B': mk('B')}, gaps).set_index('ticker')
    assert t.loc['A', 'settlement_ts'] == '2026-01-01T02:05:00Z' and t.loc['A', 'gap_reason'] == ''
    assert t.loc['B', 'gap_reason'] == 'trades: 429'
    assert t.loc['C', 'gap_reason'] == 'not in saved market lists' and pd.isna(t.loc['C', 'close_time'])


def test_market_table_empty():
    t = kmatch.market_table(pd.DataFrame(columns=['ticker', 'outright', 'tour']), {}, pd.DataFrame(columns=['ticker', 'kind', 'reason']))
    assert len(t) == 0


def test_event_coverage_counts_and_event_without_markets():
    table = pd.DataFrame({'outright': ['E1', 'E1', 'E1'], 'ticker': ['a', 'b', 'c'], 'candle_file': ['f', 'f', ''], 'trade_file': ['f', '', ''],
                          'gap_reason': ['', 'x', 'y']})
    link = pd.DataFrame({'event': ['E1', 'E0'], 'tour': ['ATP', 'WTA'], 'level': ['1000', 'Slam'], 'year': [2026, 2025],
                         'max_draw_matches': [100, 127], 'main_events': [50, 0]})
    c = kmatch.event_coverage(table, link).set_index('event')
    assert (c.loc['E1', 'markets'], c.loc['E1', 'with_candles'], c.loc['E1', 'with_trades'], c.loc['E1', 'gaps']) == (3, 2, 1, 2)
    assert c.loc['E1', 'share_of_draw_matches_with_market'] == 0.5
    assert c.loc['E0', 'markets'] == 0 and c.loc['E0', 'share_of_draw_matches_with_market'] == 0  # event with no match markets stays in the table


def test_corrupt_file_is_deleted_in_new_folder_and_ignored_in_old(tmp_path, monkeypatch):
    monkeypatch.setattr(kmatch, 'OLD', tmp_path / 'old')
    monkeypatch.setattr(km, 'CANDLES', tmp_path / 'c')
    monkeypatch.setattr(km, 'TRADES', tmp_path / 't')
    (tmp_path / 'old' / 'candles').mkdir(parents=True)
    (tmp_path / 'c').mkdir()
    good = gzip.compress(b'[1]')
    (tmp_path / 'old' / 'candles' / 'A.json.gz').write_bytes(good[:-5])  # truncated
    (tmp_path / 'c' / 'B.json.gz').write_bytes(good[:-5])
    (tmp_path / 'c' / 'D.json.gz').write_bytes(b'not gzip')
    assert kmatch.saved_file('A', 'candles') == ''
    assert (tmp_path / 'old' / 'candles' / 'A.json.gz').exists()  # raw old data never touched
    assert kmatch.saved_file('B', 'candles') == '' and not (tmp_path / 'c' / 'B.json.gz').exists()
    assert kmatch.saved_file('D', 'candles') == '' and not (tmp_path / 'c' / 'D.json.gz').exists()


def test_market_lists_extra_series_drop_outright_and_tag_tour(tmp_path, monkeypatch):
    fo = [{'ticker': 'FO1', 'rules_primary': 'If A advances past the semifinal in the 2025 French Open Men Singles, then x'},
          {'ticker': 'FO26', 'rules_primary': 'If A wins the 2026 French Open professional tennis tournament, then x'}]  # 2026 outright market in the same file
    (tmp_path / 'markets_KXFOMEN_historical.json').write_text(json.dumps(fo))
    (tmp_path / 'markets_KXWTADDF_historical.json').write_text(json.dumps([{'ticker': 'D1', 'rules_primary': 'If B is a 2025 winner of the semifinal of WTA Dubai, then x'}]))
    # no KXFOWOMEN file: an absent extra list is skipped, and the ATP/WTA main files here are missing too, so give them empty lists
    (tmp_path / 'markets_KXATPMATCH_historical.json').write_text('[]')
    (tmp_path / 'markets_KXATPMATCH_live.json').write_text('[]')
    (tmp_path / 'match_lists').mkdir()
    for tier in ('hist', 'live'):
        (tmp_path / 'match_lists' / f'KXWTAMATCH_{tier}.jsonl').write_text('')
    monkeypatch.setattr(kmatch.ki, 'RAW', tmp_path)
    out = kmatch.match_market_lists(tmp_path)
    assert set(out) == {'FO1', 'D1'}
    assert (out['FO1']['_tour'], out['FO1']['_series'], out['FO1']['_tier']) == ('ATP', 'KXFOMEN', 'hist')
    assert (out['D1']['_tour'], out['D1']['_series']) == ('WTA', 'KXWTADDF')


def test_run_paces_one_request_per_second_with_one_worker(monkeypatch):
    seen = {}
    monkeypatch.setattr(kmatch, 'target_tickers', lambda: pd.DataFrame({'ticker': ['A'], 'outright': ['E'], 'tour': ['ATP']}))
    monkeypatch.setattr(kmatch, 'match_market_lists', lambda: {'A': mk('A')})
    monkeypatch.setattr(kmatch, 'saved_file', lambda t, kind: '')
    monkeypatch.setattr(kmatch, 'fetch_missing', lambda m: seen.setdefault('pace', kmatch.k.PACE_S) and [])
    monkeypatch.setattr(kmatch, 'market_table', lambda *a: (_ for _ in ()).throw(StopIteration))
    monkeypatch.setattr(kmatch, 'REPORTS', __import__('pathlib').Path('/nonexistent-reports'))
    old = kmatch.k.PACE_S
    try:
        try:
            kmatch.run('ATP')
        except (OSError, StopIteration):
            pass  # stops once the gap file cannot be written; only the pacing is under test
    finally:
        kmatch.k.PACE_S = old
    assert seen['pace'] == 1.0
