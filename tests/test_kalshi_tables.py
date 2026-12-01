"""Tests for src/tdm/io/kalshi_tables.py (processed tables) and src/tdm/analysis/b_quality.py (outright quality checks): unit conversion, schema variants, null handling, checks. No network."""
import gzip
import json

import numpy as np
import pandas as pd

from tdm.analysis import b_quality as bq
from tdm.io import kalshi_minute as km
from tdm.io import kalshi_tables as kt


def test_to_int_centicents_and_nulls():
    assert kt.to_int('0.0100', 10_000) == 100
    assert kt.to_int('0.2900', 10_000) == 2900  # float drift: 0.29 * 10000 = 2899.999...
    assert kt.to_int('0.0000', 10_000) == 0  # zero is a value, not null
    assert kt.to_int(None, 10_000) is None
    assert kt.to_int('', 100) is None
    assert kt.to_int('12.34', 100) == 1234  # fractional contracts -> hundredths


OLD = {'end_period_ts': 100, 'open_interest': '5.00', 'volume': '2.50', 'price': {'open': '0.0100', 'high': '0.0300', 'low': '0.0100', 'close': '0.0200', 'previous': None},
       'yes_bid': {'open': '0.0000', 'high': '0.0100', 'low': '0.0000', 'close': '0.0100'}, 'yes_ask': {'open': '0.9900', 'high': '0.9900', 'low': '0.0200', 'close': '0.0200'}}
NEW = {'end_period_ts': 160, 'open_interest_fp': '7.00', 'volume_fp': '1.00', 'price': {},
       'yes_bid': {'open_dollars': '0.0100', 'high_dollars': '0.0100', 'low_dollars': '0.0100', 'close_dollars': '0.0100'},
       'yes_ask': {'open_dollars': '0.0200', 'high_dollars': '0.0200', 'low_dollars': '0.0200', 'close_dollars': '0.0200'}}


def test_candle_row_old_schema():
    row = kt.candle_row(OLD, 'T')
    assert set(row) == set(kt.CANDLE_COLS)
    assert (row['end_ts'], row['volume'], row['open_interest'], row['price_c'], row['price_h'], row['yes_ask_o']) == (100, 250, 500, 200, 300, 9900)


def test_candle_row_new_schema_and_empty_price_stay_null():
    row = kt.candle_row(NEW, 'T')
    assert (row['volume'], row['open_interest'], row['yes_bid_c'], row['yes_ask_c']) == (100, 700, 100, 200)
    assert row['price_o'] is None and row['price_c'] is None  # no trade: null, not filled


def test_candle_row_null_price_values_and_missing_price_key():
    old = {**OLD, 'price': {k: None for k in OLD['price']}}
    assert kt.candle_row(old, 'T')['price_c'] is None
    assert kt.candle_row({k: v for k, v in NEW.items() if k != 'price'}, 'T')['price_o'] is None


def test_trade_row():
    trade = {'trade_id': 'a', 'ticker': 'T', 'created_time': '2026-01-28T00:49:39.146998Z', 'yes_price_dollars': '0.0100', 'count_fp': '333.00',
             'taker_side': 'yes', 'is_block_trade': False, 'no_price_dollars': '0.9900'}
    row = kt.trade_row(trade)
    assert set(row) == set(kt.TRADE_COLS)
    assert (row['ts'], row['price'], row['count'], row['created_time']) == (1769561379, 100, 33300, '2026-01-28T00:49:39.146998Z')


def test_market_row_nulls_and_times():
    market = {'ticker': 'T', 'event_ticker': 'E', '_series': 'S', 'open_time': '2026-01-01T00:00:00Z', 'close_time': '2026-01-02T00:00:00Z', 'settlement_ts': '',
              'settlement_value_dollars': '1.0000', 'result': 'yes', 'status': 'finalized', 'volume_fp': '3.00', 'open_interest_fp': '0.00', 'yes_sub_title': 'A B'}
    row = kt.market_row(market, 'outright', 'tid', None, None)
    assert set(row) == set(kt.MARKET_COLS)
    assert row['close_ts'] - row['open_ts'] == 86400 and row['settle_ts'] is None and row['settle_value'] == 10_000
    assert row['match_id'] is None and row['player_id'] is None and row['volume'] == 300


def _raw_file(directory, ticker, items):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f'{ticker}.json.gz').write_bytes(gzip.compress(json.dumps(items).encode()))


def test_write_minute_tables_row_counts_empty_files_and_parts(tmp_path, monkeypatch):
    monkeypatch.setattr(km, 'CANDLES', tmp_path / 'c')
    monkeypatch.setattr(km, 'TRADES', tmp_path / 't')
    _raw_file(km.CANDLES, 'A', [OLD, NEW])
    _raw_file(km.CANDLES, 'B', [])  # market that never quoted
    _raw_file(km.TRADES, 'A', [])
    _raw_file(km.TRADES, 'B', [])
    out = tmp_path / 'out'
    counts = kt.write_minute_tables(['A', 'B'], 'outright', out)
    assert counts == {'kalshi_candles': 2, 'kalshi_trades': 0}
    kt.write_minute_tables(['A'], 'match', out)  # a second market type goes to its own part
    rows = list(kt.read_table('kalshi_candles', out))
    assert len(rows) == 4 and {r['ticker'] for r in rows} == {'A'}
    assert rows[1]['price_c'] == ''  # null written as empty
    assert rows[0]['end_ts'] == '100' and rows[1]['end_ts'] == '160'  # raw order kept


def test_read_table_missing_is_empty(tmp_path):
    assert list(kt.read_table('kalshi_trades', tmp_path)) == []


def test_count_non_increasing():
    assert bq.count_non_increasing([1, 2, 3]) == 0
    assert bq.count_non_increasing([1, 2, 2, 3]) == 1  # duplicate
    assert bq.count_non_increasing([3, 2, 5]) == 1  # backwards
    assert bq.count_non_increasing([]) == 0 and bq.count_non_increasing([7]) == 0


def test_asof_boundaries():
    end_ts, mid = np.array([100, 200]), np.array([0.1, 0.2])
    got = bq.asof(end_ts, mid, np.array([99, 100, 199, 200, 500]))
    assert np.isnan(got[0]) and list(got[1:]) == [0.1, 0.1, 0.2, 0.2]  # candle at exactly t counts (<= t)
    assert np.isnan(bq.asof(np.array([]), np.array([]), np.array([5]))[0])


def _candles(end_ts, bid, ask):
    return pd.DataFrame({'end_ts': end_ts, 'yes_bid_c': bid, 'yes_ask_c': ask})


def test_quote_grid_live_window_and_missing():
    markets = pd.DataFrame({'ticker': ['A', 'B', 'C'], 'open_ts': [0, 7200, 0], 'close_ts': [14400, 14400, 3600]})
    candles = {'A': _candles([0], [5000.0], [6000.0]), 'B': _candles([7200], [3000.0], [np.nan])}  # C has no candle file; B has a null ask
    grid = np.array([0, 3600, 7200, 14400])
    bid, ask, age = bq.quote_grid(markets, candles, grid)
    assert bid[:3, 0].tolist() == [5000, 5000, 5000] and np.isnan(bid[3, 0])  # A not live at t == close_ts
    assert np.isnan(bid[:2, 1]).all() and bid[2, 1] == 3000 and np.isnan(ask[2, 1])  # B absent before open; null ask stays null
    assert np.isnan(bid[:, 2]).all() and np.isnan(ask[:, 2]).all()
    assert age[:3, 0].tolist() == [0, 60, 120] and np.isnan(age[3, 0]) and age[2, 1] == 0  # minutes since the candle; NaN when not live
    assert np.isnan(age[:, 2]).all()


def test_sum_check_tight_filter_bid_and_ask_rules():
    bid = np.array([[3000.0, 4000.0, 0.0], [6000.0, 5000.0, 0.0]])  # two time points, three players; third player has an empty book (0 / 9900)
    ask = np.array([[3500.0, 4500.0, 9900.0], [6500.0, 5500.0, 9900.0]])
    r = bq.sum_check(bid, ask, 10, np.array([2.0, 2.0]))  # gap limit 0.10 -> 1000 centicents; empty book is not tight
    assert r['n_tight'].tolist() == [2, 2] and np.allclose(r['sum_mid'], [0.75, 1.15])
    assert r['bid_fail'].tolist() == [False, True]  # bids 0.30+0.40 = 0.70 ok; 0.60+0.50 = 1.10 > 1
    assert r['ask_checked'].tolist() == [True, True] and r['ask_fail'].tolist() == [True, False]  # asks 0.80 < 1 fails; 1.20 passes
    assert r['tight_market'].tolist() == [True, True, False]
    wide = bq.sum_check(bid, ask, 1, np.array([2.0, 2.0]))  # gap limit 0.01: nothing tight (gaps are 0.05)
    assert wide['n_tight'].tolist() == [0, 0] and not wide['ask_checked'].any() and not wide['bid_fail'].any()
    exact = bq.sum_check(np.array([[1000.0]]), np.array([[1100.0]]), 1, np.array([1.0]))  # gap exactly 0.01 is not below the limit
    assert exact['n_tight'][0] == 0


def test_sum_check_age_limit_drops_stale_quotes():
    bid, ask = np.array([[3000.0, 4000.0]]), np.array([[3500.0, 4500.0]])
    age = np.array([[5.0, 6.0]])
    assert bq.sum_check(bid, ask, 10, np.array([2.0]), age=age, max_age=5)['n_tight'][0] == 1  # age == limit is fresh, age 6 is not
    assert bq.sum_check(bid, ask, 10, np.array([2.0]), age=age, max_age=4)['n_tight'][0] == 0
    assert not bq.sum_check(bid, ask, 10, np.array([2.0]), age=age, max_age=5)['ask_checked'][0]  # one stale player -> ask side skipped
    assert bq.sum_check(bid, ask, 10, np.array([2.0]), age=age)['n_tight'][0] == 2  # default any age
    nan_age = bq.sum_check(bid, ask, 10, np.array([2.0]), age=np.array([[np.nan, 0.0]]), max_age=5)
    assert nan_age['n_tight'][0] == 1  # unknown age is never fresh


def test_sum_check_skips_ask_when_remaining_unknown_or_not_all_tight():
    bid, ask = np.array([[3000.0, 4000.0]]), np.array([[3500.0, 4500.0]])
    assert not bq.sum_check(bid, ask, 10, np.array([np.nan]))['ask_checked'][0]  # unknown n_remaining -> skipped
    assert not bq.sum_check(bid, ask, 10, np.array([3.0]))['ask_checked'][0]  # 3 players still in but only 2 tight
    assert bq.sum_check(bid, ask, 10, np.array([1.0]))['ask_checked'][0]  # more tight quotes than remaining counts
    gone = np.array([[True, False]])  # market 2 is an eliminated player: its tight quote cannot stand in for a missing remaining player
    assert not bq.sum_check(bid, ask, 10, np.array([2.0]), gone)['ask_checked'][0]
    assert bq.sum_check(bid, ask, 10, np.array([1.0]), gone)['ask_checked'][0]
    empty = bq.sum_check(np.zeros((0, 2)), np.zeros((0, 2)), 10, np.zeros(0))
    assert len(empty['n_tight']) == 0
    nan_only = bq.sum_check(np.array([[np.nan]]), np.array([[np.nan]]), 10, np.array([1.0]))
    assert nan_only['n_tight'][0] == 0 and not nan_only['ask_checked'][0] and not nan_only['bid_fail'][0]


def test_eliminated_near_zero_uses_last_tight_quote():
    markets = pd.DataFrame({'ticker': ['A', 'B', 'C', 'W', 'D'], 'result': ['no', 'no', 'no', 'yes', 'no'], 'close_ts': [1000] * 5})
    candles = {'A': _candles([0, 500, 900], [4000.0, 0.0, 0.0], [6000.0, 100.0, 9900.0]),  # last tight quote 0.00/0.01 (mid 0.005); final empty book ignored
               'B': _candles([0, 500], [0.0, 1000.0], [100.0, 3000.0]),  # last tight quote: gap 0.20 not tight, so the earlier 0.005 mid counts
               'W': _candles([0], [9000.0], [9100.0]),
               'D': _candles([0, 2000], [0.0, 0.0], [100.0, 100.0])}  # only tight quote is after close -> the one at 0 counts
    failing, checked, unscored = bq.eliminated_near_zero(markets, candles)
    assert failing == [] and checked == 3 and unscored == 1  # C has no candles; winner not tested
    candles['B'] = _candles([0], [1000.0], [1500.0])  # tight, mid 0.125 > 0.02
    assert bq.eliminated_near_zero(markets, candles)[0] == ['B']
    candles['A'] = _candles([0], [0.0], [9900.0])  # never tight
    assert bq.eliminated_near_zero(markets, candles)[2] == 2


def _event():
    markets = pd.DataFrame({'ticker': ['A', 'B'], 'open_ts': [0, 0], 'close_ts': [7200, 7200], 'result': ['no', 'yes']})
    candles = {'A': _candles([0], [4000.0], [4500.0]), 'B': _candles([0], [5000.0], [5500.0])}
    return markets, candles


def test_check_event_and_gap_table_and_report(tmp_path):
    markets, candles = _event()
    result = bq.check_event(markets, candles, {'A': np.array([0, 0]), 'B': np.array([0])}, lambda grid: (np.full(len(grid), 2.0), np.ones((len(grid), 2), bool)))
    assert not result['pass_order'] and result['bad_order_tickers'] == ['A'] and result['n_grid'] == 3 and result['elim_checked'] == 1 and result['pass_elim'] is False
    s = bq.sum_summary(result, 10)
    assert s['n_tight_points'] == 2 and s['bid_fail_points'] == 0 and s['ask_fail_points'] == 0 and s['pass_sum'] and np.isclose(s['sum_mid_median'], 0.95)  # bids .90, asks 1.00 (>= 1 passes)
    table = bq.gap_table({'tid': result})
    assert len(table) == 15 and table.gap.round(2).tolist() == [i / 100 for i in range(1, 16)]
    assert table.loc[table.gap == 0.04, 'time_points_with_tight_quote'].item() == 0 and table.loc[table.gap == 0.06, 'events_with_tight_quote'].item() == 1  # gaps are 0.05 -> tight from limit 0.06
    assert np.isnan(table.loc[table.gap == 0.01, 'sum_mid_median'].item()) and table.events_passing.eq(1).all()
    assert table.columns[-1] == 'events_passing_fresh5' and len(table.columns) == 1 + 2 * 10  # any-age columns, then the same with suffix _fresh5
    assert table.time_points_with_tight_quote_fresh5.tolist() == [0] * 5 + [1] * 10  # only grid point 0 has a quote <= 5 minutes old (others are 60 and 120 old)
    assert np.isnan(table.sum_mid_median_fresh5[0]) and table.sum_mid_median.iloc[-1] == 0.95
    ages = bq.age_table({'tid': result})
    assert ages.max_quote_age_min.tolist() == ['any'] + list(range(1, 11)) and ages.time_points_with_tight_quote.tolist() == [2] + [1] * 10
    assert ages.share_time_points_skipped.tolist() == [1 / 3] + [2 / 3] * 10  # ask side checked at 2 of 3 points at any age, at 1 of 3 when fresh
    bq.write_report('tid', result, tmp_path / 'r.md')
    text = (tmp_path / 'r.md').read_text()
    assert 'FAIL' in text and 'failing: A' in text and 'PASS' in text


def test_check_event_without_remaining_info_skips_ask_side():
    markets, candles = _event()
    result = bq.check_event(markets, candles, {})
    s = bq.sum_summary(result, 10)
    assert s['share_ask_skipped'] == 1.0 and s['ask_fail_points'] == 0 and s['n_tight_points'] == 2


def test_duplicate_candles_dropped_logged_and_raw_untouched(tmp_path):
    changed = {**OLD, 'volume': '9.00'}  # same end_period_ts, different content
    raw = tmp_path / 'A.json.gz'
    raw.write_bytes(gzip.compress(json.dumps([OLD, NEW, OLD, changed]).encode()))
    before = raw.read_bytes()
    trades = tmp_path / 'T.json.gz'
    trades.write_bytes(gzip.compress(b'[]'))
    dropped = []
    out = tmp_path / 'out'
    counts = kt.write_minute_tables(['A'], 'match', out, {'A': raw}, {'A': trades}, dropped)
    assert counts['kalshi_candles'] == 4 - 2  # raw rows minus logged drops
    assert dropped == [('A', True), ('A', False)]  # exact duplicate, then a differing one (flagged not identical)
    assert [r['volume'] for r in kt.read_table('kalshi_candles', out)] == ['250', '100']  # first copy kept
    assert raw.read_bytes() == before


def test_duplicates_are_per_ticker_not_global(tmp_path):
    for t in 'AB':
        (tmp_path / f'{t}.json.gz').write_bytes(gzip.compress(json.dumps([OLD]).encode()))
    paths = {t: tmp_path / f'{t}.json.gz' for t in 'AB'}
    dropped = []
    rows = list(kt.raw_rows(['A', 'B'], tmp_path, kt.candle_row, paths, key=lambda c: c['end_period_ts'], dropped=dropped))
    assert len(rows) == 2 and dropped == []  # same timestamp in two tickers is not a duplicate


def test_match_markets_player_id_by_name_then_override(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'reports').mkdir()
    (tmp_path / 'data/processed').mkdir(parents=True)
    (tmp_path / 'reports/in_scope_events.csv').write_text('event,tourney_id\nE,T\n')
    (tmp_path / 'data/processed/player_map.csv').write_text('tour,source,event,name,player_id\nATP,draw,E,J.J. Wolf,200\n')
    times = {'open_time': '2026-01-01T00:00:00Z', 'close_time': '2026-01-02T00:00:00Z'}
    lists = {t: {'ticker': t, 'event_ticker': 'M', 'yes_sub_title': n, '_series': 'S', **times} for t, n in (('a', 'J.J. Wolf'), ('b', 'Jeffrey John Wolf'), ('c', 'Nobody'))}
    monkeypatch.setattr(kt.km_match, 'match_market_lists', lambda: lists)
    monkeypatch.setattr(kt, 'load_overrides', lambda: {('ATP', 'Jeffrey John Wolf'): 200})
    table = pd.DataFrame({'ticker': list('abc'), 'outright': 'E', 'tour': 'ATP', 'match_event': 'M', 'player': ['J.J. Wolf', 'Jeffrey John Wolf', 'Nobody'], 'candle_file': 'c', 'trade_file': 't'})
    rows, _, _ = kt.match_markets_and_rows(table)
    assert [r['player_id'] for r in rows] == [200, 200, None]  # name match, override, neither
