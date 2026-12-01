"""Trading check (PROJECT_SPEC.md I.1 item 3): buy the title (outright) market after a big one-minute match move, sell after a hold.
- Exploratory; see docs/appendix/exploratory_report.md. Known limits: fill rule ignores trade size and quote age; no latency.
- Grid fixed in config (trading_check): 4 signal sizes x 3 holds = 12 combos; 100 contracts; taker fee rounded up per trade.
- Signal: the player's match mid moved up (buy his title Yes) or down (buy his title No) by at least the signal in one minute, spread-filtered, live window of the lag regression.
- A leg fills only if a title trade at that price or better happens within 60 s after the order time (trade records), else the try is logged 'unfilled_entry' / 'unfilled_exit'.
- Events sorted by date: first half chooses one combo (mean net), second half tests it once (event-level bootstrap); Holm over the 12. Every try is logged to CSV.
Run from the project root: PYTHONPATH=src python3 src/tdm/analysis/trading_check.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from tdm.fees import trade_fee

sys.path.insert(0, 'data_visualization')  # reuse loaders of make_figures.py (not edited)
import make_figures as mf  # noqa: E402

CONFIG = yaml.safe_load(Path('config/default.yaml').read_text())
CFG, OP = CONFIG['trading_check'], CONFIG['other_players']
GRID = [(s, h) for s in CFG['signals'] for h in CFG['holds_min']]
TRIES_OUT, COMBOS_OUT = Path('reports/trading_check_tries.csv'), Path('reports/trading_check_combos.csv')


# Args: ts, price (ndarray) sorted trade times (s) and Yes prices (dollars) of one title market; t0 (float) order time; side (str) 'yes' or 'no'; leg (str) 'buy' or 'sell';
#       limit (float) the Yes-price quote used (ask or bid); window_s (float).
# Returns: bool, True if a trade in (t0, t0 + window_s] is at the quoted price or better for that leg.
# Modifies: nothing.
# Goal: fill rule. Buy Yes at ask / sell No at 1-ask: needs a trade at Yes price <= limit; sell Yes at bid / buy No at 1-bid: needs a trade at Yes price >= limit.
def filled(ts, price, t0, side, leg, limit, window_s):
    lo, hi = np.searchsorted(ts, t0, side='right'), np.searchsorted(ts, t0 + window_s, side='right')
    if hi <= lo:
        return False
    seen = price[lo:hi]
    wants_low = (side == 'yes') == (leg == 'buy')  # buy Yes and sell No both need a low Yes price
    return bool((seen <= limit + 1e-9).any() if wants_low else (seen >= limit - 1e-9).any())


# Args: book (tuple|None) title book (end_ts, bid, ask); t (float) seconds; close (int) market close.
# Returns: (bid, ask) of the last candle at or before t, or (NaN, NaN) if none, market closed at t, or a side is empty.
# Modifies: nothing.
# Goal: the two-sided title quote in force at t.
def quote_at(book, t, close):
    if book is None or t >= close or (i := np.searchsorted(book[0], t, side='right') - 1) < 0:
        return np.nan, np.nan
    bid, ask = book[1][i], book[2][i]
    return (bid, ask) if bid > 0 and ask < 1 else (np.nan, np.nan)


# Args: book, close, trades as (ts, price) for the title market; t (float) signal time; direction (int) +1 buy Yes, -1 buy No; hold_s (float); contracts (int); window_s (float).
# Returns: dict status, entry, exit (prices paid / received per contract for the side bought), gross, fee, net (dollars for all contracts; NaN unless status 'filled'), exit_time.
#          status in {'filled', 'no_quote', 'unfilled_entry', 'unfilled_exit'}.
# Modifies: nothing.
# Goal: simulate one round trip: enter at the ask (Yes) or 1-bid (No) in force at t, exit at the bid / 1-ask in force at t + hold, each leg subject to the fill rule.
def round_trip(book, close, trades, t, direction, hold_s, contracts, window_s):
    side, t_exit = ('yes' if direction > 0 else 'no'), t + hold_s
    out = dict(status='no_quote', entry=np.nan, exit=np.nan, gross=np.nan, fee=np.nan, net=np.nan, exit_time=t_exit)
    bid0, ask0 = quote_at(book, t, close)
    bid1, ask1 = quote_at(book, t_exit, close)
    if np.isnan(bid0) or np.isnan(bid1):
        return out
    entry, exit_ = (ask0, bid1) if direction > 0 else (1 - bid0, 1 - ask1)
    out |= dict(entry=entry, exit=exit_)
    if not filled(*trades, t, side, 'buy', ask0 if direction > 0 else bid0, window_s):
        return out | dict(status='unfilled_entry')
    if not filled(*trades, t_exit, side, 'sell', bid1 if direction > 0 else ask1, window_s):
        return out | dict(status='unfilled_exit')
    gross = (exit_ - entry) * contracts
    fee = trade_fee(contracts, entry) + trade_fee(contracts, exit_)
    return out | dict(status='filled', gross=gross, fee=fee, net=gross - fee)


# Args: mid (ndarray players x minutes) match mids with NaN where not two-sided; gap (same shape) quote gaps; has_title (ndarray bool per player); max_gap (float).
# Returns: (move, who): move (ndarray, minutes-1) signed one-minute change of the chosen player, NaN where no player qualifies; who (ndarray int) the player row chosen.
# Modifies: nothing.
# Goal: per minute, the signal: the larger absolute filtered move among players that have a title market (tie: the rising player).
def minute_signal(mid, gap, has_title, max_gap):
    good = ~np.isnan(mid) & (gap <= max_gap + 1e-9)
    move = np.where(good[:, 1:] & good[:, :-1] & has_title[:, None], np.diff(mid, axis=1), np.nan)
    score = np.where(np.isnan(move), -1.0, np.abs(move) + 1e-9 * (move > 0))
    who = score.argmax(axis=0)
    chosen = move[who, np.arange(move.shape[1])] if move.shape[1] else np.empty(0)
    return chosen, who


# Args: signal (float), hold_min (float), move (ndarray) from minute_signal; minutes (ndarray) minute grid in seconds.
# Returns: list of (index, time) of the first qualifying minute and each later one at least one hold after the previous entry (no overlapping positions); time = minutes[index + 1].
# Modifies: nothing.
# Goal: signal times for one match and one combo.
def signal_times(signal, hold_min, move, minutes):
    out, free_at = [], -np.inf
    for i in np.flatnonzero(np.abs(np.nan_to_num(move)) >= signal - 1e-6):
        t = minutes[i + 1]
        if t >= free_at:
            out.append((i, t))
            free_at = t + 60 * hold_min
    return out


# Args: inputs from make_figures.load_elimination_inputs; starts (Series) match_id -> scheduled start s; trades (dict) title ticker -> (ts, price).
# Returns: DataFrame, one row per try: event, event_date (s), match_id, signal, hold_min, direction, ticker, signal_time, status, entry, exit, gross, fee, net.
# Modifies: nothing.
# Goal: run every combo on every live match of every event with a usable scheduled start.
def run_all(inputs, starts, trades):
    ob, mb, mo, mm, ev = inputs
    cap_s, exclude_s = 3600 * CONFIG['lag_regression']['live_max_hours'], 60 * OP['big_move_exclude_min']
    rows = []
    for event, tid in zip(ev.event, ev.tourney_id):
        size, _, out, wins = mf.event_wins(tid, mo, mm, CONFIG['match_overrides']['left_at_close'])
        event_date = wins.close_ts.min() if len(wins) else np.nan
        for w in wins.itertuples():
            start = starts.get(w.match_id, np.nan)
            if not (start == start and 0 < w.close_ts - start <= cap_s):
                continue
            minutes = np.arange(int(start), int(w.close_ts - exclude_s), 60)
            if len(minutes) < 2:
                continue
            pids, tickers = [w.winner, w.loser], [w.winner_ticker, w.loser_ticker]
            quotes = [mf.quote_array(mb.get(t), minutes, w.close_ts) for t in tickers]
            mid, gap = np.vstack([q[0] for q in quotes]), np.vstack([q[2] for q in quotes])
            has_title = np.array([p in out.index for p in pids])
            move, who = minute_signal(mid, gap, has_title, OP['big_move_max_spread'])
            for signal, hold in GRID:
                for i, t in signal_times(signal, hold, move, minutes):
                    o = out.loc[pids[who[i]]]
                    trip = round_trip(ob.get(o.ticker), o.close_ts, trades.get(o.ticker, (np.empty(0), np.empty(0))), t, 1 if move[i] > 0 else -1, 60 * hold,
                                      CFG['contracts'], CFG['fill_window_s'])
                    rows.append(dict(event=event, event_date=event_date, match_id=w.match_id, signal=signal, hold_min=hold, direction=int(np.sign(move[i])), ticker=o.ticker,
                                     signal_time=t, **{k: v for k, v in trip.items() if k != 'exit_time'}))
    return pd.DataFrame(rows)


# Args: tries (DataFrame) from run_all; events (list) event names in the sample.
# Returns: DataFrame, one row per combo: signal, hold_min, tries, filled, unfilled_entry, unfilled_exit, no_quote, mean_gross, mean_net (over filled round trips, dollars for all contracts).
# Modifies: nothing.
# Goal: descriptive table of a set of tries.
def describe(tries, events):
    t = tries[tries.event.isin(events)]
    rows = []
    for signal, hold in GRID:
        g = t[(t.signal == signal) & (t.hold_min == hold)]
        f = g[g.status == 'filled']
        rows.append(dict(signal=signal, hold_min=hold, tries=len(g), filled=len(f), unfilled_entry=int((g.status == 'unfilled_entry').sum()),
                         unfilled_exit=int((g.status == 'unfilled_exit').sum()), no_quote=int((g.status == 'no_quote').sum()),
                         mean_gross=f.gross.mean() if len(f) else np.nan, mean_net=f.net.mean() if len(f) else np.nan))
    return pd.DataFrame(rows)


# Args: filled_tries (DataFrame) with event and net; reps (int); seed (int).
# Returns: (mean, low, high, p): mean net per filled trade, 95% percentile interval, one-sided p for mean <= 0 from the null-centred bootstrap; all NaN when no filled trades.
# Modifies: nothing.
# Goal: event-level resampling: whole events drawn with replacement, mean = total net / total trades of the draw.
def event_bootstrap(filled_tries, reps, seed):
    if filled_tries.empty:
        return (np.nan,) * 4
    per = filled_tries.groupby('event').net.agg(['sum', 'size'])
    s, n = per['sum'].to_numpy(), per['size'].to_numpy()
    draws = np.random.default_rng(seed).integers(0, len(s), (reps, len(s)))
    boot = s[draws].sum(1) / n[draws].sum(1)
    obs = s.sum() / n.sum()
    return obs, *np.percentile(boot, [2.5, 97.5]), float((boot - obs >= obs - 1e-12).mean())


# Args: p (list of float) raw p-values (NaN allowed: treated as 1).
# Returns: list of float Holm-adjusted p-values in the input order.
# Modifies: nothing.
# Goal: Holm step-down correction over the family.
def holm(p):
    p = np.nan_to_num(np.array(p, float), nan=1.0)
    order = np.argsort(p)
    adj, running = np.empty(len(p)), 0.0
    for rank, i in enumerate(order):
        running = max(running, (len(p) - rank) * p[i])
        adj[i] = min(1.0, running)
    return list(adj)


# Args: tries (DataFrame) from run_all.
# Returns: (events, choose_events, test_events, chosen (signal, hold) or None, combos table): events sorted by first match close; the first ceil(n/2) choose, the rest test;
#          combos has per combo the all-events description, selection-half mean net, test-half mean net, interval, raw p and Holm p (over the 12).
# Modifies: nothing.
# Goal: choose one combo on the first half by mean net, test it once on the second half; the other 11 are tested only to supply the Holm family.
def split_and_test(tries):
    dates = tries.groupby('event').event_date.first().sort_values(kind='stable')
    events = list(dates.index)
    cut = -(-len(events) // 2)
    choose, test = events[:cut], events[cut:]
    sel = describe(tries, choose).set_index(['signal', 'hold_min']).mean_net
    chosen = sel.idxmax() if sel.notna().any() else None
    table = describe(tries, events).rename(columns={'mean_gross': 'all_mean_gross', 'mean_net': 'all_mean_net', 'tries': 'all_tries', 'filled': 'all_filled'})
    table = table[['signal', 'hold_min', 'all_tries', 'all_filled', 'unfilled_entry', 'unfilled_exit', 'no_quote', 'all_mean_gross', 'all_mean_net']]
    table['choose_mean_net'] = [sel[k] for k in GRID]
    res = []
    for signal, hold in GRID:
        g = tries[tries.event.isin(test) & (tries.signal == signal) & (tries.hold_min == hold) & (tries.status == 'filled')]
        res.append(event_bootstrap(g, CFG['bootstrap_reps'], CFG['bootstrap_seed']) + (len(g),))
    table[['test_mean_net', 'test_low', 'test_high', 'p_raw', 'test_filled']] = pd.DataFrame(res)
    table['p_holm'] = holm(table.p_raw)
    table['chosen'] = [k == chosen for k in GRID]
    return events, choose, test, chosen, table


# Args: tries (DataFrame) from run_all; books (dict) title ticker -> (end_ts, bid, ask); signals (list of float); settle (dict) title ticker -> settlement Yes value in dollars (0 or 1).
# Returns: (cells, events, small): cells = one row per signal x hold (tries, entry/exit fills, no-exit count, mean gross/net of filled, total net of filled, totals with no-exit
#          tries marked neutral / worst, events with exit fills, event-bootstrap mean + interval when exit fills span >= 5 events); events = fills and net per event and cell;
#          small = every entry-filled try of cells with exit fills in < 5 events, with both marks.
# Modifies: nothing.
# Goal: descriptive large-signal description. No-exit try (entry filled, exit not): neutral mark = midpoint at exit time; worst mark = lowest bid within 60 min of the exit time
#       (an empty bid side counts as 0; no candle: 0); both pay the taker fee. Settlement mark = position held to settlement (Yes: settle value, No: 1 - it), entry fee only
#       (settlement assumed fee-free); cells column total_net_settle.
def trade_description(tries, books, signals, settle):
    n, t = CFG['contracts'], tries[tries.signal.isin(signals)].copy()
    t['neutral_net'] = t['worst_net'] = t['settle_net'] = t.net
    for i in t.index[t.status == 'unfilled_exit']:
        r, book = t.loc[i], books[t.at[i, 'ticker']]
        t_exit = r.signal_time + 60 * r.hold_min
        bid, ask = quote_at(book, t_exit, np.inf)
        lo, hi = max(np.searchsorted(book[0], t_exit, side='right') - 1, 0), np.searchsorted(book[0], t_exit + 3600, side='right')
        bids = book[1][lo:hi] if r.direction > 0 else 1 - book[2][lo:hi]  # bid of the side held (Yes bid, or 1 - Yes ask for No)
        held = settle[r.ticker] if r.direction > 0 else 1 - settle[r.ticker]
        t.at[i, 'settle_net'] = (held - r.entry) * n - trade_fee(n, r.entry)
        for col, mark in (('neutral_net', (bid + ask) / 2 if r.direction > 0 else 1 - (bid + ask) / 2), ('worst_net', bids.min() if len(bids) else 0.0)):
            t.at[i, col] = (mark - r.entry) * n - trade_fee(n, r.entry) - trade_fee(n, mark)
    t['entered'], t['exited'] = t.status.isin(['filled', 'unfilled_exit']), t.status == 'filled'
    cells, rows = [], []
    for signal in signals:
        for hold in CFG['holds_min']:
            g = t[(t.signal == signal) & (t.hold_min == hold)]
            f, e = g[g.exited], g[g.entered]
            boot = event_bootstrap(f, CFG['bootstrap_reps'], CFG['bootstrap_seed'])[:3] if f.event.nunique() >= 5 else (np.nan,) * 3
            cells.append(dict(signal=signal, hold_min=hold, tries=len(g), entry_fills=len(e), exit_fills=len(f), no_exit=len(e) - len(f), mean_gross=f.gross.mean(), mean_net=f.net.mean(),
                              total_net=f.net.sum(), total_net_neutral=e.neutral_net.sum(), total_net_worst=e.worst_net.sum(), total_net_settle=e.settle_net.sum(), events=f.event.nunique(),
                              boot_mean=boot[0], boot_low=boot[1], boot_high=boot[2]))
            rows.append(e.groupby('event').agg(entry_fills=('entered', 'sum'), exit_fills=('exited', 'sum'), net=('net', 'sum'), neutral_net=('neutral_net', 'sum'),
                                               worst_net=('worst_net', 'sum')).reset_index().assign(signal=signal, hold_min=hold))
    cells = pd.DataFrame(cells)
    small = cells[cells.events < 5][['signal', 'hold_min']]
    listed = t[t.entered].merge(small)[['signal', 'hold_min', 'event', 'match_id', 'ticker', 'signal_time', 'direction', 'status', 'entry', 'exit', 'net', 'neutral_net', 'worst_net']]
    return cells, pd.concat(rows, ignore_index=True), listed


def main():
    inputs = mf.load_elimination_inputs()
    ms = pd.read_csv('data/processed/kalshi/kalshi_milestones.csv.gz', usecols=['event_ticker', 'start_date']).dropna().drop_duplicates('event_ticker')
    starts = (pd.to_datetime(ms.start_date, utc=True) - pd.Timestamp('1970', tz='UTC')).dt.total_seconds().set_axis(ms.event_ticker)
    tr = pd.read_csv('data/processed/kalshi/kalshi_trades_outright.csv.gz', usecols=['ticker', 'ts', 'price']).sort_values(['ticker', 'ts'], kind='stable')
    trades = {t: (g.ts.to_numpy(float), g.price.to_numpy() / 1e4) for t, g in tr.groupby('ticker')}
    tries = run_all(inputs, starts, trades)
    mo = pd.read_csv('data/processed/kalshi/kalshi_markets_outright.csv.gz', usecols=['ticker', 'settle_value'])
    settle = dict(zip(mo.ticker, mo.settle_value / 1e4))  # title Yes settlement value, dollars
    tries.to_csv(TRIES_OUT, index=False)
    events, choose, test, chosen, table = split_and_test(tries)
    table.to_csv(COMBOS_OUT, index=False)
    print(f'events {len(events)} choose {len(choose)} test {len(test)} chosen {chosen}; tries {len(tries)}')
    pd.set_option('display.width', 250, 'display.max_columns', 30)
    print(table.round(3).to_string())
    for name, df in zip(('cells', 'events', 'small'), trade_description(tries, inputs[0], [0.18, 0.30, 0.43], settle)):
        df.to_csv(f'reports/trading_description_{name}.csv', index=False)
        print(name, '\n', df.round(3).to_string() if name != 'events' else f'{len(df)} rows')


if __name__ == '__main__':
    main()
