"""Match data quality items 2 and 3 (spec 6.11) on the processed match tables. Distributions are reported; no pass/fail thresholds.
- Item 2, match overround: for each match with two markets, the sum of the two players' mids (bid+ask)/2 on a 1-minute grid, as-of the last candle (spec 6.9).
- Item 3, coverage: per in-scope event, draw matches with a market, split by result (decided = yes/no, void = scalar), against the draw's possible matches.
- Writes reports/quality/match_overround.csv (per match), match_overround.md (pooled quantiles per tour), match_coverage.csv (per event).
Run from the project root after tdm.io.kalshi_tables match: PYTHONPATH=src python3 -m tdm.analysis.b_match_quality
"""
from pathlib import Path

import numpy as np
import pandas as pd

from tdm.io import kalshi_tables as kt

REPORTS = 'reports/quality/'
QUANTILES = [0.001, 0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99, 0.999]


# Args: bid_ask (DataFrame) candles of one ticker: end_ts, yes_bid_c, yes_ask_c (centicents); grid (array of int) minute-end times.
# Returns: array of float, mid in dollars as of each grid time (last candle at or before it); NaN before the first candle or when that candle lacks a bid or ask.
# Modifies: nothing.
# Goal: the quote of one player at each minute.
def mid_on_grid(bid_ask, grid):
    mid = ((bid_ask.yes_bid_c + bid_ask.yes_ask_c) / 2 / 10_000).to_numpy()
    ends = bid_ask.end_ts.to_numpy()
    idx = np.searchsorted(ends, grid, side='right') - 1
    return np.where(idx >= 0, mid[np.maximum(idx, 0)], np.nan)


# Args: first, second (DataFrame) candles of the two players (sorted by end_ts, unique); close_ts (int) earlier of the two market close times, unix seconds.
# Returns: array of float, mid(first) + mid(second) for each minute from when both have a candle to close_ts; empty if never both quoted; NaN minutes dropped.
# Modifies: nothing.
# Goal: the overround path of one match.
def overround_path(first, second, close_ts):
    if first.empty or second.empty:
        return np.array([])
    start = max(first.end_ts.iloc[0], second.end_ts.iloc[0])
    grid = np.arange(start // 60 * 60, close_ts + 1, 60)
    total = mid_on_grid(first, grid) + mid_on_grid(second, grid)
    return total[~np.isnan(total)]


# Args: markets (DataFrame) kalshi_markets rows of type match (ticker, match_id, close_ts); candles (DataFrame) kalshi_candles match (ticker, end_ts, yes_bid_c, yes_ask_c).
# Returns: tuple (DataFrame per match: match_id, tourney_id, n_minutes, sum_min, sum_median, sum_max; list[str] match_ids that do not have exactly two markets).
# Modifies: nothing.
# Goal: item 2 for every match; matches without two markets or without a quoted minute are listed or get n_minutes 0.
def match_overround(markets, candles):
    by_ticker = {t: g.sort_values('end_ts').drop_duplicates('end_ts') for t, g in candles.groupby('ticker', sort=False)}
    empty = candles.iloc[:0]
    rows, not_two = [], []
    for match_id, m in markets.groupby('match_id'):
        if len(m) != 2:
            not_two.append(match_id)
            continue
        a, b = m.itertuples()
        path = overround_path(by_ticker.get(a.ticker, empty), by_ticker.get(b.ticker, empty), min(a.close_ts, b.close_ts))
        rows.append({'match_id': match_id, 'tourney_id': a.tourney_id, 'n_minutes': len(path), 'sum_min': path.min() if len(path) else np.nan,
                     'sum_median': np.median(path) if len(path) else np.nan, 'sum_max': path.max() if len(path) else np.nan})
    return pd.DataFrame(rows), not_two


# Args: markets (DataFrame) kalshi_markets rows of type match (match_id, tourney_id, result); events (DataFrame) reports/b5_event_coverage.csv; in_scope (DataFrame) reports/in_scope_events.csv.
# Returns: DataFrame per in-scope event: possible draw matches, matches with a market split into decided (both results yes/no) and void (any result scalar), and shares of possible.
# Modifies: nothing.
# Goal: item 3; void matches are shown beside, not inside, the decided count. share_decided = decided / possible; share_all = (decided + void) / possible.
def draw_coverage(markets, events, in_scope):
    per_match = markets.groupby(['tourney_id', 'match_id']).result.agg(lambda r: 'void' if (r == 'scalar').any() else 'decided').reset_index()
    counts = per_match.groupby(['tourney_id', 'result']).size().unstack(fill_value=0).reindex(columns=['decided', 'void'], fill_value=0)
    out = in_scope.merge(events[['event', 'max_draw_matches']], on='event').set_index('tourney_id')[['event', 'tour', 'level', 'year', 'max_draw_matches']]
    out = out.join(counts).fillna({'decided': 0, 'void': 0}).astype({'decided': int, 'void': int})
    out['share_decided'] = (out.decided / out.max_draw_matches).round(3)
    out['share_all'] = ((out.decided + out.void) / out.max_draw_matches).round(3)
    return out.reset_index().rename(columns={'decided': 'matches_decided', 'void': 'matches_void'})


# Args: per_match (DataFrame) from match_overround; tour_of (dict[str, str]) tourney_id -> tour.
# Returns: str, markdown of quantiles of per-match sum_min, sum_median, sum_max by tour.
# Modifies: nothing.
# Goal: the reported distribution of item 2.
def overround_text(per_match, tour_of):
    per_match = per_match.assign(tour=per_match.tourney_id.map(tour_of))
    lines = ['# Match overround (sum of the two players\' mids), distribution over matches', '']
    for tour, g in per_match.groupby('tour'):
        g = g[g.n_minutes > 0]
        lines += [f'## {tour}: {len(g)} matches with at least one minute quoted on both players; total minutes {int(g.n_minutes.sum())}', '',
                  '| quantile | ' + ' | '.join(f'{q:g}' for q in QUANTILES) + ' |', '|---|' + '---|' * len(QUANTILES)]
        for col in ('sum_min', 'sum_median', 'sum_max'):
            lines.append(f'| {col} | ' + ' | '.join(f'{v:.3f}' for v in g[col].quantile(QUANTILES)) + ' |')
        lines.append('')
    return '\n'.join(lines)


# Args: out_dir (Path) processed tables folder.
# Returns: tuple (per-match overround DataFrame, coverage DataFrame).
# Modifies: writes the three files named at the top (reports/quality/).
# Goal: run match quality items 2 and 3.
def run(out_dir=kt.OUT):
    markets = pd.DataFrame(kt.read_table('kalshi_markets', out_dir))
    markets = markets[markets.market_type == 'match'].astype({'close_ts': int})
    candles = pd.read_csv(out_dir / 'kalshi_candles_match.csv.gz', usecols=['ticker', 'end_ts', 'yes_bid_c', 'yes_ask_c'])
    per_match, not_two = match_overround(markets, candles)
    in_scope = pd.read_csv('reports/in_scope_events.csv')
    coverage = draw_coverage(markets, pd.read_csv('reports/b5_event_coverage.csv'), in_scope)
    per_match.to_csv(REPORTS + 'match_overround.csv', index=False)
    coverage.to_csv(REPORTS + 'match_coverage.csv', index=False)
    text = overround_text(per_match, dict(zip(in_scope.tourney_id, in_scope.tour)))
    text += f'\nMatches without exactly two markets (not summed): {len(not_two)}. Matches with no minute quoted on both: {int((per_match.n_minutes == 0).sum())}.\n'
    Path(REPORTS + 'match_overround.md').write_text(text)
    return per_match, coverage


if __name__ == '__main__':
    run()
