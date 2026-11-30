"""P0 acceptance tests (mocked responses, no network).
- kalshi_client.get: retries on 429 and gives up with an error.
- kalshi_ingest.save_candles_60: live vs /historical routing, 5,000-period chunking, no re-download.
- a_coverage.val / market_stats: candle fields under the live (*_dollars, *_fp) and historical (plain) schemas.
"""
import gzip
import json

import pytest

from tdm.analysis import a_coverage as cov
from tdm.io import kalshi_client as k
from tdm.io import kalshi_ingest as ki


class FakeResponse:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def json(self):
        return self._body


# Args: monkeypatch (pytest fixture), statuses (list of int HTTP codes returned in order).
# Returns: list, the URLs requested.
# Modifies: replaces k.SESSION.get and time.sleep for the test (restored by pytest).
# Goal: serve scripted HTTP statuses without network or waiting.
def script_http(monkeypatch, statuses):
    calls = []

    def fake_get(url, params, timeout):
        calls.append(url)
        return FakeResponse(statuses[len(calls) - 1], {'ok': True})
    monkeypatch.setattr(k.SESSION, 'get', fake_get)
    monkeypatch.setattr(k.time, 'sleep', lambda s: None)
    return calls


def test_get_retries_429_then_returns(monkeypatch):
    calls = script_http(monkeypatch, [429, 503, 200])
    assert k.get('/x') == {'ok': True}
    assert len(calls) == 3


def test_get_gives_up_after_retries(monkeypatch):
    calls = script_http(monkeypatch, [429] * 3)
    with pytest.raises(RuntimeError, match='giving up'):
        k.get('/x', retries=3)
    assert len(calls) == 3


def test_candles_routed_by_tier_and_chunked(monkeypatch, tmp_path):
    paths = []
    monkeypatch.setattr(ki, 'RAW', tmp_path)
    monkeypatch.setattr(ki.k, 'get', lambda path, **p: paths.append((path, p)) or {'candlesticks': [{'end_period_ts': p['start_ts']}]})
    # 6,000 hours open to close -> 2 chunks of at most 5,000 periods
    market = {'ticker': 'T1', 'open_time': '2025-01-01T00:00:00Z', 'close_time': '2025-09-08T00:00:00Z'}  # 250 days = 6,000 h
    ki.save_candles_60({**market, '_tier': 'hist'}, 'KXATP')
    assert [p for p, _ in paths] == ['/historical/markets/T1/candlesticks'] * 2
    assert all(q['end_ts'] - q['start_ts'] <= 5000 * 3600 for _, q in paths)
    saved = json.loads(gzip.decompress((tmp_path / 'candles_60m' / 'T1.json.gz').read_bytes()))
    assert len(saved) == 2
    paths.clear()
    ki.save_candles_60({**market, '_tier': 'hist'}, 'KXATP')  # file exists: no call
    assert paths == []
    ki.save_candles_60({**market, 'ticker': 'T2', '_tier': 'live'}, 'KXATP')
    assert paths[0][0] == '/series/KXATP/markets/T2/candlesticks'


def test_val_reads_both_schemas():
    live = {'yes_bid': {'close_dollars': '0.4500'}}
    hist = {'yes_bid': {'close': '0.4500'}}
    assert cov.val(live, 'yes_bid', 'close') == 0.45
    assert cov.val(hist, 'yes_bid', 'close') == 0.45
    assert cov.val({'yes_bid': {'close': None}}, 'yes_bid', 'close') is None


def test_market_stats_live_vs_historical_fields(monkeypatch, tmp_path):
    monkeypatch.setattr(ki, 'RAW', tmp_path)
    (tmp_path / 'candles_60m').mkdir()
    live = [{'volume_fp': '5.00', 'yes_bid': {'close_dollars': '0.40'}, 'yes_ask': {'close_dollars': '0.46'}},
            {'volume_fp': '0.00', 'yes_bid': {'close_dollars': '0.00'}, 'yes_ask': {'close_dollars': '0.01'}}]  # no bid: not a two-sided quote
    hist = [{'volume': '5.00', 'yes_bid': {'close': '0.40'}, 'yes_ask': {'close': '0.46'}}, {'volume': '0.00', 'yes_bid': {'close': None}, 'yes_ask': {'close': None}}]
    for name, c in (('live', live), ('hist', hist)):
        (tmp_path / 'candles_60m' / f'{name}.json.gz').write_bytes(gzip.compress(json.dumps(c).encode()))
        s = cov.market_stats(name)
        assert (s['candles'], s['hours_traded'], s['contracts'], s['quoted_hours']) == (2, 1, 5.0, 1)
        assert s['median_spread'] == pytest.approx(0.06)


def test_market_stats_empty_candles(monkeypatch, tmp_path):
    monkeypatch.setattr(ki, 'RAW', tmp_path)
    (tmp_path / 'candles_60m').mkdir()
    (tmp_path / 'candles_60m' / 'e.json.gz').write_bytes(gzip.compress(b'[]'))
    s = cov.market_stats('e')
    assert s['hours_traded'] == 0 and s['contracts'] == 0 and s['median_spread'] != s['median_spread']  # NaN
