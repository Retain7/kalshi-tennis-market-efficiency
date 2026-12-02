"""Match table for the Elo vs Kalshi price comparison (NOTES.md "Elo vs Kalshi price pre-registration", plan step 3). No score is computed here.
- Match set: the calibration set (31 Slam and 1000 events, singles main draw, clean settlement; cancelled and walkover dropped by calibration.build_matches).
- Dropped here, each counted by cause: event after the last result on disk, player not linked to an Elo id, no unique Elo prediction, no detected start, no fresh two-sided price.
- Each kept match: frozen Elo probability (winner side, from config), reference price (frozen calibration rule: 15 min before the detected start, fresh), fresh asks, retirement flag.
- Writes data/processed/elo_vs_price_matches.csv and reports/elo_vs_price_manifest.md. Run: PYTHONPATH=src python3 -m tdm.analysis.elo_match_table
- Exploratory switch (post-hoc, not registered): add --lag0 to set both Elo look-ahead lags to 0 days; writes *_lag0 files instead, registered files untouched.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from tdm.analysis import calibration as cal
from tdm.entities import elo
from tdm.io import elo_results as er

mf = cal.mf  # make_figures, loaded by calibration (quote and loaders)
RESULTS, CONFIG = Path('data/clean/elo_results.csv'), Path('config/default.yaml')
OUT_TABLE, OUT_MANIFEST = Path('data/processed/elo_vs_price_matches.csv'), Path('reports/elo_vs_price_manifest.md')
KEY = ['tour', 'tourney_id', 'round_order', 'winner_id', 'loser_id']
START_NEED, BEFORE_MIN = 3, 15      # frozen calibration detector (0.02 x 3 of 10); price read this many minutes before the detected start
LOOKUP_DAYS = (4, 1)                # an Elo row belongs to the event if its date lies from this many days before the first match close of the event
                                    # to this many days after its last (ATP dates are match days, WTA tournament starts)
LAG0_SUFFIX = '_lag0'               # output file suffix of the exploratory lag-0 run
CAUSES = ['event after last result on disk', 'player not linked', 'no Elo result row for the pair', 'result row has the pair reversed', 'more than one Elo row for the pair',
          'no detected start', 'no fresh two-sided price at the reference']


# Args: params (dict) the frozen config 'elo' section; lag0 (bool).
# Returns: dict, params unchanged if lag0 is False; else a copy with lag_days and long_event_lag_days set to 0 (everything else frozen).
# Modifies: nothing.
# Goal: the one change of the exploratory lag-0 rerun.
def lag_params(params, lag0):
    return {**params, 'lag_days': 0, 'long_event_lag_days': 0} if lag0 else params


# Args: preds (DataFrame) output of elo.run_elo; results (DataFrame) the Elo results table (has retirement).
# Returns: (DataFrame, int): predictions with the retirement flag added, rows whose KEY occurs twice removed (all copies); count of rows removed.
# Modifies: nothing.
# Goal: one prediction per result row, with the flag taken from the same row.
def predictions_with_flags(preds, results):
    flags = results[KEY + ['retirement']].drop_duplicates(KEY, keep=False)
    unique = preds.drop_duplicates(KEY, keep=False)
    return unique.merge(flags, on=KEY, how='left'), len(preds) - len(unique)


# Args: matches (DataFrame) calibration matches with winner_ticker, loser_ticker, tour; ticker_player (dict) ticker -> Sackmann player id (int);
#       atp_id_map (dict) Sackmann id (str) -> Elo id; elo_ids (set) Elo ids that occur in the results table.
# Returns: DataFrame, matches plus winner_elo_id and loser_elo_id (str; None when the player is not linked).
# Modifies: nothing.
# Goal: link Kalshi players to Elo ids. WTA: same Sackmann id, linked if it occurs in the results. ATP: through the id map (unique identical name or matched rows).
def link_players(matches, ticker_player, atp_id_map, elo_ids):
    def elo_id(tour, ticker):
        sackmann = str(int(ticker_player[ticker])) if ticker in ticker_player else None
        mapped = atp_id_map.get(sackmann) if tour == 'ATP' else sackmann
        return mapped if mapped in elo_ids else None
    out = matches.copy()
    out['winner_elo_id'] = [elo_id(t, w) for t, w in zip(out.tour, out.winner_ticker)]
    out['loser_elo_id'] = [elo_id(t, w) for t, w in zip(out.tour, out.loser_ticker)]
    return out


# Args: matches (DataFrame) with tour, winner_elo_id, loser_elo_id, event_start, event_end (Timestamp, UTC dates of the event's first and last match close);
#         preds (DataFrame) from predictions_with_flags.
# Returns: (DataFrame, dict): matches with p_elo_winner and retirement added for matches with exactly one Elo row of the pair (winner, loser) whose date lies within
#          LOOKUP_DAYS of the event's first and last match close (the same pair can meet at two events a week or two apart);
#         dict cause -> count for the others ('no Elo result row for the pair', 'result row has the pair reversed', 'more than one Elo row for the pair').
# Modifies: nothing.
# Goal: attach the frozen Elo probability to each match without trusting names or round labels.
def attach_elo(matches, preds):
    pairs = matches[['match_id', 'tour', 'winner_elo_id', 'loser_elo_id', 'event_start', 'event_end']]
    before, after = (pd.Timedelta(days=d) for d in LOOKUP_DAYS)

    def candidates(reverse):
        left = pairs.rename(columns={'winner_elo_id': 'loser_id', 'loser_elo_id': 'winner_id'} if reverse else {'winner_elo_id': 'winner_id', 'loser_elo_id': 'loser_id'})
        joined = left.merge(preds[['tour', 'date', 'winner_id', 'loser_id', 'p_winner', 'retirement']], on=['tour', 'winner_id', 'loser_id'])
        return joined[(joined['date'] >= joined['event_start'] - before) & (joined['date'] <= joined['event_end'] + after)]
    same, reversed_pair = candidates(False), candidates(True)
    counts = same.groupby('match_id').size()
    unique = same[same.match_id.isin(counts[counts == 1].index)].set_index('match_id')
    n_multi = int((counts > 1).sum())
    n_reversed = len(set(reversed_pair.match_id) - set(counts.index))
    kept = matches[matches.match_id.isin(unique.index)].assign(p_elo_winner=lambda d: d.match_id.map(unique.p_winner), retirement=lambda d: d.match_id.map(unique.retirement).astype(bool))
    n_none = len(matches) - len(kept) - n_multi - n_reversed
    return kept, {CAUSES[2]: n_none, CAUSES[3]: n_reversed, CAUSES[4]: n_multi}


# Args: book (tuple or None) one ticker from make_figures.book; t (float) seconds; close (float) market close seconds.
# Returns: float, the ask (dollars) of a two-sided quote at most FRESH_MAX_AGE_MIN old at time t; NaN otherwise.
# Modifies: nothing.
# Goal: the price a taker pays at the reference time.
def fresh_ask(book, t, close):
    mid, spread, age = mf.quote(book, t, close)
    return round(mid + spread / 2, 6) if mid == mid and age <= cal.FRESH_MAX_AGE_MIN else np.nan


# Args: matches (DataFrame) with winner_ticker, loser_ticker, close_ts, scheduled; books (dict) match books.
# Returns: (DataFrame, dict): matches with reference_ts (detected start minus BEFORE_MIN minutes), price_winner (calibration.winner_price: mean of the winner's midpoint and 1 - the loser's
#          midpoint, i.e. both sides shifted to sum to 1), ask_winner, ask_loser; dict cause -> count dropped ('no detected start', 'no fresh two-sided price at the reference').
# Modifies: nothing.
# Goal: the frozen calibration reference price and the fresh asks, read only at or before the reference time.
def add_reference(matches, books):
    rows, n_no_start = [], 0
    for m in matches.itertuples():
        start = cal.detected_start(m, books, START_NEED)
        if start != start:
            n_no_start += 1
            continue
        t = start - 60 * BEFORE_MIN
        price = cal.winner_price(books, m.winner_ticker, m.loser_ticker, t, m.close_ts, True, cal.FRESH_MAX_AGE_MIN)
        rows.append((m.match_id, t, price, fresh_ask(books.get(m.winner_ticker), t, m.close_ts), fresh_ask(books.get(m.loser_ticker), t, m.close_ts)))
    ref = pd.DataFrame(rows, columns=['match_id', 'reference_ts', 'price_winner', 'ask_winner', 'ask_loser'])
    out = matches.merge(ref, on='match_id')
    n_no_price = int(out.price_winner.isna().sum())
    return out.dropna(subset=['price_winner']).reset_index(drop=True), {CAUSES[5]: n_no_start, CAUSES[6]: n_no_price}


# Args: matches (DataFrame) with tour, event, close_ts; last_date (dict) tour -> last result date (Timestamp).
# Returns: (DataFrame, int): matches of events whose first match closed on or before the tour's last result date,
#         plus event_start and event_end (Timestamp, UTC dates of the first and last match close of the event); count dropped.
# Modifies: nothing.
# Goal: events starting after the last result on disk cannot be scored by Elo.
def drop_events_after_results(matches, last_date):
    def event_date(how):
        return pd.to_datetime(matches.groupby('event').close_ts.transform(how), unit='s', utc=True).dt.tz_localize(None).dt.normalize()
    out = matches.assign(event_start=event_date('min'), event_end=event_date('max'))
    keep = out.event_start <= out.tour.map(last_date)
    return out[keep], int((~keep).sum())


# Args: lag0 (bool) exploratory switch: Elo lags set to 0 days and *_lag0 output files.
# Returns: None.
# Modifies: OUT_TABLE, OUT_MANIFEST (or their _lag0 versions if lag0).
# Goal: build the table once and write the drop counts.
def main(lag0=False):
    suffix = LAG0_SUFFIX if lag0 else ''
    out_table, out_manifest = (p.with_name(p.stem + suffix + p.suffix) for p in (OUT_TABLE, OUT_MANIFEST))
    inputs = mf.load_elimination_inputs()
    ms = pd.read_csv('data/processed/kalshi/kalshi_milestones.csv.gz', usecols=['event_ticker', 'start_date']).dropna().drop_duplicates('event_ticker')
    starts = (pd.to_datetime(ms.start_date, utc=True) - pd.Timestamp('1970', tz='UTC')).dt.total_seconds().set_axis(ms.event_ticker)
    tml = pd.read_csv('data/clean/tml_matches.csv', usecols=['tourney_date', 'winner_name', 'loser_name', 'score', 'minutes'], dtype=str)
    matches, drops, _ = cal.build_matches(inputs, starts, tml, set())
    drops = dict(drops)
    start_n = len(matches)

    results = pd.read_csv(RESULTS, parse_dates=['date'], low_memory=False)
    params = lag_params(yaml.safe_load(CONFIG.read_text())['elo'], lag0)  # frozen values, read only (lags 0 only in the exploratory run)
    preds, _ = elo.run_elo(results, params, elo.make_rank_map(params['rank_slope'], params['rank_anchor'], params['start_rating']))
    preds, n_dup_pred = predictions_with_flags(preds, results)
    last_date = results.groupby('tour').date.max().to_dict()
    id_map = er.build(2015)[1]['id_map']
    elo_ids = set(results.winner_id) | set(results.loser_id)
    ticker_player = inputs[3].drop_duplicates('ticker').set_index('ticker').player_id.to_dict()

    matches, drops[CAUSES[0]] = drop_events_after_results(matches, last_date)
    linked = link_players(matches, ticker_player, id_map, elo_ids)
    ok = linked.winner_elo_id.notna() & linked.loser_elo_id.notna()
    drops[CAUSES[1]] = int((~ok).sum())
    matches, elo_drops = attach_elo(linked[ok], preds)
    drops.update(elo_drops)
    matches, price_drops = add_reference(matches, inputs[1])
    drops.update(price_drops)

    cols = ['event', 'tour', 'match_id', 'winner_ticker', 'loser_ticker', 'close_ts', 'reference_ts', 'price_winner', 'p_elo_winner', 'ask_winner', 'ask_loser', 'retirement']
    matches[cols].to_csv(out_table, index=False)
    lines = ['# Elo vs price: match table', '',
             f'Match set: calibration.build_matches (candle calibration set, {inputs[4].event.nunique()} events with status ok), {start_n} clean-settled main-draw matches before the drops below. '
             f'Elo: frozen config values on `{RESULTS}` (last result per tour: ' + ', '.join(f'{t} {d:%Y-%m-%d}' for t, d in last_date.items()) + f'); '
             f'{n_dup_pred} prediction rows with a repeated key removed.',
             f'Reference: detected start (0.02 x {START_NEED} of 10), {BEFORE_MIN} min before, fresh (at most {cal.FRESH_MAX_AGE_MIN} min) two-sided quotes. '
             f'Elo row lookup: Elo date from {LOOKUP_DAYS[0]} days before the first match close of the event to {LOOKUP_DAYS[1]} day after its last.',
             '', '## Drops by cause (in this order)', '', '| cause | matches |', '|---|---|']
    lines += [f'| {k} | {v} |' for k, v in drops.items()]
    lines += ['', f'**Matches kept: {len(matches)}** (ATP {int((matches.tour == "ATP").sum())}, WTA {int((matches.tour == "WTA").sum())}; '
              f'events {matches.event.nunique()}; retirements {int(matches.retirement.sum())}; '
              f'matches with a fresh ask on the winner side {int(matches.ask_winner.notna().sum())}, loser side {int(matches.ask_loser.notna().sum())}).', '',
              f'Table: `{out_table}` (winner-oriented: p_elo_winner and price_winner are the winner\'s probabilities).']
    out_manifest.write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main('--lag0' in sys.argv)
