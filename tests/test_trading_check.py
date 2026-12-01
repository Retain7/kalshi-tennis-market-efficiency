"""Tests for src/tdm/analysis/trading_check.py (run from the project root): fill rule, quotes, round trip, signals, bootstrap, Holm, split."""
import numpy as np
import pandas as pd

from tdm.analysis import trading_check as tc
from tdm.fees import trade_fee

NAN = np.nan


def trades(ts, price):
    return np.array(ts, float), np.array(price, float)


def test_filled_rules_and_window_edges():
    tr = trades([100, 130, 161], [0.50, 0.55, 0.40])
    assert tc.filled(*tr, 100, 'yes', 'buy', 0.55, 60)       # 130 at 0.55 <= limit; trade at t0 itself is excluded
    assert not tc.filled(*trades([100], [0.40]), 100, 'yes', 'buy', 0.55, 60)
    assert not tc.filled(*tr, 100, 'yes', 'buy', 0.45, 60)   # 161 is outside the window, others too high
    assert tc.filled(*trades([160], [0.4]), 100, 'yes', 'buy', 0.45, 60)  # t0 + window inclusive
    assert tc.filled(*tr, 100, 'yes', 'sell', 0.55, 60)      # sell Yes needs price >= bid
    assert not tc.filled(*tr, 100, 'yes', 'sell', 0.56, 60)
    assert tc.filled(*tr, 100, 'no', 'buy', 0.50, 60)        # buy No needs Yes price >= bid
    assert tc.filled(*tr, 100, 'no', 'sell', 0.55, 60)       # sell No needs Yes price <= ask
    assert not tc.filled(*trades([], []), 0, 'yes', 'buy', 1, 60)


def test_quote_at_cases():
    book = (np.array([10., 20.]), np.array([0.4, 0.0]), np.array([0.5, 0.6]))
    assert tc.quote_at(book, 15, 100) == (0.4, 0.5)
    assert np.isnan(tc.quote_at(book, 25, 100)[0])   # empty bid side
    assert np.isnan(tc.quote_at(book, 5, 100)[0])    # before first candle
    assert np.isnan(tc.quote_at(book, 100, 100)[0])  # at the close
    assert np.isnan(tc.quote_at(None, 15, 100)[0])


def test_round_trip_yes_filled_with_fee():
    book = (np.array([0., 300.]), np.array([0.40, 0.50]), np.array([0.44, 0.54]))
    tr = trades([10, 310], [0.44, 0.50])
    r = tc.round_trip(book, 10_000, tr, 0, 1, 300, 100, 60)
    assert r['status'] == 'filled' and r['entry'] == 0.44 and r['exit'] == 0.50
    assert abs(r['gross'] - 6.0) < 1e-9
    assert abs(r['fee'] - (trade_fee(100, 0.44) + trade_fee(100, 0.50))) < 1e-9 and abs(r['net'] - (6 - r['fee'])) < 1e-9


def test_round_trip_no_side_prices():
    book = (np.array([0., 300.]), np.array([0.40, 0.30]), np.array([0.44, 0.34]))
    tr = trades([10, 310], [0.40, 0.34])  # buy No needs Yes >= bid0 0.40; sell No needs Yes <= ask1 0.34
    r = tc.round_trip(book, 10_000, tr, 0, -1, 300, 100, 60)
    assert r['status'] == 'filled' and abs(r['entry'] - 0.60) < 1e-9 and abs(r['exit'] - 0.66) < 1e-9 and abs(r['gross'] - 6.0) < 1e-9


def test_round_trip_unfilled_and_no_quote():
    book = (np.array([0., 300.]), np.array([0.40, 0.50]), np.array([0.44, 0.54]))
    assert tc.round_trip(book, 10_000, trades([10], [0.50]), 0, 1, 300, 100, 60)['status'] == 'unfilled_entry'  # trade above ask
    assert tc.round_trip(book, 10_000, trades([10, 310], [0.44, 0.45]), 0, 1, 300, 100, 60)['status'] == 'unfilled_exit'  # trade below bid
    out = tc.round_trip(book, 250, trades([10], [0.44]), 0, 1, 300, 100, 60)  # market closed before exit
    assert out['status'] == 'no_quote' and np.isnan(out['net'])
    assert tc.round_trip(None, 305, trades([], []), 0, 1, 300, 100, 60)['status'] == 'no_quote'


def test_minute_signal_picks_larger_move_and_applies_filter():
    mid = np.array([[0.50, 0.70, 0.70], [0.50, 0.30, 0.31]])
    gap = np.full((2, 3), 0.02)
    move, who = tc.minute_signal(mid, gap, np.array([True, True]), 0.10)
    assert np.allclose(move, [0.20, 0.01]) and who[0] == 0  # tie at minute 0 (+0.2 / -0.2): rising player
    gap[0, 1] = 0.5  # wide gap at the move's end: player 0 filtered out, player 1 takes it
    move, who = tc.minute_signal(mid, gap, np.array([True, True]), 0.10)
    assert abs(move[0] + 0.20) < 1e-9 and who[0] == 1
    move, _ = tc.minute_signal(mid, gap, np.array([True, False]), 0.10)  # no title market for player 1, player 0 filtered
    assert np.isnan(move).all()
    mid_nan = np.array([[0.5, NAN, 0.9]])
    assert np.isnan(tc.minute_signal(mid_nan, np.full((1, 3), .02), np.array([True]), .1)[0]).all()  # NaN mid: no move


def test_signal_times_no_overlap_and_threshold():
    minutes = np.arange(0, 600, 60)
    move = np.array([0.5, 0.5, 0.0, -0.5, NAN, 0.43, 0.1, 0.1, 0.1])
    got = tc.signal_times(0.43, 2, move, minutes)
    assert got == [(0, 60), (3, 240), (5, 360)]  # second signal is inside the first hold (60 + 120 > 120)
    assert [i for i, _ in tc.signal_times(0.43, 1, move, minutes)] == [0, 1, 3, 5]
    assert tc.signal_times(0.9, 1, move, minutes) == [] and tc.signal_times(0.1, 1, np.empty(0), minutes) == []


def test_event_bootstrap():
    assert np.isnan(tc.event_bootstrap(pd.DataFrame(columns=['event', 'net']), 100, 1)[0])
    g = pd.DataFrame({'event': ['a', 'a', 'b'], 'net': [1.0, 3.0, 5.0]})
    obs, low, high, p = tc.event_bootstrap(g, 2000, 1)
    assert abs(obs - 3.0) < 1e-9 and low <= obs <= high and 0 <= p <= 1
    pos = pd.DataFrame({'event': list('abcdef'), 'net': [10.0] * 6})
    pos = tc.event_bootstrap(pos, 200, 1)
    assert pos[0] == 10.0 and pos[1] == pos[2] == 10.0  # constant gains: degenerate interval
    assert tc.event_bootstrap(g, 200, 5) == tc.event_bootstrap(g, 200, 5)  # seeded


def test_holm():
    assert np.allclose(tc.holm([0.01, 0.04, 0.03]), [0.03, 0.06, 0.06])
    assert tc.holm([NAN, 0.5]) == [1.0, 1.0]
    assert np.allclose(tc.holm([0.9] * 3), [1.0] * 3)  # 3 x 0.9 capped at 1
    assert tc.holm([]) == []


def make_tries():
    rows = []
    for event, date in [('e3', 300), ('e1', 100), ('e2', 200)]:
        for signal, hold in tc.GRID:
            gain = 5.0 if (signal, hold) == (0.10, 1) and event in ('e1', 'e2') else -2.0
            rows.append(dict(event=event, event_date=date, signal=signal, hold_min=hold, status='filled', gross=gain, fee=0.0, net=gain))
    return pd.DataFrame(rows)


def test_split_and_test_orders_events_and_chooses():
    events, choose, test, chosen, table = tc.split_and_test(make_tries())
    assert events == ['e1', 'e2', 'e3'] and choose == ['e1', 'e2'] and test == ['e3']  # sorted by date, first ceil(n/2)
    assert chosen == (0.10, 1)  # best mean net on the choosing half
    assert len(table) == 12 and table.chosen.sum() == 1
    row = table[table.chosen].iloc[0]
    assert row.test_mean_net == -2.0 and row.test_filled == 1 and row.all_filled == 3
    assert (table.p_holm >= table.p_raw.fillna(1) - 1e-12).all()


def test_describe_counts_statuses():
    t = make_tries()
    t.loc[0, 'status'] = 'unfilled_exit'
    t.loc[0, ['gross', 'fee', 'net']] = NAN
    d = tc.describe(t, ['e1', 'e2', 'e3']).iloc[0]
    assert d.tries == 3 and d.filled == 2 and d.unfilled_exit == 1
    assert tc.describe(t, []).filled.sum() == 0


def test_trade_description_marks(tmp_path):
    book = (np.array([0., 300., 600.]), np.array([0.40, 0.50, 0.20]), np.array([0.44, 0.54, 0.60]))
    row = dict(event='E', match_id='m', signal=0.18, hold_min=5, direction=1, ticker='T', signal_time=0, status='unfilled_exit', entry=0.44, exit=0.5, gross=NAN, fee=NAN, net=NAN)
    tries = pd.DataFrame([row, row | dict(status='filled', gross=6.0, fee=2.0, net=4.0), row | dict(signal=0.10)])
    cells, events, listed = tc.trade_description(tries, {'T': book}, [0.18], {'T': 1.0})
    c = cells[cells.hold_min == 5].iloc[0]
    assert (c.tries, c.entry_fills, c.exit_fills, c.no_exit, c.events) == (2, 2, 1, 1, 1)  # the 0.10 row is dropped
    neutral = (0.52 - 0.44) * 100 - trade_fee(100, 0.44) - trade_fee(100, 0.52)
    worst = (0.20 - 0.44) * 100 - trade_fee(100, 0.44) - trade_fee(100, 0.20)  # lowest bid in the 60 min after t_exit
    assert abs(c.total_net_neutral - (4 + neutral)) < 1e-9 and abs(c.total_net_worst - (4 + worst)) < 1e-9 and c.total_net == 4.0
    assert abs(c.total_net_settle - (4 + (1.0 - 0.44) * 100 - trade_fee(100, 0.44))) < 1e-9  # held to settlement, Yes settled 1, entry fee only
    assert len(listed[listed.hold_min == 5]) == 2 and events.entry_fills.iloc[0] == 2
