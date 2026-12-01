"""Outright-only data quality checks (spec 6.11 items 1, 4, 5) per event, from the processed Kalshi tables, under the answered rules for tight quotes.
- Sum of prices, hourly from first open to last close, using only tight quotes (bid-ask gap below a limit). Bid side: sum of tight bids <= 1, valid at any time. Ask side: sum of tight asks >= 1,
  valid only when every player still in (n_remaining of the eligibility table) is tight-quoted; otherwise the time point is skipped. Only quotes of players still in count for the ask
  side (a tight quote of an eliminated or non-draw player must not stand in for a missing one). Gap limits 0.01-0.15 give the sensitivity table.
- Candle end_ts strictly increasing within each ticker (item 5). Settled-No markets: last tight quote at or before close has midpoint <= ELIM_MAX_MID; none = unscored (item 4, outright part).
- Quote age = minutes since the quote's candle, same definition as b_eligibility (age 0 = candle in the current minute); fresh = age <= limit. Any age is the main result, fresh the second.
- Writes reports/quality/<tourney_id>_outright.md and summary_outright.csv (main gap 0.10), data_visualization/sum_check/sum_check_by_gap.csv (any age + 5-minute fresh columns) and
  data_visualization/sum_check/sum_check_by_quote_age.csv (gap 0.10, limits 'any' and 1-10 minutes). No interpretation.
Run from the project root after tdm.io.kalshi_tables and tdm.analysis.b_eligibility: PYTHONPATH=src python3 -m tdm.analysis.b_quality
"""
import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from tdm.analysis import b_eligibility as be
from tdm.io import kalshi_tables as kt

REPORTS = Path('reports/quality')
SUM_TABLE = Path('data_visualization/sum_check/sum_check_by_gap.csv')
AGE_TABLE = Path('data_visualization/sum_check/sum_check_by_quote_age.csv')
ANY_AGE = np.inf  # age limit meaning no limit
FRESH_MAIN_MIN = be.FRESH_MAIN_MIN  # second column of the gap table (user decision on old quotes)
AGE_LIMITS = [ANY_AGE, *be.FRESH_LIMITS]  # rows of the quote-age table, reuses b_eligibility's 1-10 minutes
ELIGIBILITY_TABLE = Path('data/processed/eligibility/eligibility_minute.csv.gz')
GRID_S = 3600  # sampling step of the sum check
ONE = 10_000  # $1.00 in centicents (candle prices are centicents)
GAPS_CENTS = range(1, 16)  # gap limits 0.01 ... 0.15 of the sensitivity table (user decision)
MAIN_GAP_CENTS = 10  # main gap limit 0.10 (user decision), used for the per-event reports
ELIM_MAX_MID = 0.02  # a market that settled No must have last tight midpoint <= this (dollars; user decision)


# Args: end_ts (array-like of int) candle end times of one ticker in table order.
# Returns: int, number of steps that are not strictly greater than the previous (duplicates and going backwards).
# Modifies: nothing.
# Goal: item 5, timestamp monotonic with no duplicates.
def count_non_increasing(end_ts):
    return int((np.diff(np.asarray(end_ts)) <= 0).sum())


# Args: end_ts (array of int) sorted candle times; values (array of float) one price per candle; times (array of int) query times.
# Returns: array of float, value of the last candle with end_ts <= t for each t; NaN when none exists yet.
# Modifies: nothing.
# Goal: the price convention of spec 6.9 (last candle at or before t).
def asof(end_ts, values, times):
    if len(end_ts) == 0:
        return np.full(len(times), np.nan)
    idx = np.searchsorted(end_ts, times, side='right') - 1
    return np.where(idx >= 0, values[np.maximum(idx, 0)], np.nan)


# Args: markets (DataFrame) one event's rows (ticker, open_ts, close_ts); candles (dict[str, DataFrame]) per ticker with end_ts, yes_bid_c, yes_ask_c (centicents, sorted by end_ts); grid
# (array of int).
# Returns: tuple (bid, ask, age): float arrays (grid x markets) of the last bid / ask at or before each time while the market is live (open_ts <= t < close_ts); NaN when not live, no candle yet
# or a null side; age is minutes since that candle (b_eligibility's definition: difference of whole-minute indices), NaN where bid is NaN because not live / no candle.
# Modifies: nothing.
# Goal: the quotes behind item 1, one column per market in table order.
def quote_grid(markets, candles, grid):
    bid = np.full((len(grid), len(markets)), np.nan)
    ask, age = bid.copy(), bid.copy()
    for col, m in enumerate(markets.itertuples()):
        c = candles.get(m.ticker)
        if c is None or c.empty:
            continue
        live = (grid >= m.open_ts) & (grid < m.close_ts)
        bid[:, col] = np.where(live, asof(c.end_ts.to_numpy(), c.yes_bid_c.to_numpy(float), grid), np.nan)
        ask[:, col] = np.where(live, asof(c.end_ts.to_numpy(), c.yes_ask_c.to_numpy(float), grid), np.nan)
        last_end = asof(c.end_ts.to_numpy(), c.end_ts.to_numpy(float), grid)
        age[:, col] = np.where(live, grid // 60 - last_end // 60, np.nan)
    return bid, ask, age


# Args: bid, ask (arrays grid x markets) from quote_grid; gap_cents (int) limit in cents (quote tight when ask - bid < gap_cents / 100); n_remaining (array of float) players still in per
# time, NaN = unknown; still_in (bool array grid x markets | None) market's player still in at that time, None = all; age (array grid x markets | None) quote age in minutes and max_age
# (float) freshness limit: a quote also needs age <= max_age to count (None = any age).
# Returns: dict of arrays per time: n_tight, sum_mid (dollars), bid_fail (sum of tight bids > $1), ask_checked (at least 1 tight quote and tight quotes >= n_remaining), ask_fail (checked
# and sum of tight asks < $1),
#          and tight_market (bool per market: tight at least once).
# Modifies: nothing.
# Goal: item 1 with tight (and, if asked, fresh) quotes only.
#       The ask side is skipped (ask_checked False) unless every remaining player is tight-quoted (counting only players still in); a NaN n_remaining skips it too.
def sum_check(bid, ask, gap_cents, n_remaining, still_in=None, age=None, max_age=ANY_AGE):
    tight = (ask - bid) < gap_cents * 100  # NaN compares False: an unquoted or null side is never tight
    if age is not None:
        tight = tight & (age <= max_age)  # stale quotes count as not tight (NaN age -> False)
    n_tight = tight.sum(1)
    sum_bid = np.where(tight, bid, 0).sum(1)
    sum_ask = np.where(tight, ask, 0).sum(1)
    ask_tight = tight if still_in is None else tight & still_in
    n_ask = ask_tight.sum(1)
    checked = (n_ask >= 1) & (n_ask >= n_remaining)  # NaN n_remaining -> False
    sum_ask_in = np.where(ask_tight, ask, 0).sum(1)
    return {'n_tight': n_tight, 'sum_mid': (sum_bid + sum_ask) / 2 / ONE, 'bid_fail': sum_bid > ONE, 'ask_checked': checked, 'ask_fail': checked & (sum_ask_in < ONE), 'tight_market': tight.any(0)}


# Args: markets (DataFrame) one event's rows (ticker, result, close_ts); candles as in quote_grid.
# Returns: tuple (list[str] failing tickers, int markets checked, int markets unscored); a market is unscored when it has no tight quote (gap below MAIN_GAP_CENTS) at or before close_ts.
# Modifies: nothing.
# Goal: item 4 restricted to what outrights alone give: players whose market settled No sit near zero at their last tight quote before close.
def eliminated_near_zero(markets, candles):
    failing, checked, unscored = [], 0, 0
    for m in markets[markets.result == 'no'].itertuples():
        c = candles.get(m.ticker)
        if c is None or c.empty:
            unscored += 1
            continue
        tight = c[((c.yes_ask_c - c.yes_bid_c) < MAIN_GAP_CENTS * 100) & (c.end_ts <= m.close_ts)]
        if tight.empty:
            unscored += 1
            continue
        checked += 1
        last = tight.iloc[-1]
        if (last.yes_bid_c + last.yes_ask_c) / 2 / ONE > ELIM_MAX_MID:
            failing.append(m.ticker)
    return failing, checked, unscored


# Args: markets (DataFrame) one event's rows; candles as in quote_grid; raw_end_ts (dict[str, array]) end_ts per ticker in table order; remaining_at (callable | None) grid -> (n_remaining
# array, bool array grid x markets of players still in).
# Returns: dict: n_markets, n_grid, by_gap (dict (gap_cents, age limit) -> sum_check result: every gap with any age and with FRESH_MAIN_MIN; MAIN_GAP_CENTS with every limit of AGE_LIMITS),
#          bad_order_tickers, pass_order, elim_checked, elim_unscored, elim_failing, pass_elim.
# Modifies: nothing.
# Goal: run the three checks on one event, the sum check at every gap limit.
def check_event(markets, candles, raw_end_ts, remaining_at=None):
    grid = np.arange(int(markets.open_ts.min()) // GRID_S * GRID_S, int(markets.close_ts.max()) + 1, GRID_S)
    n_remaining, still_in = (np.full(len(grid), np.nan), None) if remaining_at is None else remaining_at(grid)
    bid, ask, age = quote_grid(markets, candles, grid)
    bad_order = [t for t, e in raw_end_ts.items() if count_non_increasing(e) > 0]
    elim_failing, elim_checked, elim_unscored = eliminated_near_zero(markets, candles)
    keys = {(g, limit) for g in GAPS_CENTS for limit in (ANY_AGE, FRESH_MAIN_MIN)} | {(MAIN_GAP_CENTS, limit) for limit in AGE_LIMITS}
    return {'n_markets': len(markets), 'n_grid': len(grid), 'by_gap': {key: sum_check(bid, ask, key[0], n_remaining, still_in, age, key[1]) for key in keys},
            'bad_order_tickers': bad_order, 'pass_order': not bad_order,
            'elim_checked': elim_checked, 'elim_unscored': elim_unscored, 'elim_failing': elim_failing, 'pass_elim': not elim_failing}


# Args: r (dict) result of check_event; gap_cents (int) gap limit; max_age (float) age limit in minutes.
# Returns: dict: n_tight_points, share_ask_skipped, bid_fail_points, ask_fail_points, sum_mid_median (NaN without tight points), pass_sum (no failing point on either side).
# Modifies: nothing.
# Goal: one event's sum-check summary at one gap limit.
def sum_summary(r, gap_cents, max_age=ANY_AGE):
    s = r['by_gap'][(gap_cents, max_age)]
    has_tight = s['n_tight'] >= 1
    return {'n_tight_points': int(has_tight.sum()), 'share_ask_skipped': float((~s['ask_checked']).mean()),
            'bid_fail_points': int(s['bid_fail'].sum()), 'ask_fail_points': int(s['ask_fail'].sum()),
            'sum_mid_median': float(np.median(s['sum_mid'][has_tight])) if has_tight.any() else float('nan'), 'pass_sum': not (s['bid_fail'].any() or s['ask_fail'].any())}


# Args: results (dict[str, dict]) check_event result per tourney_id; gap_cents (int); max_age (float) age limit in minutes.
# Returns: dict: time_points (points with at least 1 tight, fresh quote, events pooled), share_skipped (share of all points whose ask side was skipped), sum_mid_median / p10 / p90 (over those
#          points), share_failing_bid_side, share_checked_failing_ask_side (NaN without checked points), events_passing, and events / markets with a tight quote.
# Modifies: nothing.
# Goal: one pooled row of the sum check at one gap limit and one age limit.
def pooled_row(results, gap_cents, max_age):
    parts = [(r['by_gap'][(gap_cents, max_age)], sum_summary(r, gap_cents, max_age)) for r in results.values()]
    tight_pts = np.concatenate([s['n_tight'] >= 1 for s, _ in parts])
    mids = np.concatenate([s['sum_mid'][s['n_tight'] >= 1] for s, _ in parts])
    checked = np.concatenate([s['ask_checked'] for s, _ in parts])
    ask_fail = np.concatenate([s['ask_fail'] for s, _ in parts])
    quantile = lambda q: float(np.percentile(mids, q)) if len(mids) else float('nan')
    return {'events_with_tight_quote': sum(summary['n_tight_points'] > 0 for _, summary in parts), 'markets_with_tight_quote': int(sum(s['tight_market'].sum() for s, _ in parts)),
            'time_points_with_tight_quote': int(tight_pts.sum()), 'share_time_points_skipped': float((~checked).mean()),
            'sum_mid_median': quantile(50), 'sum_mid_p10': quantile(10), 'sum_mid_p90': quantile(90),
            'share_failing_bid_side': float(np.concatenate([s['bid_fail'] for s, _ in parts]).mean()),
            'share_checked_failing_ask_side': float(ask_fail.sum() / checked.sum()) if checked.any() else float('nan'),
            'events_passing': sum(summary['pass_sum'] for _, summary in parts)}


# Args: results (dict[str, dict]) check_event result per tourney_id.
# Returns: DataFrame, one row per gap limit 0.01-0.15 with the pooled_row columns for any age, then the same columns suffixed _fresh<FRESH_MAIN_MIN> (quote age <= that many minutes).
# Modifies: nothing.
# Goal: the sensitivity table of the sum check against the gap limit, any age next to fresh.
def gap_table(results):
    rows = []
    for g in GAPS_CENTS:
        fresh = {f'{k}_fresh{FRESH_MAIN_MIN}': v for k, v in pooled_row(results, g, FRESH_MAIN_MIN).items()}
        rows.append({'gap': g / 100, **pooled_row(results, g, ANY_AGE), **fresh})
    return pd.DataFrame(rows)


# Args: results (dict[str, dict]) check_event result per tourney_id.
# Returns: DataFrame, one row per age limit ('any' then 1-10 minutes) at the main gap limit with the pooled_row columns.
# Modifies: nothing.
# Goal: the sensitivity table of the sum check against quote age.
def age_table(results):
    rows = [{'max_quote_age_min': 'any' if limit == ANY_AGE else int(limit), **pooled_row(results, MAIN_GAP_CENTS, limit)} for limit in AGE_LIMITS]
    return pd.DataFrame(rows)


# Args: ok (bool).
# Returns: str, 'PASS' or 'FAIL'.
# Modifies: nothing.
# Goal: label for the report.
def flag(ok):
    return 'PASS' if ok else 'FAIL'


# Args: tourney_id (str); r (dict) result of check_event; path (Path) output file.
# Returns: None.
# Modifies: writes path (markdown).
# Goal: the per-event report (main gap limit) with pass/fail per check and the failures listed.
def write_report(tourney_id, r, path):
    order_fail = f"; failing: {', '.join(r['bad_order_tickers'])}" if r['bad_order_tickers'] else ''
    elim_fail = f"; failing: {', '.join(r['elim_failing'])}" if r['elim_failing'] else ''
    s = sum_summary(r, MAIN_GAP_CENTS)
    lines = [f'# {tourney_id}: outright quality checks', '',
             f"- Markets: {r['n_markets']}; hourly grid points: {r['n_grid']}",
             f"- Sum of tight quotes (gap < {MAIN_GAP_CENTS / 100:.2f}): points with a tight quote {s['n_tight_points']}; median sum of midpoints {s['sum_mid_median']:.3f}; "
             f"bid side (sum of bids <= 1) failing points {s['bid_fail_points']}; ask side (sum of asks >= 1) failing points {s['ask_fail_points']}, "
             f"share of points skipped {s['share_ask_skipped']:.3f}: {flag(s['pass_sum'])}",
             f"- Candle times strictly increasing: {flag(r['pass_order'])}{order_fail}",
             f"- Settled-No markets with last tight midpoint <= {ELIM_MAX_MID} at close ({r['elim_checked']} checked, {r['elim_unscored']} unscored): {flag(r['pass_elim'])}{elim_fail}"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('\n'.join(lines) + '\n')


# Args: ev (DataFrame) one event's outright markets (player_id); tourney_id (str); match_markets (DataFrame) all match markets; n_remaining (Series) eligibility-table n_remaining indexed by t;
#       overrides (dict) config match_overrides (cancelled, left_at_close), the same as the eligibility step uses.
# Returns: callable grid -> (n_remaining array, bool array grid x markets of players still in); a market whose player is not in the main draw is never still in.
# Modifies: nothing.
# Goal: who is still in at each time (same elimination times as the eligibility step) for the ask-side skip rule.
def remaining_at_factory(ev, tourney_id, match_markets, n_remaining, overrides):
    draw = json.loads((Path('data/processed/draws') / f'{tourney_id}.json').read_text())['slots']
    draw_ids = {s['player_id'] for s in draw if not s['bye'] and s['player_id'] is not None}
    _, players = be.match_facts(match_markets[match_markets.tourney_id == tourney_id], draw_ids, overrides['cancelled'], overrides['left_at_close'])
    elim = players.set_index('player_id').elim_ts
    pid = pd.to_numeric(ev.player_id, errors='coerce')
    elim_ts = np.array([-np.inf if p != p or int(p) not in draw_ids else elim.get(int(p), np.inf) for p in pid], float)
    elim_ts = np.where(np.isnan(elim_ts), np.inf, elim_ts)  # never lost -> still in until the end
    return lambda grid: (n_remaining.reindex(grid).to_numpy(float), grid[:, None] < elim_ts[None, :])


# Args: out_dir (Path) processed tables folder.
# Returns: dict[str, dict], check_event result per tourney_id.
# Modifies: writes reports/quality/<tourney_id>_outright.md, summary_outright.csv, data_visualization/sum_check/sum_check_by_gap.csv and sum_check_by_quote_age.csv.
# Goal: run the outright quality checks on every outright event.
def run(out_dir=kt.OUT):
    markets = pd.DataFrame(kt.read_table('kalshi_markets', out_dir))
    markets = markets[markets.market_type == 'outright'].astype({'open_ts': int, 'close_ts': int, 'settle_ts': int})
    markets['close_ts'] = markets[['close_ts', 'settle_ts']].min(axis=1)  # live window ends at settlement when that is earlier (2025 events settle each player when eliminated)
    candles = pd.read_csv(out_dir / 'kalshi_candles_outright.csv.gz', usecols=['ticker', 'end_ts', 'yes_bid_c', 'yes_ask_c'])
    by_ticker = {t: g for t, g in candles.groupby('ticker', sort=False)}
    raw_end_ts = {t: g.end_ts.to_numpy() for t, g in by_ticker.items()}
    sorted_candles = {t: g.sort_values('end_ts') for t, g in by_ticker.items()}
    event_of = pd.read_csv('reports/in_scope_events.csv').set_index('tourney_id').event
    remaining = pd.read_csv(ELIGIBILITY_TABLE, usecols=['event', 'status', 't', 'n_remaining'], dtype={'status': str})
    remaining = remaining[remaining.status == 'ok'].drop_duplicates(['event', 't']).set_index(['event', 't']).n_remaining  # only events with elimination times know who is still in
    match_markets = pd.read_csv(out_dir / 'kalshi_markets_match.csv.gz', usecols=['ticker', 'tourney_id', 'match_id', 'player_id', 'player_name', 'close_ts', 'settle_ts', 'settle_value',
                                                                       'rules_primary'])
    overrides = yaml.safe_load(Path('config/default.yaml').read_text())['match_overrides']
    results = {}
    for tourney_id, ev in markets.groupby('tourney_id'):
        tickers = [t for t in ev.ticker if t in by_ticker]
        event = event_of.get(tourney_id)
        known = event in remaining.index.get_level_values(0)  # only events with elimination times know who is still in
        remaining_at = remaining_at_factory(ev, tourney_id, match_markets, remaining.loc[event], overrides) if known else None
        results[tourney_id] = check_event(ev, {t: sorted_candles[t] for t in tickers}, {t: raw_end_ts[t] for t in tickers}, remaining_at)
        write_report(tourney_id, results[tourney_id], REPORTS / f'{tourney_id}_outright.md')
    with open(REPORTS / 'summary_outright.csv', 'w', newline='') as f:
        writer = csv.writer(f)
        columns = ['n_tight_points', 'share_ask_skipped', 'bid_fail_points', 'ask_fail_points', 'sum_mid_median', 'pass_sum']
        writer.writerow(['tourney_id', 'n_markets'] + columns + ['pass_order', 'elim_checked', 'elim_unscored', 'pass_elim'])
        for tourney_id, r in results.items():
            s = sum_summary(r, MAIN_GAP_CENTS)
            writer.writerow([tourney_id, r['n_markets']] + [s[c] for c in columns] + [r['pass_order'], r['elim_checked'], r['elim_unscored'], r['pass_elim']])
    SUM_TABLE.parent.mkdir(parents=True, exist_ok=True)
    gap_table(results).to_csv(SUM_TABLE, index=False)
    age_table(results).to_csv(AGE_TABLE, index=False)
    return results


if __name__ == '__main__':
    run()
