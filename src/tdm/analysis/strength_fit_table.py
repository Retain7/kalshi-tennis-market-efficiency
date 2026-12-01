"""Fit-time table for the strength fit (NOTES.md "Quant researcher (2026-12-01)", plan step 4). No fit and no error number is computed here.
- Targets: every match from the second round on whose players are linked to Elo, in events with Elo results; fit time t = listing time of the match (earliest open_ts of its two markets).
- Inputs at t, same event only: started matches (detected start + 10 min < t) at the frozen pre-start price; listed unstarted matches at the latest fresh two-sided mid at t. Nothing at or after t.
- Priors: each player's frozen-Elo rating and career match count n from the player's latest match listed at or before t (its Elo row uses only earlier rounds of the event, so no result after t).
- Writes data/processed/strength_fit_table.csv (long: roles target / input / player) and reports/strength_fit_manifest.md with drops by cause.
Run: PYTHONPATH=src python3 -m tdm.analysis.strength_fit_table
"""
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from tdm.analysis import calibration as cal
from tdm.analysis import elo_match_table as mt
from tdm.entities import elo
from tdm.io import elo_results as er
from tdm.model.strength import clipped_logit, spread_weight

mf = cal.mf
OUT_TABLE, OUT_MANIFEST = Path('data/processed/strength_fit_table.csv'), Path('reports/strength_fit_manifest.md')
TARGET_WINDOW_MIN = 6 * 60       # the target is the first fresh two-sided mid within this many minutes of listing
START_BUFFER_MIN = 10            # a match counts as started this long after its detected start
TARGET_CAUSES = ['no fresh two-sided mid within 6 hours of listing']
INPUT_CAUSES = ['no usable pre-start reference (no detected start or no fresh price)', 'in play at t (started less than 10 min before t)', 'listed unstarted but no fresh two-sided mid at t']
COLUMNS = ['target_id', 'event', 'tour', 'role', 'a', 'b', 'y', 'weight', 'bo5', 'rating', 'n', 'y_ref', 'p_elo']


# Args: results (DataFrame) Elo results table (date, tour, tourney_id, round_order, winner_id, loser_id, draw_size, walkover);
#       params (dict) config 'elo' section (lag_days, long_event_lag_days, long_event_draw_size).
# Returns: DataFrame, results minus walkovers (as run_elo does) plus n_winner, n_loser: matches each player had counted before this row.
# Modifies: nothing.
# Goal: the Elo career count n_i without touching the frozen Elo: a row counts for a later batch (date, round, event) if it is from the same event, or from another event whose results are visible
#       (start + lag <= the batch date), the visibility rule of elo.run_elo. Rows of the same batch do not count.
def career_counts(results, params):
    df = results[~results['walkover'].fillna(False).astype(bool)].copy()
    df['n_winner'], df['n_loser'] = 0, 0
    for _, tour_df in df.groupby('tour'):
        big = tour_df.groupby('tourney_id')['draw_size'].max() >= params['long_event_draw_size']
        lag = big.map({True: params['long_event_lag_days'], False: params['lag_days']})
        visible = tour_df.groupby('tourney_id')['date'].min() + pd.to_timedelta(lag, unit='D')
        tour_df = tour_df.assign(batch=tour_df.groupby(['date', 'round_order', 'tourney_id']).ngroup(), visible=tour_df['tourney_id'].map(visible))
        long = pd.concat([tour_df.assign(player=tour_df.winner_id, col='n_winner'), tour_df.assign(player=tour_df.loser_id, col='n_loser')])
        for _, rows in long.groupby('player'):
            batch, event, vis, date = (rows[c].to_numpy() for c in ('batch', 'tourney_id', 'visible', 'date'))
            counted = (batch[None, :] < batch[:, None]) & ((event[None, :] == event[:, None]) | (vis[None, :] <= date[:, None]))
            for col in ('n_winner', 'n_loser'):
                mine = (rows.col == col).to_numpy()
                df.loc[rows.index[mine], col] = counted.sum(axis=1)[mine]
    return df


# Args: books (dict) match books; winner_ticker, loser_ticker (str); t (float) seconds; close (float) market close seconds.
# Returns: (float, float): the winner's fresh two-sided price at t (cal.winner_price rule) and the mean spread (dollars) of the sides used; (NaN, NaN) if no side is fresh and two-sided.
# Modifies: nothing.
# Goal: the market price and liquidity read for one match at one time, using only quotes at or before t.
def fresh_price_spread(books, winner_ticker, loser_ticker, t, close):
    price = cal.winner_price(books, winner_ticker, loser_ticker, t, close, True, cal.FRESH_MAX_AGE_MIN)
    spreads = [s for s in (mf.quote(books.get(k), t, close)[1:] for k in (winner_ticker, loser_ticker)) if s[0] == s[0] and s[1] <= cal.FRESH_MAX_AGE_MIN]
    return price, (float(np.mean([s[0] for s in spreads])) if spreads else np.nan)


# Args: match (row with winner_ticker, loser_ticker, close_ts); books (dict); listing_ts (float) seconds.
# Returns: (float, float): price of the winner and mean spread at the first minute from listing (at most TARGET_WINDOW_MIN later) with a fresh two-sided quote; (NaN, NaN) if none.
# Modifies: nothing.
# Goal: the target: the market's first price on the match after it is listed.
def first_fresh_price(match, books, listing_ts):
    for minute in range(TARGET_WINDOW_MIN + 1):
        price, spread = fresh_price_spread(books, match.winner_ticker, match.loser_ticker, listing_ts + 60 * minute, match.close_ts)
        if price == price:
            return price, spread
    return np.nan, np.nan


# Args: target (row) one match: match_id, event, tour, winner_elo_id, loser_elo_id, rating_w, rating_l, n_w, n_l, best_of, listing_ts, p_elo_winner, target_price, price_winner (reference, may be NaN);
#       event_matches (DataFrame) all Elo-linked matches of the event with listing_ts, reference_ts (NaN if none), price_winner, ref_spread, tickers, ids, ratings, n, best_of, close_ts; books (dict).
# Returns: (DataFrame, dict): the long rows of this target (columns COLUMNS) and counts of input matches left out by cause (INPUT_CAUSES).
# Modifies: nothing.
# Goal: assemble the fit inputs known at t = the target's listing time; matches listed after t, and the target itself, are never read.
def build_group(target, event_matches, books):
    t, rows, left_out = target.listing_ts, [], dict.fromkeys(INPUT_CAUSES, 0)
    listed = event_matches[event_matches.listing_ts <= t]
    for o in listed[listed.match_id != target.match_id].itertuples():
        start = o.reference_ts + 60 * mt.BEFORE_MIN                        # detected start (reference = start - 15 min)
        if start != start:
            left_out[INPUT_CAUSES[0]] += 1
            continue
        if start + 60 * START_BUFFER_MIN < t:
            price, spread = o.price_winner, o.ref_spread                   # started: the frozen pre-start price
        elif start >= t:
            price, spread = fresh_price_spread(books, o.winner_ticker, o.loser_ticker, t, o.close_ts)
        else:
            left_out[INPUT_CAUSES[1]] += 1
            continue
        if price != price or spread != spread:
            left_out[INPUT_CAUSES[2]] += 1
            continue
        rows.append(dict(role='input', a=o.winner_elo_id, b=o.loser_elo_id, y=float(clipped_logit(price)), weight=float(spread_weight(spread)), bo5=int(o.best_of == 5)))
    latest = {}                                                            # player -> (rating, n) from the latest match listed at or before t; the target (listed at t) goes last
    for m in [*listed[listed.match_id != target.match_id].sort_values(['listing_ts', 'close_ts']).itertuples(), target]:
        latest[m.winner_elo_id], latest[m.loser_elo_id] = (m.rating_w, m.n_w), (m.rating_l, m.n_l)
    wanted = {r['a'] for r in rows} | {r['b'] for r in rows} | {target.winner_elo_id, target.loser_elo_id}
    rows += [dict(role='player', a=p, rating=latest[p][0], n=latest[p][1]) for p in sorted(wanted)]
    ref = float(clipped_logit(target.price_winner)) if target.price_winner == target.price_winner else np.nan
    rows.append(dict(role='target', a=target.winner_elo_id, b=target.loser_elo_id, y=float(clipped_logit(target.target_price)), bo5=int(target.best_of == 5), y_ref=ref, p_elo=target.p_elo_winner))
    return pd.DataFrame(rows).assign(target_id=target.match_id, event=target.event, tour=target.tour).reindex(columns=COLUMNS), left_out


# Args: none.
# Returns: (DataFrame, dict, dict): Elo-linked matches of the in-scope events (calibration set) with ratings, n, best_of, listing_ts, and reference price columns (NaN where there is none);
#          drops by cause (the match-table causes up to and including the Elo lookup); last result date per tour is inside the drop labels' source (elo_match_table).
# Modifies: nothing (reads the saved data).
# Goal: the same match set, linking and Elo lookup as the Elo vs price table (frozen settings), plus the extra Elo columns the fit needs.
def load_matches():
    inputs = mf.load_elimination_inputs()
    ms = pd.read_csv('data/processed/kalshi/kalshi_milestones.csv.gz', usecols=['event_ticker', 'start_date']).dropna().drop_duplicates('event_ticker')
    starts = (pd.to_datetime(ms.start_date, utc=True) - pd.Timestamp('1970', tz='UTC')).dt.total_seconds().set_axis(ms.event_ticker)
    tml = pd.read_csv('data/clean/tml_matches.csv', usecols=['tourney_date', 'winner_name', 'loser_name', 'score', 'minutes'], dtype=str)
    matches, drops, _ = cal.build_matches(inputs, starts, tml, set())
    drops = dict(drops)
    results = pd.read_csv(mt.RESULTS, parse_dates=['date'], low_memory=False)
    params = yaml.safe_load(mt.CONFIG.read_text())['elo']                  # frozen values, read only
    preds, _ = elo.run_elo(results, params, elo.make_rank_map(params['rank_slope'], params['rank_anchor'], params['start_rating']))
    counts = career_counts(results, params)
    preds = preds.merge(counts[mt.KEY + ['n_winner', 'n_loser']].drop_duplicates(mt.KEY, keep=False), on=mt.KEY, how='left')
    preds, _ = mt.predictions_with_flags(preds, results)
    last_date = results.groupby('tour').date.max().to_dict()
    ticker_player = inputs[3].drop_duplicates('ticker').set_index('ticker').player_id.to_dict()
    matches, drops[mt.CAUSES[0]] = mt.drop_events_after_results(matches, last_date)
    linked = mt.link_players(matches, ticker_player, er.build(2015)[1]['id_map'], set(results.winner_id) | set(results.loser_id))
    ok = linked.winner_elo_id.notna() & linked.loser_elo_id.notna()
    drops[mt.CAUSES[1]] = int((~ok).sum())
    kept, elo_drops = mt.attach_elo(linked[ok], preds)
    drops.update(elo_drops)
    for column, name in [('rating_winner', 'rating_w'), ('rating_loser', 'rating_l'), ('n_winner', 'n_w'), ('n_loser', 'n_l'), ('best_of', 'best_of')]:
        # attach_elo returns the p_winner column, so each extra Elo column is passed in its place
        extra, _ = mt.attach_elo(linked[ok], preds.assign(p_winner=preds[column]))
        kept[name] = kept.match_id.map(extra.set_index('match_id').p_elo_winner)
    opens = pd.read_csv('data/processed/kalshi/kalshi_markets_match.csv.gz', usecols=['match_id', 'open_ts']).groupby('match_id').open_ts.min()
    kept = kept.assign(listing_ts=kept.match_id.map(opens))
    with_ref, _ = mt.add_reference(kept, inputs[1])
    ref_spread = [fresh_price_spread(inputs[1], m.winner_ticker, m.loser_ticker, m.reference_ts, m.close_ts)[1] for m in with_ref.itertuples()]
    kept = kept.merge(with_ref[['match_id', 'reference_ts', 'price_winner']].assign(ref_spread=ref_spread), on='match_id', how='left')
    return kept, drops, inputs[1]


# Args: none.
# Returns: None.
# Modifies: OUT_TABLE, OUT_MANIFEST.
# Goal: build the fit-time table once and write the drop counts.
def main():
    kept, drops, books = load_matches()
    targets, n_first = kept[kept['round'] != cal.ROUNDS[0]], int((kept['round'] == cal.ROUNDS[0]).sum())
    found = [first_fresh_price(m, books, m.listing_ts) for m in targets.itertuples()]
    targets = targets.assign(target_price=[f[0] for f in found])
    drops[TARGET_CAUSES[0]] = int(targets.target_price.isna().sum())
    targets = targets.dropna(subset=['target_price'])
    groups, left_out = [], dict.fromkeys(INPUT_CAUSES, 0)
    for event, event_targets in targets.groupby('event'):
        event_matches = kept[kept.event == event]
        for m in event_targets.itertuples():
            group, out = build_group(m, event_matches, books)
            groups.append(group)
            left_out = {k: left_out[k] + out[k] for k in left_out}
    table = pd.concat(groups, ignore_index=True)
    table.to_csv(OUT_TABLE, index=False)
    inputs_per_target = table[table.role == 'input'].groupby('target_id').size().reindex(targets.match_id, fill_value=0)
    lines = ['# Strength fit: fit-time table', '',
             'Match set and Elo link: as `reports/elo_vs_price_manifest.md` (calibration set, frozen Elo settings, Elo lookup by pair within the event dates). '
             'Fit time t = earliest open_ts of the match\'s two markets. '
             f'Target = first fresh (at most {cal.FRESH_MAX_AGE_MIN} min) two-sided mid within {TARGET_WINDOW_MIN // 60} h of listing. No fit or error is computed here.',
             '', '## Matches dropped by cause (in this order; counted over all rounds until the target step)', '', '| cause | matches |', '|---|---|']
    lines += [f'| {k} | {v} |' for k, v in drops.items()]
    lines += ['', f'First-round matches (not targets by design): {n_first}.', '',
              f'**Target matches kept: {len(targets)}** (ATP {int((targets.tour == "ATP").sum())}, WTA {int((targets.tour == "WTA").sum())}; events {targets.event.nunique()}).',
              '',
              '## Input matches left out of a fit, by cause (summed over targets)', '', '| cause | input slots |', '|---|---|']
    lines += [f'| {k} | {v} |' for k, v in left_out.items()]
    lines += ['', f'Inputs per target: mean {inputs_per_target.mean():.1f}, median {inputs_per_target.median():.0f}, zero inputs in {int((inputs_per_target == 0).sum())} targets.', '',
              f'Table: `{OUT_TABLE}` (long format, roles target / input / player; y = logit of the winner\'s price, winner-oriented; weight = inverse squared spread before rescaling).']
    OUT_MANIFEST.write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
