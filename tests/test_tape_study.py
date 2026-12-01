"""Tests for src/tdm/analysis/tape_study.py (run from the project root): fees, eligibility, tape parsing, detector, P&L, bootstrap, Holm, carry rule, test-stage guard."""
import gzip
import json

import numpy as np
import pandas as pd
import pytest

from tdm.analysis import tape_study as ts
from tdm.fees import fee_cents, trade_fee


def contracts(rows):
    columns = ['ticker', 'event', 'tour', 'result', 'cancelled', 'doubles', 'date', 'qualifying']
    return pd.DataFrame(rows, columns=columns)


def test_fee_cents_unrounded_and_rounded():
    # 100 contracts at 50c taker: 0.07 * 100 * 0.25 = 1.75 dollars = 175 cents; one contract: 1.75 cents
    assert fee_cents(50, 100, 0.07) == pytest.approx(175.0)
    assert fee_cents(50, 1, 0.07) == pytest.approx(1.75)
    assert fee_cents(50, 1, 0.07, round_up=True) == 2.0
    assert fee_cents(50, 100, 0.0175, round_up=True) == 44.0  # 43.75 -> 44, same as trade_fee 0.44 dollars
    assert fee_cents(50, 100, 0.0175, round_up=True) / 100 == trade_fee(100, 0.5, maker=True)
    assert fee_cents(np.array([1, 99]), 1, 0.07)[0] == pytest.approx(0.0693 * 100 / 100 * 1.0, rel=1e-6)  # 0.07 * 1 * 99 / 100
    assert fee_cents(50, 1, 0.0) == 0  # taker-only series: maker coefficient 0
    assert fee_cents(30, 10, 0.07, round_up=True) == 15.0  # 14.7 -> 15
    assert fee_cents(50, 4, 0.07, round_up=True) == 7.0  # exactly 7.0 stays 7 (float noise must not add a cent)


def test_eligible_contracts_drops_and_counts():
    raw = contracts([
        ['A-1', 'A', 'ATP', 'yes', False, False, '2025-07-02', False], ['A-2', 'A', 'ATP', 'no', False, False, '2025-07-02', False],
        ['B-1', 'B', 'ATP', 'yes', False, True, '2025-07-02', False], ['B-2', 'B', 'ATP', 'no', False, True, '2025-07-02', False],  # doubles
        ['C-1', 'C', 'ATP', 'scalar', False, False, '2025-07-02', False], ['C-2', 'C', 'ATP', 'scalar', False, False, '2025-07-02', False],  # fractional settlement
        ['D-1', 'D', 'ATP', 'no', True, False, '2025-07-02', False], ['D-2', 'D', 'ATP', 'yes', True, False, '2025-07-02', False],  # cancelled
        ['E-1', 'E', 'ATP', 'yes', False, False, '2025-07-02', False]])  # event with one ticker only
    kept, drops = ts.eligible_contracts(raw)
    assert list(kept.ticker) == ['A-1', 'A-2']
    assert list(kept.settle) == [1.0, 0.0]
    assert drops == {'doubles': 2, 'cancelled (singles)': 2, 'result not yes/no (scalar), not cancelled': 2, 'contracts in events without exactly two clean tickers': 1}
    # 2025-07-02 is a Wednesday: its tournament week starts Monday 2025-06-30
    assert kept.week.iloc[0] == '2025-06-30'


def test_eligible_contracts_empty_input():
    kept, drops = ts.eligible_contracts(contracts([]).astype({'cancelled': bool, 'doubles': bool}))
    assert len(kept) == 0 and sum(drops.values()) == 0


def test_normalise_trades_both_schemas_and_duplicates():
    new = [{'ticker': 'T', 'created_time': '2026-01-01T00:00:00Z', 'yes_price_dollars': '0.9900', 'count_fp': '17.00', 'taker_side': 'no', 'is_block_trade': True, 'trade_id': 'x'},
           {'ticker': 'T', 'created_time': '2026-01-01T00:00:00Z', 'yes_price_dollars': '0.9900', 'count_fp': '17.00', 'taker_side': 'no', 'is_block_trade': True, 'trade_id': 'x'}]
    out = ts.normalise_trades(new)
    assert len(out) == 1  # the same trade_id twice is one print
    assert out.iloc[0].tolist() == ['T', '2026-01-01T00:00:00Z', 0.99, 17.0, 0, 1]
    old = ts.normalise_trades([{'ticker': 'T', 'created_time': '2025-01-01T00:00:00Z', 'yes_price': 40, 'count': 3, 'taker_side': 'yes', 'trade_id': 'y'}])
    assert old.iloc[0].tolist() == ['T', '2025-01-01T00:00:00Z', 0.4, 3, 1, 0]
    assert len(ts.normalise_trades([])) == 0


def test_json_chunks_batches_files(tmp_path):
    for name in ('T1', 'T2', 'T3'):
        with gzip.open(tmp_path / f'{name}.json.gz', 'wt') as handle:
            json.dump([{'ticker': name, 'created_time': '2026-01-01T00:00:00Z', 'yes_price_dollars': '0.5', 'count_fp': '1', 'taker_side': 'yes', 'trade_id': name}], handle)
    with gzip.open(tmp_path / 'T4.json.gz', 'wt') as handle:  # dict layout of the seen-event files; an empty trade list is fine
        json.dump({'m': {}, 't': []}, handle)
    files = sorted(tmp_path.glob('*.json.gz'))[:3]
    frames = list(ts.json_chunks(files, batch=2))
    assert [len(f) for f in frames] == [2, 1]
    dict_frames = list(ts.json_chunks([tmp_path / 'T4.json.gz'], batch=2))
    assert len(dict_frames) == 1 and len(dict_frames[0]) == 0


def trade_frame(rows):
    return pd.DataFrame(rows, columns=['ticker', 't', 'yes_price', 'count', 'taker_yes', 'block'])


def test_prepare_mixed_fractional_seconds_and_cent_rounding():
    chunk = trade_frame([['A', '2025-08-01T12:17:07.050151Z', 0.53, 1, 1, 0], ['A', '2025-08-01T12:17:59Z', 0.29, 1, 1, 0]])
    out = ts.prepare(chunk)
    assert out.price.tolist() == [53, 29]  # 0.29 * 100 = 28.999999999999996 must become 29
    assert out.minute.iloc[0] == out.minute.iloc[1]
    assert out.sec.iloc[1] - out.sec.iloc[0] == pytest.approx(51.949849)


def test_aggregate_chunks_filters_merges_and_keeps_last_price():
    chunk1 = trade_frame([['A', '2025-08-01T12:00:10Z', 0.50, 2, 1, 0], ['A', '2025-08-01T12:00:50Z', 0.52, 2, 1, 0], ['Z', '2025-08-01T12:00:10Z', 0.1, 1, 1, 0]])
    chunk2 = trade_frame([['A', '2025-08-01T12:00:55Z', 0.55, 2, 1, 0], ['A', '2025-08-01T12:00:10Z', 0.50, 2, 1, 0]])  # same minute, split over chunks; one print repeats
    last, prints, read, kept = ts.aggregate_chunks([chunk1, chunk2], {'A'})
    assert (read, kept) == (5, 4)
    assert last.price.tolist() == [55]  # latest print in the minute wins across chunks
    row = prints[(prints.price == 50) & (prints['count'] == 2)]
    assert row.n.iloc[0] == 2  # identical prints are merged with multiplicity 2
    assert prints.n.sum() == 4


def test_aggregate_chunks_nothing_kept():
    last, prints, read, kept = ts.aggregate_chunks([trade_frame([['Z', '2025-08-01T12:00:10Z', 0.5, 1, 1, 0]])], {'A'})
    assert len(last) == 0 and len(prints) == 0 and (read, kept) == (1, 0)


def last_table(a_prices, b_prices, start_minute=1000):
    rows = [['A', start_minute + i, 0.0, p] for i, p in a_prices.items()] + [['B', start_minute + i, 0.0, p] for i, p in b_prices.items()]
    return pd.DataFrame(rows, columns=['ticker', 'minute', 'sec', 'price'])


PAIRS = pd.DataFrame({'event': ['E'], 'ticker_a': ['A'], 'ticker_b': ['B']})


def test_start_minutes_fires_on_third_move_and_uses_no_later_data():
    # A moves 3 cents at minutes 12, 14, 16 (50, 53, 56, 59); B never trades in that window. Quiet before: A trades every minute at 50.
    a = {i: 50 for i in range(0, 12)} | {12: 53, 14: 56, 16: 59}
    fired = ts.start_minutes(last_table(a, {}), PAIRS, need=3)
    assert fired['E'] == (1000 + 16) * 60  # fires at the third move-minute (minute 16)
    # data after the firing minute cannot change the firing minute
    longer = ts.start_minutes(last_table(a | {17: 90, 18: 10}, {}), PAIRS, need=3)
    assert longer['E'] == fired['E']


def test_start_minutes_no_trade_means_no_move_and_threshold_edge():
    # one jump of 10 cents after a 15-minute gap is a single move minute, not a burst
    assert np.isnan(ts.start_minutes(last_table({0: 50, 20: 60}, {}), PAIRS, need=3)['E'])
    # moves of exactly 2 cents count (>= 0.02); 1 cent does not
    two = {i: 50 + 2 * (i % 2 == 1) for i in range(30)}
    assert not np.isnan(ts.start_minutes(last_table(two, {}), PAIRS, need=3)['E'])
    one = {i: 50 + (i % 2 == 1) for i in range(30)}
    assert np.isnan(ts.start_minutes(last_table(one, {}), PAIRS, need=3)['E'])


def test_start_minutes_two_tickers_add_and_empty_event():
    # two tickers each moving 1 cent per move-minute: together 2 cents, which counts
    a = {i: 50 + (i % 2) for i in range(30)}
    b = {i: 50 - (i % 2) for i in range(30)}
    assert not np.isnan(ts.start_minutes(last_table(a, b), PAIRS, need=3)['E'])
    assert np.isnan(ts.start_minutes(last_table({}, {}), PAIRS, need=3)['E'])
    # fewer than 10 minutes of tape: cannot fire
    assert np.isnan(ts.start_minutes(last_table({0: 50, 1: 60, 2: 70}, {}), PAIRS, need=3)['E'])


def test_weighted_cuts():
    assert ts.weighted_cuts(np.array([1, 2, 3]), np.array([1, 1, 1])).tolist() == [1, 2]
    assert ts.weighted_cuts(np.array([1, 100]), np.array([98, 1])).tolist() == [1, 1]  # a print counts n times
    assert ts.weighted_cuts(np.array([5]), np.array([3])).tolist() == [5, 5]


def info_table():
    return pd.DataFrame({'event': ['E', 'E'], 'settle': [1.0, 0.0], 'date': ['2025-12-01', '2025-12-01']}, index=pd.Index(['A', 'B'], name='ticker'))


def one_print(ticker='A', minute=100, taker_yes=1, price=40, count=10.0, n=1, block=0):
    return pd.DataFrame([[ticker, minute, taker_yes, price, block, count, n]], columns=ts.PRINT_KEYS + ['n'])


def test_print_sums_taker_yes_winner_by_hand():
    # taker buys yes at 40c on A (A wins): g = 100 - 40 = 60; 10 contracts; taker fee 0.07 x 40 x 60 / 100 = 1.68 per contract; maker fee 0.0175 x ... = 0.42
    sums, stats_, dropped = ts.print_sums(one_print(), info_table(), pd.Series({'E': np.nan}), 'ATP')
    row = sums.iloc[0]
    assert (row.regime, row.band, row.n, row.contracts) == (0, 4, 1, 10)
    assert row.g_w == pytest.approx(600) and row.g_e == pytest.approx(60)
    assert row.ft_w == pytest.approx(16.8) and row.ft_e == pytest.approx(1.68) and row.ft_wr == 17
    assert row.fm_w == pytest.approx(4.2) and row.fm_wr == 5
    assert row.fm_wpre == pytest.approx(4.2)  # event dated after 2025-11-15: maker fee applies
    assert dropped == {'prints with yes price outside 1-99 cents': 0, 'prints with count <= 0': 0}


def test_print_sums_taker_no_side_and_mirror_price():
    # taker buys no (taker_yes = 0) when yes trades at 70c on ticker B (B lost, so No wins): p = 30, g = 100 - 30 = 70
    sums, _, _ = ts.print_sums(one_print('B', taker_yes=0, price=70, count=1), info_table(), pd.Series({'E': np.nan}), 'ATP')
    row = sums.iloc[0]
    assert row.band == 3 and row.g_w == pytest.approx(70)
    # taker buys yes on the loser at 20c: g = -20
    sums, _, _ = ts.print_sums(one_print('B', taker_yes=1, price=20, count=1), info_table(), pd.Series({'E': np.nan}), 'ATP')
    assert sums.iloc[0].g_w == pytest.approx(-20) and sums.iloc[0].band == 2


def test_print_sums_band_edges_and_dropped_prints():
    prints = pd.concat([one_print(price=p) for p in (1, 9, 10, 99, 0, 100)] + [one_print(price=50, count=0.0)], ignore_index=True)
    sums, _, dropped = ts.print_sums(prints, info_table(), pd.Series({'E': np.nan}), 'ATP')
    assert sums.groupby('band').n.sum().to_dict() == {0: 2, 1: 1, 9: 1}  # taker prices 1 and 9 -> band 0; 10 -> band 1; 99 -> band 9 (the last band includes 99)
    assert dropped == {'prints with yes price outside 1-99 cents': 2, 'prints with count <= 0': 1}


def test_print_sums_regime_lag_and_contamination():
    fire = pd.Series({'E': 100 * 60.0})
    prints = pd.concat([one_print(minute=m) for m in (85, 95, 99, 100, 101, 110)], ignore_index=True)
    sums, stats_, _ = ts.print_sums(prints, info_table(), fire, 'ATP')
    by_regime = sums.groupby('regime').n.sum()
    # in_play_lag_min = 1: minutes 101 and 110 are in-play; the firing minute 100 itself is still pre-match
    assert (by_regime[0], by_regime[1]) == (4, 2)
    assert stats_['pre_fired'] == 40 and stats_['near_start'] == 30  # minutes 95, 99, 100 are within 10 minutes of minute 100; 85 is not


def test_print_sums_maker_fee_zero_before_start_date_and_challenger():
    early = info_table().assign(date='2025-11-14')
    sums, _, _ = ts.print_sums(one_print(), early, pd.Series({'E': np.nan}), 'ATP')
    assert sums.iloc[0].fm_wpre == 0 and sums.iloc[0].fm_w > 0
    sums, _, _ = ts.print_sums(one_print(), info_table(), pd.Series({'E': np.nan}), 'Challenger')
    assert sums.iloc[0].fm_w == 0 and sums.iloc[0].ft_w == pytest.approx(16.8)  # taker-only series


def test_print_sums_empty():
    sums, stats_, dropped = ts.print_sums(one_print().iloc[0:0], info_table(), pd.Series({'E': np.nan}), 'ATP')
    assert len(sums) == 0 and stats_['pre_fired'] == 0


def test_holm():
    adjusted = ts.holm([0.01, 0.04, 0.03, np.nan])
    assert adjusted[:3] == pytest.approx([0.03, 0.06, 0.06])  # 3 x 0.01; max(0.03, 2 x 0.03); max(0.06, 0.04)
    assert np.isnan(adjusted[3])
    assert ts.holm([0.6, 0.9]) == pytest.approx([1.0, 1.0])  # capped at 1
    assert len(ts.holm([])) == 0


def test_cluster_bootstrap_shapes_reproducible_and_zero_denominator():
    num = np.array([[1.0, 0.0], [3.0, 0.0], [5.0, 0.0]])
    den = np.array([[1.0, 0.0], [1.0, 0.0], [1.0, 0.0]])
    first, second = ts.cluster_bootstrap(num, den, 50, 42), ts.cluster_bootstrap(num, den, 50, 42)
    assert first.shape == (50, 2) and np.array_equal(first, second, equal_nan=True)
    assert np.isnan(first[:, 1]).all()  # 0 / 0
    assert 1 <= first[:, 0].min() and first[:, 0].max() <= 5


def make_cells_input():
    # two events, one print each, both taker-yes at 40c, in pre-match; event 1 wins (g = +60), event 2 loses (g = -40), 1 contract each
    sums = pd.DataFrame({'event': ['E1', 'E2'], 'regime': 0, 'band': 4, 'block': 0, 'size_q': 0, 'n': 1.0, 'contracts': 1.0, 'g_w': [60.0, -40.0], 'g_e': [60.0, -40.0],
                         'ft_w': 1.68, 'ft_wr': 2.0, 'ft_e': 1.68, 'fm_w': 0.42, 'fm_wr': 1.0, 'fm_wpre': 0.42, 'fm_e': 0.42})
    events = pd.DataFrame({'event': ['E1', 'E2', 'E3'], 'week': ['w1', 'w1', 'w2'], 'qualifying': False, 'fired': True})  # E3 has no prints
    return sums, events


def test_cell_sides_point_estimates_by_hand():
    sums, events = make_cells_input()
    table = ts.cell_sides(sums, events, 'main', reps=200, seed=1)
    assert len(table) == 40
    taker = table[(table.regime == 'pre-match') & (table.band == '40-49') & (table.side == 'taker')].iloc[0]
    maker = table[(table.regime == 'pre-match') & (table.band == '40-49') & (table.side == 'maker')].iloc[0]
    assert taker.units == 2 and taker.prints == 2 and taker.events == 2 and taker.weeks == 1
    assert taker.gross == pytest.approx(10.0) and taker.fee == pytest.approx(1.68) and taker.net == pytest.approx(8.32)  # (60 - 40) / 2
    assert maker.gross == pytest.approx(-10.0) and maker.net == pytest.approx(-10.42)
    empty = table[(table.regime == 'in-play') & (table.band == '1-9') & (table.side == 'taker')].iloc[0]
    assert empty.units == 0 and np.isnan(empty.net) and np.isnan(empty.p) and not empty.testable
    assert table.holm_p.notna().sum() == 2  # the family is the 2 non-empty cell-sides


def test_cell_sides_variants_rounded_fee_and_equal_weight():
    sums, events = make_cells_input()
    rounded = ts.cell_sides(sums, events, 'rounded fee', reps=50, seed=1)
    assert rounded[(rounded.band == '40-49') & (rounded.side == 'taker') & (rounded.regime == 'pre-match')].fee.iloc[0] == pytest.approx(2.0)
    equal = ts.cell_sides(sums.assign(contracts=[1.0, 1.0], n=[1.0, 1.0]), events, 'equal weight per print', reps=50, seed=1)
    assert equal[(equal.band == '40-49') & (equal.side == 'taker') & (equal.regime == 'pre-match')].gross.iloc[0] == pytest.approx(10.0)


def test_cell_sides_empty_sums():
    sums, events = make_cells_input()
    table = ts.cell_sides(sums.iloc[0:0], events, 'main', reps=20, seed=1)
    assert len(table) == 40 and table.units.sum() == 0 and table.net.isna().all()


def test_strata_filters_and_skips_empty():
    sums, events = make_cells_input()
    events = events.assign(qualifying=[False, True, False], fired=[True, True, False])
    out = ts.strata(sums.assign(size_q=[0, 2]), events)
    assert set(events.event[~events.qualifying]) == set(out['main draw (not qualifying)'][1].event)
    assert list(out['qualifying'][0].event) == ['E2'] and list(out['detector fired only'][1].event) == ['E1', 'E2']
    assert list(out['size tercile 3'][0].event) == ['E2']
    assert 'block trades only' not in out or len(out['block trades only'][0]) == 0
    assert len(ts.strata(sums, events.iloc[0:0])) == 0


def cells_with_z(zs):
    return pd.DataFrame({'regime': 'pre-match', 'band': [f'{i}' for i in range(len(zs))], 'side': 'taker', 'z': zs})


def test_carry_rule_cap_floor_and_nan():
    many = ts.carry_rule(cells_with_z([1.5, 3.0, 2.0, 1.1, 1.2, 1.3, 1.4, 1.6, 1.7, 1.8, 0.5, np.nan]))
    assert len(many) == 8 and many.z.max() == 3.0 and many.z.min() == 1.3  # cap 8 by z
    assert ts.carry_rule(cells_with_z([0.5, 0.2, -1.0, 0.9, np.nan])).z.tolist() == [0.9, 0.5, 0.2]  # fewer than 3 with z >= 1: top 3
    assert ts.carry_rule(cells_with_z([2.0, 0.5, 0.4, 0.3])).z.tolist() == [2.0, 0.5, 0.4]  # 1 qualifies < 3: top 3 (floor)
    assert len(ts.carry_rule(cells_with_z([2.0, 1.5, 1.0]))) == 3  # z = 1 exactly qualifies
    assert len(ts.carry_rule(cells_with_z([0.1]))) == 1  # fewer cells than the floor


def test_carried_lines_roundtrip_and_guard():
    carried = pd.DataFrame({'regime': ['in-play', 'pre-match'], 'band': ['10-19', '1-9'], 'side': ['maker', 'taker']})
    lines = ts.carried_lines(carried)
    manifest = '# m\n\n' + ts.CARRIED_MARKER + '\n' + '\n'.join(lines) + '\n'
    notes = 'x\n' + ts.CARRIED_MARKER + '\n' + '\n'.join(lines) + '\n\nlater text\n'
    assert ts.read_carried(manifest, notes) == [('in-play', '10-19', 'maker'), ('pre-match', '1-9', 'taker')]
    with pytest.raises(SystemExit):
        ts.read_carried('no list here\n', notes)  # nothing carried in the manifest
    with pytest.raises(SystemExit):
        ts.read_carried(manifest, 'notes without the marker\n')  # lead has not copied the list
    with pytest.raises(SystemExit):
        ts.read_carried(manifest, notes.replace('10-19', '20-29'))  # copied list differs


def test_load_wta_markets_parses_lists(tmp_path):
    market = {'ticker': 'KXWTAMATCH-26SEP26PROGIB-PRO', 'event_ticker': 'KXWTAMATCH-26SEP26PROGIB', 'result': 'yes', 'yes_sub_title': 'A Pro', 'rules_primary': 'main draw'}
    doubles = dict(market, ticker='KXWTAMATCH-26SEP26AABB-X', event_ticker='KXWTAMATCH-26SEP26AABB', yes_sub_title='A/B')
    path = tmp_path / 'KXWTAMATCH_x.jsonl'
    path.write_text(json.dumps({'markets': [market, market, doubles]}) + '\n')
    out = ts.load_wta_markets(str(tmp_path / '*.jsonl'))
    assert len(out) == 2  # duplicate ticker merged
    assert out.date.iloc[0] == '2026-09-26' and out.doubles.tolist() == [False, True]
    assert len(ts.load_wta_markets(str(tmp_path / 'none*.jsonl'))) == 0


def test_scheduled_agreement(tmp_path):
    path = tmp_path / 'ms.csv'
    pd.DataFrame({'event_ticker': ['E1', 'E2'], 'start_date': ['2025-08-01T12:00:00Z', '2025-08-01T12:00:00Z']}).to_csv(path, index=False)
    base = (pd.Timestamp('2025-08-01T12:00:00Z') - pd.Timestamp('1970-01-01', tz='UTC')).total_seconds()
    events = pd.DataFrame({'event': ['E1', 'E2', 'E3'], 'fire_sec': [base + 300, base + 3600, base]})
    out = ts.scheduled_agreement(events, path)
    assert out['events with scheduled start and detection'] == 2 and out['share within 10 min'] == 0.5 and out['median detected minus scheduled (min)'] == 32.5
    assert ts.scheduled_agreement(events, tmp_path / 'missing.csv') == {}


def test_cluster_bootstrap_centre_same_draws_and_studentized():
    rng = np.random.default_rng(0)
    den = rng.integers(1, 5, (30, 2)).astype(float)
    num = den * 2 + rng.normal(0, 1, (30, 2))
    plain = ts.cluster_bootstrap(num, den, 100, 7)
    ratios, t_stats = ts.cluster_bootstrap(num, den, 100, 7, centre=num.sum(0) / den.sum(0))
    assert np.array_equal(plain, ratios) and t_stats.shape == (100, 2)
    assert abs(np.nanmedian(t_stats)) < 0.5  # centred on the full-sample ratio
    # identical clusters: no spread, so the studentized draw is NaN (0 / 0) and the ratio is constant
    flat_num, flat_den = np.full((5, 1), 2.0), np.ones((5, 1))
    ratios, t_stats = ts.cluster_bootstrap(flat_num, flat_den, 20, 1, centre=np.array([2.0]))
    assert (ratios == 2).all() and np.isnan(t_stats).all()


def test_effective_events():
    weights = np.array([[1.0, 100.0, 0.0], [1.0, 1.0, 0.0], [1.0, 1.0, 0.0], [1.0, 1.0, 0.0]])
    out = ts.effective_events(weights)
    assert out[0] == pytest.approx(4.0)  # equal weights: all 4 events count
    assert out[1] == pytest.approx(103 ** 2 / (100 ** 2 + 3))  # one event dominates: about 1.06
    assert np.isnan(out[2])  # no weight


def test_drop_top_interval_removes_largest_events():
    # 12 events with weight 1 and numerator 1 (ratio 1), plus 10 giant events with ratio -5: after removing the 10 largest, only ratio-1 events remain
    num = np.array([[1.0]] * 12 + [[-500.0]] * 10)
    den = np.array([[1.0]] * 12 + [[100.0]] * 10)
    lo, hi = ts.drop_top_interval(num, den, 200, 1)
    assert lo[0] == pytest.approx(1.0) and hi[0] == pytest.approx(1.0)
    lo_all = np.nanpercentile(ts.cluster_bootstrap(num, den, 200, 1), 2.5)
    assert lo_all < -4  # with the giants the interval is far lower
    # 10 or fewer events with weight: nothing is left
    assert np.isnan(ts.drop_top_interval(num[:10], den[:10], 50, 1)).all()
    # events with zero weight are not counted as events
    assert np.isnan(ts.drop_top_interval(np.zeros((20, 1)), np.zeros((20, 1)), 50, 1)).all()


def test_cell_sides_robustness_columns():
    sums, events = make_cells_input()
    table = ts.cell_sides(sums, events, 'main', reps=300, seed=1, robust=True)
    cell = table[(table.regime == 'pre-match') & (table.band == '40-49') & (table.side == 'taker')].iloc[0]
    assert cell.eff_events == pytest.approx(2.0) and 0 < cell.boot_t_p <= 1
    assert np.isnan(cell.net_lo_top10)  # only 2 events: all removed
    empty = table[(table.regime == 'in-play') & (table.band == '1-9') & (table.side == 'taker')].iloc[0]
    assert np.isnan(empty.eff_events) and np.isnan(empty.boot_t_p)
    plain = ts.cell_sides(sums, events, 'main', reps=300, seed=1)
    assert plain.net_lo_top10.isna().all()  # only computed when robust=True
    assert np.allclose(plain.net_lo, table.net_lo, equal_nan=True)  # robustness columns leave the main numbers unchanged


def test_boot_t_p_small_for_clear_edge():
    events = pd.DataFrame({'event': [f'E{i}' for i in range(40)], 'week': 'w', 'qualifying': False, 'fired': True})
    sums = pd.DataFrame({'event': events.event, 'regime': 0, 'band': 4, 'block': 0, 'size_q': 0, 'n': 1.0, 'contracts': 1.0, 'g_w': np.where(np.arange(40) % 2 == 0, 60.0, 50.0),
                         'g_e': 55.0, 'ft_w': 1.68, 'ft_wr': 2.0, 'ft_e': 1.68, 'fm_w': 0.42, 'fm_wr': 1.0, 'fm_wpre': 0.42, 'fm_e': 0.42})
    table = ts.cell_sides(sums, events, 'main', reps=500, seed=3)
    cell = table[(table.regime == 'pre-match') & (table.band == '40-49') & (table.side == 'taker')].iloc[0]
    assert cell.boot_t_p < 0.01 and cell.p < 0.01
    maker = table[(table.regime == 'pre-match') & (table.band == '40-49') & (table.side == 'maker')].iloc[0]
    assert maker.boot_t_p > 0.9


def family_cells(testable_flags):
    rows = [{'regime': 'pre-match', 'band': b, 'side': 'taker', 'tour': 'ATP', 'stratum': 'all', 'variant': 'main', 'p': p, 'testable': t}
            for b, p, t in zip(('1-9', '10-19', '20-29'), (0.01, 0.02, 0.5), testable_flags)]
    return pd.DataFrame(rows)


def test_family_holm_testable_gate():
    cells = family_cells([True, False, True])
    carried = [('pre-match', '1-9', 'taker'), ('pre-match', '10-19', 'taker'), ('pre-match', '20-29', 'taker')]
    gated = ts.family_holm(cells, carried, 'p')
    assert gated[0] == pytest.approx(0.02) and np.isnan(gated[1]) and gated[2] == pytest.approx(0.5)  # family of 2
    ungated = ts.family_holm(cells, carried, 'p', gate=False)
    assert ungated[0] == pytest.approx(0.03) and ungated[1] == pytest.approx(0.04)  # family of 3
    assert ts.family_holm(cells, [('pre-match', '1-9', 'taker')], 'p').notna().sum() == 1  # only the carried cell-side is in the family
    assert ts.family_holm(cells.assign(tour='Challenger'), carried, 'p').isna().all()  # ATP only


def verdict_cells(**override):
    base = {'tour': 'ATP', 'stratum': 'all', 'regime': 'pre-match', 'band': '10-19', 'p': 0.001, 'boot_t_p': 0.002, 'eff_events': 50.0, 'events': 300, 'net': 5.0, 'net_lo': 2.0, 'net_hi': 8.0,
            'net_lo_week': 1.0, 'net_lo_top10': 0.5, 'holm_p_carried': 0.01, 'bt_holm_p_carried': 0.02, 'gross_lo': 2.0, 'gross_hi': 8.0, 'fee': 0.3}
    base.update(override)
    maker = dict(base, side='maker', variant='main')
    taker = dict(base, side='taker', variant='main')
    rounded = dict(base, side='maker', variant='rounded fee', net_lo=override.get('rounded_lo', 1.0))
    return pd.DataFrame([maker, taker, rounded])


def test_verdict_table_edge_inconclusive_and_efficient():
    carried = [('pre-match', '10-19', 'maker')]
    assert ts.verdict_table(verdict_cells(), carried).verdict.iloc[0] == 'edge found'
    for failing in ({'holm_p_carried': 0.2}, {'net_lo_week': -0.1}, {'rounded_lo': -0.1}, {'bt_holm_p_carried': 0.2}, {'net_lo_top10': -0.1}, {'net_lo_top10': np.nan}):
        table = ts.verdict_table(verdict_cells(**failing), carried)  # any single failing (or missing) condition turns the find into inconclusive
        assert table.verdict.iloc[0] == 'inconclusive', failing
    # gross interval inside [-0.3 - 1, 0.3 + 1]: efficient to within fees
    efficient = ts.verdict_table(verdict_cells(gross_lo=-0.5, gross_hi=0.9, holm_p_carried=0.9), carried)
    assert efficient.verdict.iloc[0] == 'efficient to within fees'
    assert ts.verdict_table(verdict_cells(gross_lo=-0.5, gross_hi=1.4, holm_p_carried=0.9), carried).verdict.iloc[0] == 'inconclusive'  # 1.4 > fee 0.3 + 1
    ungated = ts.verdict_table(verdict_cells().assign(holm_p_carried_ungated=0.3, bt_holm_p_carried_ungated=0.3), carried, '_ungated')
    assert ungated.verdict.iloc[0] == 'inconclusive' and ungated.holm_p_carried.iloc[0] == 0.3
    lines = ts.verdict_lines(ts.verdict_table(verdict_cells(), carried))
    assert 'edge found' in lines[-1] and 'adverse selection' in lines[1]


def test_manifest_text_has_hashes_interpretation_and_carried():
    events = pd.DataFrame({'event': ['E'], 'fired': [True], 'fire_sec': [1.0]})
    tours = {'Challenger': (None, events, {'near_start': 1.0, 'pre_fired': 4.0}, {})}
    carried = pd.DataFrame({'regime': ['in-play'], 'band': ['1-9'], 'side': ['taker']})
    text = ts.manifest_text('train', tours, ['- input'], {'Challenger': {'doubles': 0}}, carried, {'Challenger': (10, 5)}, ['EXTRA'])
    assert 'sha256 of tape_study.py' in text and 'Monday-start calendar week' in text and 'taker price band' in text and '250' in text and '1,236' in text
    assert ts.CARRIED_MARKER in text and '- in-play | band 1-9 | taker' in text and text.rstrip().endswith('EXTRA') and '25.0%' in text


def test_scheduled_agreement_signed_distribution(tmp_path):
    path = tmp_path / 'ms.csv'
    pd.DataFrame({'event_ticker': ['E1', 'E2', 'E3'], 'start_date': ['2025-08-01T12:00:00Z'] * 3}).to_csv(path, index=False)
    base = (pd.Timestamp('2025-08-01T12:00:00Z') - pd.Timestamp('1970-01-01', tz='UTC')).total_seconds()
    events = pd.DataFrame({'event': ['E1', 'E2', 'E3'], 'fire_sec': [base - 600, base + 600, base]})
    out = ts.scheduled_agreement(events, path)
    assert out['share early (detected before scheduled)'] == pytest.approx(1 / 3) and out['share late (detected after scheduled)'] == pytest.approx(1 / 3)  # exactly on time is neither
    assert out['quartiles (min)'] == [-5.0, 5.0] and out['median detected minus scheduled (min)'] == 0.0
