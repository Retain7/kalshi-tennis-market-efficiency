"""Outright vs match consistency: a model-free scan for executable trades, and residual levels (DECISIONS.md D68). No hypothesis test, no p-value.
- Scan (spec 5.6 C2-C5, 8.C): per event and minute, every constraint is priced at executable quotes (buy No at 1 - bid, buy match Yes at the ask), fresh two-sided quotes only (age at most 5
  minutes), taker fee 0.07 * p * (1 - p) per leg (unrounded main row; rounded up to a cent on 100 contracts as a check). Episode = run of consecutive minutes with net > 0.
  Per episode: peak net (cents per contract set), minutes, fill evidence (an outright trade at or better than each leg's price during the episode),
  days until the outright settles, net per dollar per day.
- Residuals: model title probability (bracket engine; strengths = frozen Elo plus the strength fit at lambda = 1, per-player prior weight) at the start of each round, residual = outright mid - model,
  compared with spread + one taker fee.
- Fee coefficient 0.07 is user-supplied and unverified. Writes reports/outright_scan.md.
Run from the project root: PYTHONPATH=src python3 -m tdm.analysis.outright_scan
"""
import math
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from tdm.analysis import b_eligibility as be
from tdm.analysis import elo_match_table as mt
from tdm.analysis import strength_fit_table as sft
from tdm.fees import TAKER_RATE, fee_cents
from tdm.io import kalshi_tables as kt
from tdm.model import strength as st
from tdm.model.bracket import reach_probs

REPORT = Path('reports/outright_scan.md')
FRESH_MAX_MIN = be.FRESH_MAIN_MIN             # quote age limit, minutes (same as the eligibility step)
ONE = 10_000                                  # $1.00 in centicents
FEE_CONTRACTS = 100                           # rounded-fee check: fee rounded up to a cent on this many contracts
DAY_S = 86400
NAMES = ['C2 every remaining', 'C2 all fresh legs (subset)', 'C3 outright vs match', 'C4 same match pair', 'C5 half']
BUCKETS = [0, 0.01, 0.05, 0.15, 0.40, 1.0001]  # outright mid price buckets (dollars)
LAMBDA = 1.0
DROP_CAUSES = ['missing rating', 'bracket mismatch', 'no_fresh_quote']


# Args: price_cents (array) execution price of a leg in cents; rounded (bool).
# Returns: array, taker fee per contract in cents: 0.07 * p * (1 - p) * 100; rounded: the fee on 100 contracts rounded up to a whole cent, divided by 100.
# Modifies: nothing.
# Goal: the per-leg fee of the scan (src/tdm/fees.py formula; coefficient user-supplied, unverified).
def leg_fee_cents(price_cents, rounded=False):
    if rounded:
        return fee_cents(price_cents, FEE_CONTRACTS, TAKER_RATE, round_up=True) / FEE_CONTRACTS
    return fee_cents(price_cents, 1, TAKER_RATE)


# Args: bid, ask, age (arrays) outright quotes in centicents and quote age in minutes (NaN = not quoted).
# Returns: bool array, True where bid > 0, ask < $1 (a real two-sided quote) and age <= FRESH_MAX_MIN.
# Modifies: nothing.
# Goal: the "fresh two-sided" rule (an empty bid is stored as 0, an empty ask as $1).
def fresh_two_sided(bid, ask, age):
    with np.errstate(invalid='ignore'):
        return (bid > 0) & (ask < ONE) & (age <= FRESH_MAX_MIN)


# Args: bid_c (array minutes x legs) yes bids in cents; legs (bool array, same shape) which legs are traded; min_legs (int).
# Returns: tuple of 4 arrays per minute: gross (cents; sum of bids - 100, NaN if fewer than min_legs legs), fee, fee_rounded (sum of leg fees), capital (sum of No prices + fee).
# Modifies: nothing.
# Goal: the buy-No bundle: at most one player wins the title, so No on k players pays at least k - 1 dollars; cost = sum of (100 - bid); net = sum of bids - 100 - fees.
def no_bundle(bid_c, legs, min_legs=2):
    no_price = np.where(legs, 100 - bid_c, 50.0)
    fee = np.where(legs, leg_fee_cents(no_price), 0).sum(1)
    fee_rounded = np.where(legs, leg_fee_cents(no_price, True), 0).sum(1)
    gross = np.where(legs.sum(1) >= min_legs, np.where(legs, bid_c, 0).sum(1) - 100, np.nan)
    return gross, fee, fee_rounded, np.where(legs, no_price, 0).sum(1) + fee


# Args: bid_c (array) outright yes bid in cents; ask_c (array) match yes ask in cents (same shape).
# Returns: tuple of 4 arrays: gross = bid - ask, fee, fee_rounded (match Yes leg at the ask plus outright No leg at 100 - bid), capital (ask + 100 - bid + fee).
# Modifies: nothing.
# Goal: C3: match Yes plus outright No pays at least $1 in every state (title win implies match win), so net = bid - ask - fees.
def c3_bundle(bid_c, ask_c):
    fee = leg_fee_cents(ask_c) + leg_fee_cents(100 - bid_c)
    fee_rounded = leg_fee_cents(ask_c, True) + leg_fee_cents(100 - bid_c, True)
    return bid_c - ask_c, fee, fee_rounded, ask_c + 100 - bid_c + fee


# Args: trade (tuple (ts array, price array in centicents) or None) the outright trade records of one market; t_from, t_to (float) window in seconds,
# open at t_from and closed at t_to; bid (float) centicents.
# Returns: bool, True if a trade printed in the window at a Yes price at or above `bid` (a taker selling Yes at the bid is filled at that price or better).
# Modifies: nothing.
# Goal: fill evidence for one buy-No leg.
def has_print(trade, t_from, t_to, bid):
    if trade is None:
        return False
    ts, price = trade
    return bool(((ts > t_from) & (ts <= t_to) & (price >= bid)).any())


# Args: name, event, key (str) labels; grid (array) minute timestamps; rounds (array) round code per minute; mask (bool array) minutes where the constraint can be traded; gross, fee, fee_rounded,
#       capital (arrays) from no_bundle / c3_bundle; legs_at (function minute index -> list of (ticker, bid centicents)); trades (dict ticker -> (ts, price)); settle_ts (float) outright settlement.
# Returns: (DataFrame, int): one row per net-positive episode (columns constraint, event, key, round, start_ts, minutes, peak_net_c, peak_net_rounded_c, capital_c, n_legs, legs_printed,
#          days_to_settle, net_per_dollar_day), and the number of gross-positive episodes (same mask, before fees).
# Modifies: nothing.
# Goal: episodes at the peak minute of each run; the rounded-fee net is read at the same minute.
def episode_rows(name, event, key, grid, rounds, mask, gross, fee, fee_rounded, capital, legs_at, trades, settle_ts):
    net = gross - fee
    zeros = np.zeros(len(grid))
    with np.errstate(invalid='ignore'):
        gross_runs = len(be.episodes(mask & (gross > 0), grid, rounds, zeros))
        runs = be.episodes(mask & (net > 0), grid, rounds, zeros)
    rows = []
    for run in runs.itertuples():
        first = int((run.start_ts - grid[0]) // 60)
        last = first + run.n_minutes
        peak = first + int(np.argmax(net[first:last]))
        legs = legs_at(peak)
        printed = sum(has_print(trades.get(ticker), grid[first] - 60, grid[last - 1], bid) for ticker, bid in legs)
        days = (settle_ts - grid[peak]) / DAY_S
        rows.append(dict(constraint=name, event=event, key=key, round=run.round_size, start_ts=run.start_ts, minutes=run.n_minutes, peak_net_c=net[peak],
                         peak_net_rounded_c=gross[peak] - fee_rounded[peak], capital_c=capital[peak], n_legs=len(legs), legs_printed=printed,
                         days_to_settle=days if days > 0 else np.nan, net_per_dollar_day=net[peak] / capital[peak] / days if days > 0 else np.nan))
    return pd.DataFrame(rows, columns=EPISODE_COLUMNS), gross_runs


EPISODE_COLUMNS = ['constraint', 'event', 'key', 'round', 'start_ts', 'minutes', 'peak_net_c', 'peak_net_rounded_c', 'capital_c', 'n_legs', 'legs_printed', 'days_to_settle',
                   'net_per_dollar_day']


# Args: grid (array) minute timestamps; mm (DataFrame) main-draw match markets of the event (ticker, match_id, player_id, open_ts, close_ts); col_of (dict player_id -> column index);
#       candles (dict ticker -> DataFrame) match candles.
# Returns: (bid, ask, age): arrays minutes x draw players, in centicents / minutes: the quote of the player's current match market (open <= t < close); if two are open, the one closing first.
# Modifies: nothing.
# Goal: the match Yes quote for C3, one column per draw player (NaN when the player has no open match market with a candle yet).
def current_match_quotes(grid, mm, col_of, candles, n_players):
    markets = mm.to_dict('records')
    bid, ask, age = be.quote_matrix(grid, markets, candles)
    out = [np.full((len(grid), n_players), np.nan, np.float32) for _ in range(3)]
    for k in np.argsort(-mm.close_ts.to_numpy(), kind='stable'):      # latest close first: the earliest close is written last and wins
        quoted = ~np.isnan(ask[:, k])
        j = col_of[int(mm.player_id.iloc[k])]
        for target, source in zip(out, (bid, ask, age)):
            target[quoted, j] = source[quoted, k]
    return out


# Args: event (str); arrays (dict) from be.event_arrays; elim_ts (array) elimination time per draw player (inf = never); mm (DataFrame) main-draw match markets of the event;
#       match_candles, trades (dicts) ticker -> candles / (ts, price); settle_ts (float) outright settlement time.
# Returns: (DataFrame, dict, array, array): episodes of all constraints, gross-positive episode counts per constraint, remaining mask (minutes x players) and fresh-quote mask.
# Modifies: nothing.
# Goal: price C2-C5 at every minute of one event at executable fresh quotes and cut the net-positive runs into episodes.
def scan_event(event, arrays, elim_ts, mm, match_candles, trades, settle_ts):
    grid, bid, ask, age = (arrays[k] for k in ('grid', 'bid', 'ask', 'age'))
    rounds = be.current_round(grid, arrays['matches'])
    remaining = grid[:, None] < elim_ts[None, :]
    fresh = remaining & fresh_two_sided(bid, ask, age)
    bid_c = np.where(fresh, bid / 100, 0.0)                                  # cents
    tickers = [c['ticker'] if c is not None else None for c in arrays['columns']]
    n_players = len(tickers)
    episodes, gross_runs = [], dict.fromkeys(NAMES, 0)

    def add(name, key, mask, bundle, legs_at):
        eps, runs = episode_rows(name, event, key, grid, rounds, mask, *bundle, legs_at, trades, settle_ts)
        episodes.append(eps)
        gross_runs[name] += runs

    def legs_in(columns):                                                    # legs at minute i among `columns` with a fresh quote
        return lambda i: [(tickers[j], bid[i, j]) for j in columns if fresh[i, j]]
    all_columns = range(n_players)
    n_fresh, n_remaining = fresh.sum(1), remaining.sum(1)
    bundle = no_bundle(bid_c, fresh)
    add(NAMES[0], '', n_fresh == n_remaining, bundle, legs_in(all_columns))
    add(NAMES[1], '', np.ones(len(grid), bool), bundle, legs_in(all_columns))
    for half, columns in enumerate((range(n_players // 2), range(n_players // 2, n_players))):    # top half / bottom half of the draw
        in_half = np.zeros(n_players, bool)
        in_half[list(columns)] = True
        add(NAMES[4], f'half {half + 1}', (fresh & in_half).sum(1) == (remaining & in_half).sum(1), no_bundle(bid_c, fresh & in_half), legs_in(columns))
    col_of = {pid: j for j, pid in enumerate(arrays['draw_ids'])}
    for match_id, rows in mm.groupby('match_id'):                            # C4: both players of one match market pair
        a, b = (col_of[int(p)] for p in rows.player_id)
        window = (grid >= rows.open_ts.max()) & (grid < rows.close_ts.min())
        add(NAMES[3], match_id, window, no_bundle(bid_c[:, [a, b]], fresh[:, [a, b]]), legs_in([a, b]))   # only the two columns: keeps the 100+ pairs cheap
    m_bid, m_ask, m_age = current_match_quotes(grid, mm, col_of, match_candles, n_players)
    match_ok = fresh_two_sided(m_bid, m_ask, m_age)
    bundle3 = c3_bundle(bid_c, m_ask / 100)
    for j in all_columns:                                                    # C3 per player
        add(NAMES[2], tickers[j] or '', fresh[:, j] & match_ok[:, j], tuple(x[:, j] for x in bundle3), legs_in([j]))
    return pd.concat(episodes), gross_runs, remaining, fresh


# Args: eps (DataFrame) episodes of all events; gross_runs (dict constraint -> int); events (list[str]) events scanned.
# Returns: DataFrame, one row per constraint: episodes, gross episodes, events with a net-positive episode, largest and median net, episodes still positive with rounded fees, episodes with every leg
#          printed / at least one leg printed, median minutes, median days to settle, median net per dollar per day.
# Modifies: nothing.
# Goal: the totals table.
def scan_summary(eps, gross_runs, events):
    rows = []
    for name in NAMES:
        e = eps[eps.constraint == name]
        rows.append(dict(constraint=name, events_scanned=len(events), gross_episodes=gross_runs.get(name, 0), net_episodes=len(e), events_with_net=e.event.nunique(),
                         largest_net_c=e.peak_net_c.max(), median_net_c=e.peak_net_c.median(), positive_rounded=int((e.peak_net_rounded_c > 0).sum()),
                         all_legs_printed=int((e.legs_printed == e.n_legs).sum()), any_leg_printed=int((e.legs_printed > 0).sum()), median_minutes=e.minutes.median(),
                         median_days=e.days_to_settle.median(), median_net_per_dollar_day=e.net_per_dollar_day.median()))
    return pd.DataFrame(rows)


# Args: slot_ids (list) player id per draw slot, None = bye or unknown (length a power of 2); alive (set) player ids still in.
# Returns: dict (level, index) -> player id, for every bracket node whose span holds exactly one alive player (that node is decided).
# Modifies: nothing.
# Goal: the `winners` argument of the bracket engine at a given time.
def resolved_winners(slot_ids, alive):
    winners = {}
    for level in range(1, len(slot_ids).bit_length()):
        size = 2 ** level
        for index in range(len(slot_ids) // size):
            left = [p for p in slot_ids[index * size:(index + 1) * size] if p is not None and p in alive]
            if len(left) == 1:
                winners[(level, index)] = left[0]
    return winners


# Args: n_remaining (array) players still in per minute; first_idx (int) minute index of the first round start.
# Returns: list of (players still in, minute index): the first round at first_idx, then each later round (size s = largest power of 2 below the previous, down to 2) at the first minute with at most s
#          players left (all earlier rounds settled).
# Modifies: nothing.
# Goal: "start of each round".
def round_starts(n_remaining, first_idx):
    starts = [(int(n_remaining[first_idx]), first_idx)]
    size = 1 << (int(n_remaining[first_idx]) - 1).bit_length() - 1 if n_remaining[first_idx] > 2 else 0
    while size >= 2:
        later = np.flatnonzero(n_remaining[first_idx:] <= size)
        if len(later):
            starts.append((size, first_idx + int(later[0])))
        size //= 2
    return starts


# Args: event_matches (DataFrame) Elo-linked matches of the event (strength_fit_table.load_matches columns); t (float) seconds.
# Returns: DataFrame (elo_id, rating, n): per player the rating and career count of his latest match listed at or before t, else of his first match listed after t.
# Modifies: nothing.
# Goal: priors known at t (a match's Elo row uses only earlier rounds of the event, so no result after t).
def ratings_at(event_matches, t):
    long = pd.concat([event_matches.rename(columns={'winner_elo_id': 'elo_id', 'rating_w': 'rating', 'n_w': 'n'}),
                      event_matches.rename(columns={'loser_elo_id': 'elo_id', 'rating_l': 'rating', 'n_l': 'n'})])[['elo_id', 'rating', 'n', 'listing_ts', 'close_ts']]
    long = long.sort_values(['listing_ts', 'close_ts'])
    before = long[long.listing_ts <= t].groupby('elo_id').last()
    after = long[long.listing_ts > t].groupby('elo_id').first()
    return before.combine_first(after)[['rating', 'n']]


# Args: event_matches (DataFrame), books (dict), t (float) as in strength_fit_table.build_group (but no target is excluded).
# Returns: DataFrame (a, b, y, weight, bo5): the fit inputs at t: started matches (detected start + 10 min < t) at the frozen pre-start price,
#          listed unstarted ones at the latest fresh two-sided mid at t;
#          matches in play at t and matches without a price are left out.
# Modifies: nothing.
# Goal: the same inputs rule as the registered fit, evaluated at a round start.
def inputs_at(event_matches, books, t):
    rows = []
    for o in event_matches[event_matches.listing_ts <= t].itertuples():
        start = o.reference_ts + 60 * mt.BEFORE_MIN
        if start != start:
            continue
        if start + 60 * sft.START_BUFFER_MIN < t:
            price, spread = o.price_winner, o.ref_spread
        elif start >= t:
            price, spread = sft.fresh_price_spread(books, o.winner_ticker, o.loser_ticker, t, o.close_ts)
        else:
            continue
        if price == price and spread == spread:
            rows.append(dict(a=o.winner_elo_id, b=o.loser_elo_id, y=float(st.clipped_logit(price)), weight=float(st.spread_weight(spread)), bo5=int(o.best_of == 5)))
    return pd.DataFrame(rows, columns=['a', 'b', 'y', 'weight', 'bo5'])


# Args: slot_ids (list) draw slots; alive (set) player ids still in; elo_of (dict player id -> Elo id); event_matches, books, t as in inputs_at; bo5_event (bool).
# Returns: (dict, str): player id -> model title probability for alive players and '' ; or ({}, cause) with cause 'missing rating' (an alive player has no Elo rating) or 'bracket mismatch'
#          (the alive probabilities do not sum to 1).
# Modifies: nothing.
# Goal: strengths = ridge fit (lambda = 1, per-player prior weight) of the inputs at t around the frozen Elo; titles from the bracket engine with decided nodes fixed.
def model_titles(slot_ids, alive, elo_of, event_matches, books, t, bo5_event):
    ratings = ratings_at(event_matches, t)
    inputs = inputs_at(event_matches, books, t)
    wanted = {elo_of.get(p) for p in alive} | set(inputs.a) | set(inputs.b)
    if None in wanted or not wanted <= set(ratings.index):
        return {}, 'missing rating'
    ids = sorted(wanted)
    index = {e: i for i, e in enumerate(ids)}
    factor = st.BO5_FACTOR if bo5_event else 1.0
    pairs = np.array([[index[a], index[b]] for a, b in zip(inputs.a, inputs.b)], dtype=int).reshape(-1, 2)
    y = inputs.y.to_numpy(float) / np.where(inputs.bo5.astype(bool), factor, 1.0)
    prior = ratings.loc[ids]
    theta = st.fit_strengths(pairs, y, inputs.weight.to_numpy(float), prior.rating.to_numpy(float) * st.ELO_TO_LOGIT, st.prior_weights(prior.n.to_numpy(float), LAMBDA, True))

    def p_win(i, j):                                                          # dead players can only sit in decided nodes; theta 0 keeps the recursion defined
        gap = (theta[index[elo_of[i]]] if elo_of.get(i) in index else 0.0) - (theta[index[elo_of[j]]] if elo_of.get(j) in index else 0.0)
        return 1 / (1 + math.exp(-gap * factor))
    reach = reach_probs(slot_ids, p_win, None, resolved_winners(slot_ids, alive))
    titles = {p: reach[p][-1] for p in alive}
    return (titles, '') if abs(sum(titles.values()) - 1) < 1e-6 else ({}, 'bracket mismatch')


# Args: res (DataFrame) residual rows (mid, bid, ask, model as probabilities, round).
# Returns: DataFrame, res plus residual_c = (mid - model) * 100, spread_c, fee_c (taker fee at the mid), cost_c = spread + fee, exceeds = |residual| > cost.
# Modifies: nothing.
# Goal: the residual against the round-trip cost as the task defines it (outright spread plus one taker fee).
def add_costs(res):
    mid_c = res.mid * 100
    fee = leg_fee_cents(mid_c)
    return res.assign(residual_c=mid_c - res.model * 100, spread_c=(res.ask - res.bid) * 100, fee_c=fee,
                      cost_c=(res.ask - res.bid) * 100 + fee).assign(exceeds=lambda d: d.residual_c.abs() > d.cost_c)


# Args: res (DataFrame) from add_costs; by (str) column to group by ('price_bucket' or 'round').
# Returns: DataFrame, per group: n, mean residual, median absolute residual, median cost (cents), share of rows with |residual| > cost.
# Modifies: nothing.
# Goal: the residual-versus-cost summary.
def residual_summary(res, by):
    labels = [f'{lo:g}-{min(hi, 1):g}' for lo, hi in zip(BUCKETS[:-1], BUCKETS[1:])]
    res = res.assign(price_bucket=pd.cut(res.mid, BUCKETS, right=False, labels=labels))
    g = res.assign(abs_residual_c=res.residual_c.abs()).groupby(by, observed=True)
    return g.agg(n=('mid', 'size'), mean_residual_c=('residual_c', 'mean'), median_abs_residual_c=('abs_residual_c', 'median'), median_cost_c=('cost_c', 'median'),
                 share_exceeding_cost=('exceeds', 'mean')).reset_index()


# Args: event (str); arrays (dict) from be.event_arrays; remaining, fresh (bool arrays minutes x players) from scan_event; elo_of (dict); event_matches (DataFrame); books (dict).
# Returns: (DataFrame, dict): residual rows (event, round, player_id, bid, ask, mid, model) and counts of round starts dropped by cause (DROP_CAUSES) plus remaining players without a fresh quote.
# Modifies: nothing.
# Goal: residual levels at each round start for every remaining player with a fresh two-sided outright quote.
def event_residuals(event, arrays, remaining, fresh, elo_of, event_matches, books):
    grid, bid, ask = arrays['grid'], arrays['bid'], arrays['ask']
    first_ts = arrays['players'].lock_ts.min()
    first_idx = int(np.searchsorted(grid, first_ts))
    ids = arrays['draw_ids']
    slot_ids = [s['player_id'] if not s['bye'] else None for s in arrays['slots']]
    rows, dropped = [], dict.fromkeys(DROP_CAUSES, 0)
    for size, idx in round_starts(remaining.sum(1), first_idx):
        alive = {ids[j] for j in np.flatnonzero(remaining[idx])}
        titles, cause = model_titles(slot_ids, alive, elo_of, event_matches, books, grid[idx], event_matches.best_of.max() == 5)
        if cause:
            dropped[cause] += 1
            continue
        quoted = [j for j in np.flatnonzero(fresh[idx])]
        dropped['no_fresh_quote'] += len(alive) - len(quoted)
        rows += [dict(event=event, round=f'Round of {size}', player_id=ids[j], bid=float(bid[idx, j]) / ONE, ask=float(ask[idx, j]) / ONE,
                mid=float(bid[idx, j] + ask[idx, j]) / 2 / ONE, model=titles[ids[j]])
                 for j in quoted]
    return pd.DataFrame(rows, columns=['event', 'round', 'player_id', 'bid', 'ask', 'mid', 'model']), dropped


# Args: df (DataFrame); digits (int).
# Returns: str, markdown table of df with floats rounded.
# Modifies: nothing.
# Goal: report formatting (floats printed with `digits` decimals, NaN as nan).
def md_table(df, digits=2):
    cell = lambda x: f'{x:.{digits}f}' if isinstance(x, (float, np.floating)) else str(x)
    return '\n'.join(['| ' + ' | '.join(map(str, df.columns)) + ' |', '|' + '---|' * len(df.columns)] + ['| ' + ' | '.join(map(cell, r)) + ' |' for r in df.itertuples(index=False)])


# Args: none (reads the processed Kalshi tables, draws and the strength-fit match table).
# Returns: None.
# Modifies: REPORT.
# Goal: run the scan on every event with elimination times and the residuals on the events with Elo-linked matches; write the report.
def main():
    events = pd.read_csv(be.REPORTS / 'in_scope_events.csv')
    outright = pd.read_csv(kt.OUT / 'kalshi_markets_outright.csv.gz')
    candles = pd.read_csv(kt.OUT / 'kalshi_candles_outright.csv.gz', usecols=['ticker', 'end_ts', 'yes_bid_c', 'yes_ask_c']).sort_values(['ticker', 'end_ts'])
    candles = {tick: g for tick, g in candles.groupby('ticker')}
    match_candles = pd.read_csv(kt.OUT / 'kalshi_candles_match.csv.gz', usecols=['ticker', 'end_ts', 'yes_bid_c', 'yes_ask_c']).sort_values(['ticker', 'end_ts'])
    match_candles = {tick: g for tick, g in match_candles.groupby('ticker')}
    trades = pd.read_csv(kt.OUT / 'kalshi_trades_outright.csv.gz', usecols=['ticker', 'ts', 'price'])
    trades = {tick: (g.ts.to_numpy(), g.price.to_numpy()) for tick, g in trades.groupby('ticker')}
    overrides = yaml.safe_load(Path('config/default.yaml').read_text())['match_overrides']
    match_markets = pd.read_csv(kt.OUT / 'kalshi_markets_match.csv.gz', usecols=['ticker', 'event_ticker', 'tourney_id', 'match_id', 'player_id', 'player_name', 'open_ts', 'close_ts', 'settle_ts',
                                                                                  'settle_value', 'rules_primary'])
    milestones = pd.read_csv(kt.OUT / 'kalshi_milestones.csv.gz', usecols=['event_ticker', 'round', 'start_date']).drop_duplicates('event_ticker')
    match_markets = be.fill_round_from_milestones(match_markets, milestones)
    start_ts = dict(zip(milestones.event_ticker, be.epoch_seconds(milestones.start_date)))
    left_at = be.load_left_at(be.WALKOVER_CSV, overrides)
    kept, _, books = sft.load_matches()
    ticker_player = match_markets.dropna(subset=['player_id']).drop_duplicates('ticker').set_index('ticker').player_id.astype(int)
    elo_of = {}
    for ticker_col, elo_col in (('winner_ticker', 'winner_elo_id'), ('loser_ticker', 'loser_elo_id')):
        elo_of.update({int(p): e for p, e in zip(kept[ticker_col].map(ticker_player), kept[elo_col]) if p == p})
    all_eps, gross_runs, scanned, residuals, dropped = [], dict.fromkeys(NAMES, 0), [], [], {**dict.fromkeys(DROP_CAUSES, 0), 'events_without_elo': 0}
    for row in events.itertuples():
        arrays = be.event_arrays(row.tourney_id, outright, candles, match_markets, overrides, left_at, start_ts)
        if len(arrays['matches']) / max(len(arrays['draw_ids']) - 1, 1) < be.MIN_MATCH_COVERAGE:
            continue                                                         # no elimination times: cannot tell who is still in
        players = arrays['players'].set_index('player_id')
        elim_ts = np.array([players.elim_ts.get(i, np.nan) for i in arrays['draw_ids']], float)
        mm = match_markets[(match_markets.tourney_id == row.tourney_id) & ~match_markets.match_id.isin(overrides.get('cancelled', ()))].dropna(subset=['player_id'])
        mm = mm[mm.player_id.astype(int).isin(arrays['draw_ids'])]
        mm = mm[mm.groupby('match_id').ticker.transform('size') == 2].assign(player_id=lambda d: d.player_id.astype(int))
        settle_ts = outright[outright.tourney_id == row.tourney_id].settle_ts.max()
        eps, runs, remaining, fresh = scan_event(row.event, arrays, np.nan_to_num(elim_ts, nan=np.inf), mm, match_candles, trades, settle_ts)
        all_eps.append(eps)
        scanned.append(row.event)
        gross_runs = {k: gross_runs[k] + runs[k] for k in NAMES}
        print(row.event, len(eps), flush=True)
        event_matches = kept[kept.event == row.event]
        if event_matches.empty:
            dropped['events_without_elo'] += 1
            continue
        res, drop = event_residuals(row.event, arrays, remaining, fresh, elo_of, event_matches, books)
        residuals.append(res)
        dropped = {k: dropped[k] + drop.get(k, 0) for k in dropped}
    eps = pd.concat(all_eps).assign(round=lambda d: d['round'].map(be.round_name))
    summary = scan_summary(eps, gross_runs, scanned)
    per_event = eps.groupby(['event', 'constraint']).peak_net_c.agg(['size', 'max']).reset_index()
    per_event = per_event.assign(cell=lambda d: d['size'].astype(str) + ' (' + d['max'].round(1).astype(str) + ')').pivot(index='event', columns='constraint', values='cell')
    per_event = per_event.reindex(index=scanned, columns=NAMES).fillna('0').reset_index()
    res = add_costs(pd.concat(residuals))
    res = res.assign(round=pd.Categorical(res['round'], sorted(res['round'].unique(), key=lambda r: -int(r.split()[-1])), ordered=True))
    top = eps.sort_values('peak_net_c', ascending=False).head(10)[['constraint', 'event', 'key', 'round', 'start_ts', 'minutes', 'peak_net_c', 'peak_net_rounded_c',
         'n_legs', 'legs_printed', 'days_to_settle']]
    lines = ['# Outright vs match consistency: scan and residual levels', '',
             f'Events scanned: {len(scanned)} of {len(events)} in-scope events (the rest have no elimination times). Quotes: fresh (at most {FRESH_MAX_MIN} min old) two-sided. '
             'Fee: taker 0.07 * p * (1 - p) per leg (coefficient user-supplied, unverified), unrounded; '
             '"positive_rounded" = episodes still positive at the peak minute with the fee rounded up to a cent on '
             f'{FEE_CONTRACTS} contracts. Sizes are cents per contract set. Fill evidence: an outright trade at a Yes price at or above each leg\'s bid during the episode.', '',
             '## Scan: totals', '', md_table(summary, 3), '',
             'Constraints: C2 every remaining = buy No on every remaining player (all must have a fresh quote); C2 subset = buy No on every remaining player with a fresh quote (pays at least k - 1); '
             'C3 = outright bid above the match ask, buy match Yes and outright No; C4 = two players of one match with bids summing above 1, buy No on both; C5 = C2 applied to the top half and the '
             'bottom half of the draw separately (no half-winner market exists, so the executable form is the buy-No side per half).', '',
             '## Scan: episodes per event (largest net in cents)', '', md_table(per_event), '', '## Scan: ten largest episodes', '', md_table(top), '',
             '## Residual levels: outright mid minus model title probability', '',
             f'Model: bracket engine, frozen Elo plus strength fit at lambda = {LAMBDA:g} (per-player prior weight), inputs at the round start; round start = first round '
             'at the first scheduled match start, '
             'later rounds at the first minute with at most that many players left. Matches in play at that minute are left out of the fit inputs. Cost = outright spread + one taker fee at the mid. '
             f'Rows: {len(res)} player-round-starts in {res.event.nunique()} events; round starts dropped: {dropped["missing rating"]} missing Elo rating of a remaining player, '
             f'{dropped["bracket mismatch"]} bracket probabilities not summing to 1; '
             f'remaining players without a fresh quote at those minutes (not used): {dropped["no_fresh_quote"]}; scanned events without Elo-linked matches: {dropped["events_without_elo"]}.', '',
             '### By price bucket (outright mid, dollars)', '', md_table(residual_summary(res, 'price_bucket')), '', '### By round', '', md_table(residual_summary(res, 'round')), '',
             f'All rows: share with |residual| > cost = {res.exceeds.mean():.3f} ({int(res.exceeds.sum())} of {len(res)}).']
    REPORT.write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
