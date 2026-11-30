"""Tests for src/tdm/io/kalshi_minute.py: chunking, routing, file writing and gap logging (no network)."""
import gzip
import json

import requests

from tdm.io import kalshi_minute as km


def test_chunks_contiguous_and_under_limit():
    chunks = km.chunk_ranges(1000, 1000 + 10_000 * 60)
    assert chunks[0][0] == 1000 and chunks[-1][1] == 1000 + 10_000 * 60
    for (_, b), (c, _) in zip(chunks, chunks[1:]):
        assert c == b + 1  # no overlap, no gap
    assert all((b - a + 1) // 60 <= 4000 < 5000 for a, b in chunks)


def test_chunks_edges():
    assert km.chunk_ranges(100, 100) == [(100, 100)]  # zero-length span
    assert km.chunk_ranges(100, 100 + 4000 * 60 - 1) == [(100, 100 + 4000 * 60 - 1)]  # exactly one chunk
    assert len(km.chunk_ranges(100, 100 + 4000 * 60)) == 2  # one second over spills to a second chunk
    assert km.chunk_ranges(200, 100) == []  # end before start


M = {'ticker': 'KXATP-26X-ABC', '_tier': 'hist', '_series': 'KXATP', 'open_time': '2026-01-01T00:00:00Z', 'close_time': '2026-01-01T01:00:00Z'}


def test_window_and_paths():
    s, e = km.window(M)
    assert e - s == 2 * 3600
    assert km.candle_path(M) == '/historical/markets/KXATP-26X-ABC/candlesticks'
    assert km.candle_path({**M, '_tier': 'live'}) == '/series/KXATP/markets/KXATP-26X-ABC/candlesticks'


def test_save_candles_chunks_and_writes_once(tmp_path, monkeypatch):
    monkeypatch.setattr(km, 'CANDLES', tmp_path)
    market = {**M, 'close_time': '2026-01-05T00:00:00Z'}  # 4 days + 1h = 2 chunks of 4000 min
    calls = []
    monkeypatch.setattr(km.k, 'get', lambda path, **p: calls.append((path, p)) or {'candlesticks': [{'end_period_ts': p['start_ts']}]})
    assert km.save_candles(market) == 'saved'
    assert len(calls) == 2 and all(p['period_interval'] == 1 for _, p in calls)
    assert len(json.loads(gzip.decompress((tmp_path / f"{M['ticker']}.json.gz").read_bytes()))) == 2
    assert km.save_candles(market) == 'exists' and len(calls) == 2  # never redownloaded


def test_save_candles_empty_market_still_writes_file(tmp_path, monkeypatch):
    monkeypatch.setattr(km, 'CANDLES', tmp_path)
    monkeypatch.setattr(km.k, 'get', lambda path, **p: {'candlesticks': []})
    km.save_candles(M)
    assert json.loads(gzip.decompress((tmp_path / f"{M['ticker']}.json.gz").read_bytes())) == []


def test_save_trades_pages_and_routing(tmp_path, monkeypatch):
    monkeypatch.setattr(km, 'TRADES', tmp_path)
    seen = []

    def fake_get(path, cursor=None, **p):
        seen.append(path)
        return {'trades': [{'trade_id': 'b'}], 'cursor': ''} if cursor else {'trades': [{'trade_id': 'a'}], 'cursor': 'c1'}
    monkeypatch.setattr(km.k, 'get', fake_get)
    assert km.save_trades(M) == 'saved'
    assert seen == ['/historical/trades'] * 2
    assert [t['trade_id'] for t in json.loads(gzip.decompress((tmp_path / f"{M['ticker']}.json.gz").read_bytes()))] == ['a', 'b']
    km.save_trades({**M, 'ticker': 'L', '_tier': 'live'})
    assert seen[-1] == '/markets/trades'


def test_fetch_market_logs_errors_and_cutoff(tmp_path, monkeypatch):
    monkeypatch.setattr(km, 'CANDLES', tmp_path / 'c')
    monkeypatch.setattr(km, 'TRADES', tmp_path / 't')

    def boom(path, **p):
        raise requests.HTTPError('404 Not Found')
    monkeypatch.setattr(km.k, 'get', boom)
    gaps = km.fetch_market(M, 0)
    assert [g[1] for g in gaps] == ['candles', 'trades'] and '404' in gaps[0][2]
    assert not (tmp_path / 'c').exists()  # no file on failure, so a rerun retries
    live = {**M, '_tier': 'live'}
    assert km.fetch_market(live, ki_ts('2027-01-01T00:00:00Z'))[0][1] == 'both'  # opened before cutoff


def ki_ts(x):
    return km.ki.ts(x)
