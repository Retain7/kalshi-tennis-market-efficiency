"""Tape study (NOTES.md "tape study pre-registration"): does any class of Kalshi match-winner trades, identifiable at trade time, earn gross P&L above the fee?
- Every print is a taker trade held to settlement; the maker side is the mirror (gross = -taker gross): fills that happened, including the adverse selection those fills suffered;
  queue position and unfilled quotes are not modelled. P&L in cents per contract.
- Regime = frozen calibration start detector on minute last-trade prices from the tape (causal, sticky); 10 taker-price bands x 2 regimes x 2 sides = 40 cell-sides.
- Inference: event bootstrap (and tournament-week bootstrap), one-sided z, Holm. `--stage train` only carries cell-sides; `--stage test` needs the carried list copied into NOTES.md.
Writes reports/tape_study_cells.csv and reports/tape_study_manifest.md. Run from the project root: PYTHONPATH=src .venv/bin/python src/tdm/analysis/tape_study.py --stage train
"""
import argparse
import glob
import gzip
import hashlib
import json
import re
import subprocess
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from scipy import stats

from tdm.analysis import calibration as cal
from tdm.fees import fee_cents

CONFIG = yaml.safe_load(Path('config/default.yaml').read_text())['tape_study']
OUT_CELLS, OUT_MANIFEST = Path('reports/tape_study_cells.csv'), Path('reports/tape_study_manifest.md')
ATP_TRADES, MARKETS_CSV = Path('data/clean/kalshi_trades.csv.gz'), Path('data/clean/kalshi_markets.csv')
CHALLENGER_DIR, WTA_DIR, WTA_LISTS = Path('data/raw/kalshi/trades_challenger'), Path('data/raw/kalshi/trades_wta'), 'data/raw/kalshi_tdm/match_lists/KXWTAMATCH_*.jsonl'
CARRIED_MARKER = 'Carried list (written before test run):'
SERIES_TO_TOUR = {'ATP': 'ATP', 'ATPCHALLENGER': 'Challenger'}
REGIMES, SIDES = ('pre-match', 'in-play'), ('taker', 'maker')
N_BANDS = 10  # taker price bands [1,10), [10,20), ..., [90,99]
PRINT_KEYS = ['ticker', 'minute', 'taker_yes', 'price', 'block', 'count']  # a print is described by these; identical prints are merged with a multiplicity n
SUM_COLS = ['n', 'contracts', 'g_w', 'g_e', 'ft_w', 'ft_wr', 'ft_e', 'fm_w', 'fm_wr', 'fm_wpre', 'fm_e']
# variant -> (denominator, gross column, taker fee column, maker fee column); all in cents, summed over prints
VARIANTS = {'main': ('contracts', 'g_w', 'ft_w', 'fm_w'), 'rounded fee': ('contracts', 'g_w', 'ft_wr', 'fm_wr'),
            'maker fee zero before start date': ('contracts', 'g_w', 'ft_w', 'fm_wpre'), 'equal weight per print': ('n', 'g_e', 'ft_e', 'fm_e')}


# Args: none.
# Returns: str, the commit hash (with '+dirty' if the working tree has uncommitted changes in src/ or config/).
# Modifies: nothing.
# Goal: stamp the run with the code version.
def commit_hash():
    head = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(['git', 'status', '--porcelain', 'src', 'config'], capture_output=True, text=True).stdout.strip()
    return head + ('+dirty' if dirty else '')


# Args: contracts (DataFrame) raw contract rows with columns ticker, event, tour, result, settlement, cancelled, doubles, date, qualifying.
# Returns: (DataFrame, dict): kept contracts (columns ticker, event, tour, settle (1.0 yes / 0.0 no), date, qualifying, week) and counts of dropped contracts / events by cause.
# Modifies: nothing.
# Goal: apply the pre-registered exclusions: result not yes/no (scalar), cancelled, doubles; then events that do not keep exactly two tickers (counted).
def eligible_contracts(contracts):
    drops = {'doubles': int(contracts.doubles.sum())}
    rest = contracts[~contracts.doubles]
    drops['cancelled (singles)'] = int(rest.cancelled.sum())
    rest = rest[~rest.cancelled]
    drops['result not yes/no (scalar), not cancelled'] = int((~rest.result.isin(['yes', 'no'])).sum())
    rest = rest[rest.result.isin(['yes', 'no'])]
    tickers_per_event = rest.groupby('event').ticker.transform('size')
    drops['contracts in events without exactly two clean tickers'] = int((tickers_per_event != 2).sum())
    rest = rest[tickers_per_event == 2].drop_duplicates('ticker')
    date = pd.to_datetime(rest.date)
    kept = rest.assign(settle=(rest.result == 'yes').astype(float), week=(date - pd.to_timedelta(date.dt.day_of_week, unit='D')).dt.strftime('%Y-%m-%d'))
    return kept[['ticker', 'event', 'tour', 'settle', 'date', 'qualifying', 'week']].reset_index(drop=True), drops


# Args: path (Path) data/clean/kalshi_markets.csv.
# Returns: DataFrame, raw contract rows for ATP and Challenger with tour labels (columns as eligible_contracts needs).
# Modifies: nothing.
# Goal: reuse the cleaned market table (flags for cancelled / doubles / qualifying already built there).
def load_markets_csv(path=MARKETS_CSV):
    markets = pd.read_csv(path, usecols=['ticker', 'event', 'series', 'result', 'cancelled', 'doubles', 'date', 'qualifying'])
    return markets.assign(tour=markets.series.map(SERIES_TO_TOUR)).dropna(subset=['tour']).drop(columns='series')


# Args: pattern (str) glob of WTA match lists (JSON lines, each {"markets": [...]}).
# Returns: DataFrame, raw WTA contract rows (same columns as load_markets_csv); empty if no file.
# Modifies: nothing.
# Goal: market metadata for WTA from the raw lists: doubles = '/' in the player name; qualifying = 'Qualification' in the rules; date from the event ticker (e.g. 26SEP26).
def load_wta_markets(pattern=WTA_LISTS):
    rows = []
    for path in sorted(glob.glob(pattern)):
        for line in Path(path).read_text().splitlines():
            for market in json.loads(line).get('markets', []):
                event = market['event_ticker']
                day = re.search(r'-(\d\d[A-Z]{3}\d\d)', event)
                rows.append({'ticker': market['ticker'], 'event': event, 'result': market.get('result'), 'cancelled': False, 'doubles': '/' in market.get('yes_sub_title', ''),
                             'qualifying': 'Qualification' in market.get('rules_primary', ''), 'date': pd.to_datetime(day.group(1), format='%y%b%d').strftime('%Y-%m-%d') if day else None,
                             'tour': 'WTA'})
    columns = ['ticker', 'event', 'result', 'cancelled', 'doubles', 'qualifying', 'date', 'tour']
    return pd.DataFrame(rows, columns=columns).drop_duplicates('ticker').dropna(subset=['date'])


# Args: records (list of dict) raw API trades of one ticker (either field naming).
# Returns: DataFrame with columns ticker, t, yes_price (dollars), count, taker_yes (0/1), block (0/1), one row per distinct trade_id.
# Modifies: nothing.
# Goal: normalise raw trade JSON: yes_price_dollars or yes_price (cents), count_fp or count, taker_side 'yes'/'no'.
def normalise_trades(records):
    frame = pd.DataFrame(records)
    if frame.empty:
        return pd.DataFrame(columns=['ticker', 't', 'yes_price', 'count', 'taker_yes', 'block'])
    if 'trade_id' in frame:
        frame = frame.drop_duplicates('trade_id')
    price = pd.to_numeric(frame['yes_price_dollars']) if 'yes_price_dollars' in frame else pd.to_numeric(frame['yes_price']) / 100
    count = pd.to_numeric(frame['count_fp']) if 'count_fp' in frame else pd.to_numeric(frame['count'])
    block = frame['is_block_trade'].astype(int) if 'is_block_trade' in frame else 0
    return pd.DataFrame({'ticker': frame.ticker, 't': frame.created_time, 'yes_price': price, 'count': count, 'taker_yes': (frame.taker_side == 'yes').astype(int), 'block': block})


# Args: files (list of Path) per-ticker raw trade files (.json.gz: a list of trades, or a dict with the trades under 't'); batch (int) files per yielded frame.
# Returns: generator of DataFrames (normalised trades).
# Modifies: nothing.
# Goal: stream a raw JSON tape in memory-sized batches.
def json_chunks(files, batch=200):
    for start in range(0, len(files), batch):
        records = []
        for path in files[start:start + batch]:
            with gzip.open(path, 'rt') as handle:
                data = json.load(handle)
                records += data['t'] if isinstance(data, dict) else data  # the seen-event files are {'m': market, 't': trades}
        yield normalise_trades(records)


# Args: path (Path) ATP trade csv.gz; rows (int) rows per chunk.
# Returns: generator of DataFrames with columns ticker, t, yes_price, count, taker_yes, block.
# Modifies: nothing.
# Goal: stream the 33M-row ATP tape in chunks.
def atp_chunks(path=ATP_TRADES, rows=None):
    return pd.read_csv(path, chunksize=rows or CONFIG['chunk_rows'], dtype={'ticker': str, 'taker_yes': int, 'block': int})


# Args: chunk (DataFrame) trades.
# Returns: DataFrame with t parsed to seconds (sec, float), minute (int, minutes since epoch), price (int cents).
# Modifies: nothing.
# Goal: add the time and price columns every later step uses (mixed fractional seconds handled by ISO8601 parsing).
def prepare(chunk):
    sec = (pd.to_datetime(chunk.t, utc=True, format='ISO8601') - pd.Timestamp('1970-01-01', tz='UTC')).dt.total_seconds()
    return chunk.assign(sec=sec.to_numpy(), minute=(sec // 60).astype('int64').to_numpy(), price=(chunk.yes_price * 100).round().astype(int).to_numpy())


# Args: parts (list of DataFrame) each with ticker, minute, sec, price.
# Returns: DataFrame, one row per (ticker, minute): the print with the latest sec (later rows win ties).
# Modifies: nothing.
# Goal: minute last-trade price table, mergeable across chunks.
def merge_last(parts):
    return pd.concat(parts).sort_values('sec', kind='stable').drop_duplicates(['ticker', 'minute'], keep='last').reset_index(drop=True)


# Args: parts (list of DataFrame) each with PRINT_KEYS and n.
# Returns: DataFrame, identical prints merged, n summed.
# Modifies: nothing.
# Goal: compress the tape so it fits in memory (prints with the same ticker, minute, side, price, block and size are interchangeable).
def merge_prints(parts):
    return pd.concat(parts).groupby(PRINT_KEYS, as_index=False, sort=False).n.sum()


# Args: chunks (iterable of DataFrame) raw trades; tickers (set) tickers to keep.
# Returns: (last, prints, rows_read, rows_kept): minute last-trade table (ticker, minute, sec, price), compressed prints (PRINT_KEYS + n), and row counts.
# Modifies: nothing.
# Goal: one pass over a tape keeping only the needed tickers and reducing them to the two small tables.
def aggregate_chunks(chunks, tickers):
    last_parts, print_parts, read, kept = [], [], 0, 0
    for chunk in chunks:
        read += len(chunk)
        chunk = chunk[chunk.ticker.isin(tickers)]
        if chunk.empty:
            continue
        kept += len(chunk)
        chunk = prepare(chunk)
        last_parts.append(chunk[['ticker', 'minute', 'sec', 'price']].sort_values('sec', kind='stable').drop_duplicates(['ticker', 'minute'], keep='last'))
        print_parts.append(chunk.assign(n=1).groupby(PRINT_KEYS, as_index=False, sort=False).n.sum())
        if len(print_parts) >= 10:
            last_parts, print_parts = [merge_last(last_parts)], [merge_prints(print_parts)]
    if not print_parts:
        return pd.DataFrame(columns=['ticker', 'minute', 'sec', 'price']), pd.DataFrame(columns=PRINT_KEYS + ['n']), read, kept
    return merge_last(last_parts), merge_prints(print_parts), read, kept


# Args: last (DataFrame) minute last-trade table; pairs (DataFrame) with event, ticker_a, ticker_b; need (int) minutes out of the last 10.
# Returns: Series indexed by event: second of the detector's firing minute (NaN if it never fires).
# Modifies: nothing.
# Goal: the frozen calibration detector on tape prices. Per ticker, the last-trade price is carried forward, so a minute with no trade has no move; the event move is the sum of both tickers'
#       absolute changes, and cal.first_burst finds the first minute with >= `need` moves of >= 2 cents in the last 10. Uses prices up to that minute only.
def start_minutes(last, pairs, need):
    by_ticker = {t: (g.minute.to_numpy(), g.price.to_numpy() / 100) for t, g in last.groupby('ticker')}
    fired = {}
    for event, ticker_a, ticker_b in pairs[['event', 'ticker_a', 'ticker_b']].itertuples(index=False):
        series = [by_ticker[t] for t in (ticker_a, ticker_b) if t in by_ticker]
        if not series:
            fired[event] = np.nan
            continue
        first, final = min(s[0].min() for s in series), max(s[0].max() for s in series)
        grid = np.arange(first, final + 1)
        moves = np.zeros(len(grid))
        for minutes, prices in series:
            level = np.full(len(grid), np.nan)
            level[minutes - first] = prices
            level = pd.Series(level).ffill().to_numpy()
            moves += np.nan_to_num(np.abs(np.diff(level, prepend=level[:1])))
        fired[event] = cal.first_burst(grid * 60.0, moves, -np.inf, cal.DETECT_MOVE, need)
    return pd.Series(fired, dtype=float)


# Args: count (array) trade sizes; n (array) multiplicities; cuts (tuple) quantiles.
# Returns: array of the size cutoffs (weighted quantiles: smallest size whose cumulative share reaches each quantile).
# Modifies: nothing.
# Goal: size tercile cutoffs over prints (a print counts n times).
def weighted_cuts(count, n, cuts=(1 / 3, 2 / 3)):
    order = np.argsort(count, kind='stable')
    share = np.cumsum(np.asarray(n, float)[order]) / np.sum(n)
    return np.array([np.asarray(count)[order][np.searchsorted(share, q - 1e-12)] for q in cuts])


# Args: prints (DataFrame) PRINT_KEYS + n; info (DataFrame) kept contracts indexed by ticker plus event attributes; fire (Series) event -> firing second; tour (str).
# Returns: (sums, stats, dropped): sums = one row per (event, regime, band, block, size tercile) with SUM_COLS (cents);
#          stats = dict pre_fired (pre-match contracts in events where the detector fired) and near_start (of those, within 10 min before
#          the firing minute: contamination); dropped = dict of print counts removed (price outside 1-99, count <= 0).
# Modifies: nothing.
# Goal: turn prints into per-event P&L sums. Taker price p = yes price if the taker bought yes else 100 - yes price; taker gross g = 100 x settlement of the taker side - p;
#       fee per contract = coefficient x p (100 - p) / 100 (maker fee uses the same form at the maker price 100 - p, which is the same number).
def print_sums(prints, info, fire, tour):
    fees = CONFIG['fees'][tour]
    rows = prints.join(info[['event', 'settle', 'date']], on='ticker')
    bad_price = (rows.price < 1) | (rows.price > 99)
    bad_count = ~(rows['count'] > 0)
    dropped = {'prints with yes price outside 1-99 cents': int(rows.n[bad_price].sum()), 'prints with count <= 0': int(rows.n[~bad_price & bad_count].sum())}
    rows = rows[~bad_price & ~bad_count]
    taker_yes = rows.taker_yes.to_numpy() == 1
    p = np.where(taker_yes, rows.price, 100 - rows.price).astype(float)
    g = 100 * np.where(taker_yes, rows.settle, 1 - rows.settle) - p
    c, n = rows['count'].to_numpy(float), rows.n.to_numpy(float)
    fire_sec = rows.event.map(fire).to_numpy(float)
    minute_sec = rows.minute.to_numpy(float) * 60
    in_play = (~np.isnan(fire_sec)) & (minute_sec >= fire_sec + 60 * CONFIG['in_play_lag_min'])
    pre_match = ~in_play
    near_start = pre_match & ~np.isnan(fire_sec) & (minute_sec >= fire_sec - 600)
    stats_ = {'pre_fired': float((n * c)[pre_match & ~np.isnan(fire_sec)].sum()), 'near_start': float((n * c)[near_start].sum())}
    maker_coefficient_pre = np.where(rows.date.to_numpy() >= CONFIG['maker_fee_start'], fees['maker'], 0.0)
    unit_taker, unit_maker = fee_cents(p, 1, fees['taker']), fee_cents(p, 1, fees['maker'])
    sums = pd.DataFrame({
        'event': rows.event.to_numpy(), 'regime': in_play.astype(int), 'band': np.minimum(p // 10, N_BANDS - 1).astype(int), 'block': rows.block.to_numpy(),
        'size_q': np.searchsorted(weighted_cuts(c, n), c, side='left') if len(c) else np.zeros(0, int),
        'n': n, 'contracts': n * c, 'g_w': n * c * g, 'g_e': n * g,
        'ft_w': n * c * unit_taker, 'ft_wr': n * fee_cents(p, c, fees['taker'], round_up=True), 'ft_e': n * unit_taker,
        'fm_w': n * c * unit_maker, 'fm_wr': n * fee_cents(p, c, fees['maker'], round_up=True), 'fm_wpre': n * c * fee_cents(p, 1, maker_coefficient_pre), 'fm_e': n * unit_maker})
    return sums.groupby(['event', 'regime', 'band', 'block', 'size_q'], as_index=False)[SUM_COLS].sum(), stats_, dropped


# Args: p_values (array) one-sided p-values, NaN allowed.
# Returns: array, Holm step-down adjusted p-values (capped at 1); NaN stays NaN and is not counted in the family size.
# Modifies: nothing.
# Goal: multiple-testing correction.
def holm(p_values):
    p_values = np.asarray(p_values, float)
    adjusted = np.full(len(p_values), np.nan)
    valid = np.flatnonzero(~np.isnan(p_values))
    order = valid[np.argsort(p_values[valid], kind='stable')]
    running = 0.0
    for rank, idx in enumerate(order):
        running = max(running, (len(order) - rank) * p_values[idx])
        adjusted[idx] = min(1.0, running)
    return adjusted


# Args: numerators, denominators (arrays, clusters x k); reps (int); seed (int); centre (array (k,)|None) point ratios of the full sample.
# Returns: array (reps, k) of bootstrap ratios of resampled numerator sums to denominator sums (NaN where the denominator is 0); if `centre` is given, a tuple (ratios, t) where
#          t = (bootstrap ratio - centre) / bootstrap standard error, the standard error being the cluster-robust one of the resampled clusters (so the draws are studentized).
# Modifies: nothing.
# Goal: cluster bootstrap by multinomial counts (same as resampling clusters with replacement): the cluster is an event or a tournament-week. Same draws with or without `centre`.
def cluster_bootstrap(numerators, denominators, reps, seed, centre=None):
    n_clusters = numerators.shape[0]
    rng = np.random.default_rng(seed)
    ratios, t_stats, done = [], [], 0
    if centre is not None:
        nn, nd, dd = numerators ** 2, numerators * denominators, denominators ** 2
    while done < reps:
        draws = min(CONFIG['bootstrap_chunk'], reps - done)
        weights = rng.multinomial(n_clusters, np.full(n_clusters, 1 / n_clusters), size=draws).astype(float)
        num, den = weights @ numerators, weights @ denominators
        with np.errstate(invalid='ignore', divide='ignore'):
            ratio = num / den
            ratios.append(ratio)
            if centre is not None:
                spread = weights @ nn - 2 * ratio * (weights @ nd) + ratio ** 2 * (weights @ dd)  # sum over resampled clusters of (numerator - ratio x denominator)^2
                t_stats.append((ratio - centre) / (np.sqrt(np.maximum(spread, 0)) / den))
        done += draws
    return (np.vstack(ratios), np.vstack(t_stats)) if centre is not None else np.vstack(ratios)


# Args: weights (array, events x k) per-event contracts (or prints) in each cell.
# Returns: array (k,), the equal-weight-equivalent number of events (sum w)^2 / sum w^2; NaN where the cell has no weight.
# Modifies: nothing.
# Goal: how many equally weighted events the cell's contract weighting is worth (a few huge events give a small number).
def effective_events(weights):
    with np.errstate(invalid='ignore', divide='ignore'):
        return weights.sum(0) ** 2 / (weights ** 2).sum(0)


# Args: numerator, denominator (arrays, events x k) of the net ratio; reps, seed (int); drop (int) events removed per cell.
# Returns: array (2, k): 2.5 and 97.5 percentiles of the event-bootstrap net after removing, in each cell, the `drop` events with the most denominator weight (NaN if nothing is left).
# Modifies: nothing.
# Goal: check that a cell's net does not hinge on its few largest events. Resamples only the events with weight in the cell.
def drop_top_interval(numerator, denominator, reps, seed, drop=10):
    out = np.full((2, numerator.shape[1]), np.nan)
    for j in range(numerator.shape[1]):
        have = np.flatnonzero(denominator[:, j] > 0)
        keep = have[np.argsort(-denominator[have, j], kind='stable')][drop:]
        if len(keep):
            boot = cluster_bootstrap(numerator[keep, j:j + 1], denominator[keep, j:j + 1], reps, seed)
            out[:, j] = np.nanpercentile(boot, [2.5, 97.5])
    return out


# Args: sums (DataFrame) from print_sums for the events in `events` (already filtered to the stratum); events (DataFrame) universe of the stratum with event, week;
#       variant (str) key of VARIANTS; reps (int); seed (int).
# Returns: DataFrame, 40 rows (regime x band x side): units (contracts, or prints for the equal-weight variant), prints, events, weeks (with a print), gross, fee, net (cents per unit),
#          95% intervals of gross and net
#          by event bootstrap and of net by week bootstrap, z (net / bootstrap SE), one-sided p (net > 0), holm_p over the 40 (NaN where the cell is empty), testable,
#          then the robustness columns: eff_events, boot_t_p (studentized event bootstrap, one-sided), and (only if `robust`) net_lo_top10 / net_hi_top10 (10 largest events removed).
# Modifies: nothing.
# Goal: every cell-side's gross and net with cluster-bootstrap inference. Empty events count as zero rows in the resampling.
def cell_sides(sums, events, variant, reps=None, seed=None, robust=False):
    reps, seed = reps or CONFIG['bootstrap_reps'], seed or CONFIG['bootstrap_seed']
    den_col, gross_col, taker_fee_col, maker_fee_col = VARIANTS[variant]
    event_code = pd.Series(np.arange(len(events)), index=events.event.to_numpy())
    week_code = pd.factorize(events.week)[0]
    cell = sums.regime.to_numpy() * N_BANDS + sums.band.to_numpy()
    rows_event = event_code.reindex(sums.event).to_numpy()
    shape = (len(events), 2 * N_BANDS)

    def per_event(column):
        out = np.zeros(shape)
        np.add.at(out, (rows_event, cell), sums[column].to_numpy())
        return out
    den, prints = per_event(den_col), per_event('n')
    gross_taker, fee_taker, fee_maker = per_event(gross_col), per_event(taker_fee_col), per_event(maker_fee_col)
    gross_num = np.hstack([gross_taker, -gross_taker])  # columns: taker cells (regime x band), then maker cells
    net_num = np.hstack([gross_taker - fee_taker, -gross_taker - fee_maker])
    den2 = np.hstack([den, den])
    ncol = den2.shape[1]
    both_num, both_den = np.hstack([gross_num, net_num]), np.hstack([den2, den2])
    by_week = np.zeros((week_code.max() + 1 if len(events) else 0, 2 * ncol))
    np.add.at(by_week, week_code, both_num)
    den_week = np.zeros_like(by_week)
    np.add.at(den_week, week_code, both_den)
    with np.errstate(invalid='ignore', divide='ignore'):
        point_gross, point_net = gross_num.sum(0) / den2.sum(0), net_num.sum(0) / den2.sum(0)
    boot_event, boot_t = cluster_bootstrap(both_num, both_den, reps, seed, centre=np.hstack([point_gross, point_net]))
    boot_week = cluster_bootstrap(by_week, den_week, reps, seed)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        gross_ci = np.nanpercentile(boot_event[:, :ncol], [2.5, 97.5], axis=0)
        net_ci = np.nanpercentile(boot_event[:, ncol:], [2.5, 97.5], axis=0)
        net_ci_week = np.nanpercentile(boot_week[:, ncol:], [2.5, 97.5], axis=0)
        se = np.nanstd(boot_event[:, ncol:], axis=0, ddof=1)
    z = np.where(se > 0, point_net / np.where(se > 0, se, 1), np.nan)
    p_value = np.where(np.isnan(z), np.nan, stats.norm.sf(z))
    n_events, n_weeks = (den2 > 0).sum(0), np.array([len(set(week_code[den2[:, j] > 0])) for j in range(ncol)])
    table = pd.DataFrame({'regime': np.tile(np.repeat(REGIMES, N_BANDS), 2), 'band': np.tile([f'{10 * b if b else 1}-{10 * b + 9}' for b in range(N_BANDS)], 4),
                          'side': np.repeat(SIDES, 2 * N_BANDS), 'units': den2.sum(0), 'prints': np.hstack([prints, prints]).sum(0), 'events': n_events, 'weeks': n_weeks,
                          'gross': point_gross, 'fee': point_gross - point_net, 'net': point_net, 'gross_lo': gross_ci[0], 'gross_hi': gross_ci[1], 'net_lo': net_ci[0], 'net_hi': net_ci[1],
                          'net_lo_week': net_ci_week[0], 'net_hi_week': net_ci_week[1], 'z': z, 'p': p_value})
    table['holm_p'] = holm(table.p)
    # bootstrap-t p: share of studentized draws at least as large as the observed t (H0: net <= 0); observed t uses the cluster-robust standard error of the full sample
    with np.errstate(invalid='ignore', divide='ignore'):
        spread = ((net_num - point_net * den2) ** 2).sum(0)
        t_observed = point_net / (np.sqrt(spread) / den2.sum(0))
    t_net = boot_t[:, ncol:]
    valid = np.isfinite(t_net).sum(0)
    table['eff_events'] = effective_events(den2)
    table['boot_t_p'] = np.where(np.isfinite(t_observed) & (valid > 0), ((np.nan_to_num(t_net, nan=-np.inf) >= t_observed).sum(0) + 1) / (valid + 1), np.nan)
    table['net_lo_top10'], table['net_hi_top10'] = np.nan, np.nan
    if robust:
        table['net_lo_top10'], table['net_hi_top10'] = drop_top_interval(net_num, den2, reps, seed)
    table['testable'] = (table.events >= CONFIG['min_events']) & (table.weeks >= CONFIG['min_weeks'])
    return table


# Args: sums (DataFrame) from print_sums with size_q, block; events (DataFrame) with event, week, qualifying, fired (bool).
# Returns: dict stratum name -> (sums, events) filtered; strata with no events are left out.
# Modifies: nothing.
# Goal: the reported-not-tested strata: all, main draw vs qualifying, block trades out / only, trade-size terciles, and events where the detector fired (drops never-fired events).
def strata(sums, events):
    out = {'all': (sums, events), 'main draw (not qualifying)': (sums, events[~events.qualifying.astype(bool)]), 'qualifying': (sums, events[events.qualifying.astype(bool)]),
           'block trades out': (sums[sums.block == 0], events), 'block trades only': (sums[sums.block == 1], events),
           'detector fired only': (sums, events[events.fired])}
    out.update({f'size tercile {q + 1}': (sums[sums.size_q == q], events) for q in range(3)})
    out = {name: (s[s.event.isin(e.event)], e) for name, (s, e) in out.items() if len(e)}
    return out


# Args: cells (DataFrame) train cell-sides, pooled / all / main variant (columns regime, band, side, z).
# Returns: DataFrame, the carried cell-sides: z >= z_min, at most cap by z; if fewer than floor qualify, the top floor by z.
# Modifies: nothing.
# Goal: the pre-registered carry rule (train only).
def carry_rule(cells):
    ranked = cells.dropna(subset=['z']).sort_values('z', ascending=False, kind='stable')
    rule = CONFIG['carry']
    chosen = ranked[ranked.z >= rule['z_min']].head(rule['cap'])
    return chosen if len(chosen) >= rule['floor'] else ranked.head(rule['floor'])


# Args: carried (DataFrame) with regime, band, side.
# Returns: list of str, one line per carried cell-side.
# Modifies: nothing.
# Goal: the text form of the carried list, the same format the manifest and NOTES.md hold.
def carried_lines(carried):
    return [f'- {r.regime} | band {r.band} | {r.side}' for r in carried.itertuples()]


# Args: manifest_text (str); notes_text (str).
# Returns: list of (regime, band, side) tuples of the carried list.
# Modifies: nothing.
# Goal: the test-stage guard. Raises SystemExit unless the manifest holds a carried list and NOTES.md has the marker line followed by the same lines.
def read_carried(manifest_text, notes_text):
    def after_marker(text):
        lines = text.splitlines()
        if CARRIED_MARKER not in [x.strip() for x in lines]:
            return None
        found = []
        for line in lines[[x.strip() for x in lines].index(CARRIED_MARKER) + 1:]:
            if not line.startswith('- '):
                break
            found.append(line.strip())
        return found
    from_manifest, from_notes = after_marker(manifest_text), after_marker(notes_text)
    if not from_manifest:
        raise SystemExit('refusing to run the test: no carried list in the manifest (run --stage train first)')
    if from_notes != from_manifest:
        raise SystemExit(f'refusing to run the test: NOTES.md must contain the line "{CARRIED_MARKER}" followed by the carried list from the manifest')
    return [re.fullmatch(r'- (.+) \| band (\S+) \| (\w+)', line).groups() for line in from_manifest]


# Args: contracts (DataFrame) kept contracts (one tour or several); tape ((last, prints) from aggregate_chunks); tours (list of str).
# Returns: dict tour -> (sums, events, stats, dropped): per-event sums, event table (event, week, qualifying, fired), contamination stats, dropped print counts.
# Modifies: nothing.
# Goal: detector + P&L for every tour from its own tape.
def build_tour_tables(contracts, tape, tours):
    out = {}
    for tour in tours:
        info = contracts[contracts.tour == tour].set_index('ticker')
        pairs = info.reset_index().groupby('event').ticker.agg(['first', 'last']).rename(columns={'first': 'ticker_a', 'last': 'ticker_b'}).reset_index()
        last, prints = tape[tour]
        fire = start_minutes(last[last.ticker.isin(info.index)], pairs, CONFIG['detector_need'])
        sums, stats_, dropped = print_sums(prints[prints.ticker.isin(info.index)], info, fire, tour)
        events = info.reset_index().drop_duplicates('event')[['event', 'week', 'qualifying', 'date']].reset_index(drop=True)
        events['fire_sec'] = events.event.map(fire).to_numpy()
        events['fired'] = events.fire_sec.notna()
        out[tour] = (sums, events, stats_, dropped)
    return out


# Args: tables (dict) tour -> (sums, events); stage (str); names (list of str) tour labels to compute.
# Returns: DataFrame, all cell-sides for every tour x stratum x variant, with stage, tour, stratum, variant columns.
# Modifies: nothing.
# Goal: the cells output.
def all_cells(tables, stage):
    frames = []
    for tour, (sums, events) in tables.items():
        for stratum, (s, e) in strata(sums, events).items():
            for variant in VARIANTS:
                if stratum != 'all' and variant != 'main':
                    continue  # strata are run for the main variant only; the other variants are robustness rows on all events
                frames.append(cell_sides(s, e, variant, robust=(stratum == 'all' and variant == 'main')).assign(stage=stage, tour=tour, stratum=stratum, variant=variant))
    return pd.concat(frames, ignore_index=True)


# Args: cells (DataFrame) with regime, band, side, tour, stratum, variant, testable and `column`; carried (iterable of (regime, band, side)); column (str) p-value column;
#       gate (bool) treat cells with testable == False as untested (p set to NaN before Holm).
# Returns: Series aligned to cells: Holm-adjusted `column` over the carried cell-sides of ATP / all trades / main variant; NaN elsewhere and for untested cells.
# Modifies: nothing.
# Goal: the primary family of the test stage (Holm over the k carried cell-sides).
def family_holm(cells, carried, column, gate=True):
    carried = set(carried)
    in_family = cells.apply(lambda r: (r.regime, r.band, r.side) in carried, axis=1) & (cells.tour == 'ATP') & (cells.stratum == 'all') & (cells.variant == 'main')
    out = pd.Series(np.nan, index=cells.index)
    p_values = cells.loc[in_family, column].where(cells.loc[in_family, 'testable'] | (not gate))
    out[in_family] = holm(p_values)
    return out


# Args: cells (DataFrame) test cells with holm_p_carried, bt_holm_p_carried and the robustness columns; carried (list of (regime, band, side)); suffix (str) '' or '_ungated'
#       to read the Holm columns computed without the testable gate.
# Returns: DataFrame, one row per carried cell-side with the five edge conditions (normal Holm p < 0.05; tournament-week net lower bound > 0; rounded-fee net lower bound > 0;
#          bootstrap-t Holm p < 0.05; net lower bound > 0 after removing the 10 largest events), and verdict: 'edge found' only if all hold; 'efficient to within fees' if the 95% interval of the taker
#          gross lies inside [-maker fee - 1, taker fee + 1] cents for the (regime, band) cell; else 'inconclusive'. A missing (NaN) value fails its condition.
# Modifies: nothing.
# Goal: the pre-registered verdict rule plus the lead's stricter addendum, computed.
def verdict_table(cells, carried, suffix=''):
    atp = cells[(cells.tour == 'ATP') & (cells.stratum == 'all')]
    key = ['regime', 'band', 'side']
    main = atp[atp.variant == 'main'].set_index(key)
    rounded = atp[atp.variant == 'rounded fee'].set_index(key)
    rows = []
    for regime, band, side in carried:
        row, taker, maker = main.loc[(regime, band, side)], main.loc[(regime, band, 'taker')], main.loc[(regime, band, 'maker')]
        rounded_lo = rounded.loc[(regime, band, side), 'net_lo']
        flags = {'normal Holm p < 0.05': row[f'holm_p_carried{suffix}'] < 0.05, 'week lower bound > 0': row.net_lo_week > 0, 'rounded-fee lower bound > 0': rounded_lo > 0,
                 'bootstrap-t Holm p < 0.05': row[f'bt_holm_p_carried{suffix}'] < 0.05, 'top-10-removed lower bound > 0': row.net_lo_top10 > 0}
        efficient = bool(taker.gross_lo >= -maker.fee - 1 and taker.gross_hi <= taker.fee + 1)
        verdict = 'edge found' if all(flags.values()) else ('efficient to within fees' if efficient else 'inconclusive')
        rows.append({'regime': regime, 'band': band, 'side': side, 'p': row.p, 'holm_p_carried': row[f'holm_p_carried{suffix}'], 'boot_t_p': row.boot_t_p,
                     'bt_holm_p_carried': row[f'bt_holm_p_carried{suffix}'],
                     'eff_events': row.eff_events, 'events': row.events, 'net': row.net, 'net_lo': row.net_lo, 'net_hi': row.net_hi, 'net_lo_week': row.net_lo_week,
                     'net_lo_rounded': rounded_lo, 'net_lo_top10': row.net_lo_top10, **{k: bool(v) for k, v in flags.items()}, 'verdict': verdict})
    return pd.DataFrame(rows)


# Args: table (DataFrame) from verdict_table.
# Returns: list of str, the manifest lines of the test-stage carried table.
# Modifies: nothing.
# Goal: print the verdict table into the manifest (maker rows are fills that happened, net of maker fee, including the adverse selection those fills suffered).
def verdict_lines(table):
    lines = ['', '## Test stage: carried cell-sides on ATP 2026 (cents per contract; maker rows = fills that happened, net of maker fee, including the adverse selection those fills suffered)']
    for r in table.itertuples():
        lines.append(f'- {r.regime} | band {r.band} | {r.side}: events {r.events}, effective events {r.eff_events:.1f}, net {r.net:.2f} [{r.net_lo:.2f}, {r.net_hi:.2f}], normal p {r.p:.4f}, '
                     f'Holm p {r.holm_p_carried:.4f}, bootstrap-t p {r.boot_t_p:.4f}, bootstrap-t Holm p {r.bt_holm_p_carried:.4f}, week lower {r.net_lo_week:.2f}, '
                     f'rounded-fee lower {r.net_lo_rounded:.2f}, '
                     f'top-10-removed lower {r.net_lo_top10:.2f} -> {r.verdict}')
    return lines


# Args: path (str) milestone csv.gz with event_ticker, start_date; events (DataFrame) with event, fire_sec.
# Returns: dict, number of events with a scheduled start and a detection; median, quartiles and share within 10 minutes of (detected - scheduled) in minutes; share detected before (early) and
#          after (late) the scheduled start; empty if the file is missing.
# Modifies: nothing.
# Goal: the agreement check of the detector against the Kalshi milestone start (a check, never a regime).
def scheduled_agreement(events, path=None):
    path = Path(path or CONFIG['milestones'])
    if not path.exists():
        return {}
    ms = pd.read_csv(path, usecols=['event_ticker', 'start_date']).dropna().drop_duplicates('event_ticker').set_index('event_ticker')
    start = (pd.to_datetime(ms.start_date, utc=True) - pd.Timestamp('1970-01-01', tz='UTC')).dt.total_seconds()
    diff = ((events.set_index('event').fire_sec - start.reindex(events.event).set_axis(events.event)) / 60).dropna()
    if diff.empty:
        return {'events with scheduled start and detection': 0}
    return {'events with scheduled start and detection': len(diff), 'median detected minus scheduled (min)': float(diff.median()),
            'quartiles (min)': [float(diff.quantile(0.25)), float(diff.quantile(0.75))], 'share early (detected before scheduled)': float((diff < 0).mean()),
            'share late (detected after scheduled)': float((diff > 0).mean()), 'share within 10 min': float((diff.abs() <= 10).mean())}


# Args: stage (str); tours (dict) from build_tour_tables; inputs (list of str) lines on the inputs; drops (dict) by cause; cells (DataFrame); carried (DataFrame|None);
#       tape_rows (dict) rows read, kept; extra_lines (iterable of str) appended at the end (the test-stage verdict table).
# Returns: str, the manifest text.
# Modifies: nothing.
# Goal: document inputs, drops by cause, detector coverage and contamination, carried list, commit and config hash.
def manifest_text(stage, tours, inputs, drops, carried, tape_rows, extra_lines=()):
    config_hash = hashlib.sha256(json.dumps(CONFIG, sort_keys=True, default=str).encode()).hexdigest()[:16]
    file_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16]
    lines = [f'# Tape study manifest ({stage} stage)', '', f'Run commit: {commit_hash()}; sha256 of tape_study.py: {file_hash}; sha256 of the tape_study config block: {config_hash}.',
             '', '## Interpretation',
             '- Band label = the taker price band for both sides (a maker pays 100 minus that price).',
             '- Week = Monday-start calendar week of the event date (not the tournament week); weeks are the clusters of the week bootstrap.',
             '- Real counts: seen Challenger events are 250 (500 ticker files), not the 217 in the pre-registration; ATP train events are 1,236 after exclusions, not 1,255.',
             '', '## Inputs', *inputs, '', '## Dropped, by cause']
    lines += [f'- {tour}: {cause}: {count}' for tour, cause_counts in drops.items() for cause, count in cause_counts.items()]
    lines += ['', '## Rows read from tapes (kept = tickers of kept events)'] + [f'- {tour}: read {read}, kept {kept}' for tour, (read, kept) in tape_rows.items()]
    lines += ['', '## Detector coverage and contamination']
    for tour, (_sums, events, stats_, dropped) in tours.items():
        share = stats_['near_start'] / stats_['pre_fired'] if stats_['pre_fired'] else float('nan')
        agreement = scheduled_agreement(events) if tour == 'ATP' else 'not checked'
        lines.append(f'- {tour}: events {len(events)}, detector fired {int(events.fired.sum())} ({events.fired.mean():.1%}); in-play lag {CONFIG["in_play_lag_min"]} min; '
                     f'share of pre-match contracts within 10 min before detection {share:.1%}; prints dropped {dropped}; scheduled-start agreement {agreement}')
    if carried is not None:
        lines += ['', CARRIED_MARKER, *carried_lines(carried)]
    lines += list(extra_lines)
    return '\n'.join(lines) + '\n'


# Args: cells (DataFrame) all cell rows.
# Returns: nothing.
# Modifies: writes OUT_CELLS with the first-version columns in their original order and the robustness columns appended.
# Goal: keep the output layout stable when columns are added.
def write_cells(cells):
    first = ['regime', 'band', 'side', 'units', 'prints', 'events', 'weeks', 'gross', 'fee', 'net', 'gross_lo', 'gross_hi', 'net_lo', 'net_hi', 'net_lo_week', 'net_hi_week', 'z', 'p', 'holm_p',
             'testable', 'stage', 'tour', 'stratum', 'variant', 'holm_p_carried']
    added = ['eff_events', 'boot_t_p', 'net_lo_top10', 'net_hi_top10', 'bt_holm_p_carried', 'holm_p_carried_ungated', 'bt_holm_p_carried_ungated']
    for column in first + added:
        if column not in cells:
            cells[column] = np.nan
    cells[first + added].to_csv(OUT_CELLS, index=False)


# Args: stage (str) 'train' or 'test'.
# Returns: nothing.
# Modifies: writes OUT_CELLS and OUT_MANIFEST (train keeps existing test rows; test keeps the train rows; a rerun replaces that stage's rows and manifest section).
# Goal: run one stage of the study.
def main(stage):
    started = pd.Timestamp.now()
    if stage == 'test':
        carried_cells = read_carried(OUT_MANIFEST.read_text(), Path('NOTES.md').read_text())
    raw = load_markets_csv()
    seen_files = sorted(Path(CONFIG['seen_challenger_dir']).glob('*.json.gz'))
    assert seen_files, f"no seen-Challenger trade files in {CONFIG['seen_challenger_dir']}"
    seen_tickers = {f.name.removesuffix('.json.gz') for f in seen_files}
    atp_raw, chal_raw = raw[raw.tour == 'ATP'], raw[raw.tour == 'Challenger']
    seen_events = set(chal_raw[chal_raw.ticker.isin(seen_tickers)].event)
    if stage == 'train':
        atp_raw = atp_raw[(atp_raw.date >= CONFIG['train_start']) & (atp_raw.date <= CONFIG['train_end'])]
        chal_raw = chal_raw[chal_raw.event.isin(seen_events)]
        sources = {'ATP': atp_raw, 'Challenger': chal_raw}
    else:
        atp_raw = atp_raw[atp_raw.date >= CONFIG['test_start']]
        chal_raw = chal_raw[~chal_raw.event.isin(seen_events)]
        sources = {'ATP': atp_raw, 'Challenger': chal_raw, 'WTA': load_wta_markets()}
    kept, drops = {}, {}
    for tour, contracts in sources.items():
        kept[tour], drops[tour] = eligible_contracts(contracts)
    contracts = pd.concat(kept.values(), ignore_index=True)
    tapes, tape_rows, inputs = {}, {}, [f'- ATP tape {ATP_TRADES}, markets {MARKETS_CSV} (series ATP and ATPCHALLENGER), WTA lists {WTA_LISTS}']
    for tour, source in kept.items():
        tickers = set(source.ticker)
        if tour == 'ATP':
            last, prints, read, kept_rows = aggregate_chunks(atp_chunks(), tickers)
        else:
            folder = {'Challenger': CHALLENGER_DIR, 'WTA': WTA_DIR}[tour]
            files = seen_files if (tour == 'Challenger' and stage == 'train') else sorted(folder.glob('*.json.gz'))
            files = [f for f in files if f.name.removesuffix('.json.gz') in tickers]
            where = CONFIG['seen_challenger_dir'] if (tour == 'Challenger' and stage == 'train') else folder
            inputs.append(f'- {tour} tape: {len(files)} ticker files from {where} ({len(tickers)} tickers of kept events)')
            last, prints, read, kept_rows = aggregate_chunks(json_chunks(files), tickers)
        tapes[tour], tape_rows[tour] = (last, prints), (read, kept_rows)
    tours = build_tour_tables(contracts, tapes, list(kept))
    tables = {tour: (v[0], v[1]) for tour, v in tours.items()}
    if stage == 'train':
        tables['pooled (ATP + seen Challenger)'] = (pd.concat([tables[t][0] for t in tables]), pd.concat([tables[t][1] for t in tables], ignore_index=True))
    cells = all_cells(tables, stage)
    if stage == 'train':
        main_rows = cells[(cells.tour == 'pooled (ATP + seen Challenger)') & (cells.stratum == 'all') & (cells.variant == 'main')]
        carried = carry_rule(main_rows)
        old = pd.read_csv(OUT_CELLS) if OUT_CELLS.exists() else cells.iloc[0:0]
        write_cells(pd.concat([cells, old[old.stage == 'test']], ignore_index=True))
        OUT_MANIFEST.write_text(manifest_text(stage, tours, inputs, drops, carried, tape_rows))
        print(OUT_MANIFEST.read_text())
        pd.set_option('display.width', 250)
        print(main_rows.sort_values('z', ascending=False).head(12)[['regime', 'band', 'side', 'units', 'events', 'gross', 'fee', 'net', 'net_lo', 'net_hi', 'z']].round(2).to_string())
    else:
        for column, name in (('p', 'holm_p_carried'), ('boot_t_p', 'bt_holm_p_carried')):
            cells[name] = family_holm(cells, carried_cells, column)  # only testable cells are tested (pre-registration)
            cells[name + '_ungated'] = family_holm(cells, carried_cells, column, gate=False)  # the version run first, kept for comparison
        table = verdict_table(cells, carried_cells)
        table_ungated = verdict_table(cells, carried_cells, '_ungated')
        old = pd.read_csv(OUT_CELLS)
        write_cells(pd.concat([old[old.stage != 'test'], cells], ignore_index=True))
        text = OUT_MANIFEST.read_text()
        train_part = text.split('\n# Tape study manifest (test stage)')[0].rstrip('\n') + '\n'  # a rerun replaces the test section
        OUT_MANIFEST.write_text(train_part + '\n' + manifest_text(stage, tours, inputs, drops, None, tape_rows, verdict_lines(table)))
        print('\n'.join(verdict_lines(table)))
        print('WITHOUT the testable gate:\n' + '\n'.join(verdict_lines(table_ungated)))
    print(f'runtime {(pd.Timestamp.now() - started).total_seconds():.0f} s')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--stage', choices=['train', 'test'], required=True)
    main(parser.parse_args().stage)
    sys.exit(0)
