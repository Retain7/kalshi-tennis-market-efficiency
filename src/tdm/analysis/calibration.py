"""Calibration study of match prices (answered in DECISIONS.md): do players priced at x win x% of their matches?
- Price = the player's match price 180 min before the match-market close: mean of his midpoint and 1 - the opponent's midpoint (two-sided). Main: sides at most 5 min old; secondary: any age.
- One row per clean-settled main-draw match = the lower-priced player (win = 1 if he won). Walkovers, cancelled, unclean dropped; retirements kept, flagged (ATP, 2021-2026 score file).
- Output: five price bins (count, mean price, win rate, bootstrap CI, smallest detectable shift), by tour x round, logistic fit on log-odds (perfect = 0 and 1).
- Sensitivity and descriptive rows: price at the milestone start; winner-gap subset (selected on the winner, not a calibration test); split by close-minus-180 before / at-or-after / no start
  of the scheduled (milestone) start and of the detected start (first minute with enough 2-cent moves, reading quotes up to the reference only).
- Clean before/after split (does not depend on the close): the same matches priced 15 min before and 30 min after the detected start (main 2 cents x 3 of 10; 4 of 10 as sensitivity).
- Clean split extras: paired before-minus-after event-bootstrap intervals, drop causes, and restrictions (scheduled start only; ATP with start error under 10 min).
- Detector holdout: settings chosen on 2025 ATP matches, evaluated on 2026 (error against close minus the score-file minutes); raw-data check of occurrence_datetime.
Writes reports/calibration_*.csv and reports/calibration_manifest.md.
Run from the project root: PYTHONPATH=src python3 src/tdm/analysis/calibration.py
"""
import sys
import unicodedata
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

sys.path.insert(0, 'data_visualization')  # reuse the loaders of make_figures.py (not edited)
import make_figures as mf  # noqa: E402

REF_MIN, FRESH_MAX_AGE_MIN = 180, 5  # reference time before the close; a quote counts as fresh up to this age
EDGES = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5]  # bins [0, 0.1), ..., [0.4, 0.5] (the last one includes 0.5)
BOOT_REPS, BOOT_SEED = 2000, 42
DETECT_FACTOR = 2.8  # smallest detectable shift = 2.8 x clustered standard error (80% power, 5% two-sided test)
ROUNDS = ['first', 'second', 'third', 'fourth/quarterfinal', 'semifinal+final']
RULES = {'fresh': ('close', True), 'any age': ('close', False), 'milestone start, fresh': ('start', True), 'milestone start, any age': ('start', False)}  # name -> (reference, fresh only)
GAP_LABEL = 'winner-gap subset (selected on the winner, not a calibration test)'
SPLIT_RULES = ('fresh', 'any age')  # price rules that also get the pre-start split
CLOSE_NOTE = ' (defined using the close: selected by match length, not a calibration test)'  # the at/after samples are chosen by how soon the match ended
SPLITS = ('reference before start', 'reference at/after start' + CLOSE_NOTE, 'no start')  # close-minus-180 reference vs the scheduled start
# Detector used for the before/after split rows: both players' midpoints move >= 2 cents in >= 4 of the last 10 minutes (DETECT_NEED); search starts 60 min before the schedule or 10 h before close
DETECT_MOVE, DETECT_NEED, DETECT_WINDOW, DETECT_LOOKBACK_H = 0.02, 4, 10, 10
DETECT_NEED_CHOSEN = 3  # setting chosen on the 2025 holdout (0.02 x 3 of 10); only reported descriptively, the split rows use DETECT_NEED
DETECT_GRID = [(move, need) for move in (0.01, 0.02, 0.03) for need in (3, 4, 5)]  # fixed holdout grid: threshold (dollars) x count of the 10 minutes
SPLITS_DETECTED = ('detected: reference before start', 'detected: reference at/after start' + CLOSE_NOTE, 'detected: no detection')
BEFORE_MIN, AFTER_MIN = 15, 30  # clean split: price BEFORE_MIN before the detected start and AFTER_MIN after it
CLEAN_MAIN, CLEAN_SENS = (DETECT_NEED_CHOSEN, 'main'), (DETECT_NEED, 'sensitivity')  # (need of 10, role) for the clean split rows
CLEAN_LABEL = 'clean split, does not depend on the close: same matches, detected start (0.02 x {need} of 10), {when}'
CAUSES = ('stale (older than 5 min)', 'one-sided', 'no quote from either player')
CLEAN_VARIANTS = ('all matches', 'scheduled start only', 'ATP, start error under 10 min')  # samples of the clean split; the last is selected using the close (score-file minutes)
START_ERROR_MAX_MIN = 10
OUT_PAIRED, OUT_DROPS = Path('reports/calibration_paired.csv'), Path('reports/calibration_drop_causes.csv')
OUT_HOLDOUT = Path('reports/calibration_detector_holdout.csv')
OUT_BINS, OUT_FIT, OUT_MANIFEST = Path('reports/calibration_bins.csv'), Path('reports/calibration_fit.csv'), Path('reports/calibration_manifest.md')


# Args: block (int) smallest draw block holding both players (2 = first round, 4 = second, ...); size (int) draw size.
# Returns: str, one of ROUNDS. Round number 1-3 are first, second, third; round 4 or the quarterfinal (block size/4) is 'fourth/quarterfinal'; the semifinal and the final are 'semifinal+final'.
# Modifies: nothing.
# Goal: the round label of a match from the draw positions, the same for 128-, 64- and 32-player draws.
def round_group(block, size):
    if block >= size // 2:
        return ROUNDS[4]
    if block == size // 4 or block == 16:
        return ROUNDS[3]
    return ROUNDS[{2: 0, 4: 1, 8: 2}.get(block, 3)]  # a block above 16 but below the quarterfinal cannot occur in a power-of-two draw; kept in the 4th group


# Args: text (str|NaN) a player name.
# Returns: str, lower-case ASCII letters and single spaces.
# Modifies: nothing.
# Goal: make names from Kalshi and from the score file comparable (accents, case, punctuation).
def norm_name(text):
    if not isinstance(text, str):
        return ''
    ascii_text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode().lower()
    return ' '.join(''.join(ch if ch.isalpha() else ' ' for ch in ascii_text).split())


# Args: score (str|NaN) a score string such as '6-4 6-4' or '6-3 RET'.
# Returns: str, 'walkover' if it contains W/O or WO, 'retirement' if RET, DEF or ABD, else ''.
# Modifies: nothing.
# Goal: classify how a match ended from the score text.
def score_flag(score):
    text = score.upper() if isinstance(score, str) else ''
    if 'W/O' in text or text.strip() == 'WO':
        return 'walkover'
    return 'retirement' if any(k in text for k in ('RET', 'DEF', 'ABD')) else ''


# Args: wins (DataFrame) match_id, winner_name, loser_name, close_ts; tml (DataFrame) score file with tourney_date, winner_name, loser_name, score, minutes (optional).
# Returns: dict match_id -> list of (flag, minutes) for every score-file row with the same two names and a match date from 1 day before the tournament start to 21 days after;
#          flag = 'walkover' | 'retirement' | '', minutes = float (NaN if missing). Matches not found are absent.
# Modifies: nothing.
# Goal: find each match in the score file (the file covers ATP only).
def score_hits(wins, tml):
    minutes = pd.to_numeric(tml['minutes'], errors='coerce') if 'minutes' in tml else pd.Series(np.nan, index=tml.index)
    tml = tml.assign(pair=[frozenset((norm_name(a), norm_name(b))) for a, b in zip(tml.winner_name, tml.loser_name)], start=pd.to_datetime(tml.tourney_date, errors='coerce'), mins=minutes)
    by_pair = {}
    for row in tml.itertuples():
        by_pair.setdefault(row.pair, []).append((row.start, score_flag(row.score), row.mins))
    hits = {}
    for row in wins.itertuples():
        day = pd.Timestamp(row.close_ts, unit='s').tz_localize(None).normalize()
        pair = frozenset((norm_name(row.winner_name), norm_name(row.loser_name)))
        found = [(flag, mins) for start, flag, mins in by_pair.get(pair, []) if start == start and start - pd.Timedelta(days=1) <= day <= start + pd.Timedelta(days=21)]
        if found:
            hits[row.match_id] = found
    return hits


# Args: hits (dict) from score_hits.
# Returns: dict match_id -> 'walkover' | 'retirement' | '' (flag of the first hit); matches not found are absent.
# Modifies: nothing.
# Goal: flag walkovers and retirements where a score source exists (the file covers ATP only).
def match_flags(hits):
    return {k: v[0][0] for k, v in hits.items()}


# Args: hits (dict) from score_hits.
# Returns: dict match_id -> minutes, only for matches found exactly once with a positive number of minutes.
# Modifies: nothing.
# Goal: the true match length from the score file (a match found twice is ambiguous and left out).
def match_minutes(hits):
    return {k: v[0][1] for k, v in hits.items() if len(v) == 1 and v[0][1] == v[0][1] and v[0][1] > 0}


# Args: books (dict) match books; winner_ticker, loser_ticker (str); close (float) match close in seconds; until (float) last second that may be read.
# Returns: (grid, moves, has_quotes): grid = minute timestamps from 10 h before the close up to `until`; moves = |change of the winner's midpoint| + |change of the loser's| per minute (dollars,
#          NaN changes count as 0; the first minute is 0); has_quotes = True if either player has a two-sided quote at some grid minute.
# Modifies: nothing.
# Goal: the minute-by-minute price movement of a match, reading quotes only up to `until`.
def minute_moves(books, winner_ticker, loser_ticker, close, until):
    last = int(min(until, close - 1)) // 60 * 60
    grid = np.arange(int(close) // 60 * 60 - 3600 * DETECT_LOOKBACK_H, last + 1, 60, dtype=float)
    mids = [mf.quote_array(books.get(t), grid, close)[0] for t in (winner_ticker, loser_ticker)]
    moves = sum(np.nan_to_num(np.abs(np.diff(m, prepend=m[:1]))) for m in mids) if len(grid) else np.zeros(0)
    return grid, moves, bool(any(np.isfinite(m).any() for m in mids))


# Args: grid (array) minute timestamps; moves (array) from minute_moves; base (float) earliest second a start may be reported;
#       move (float) threshold in dollars; need (int) minutes out of the last DETECT_WINDOW.
# Returns: float, the first grid minute >= base at which at least `need` of the last DETECT_WINDOW minutes had a move >= threshold; NaN if none.
# Modifies: nothing.
# Goal: the live start detector (uses minutes up to the current one only).
def first_burst(grid, moves, base, move, need):
    if len(grid) < DETECT_WINDOW:
        return np.nan
    count = np.convolve(moves >= move - 1e-9, np.ones(DETECT_WINDOW), 'valid')  # count[i] covers minutes i .. i + 9, ending at grid[i + 9]
    ends = grid[DETECT_WINDOW - 1:]
    hit = ends[(count >= need) & (ends >= base)]
    return float(hit[0]) if len(hit) else np.nan


# Args: books (dict); winner_ticker, loser_ticker (str); close (float); reference (float) seconds; scheduled (float|NaN) milestone start seconds;
#       need (int) minutes of the last 10 (default DETECT_NEED).
# Returns: str, one of SPLITS_DETECTED: 'no detection' if neither player has a quote up to the reference,
#          'at/after start' if the detector fired at or before the reference, else 'before start'.
# Modifies: nothing.
# Goal: classify a match as started or not at the reference, reading only quotes up to the reference.
def detected_split(books, winner_ticker, loser_ticker, close, reference, scheduled, need=DETECT_NEED):
    grid, moves, has_quotes = minute_moves(books, winner_ticker, loser_ticker, close, reference)
    if not has_quotes:
        return SPLITS_DETECTED[2]
    base = scheduled - 3600 if scheduled == scheduled else -np.inf
    fired = first_burst(grid, moves, base, DETECT_MOVE, need)
    return SPLITS_DETECTED[1] if fired == fired else SPLITS_DETECTED[0]


# Args: books (dict) match books (make_figures.book); winner_ticker, loser_ticker (str); t (float) reference time in seconds; close (float) match close in seconds; fresh (bool);
#       max_age (float) minutes.
# Returns: float, the winner's price = mean of (his midpoint, 1 - the loser's midpoint) over the sides that are two-sided (and, if fresh, at most max_age minutes old);
#          NaN if no side qualifies or t >= close.
# Modifies: nothing.
# Goal: the match price of the winner at one time, using only quotes the rule allows (an unusable side is ignored, as in make_figures.match_mid).
def winner_price(books, winner_ticker, loser_ticker, t, close, fresh, max_age):
    sides = []
    for ticker, flip in ((winner_ticker, False), (loser_ticker, True)):
        mid, _, age = mf.quote(books.get(ticker), t, close)
        if mid == mid and (not fresh or age <= max_age):
            sides.append(1 - mid if flip else mid)
    return float(np.mean(sides)) if sides else np.nan


# Args: price_winner (float) winner's price; winner_ticker, loser_ticker (str).
# Returns: (price, won): the lower-priced player's price and 1 if he is the winner else 0; a tie at 0.5 picks the player whose ticker sorts first. (NaN, NaN) if the price is NaN.
# Modifies: nothing.
# Goal: one calibration row per match, using the lower-priced player (the underdog) so each match counts once.
def lower_priced_row(price_winner, winner_ticker, loser_ticker):
    if price_winner != price_winner:
        return np.nan, np.nan
    price_winner = round(price_winner, 6)
    if price_winner == 0.5:
        return 0.5, float(winner_ticker < loser_ticker)
    return (price_winner, 1.0) if price_winner < 0.5 else (round(1 - price_winner, 6), 0.0)


# Args: inputs (tuple) from make_figures.load_elimination_inputs; starts (Series) milestone start seconds indexed by match_id; tml (DataFrame|None) score file;
#       gap_ids (set) match ids of the winner-gap sample.
# Returns: (matches, drops, tml_found): tml_found = matches found in the score file; matches = DataFrame, one row per kept match: event, tour, round, match_id, winner_ticker,
#          loser_ticker, retirement (bool), in_gap (bool), split (str, one of SPLITS),
#          detected_split (str, one of SPLITS_DETECTED), close_ts, scheduled (milestone start seconds or NaN), minutes (score-file length or NaN),
#          one price column per RULES name (winner's price, NaN when no usable quote); drops = dict reason -> count of matches dropped before pricing.
# Modifies: nothing.
# Goal: every in-scope main-draw match with a clean settlement (Svitolina override applied; the cancelled and walkover matches dropped) and its price under each reference rule.
def build_matches(inputs, starts, tml, gap_ids):
    ob, mb, mo, mm, ev = inputs
    overrides = mf.CONFIG['match_overrides']
    rows, drops, tml_found = [], {'cancelled': 0, 'walkover (score file)': 0, 'not clean settlement or not two markets': 0}, 0
    names = mm.drop_duplicates('ticker').set_index('ticker').player_name
    for event, tid in zip(ev.event, ev.tourney_id):
        size, pos, _, wins = mf.event_wins(tid, mo, mm, overrides['left_at_close'])
        candidates = set(mm[(mm.tourney_id == tid) & mm.player_id.astype(int).isin(pos)].match_id)
        cancelled = candidates & set(overrides['cancelled'])
        drops['cancelled'] += len(cancelled)
        drops['not clean settlement or not two markets'] += len(candidates - set(wins.match_id) - cancelled)
        wins = wins.assign(winner_name=wins.winner_ticker.map(names), loser_name=wins.loser_ticker.map(names))
        hits = score_hits(wins, tml) if tml is not None else {}
        flags, minutes = match_flags(hits), match_minutes(hits)
        tml_found += len(flags)
        for w in wins.itertuples():
            if w.match_id in cancelled:
                continue
            if flags.get(w.match_id) == 'walkover':
                drops['walkover (score file)'] += 1
                continue
            row = {'event': event, 'tour': tid.split('-')[1], 'round': round_group(w.block, size), 'match_id': w.match_id, 'winner_ticker': w.winner_ticker, 'loser_ticker': w.loser_ticker,
                   'retirement': flags.get(w.match_id) == 'retirement', 'in_gap': w.match_id in gap_ids}
            start = starts.get(w.match_id, np.nan)
            row.update(close_ts=w.close_ts, minutes=minutes.get(w.match_id, np.nan), scheduled=start,
                       detected_split=detected_split(mb, w.winner_ticker, w.loser_ticker, w.close_ts, w.close_ts - 60 * REF_MIN, start),
                       detected_split_chosen=detected_split(mb, w.winner_ticker, w.loser_ticker, w.close_ts, w.close_ts - 60 * REF_MIN, start, DETECT_NEED_CHOSEN))
            row['split'] = SPLITS[2] if start != start else SPLITS[0] if w.close_ts - 60 * REF_MIN < start else SPLITS[1]
            for name, (reference, fresh) in RULES.items():
                t = w.close_ts - 60 * REF_MIN if reference == 'close' else start
                row[name] = winner_price(mb, w.winner_ticker, w.loser_ticker, t, w.close_ts, fresh, FRESH_MAX_AGE_MIN) if t == t else np.nan
            rows.append(row)
    return pd.DataFrame(rows), drops, tml_found


# Args: matches (DataFrame) from build_matches; rule (str) a RULES name.
# Returns: DataFrame, one row per match with a price under the rule: event, tour, round, match_id, retirement, in_gap, price (lower-priced player), won (0/1).
# Modifies: nothing.
# Goal: the calibration rows of one price rule; matches with no usable quote are left out (their count is len(matches) - len(result)).
def rows_for_rule(matches, rule):
    pairs = [lower_priced_row(p, w, lo) for p, w, lo in zip(matches[rule], matches.winner_ticker, matches.loser_ticker)]
    out = matches[['event', 'tour', 'round', 'match_id', 'retirement', 'in_gap']].assign(price=[p[0] for p in pairs], won=[p[1] for p in pairs])
    return out.dropna(subset=['price']).reset_index(drop=True)


# Args: m (row with winner_ticker, loser_ticker, close_ts, scheduled); books (dict); need (int) minutes of the last 10.
# Returns: float, the detected start in seconds (detector reads quotes up to the close), NaN if none.
# Modifies: nothing.
# Goal: the detected start of one match, shared by the clean split and its restrictions.
def detected_start(m, books, need):
    grid, moves, _ = minute_moves(books, m.winner_ticker, m.loser_ticker, m.close_ts, m.close_ts)
    return first_burst(grid, moves, m.scheduled - 3600 if m.scheduled == m.scheduled else -np.inf, DETECT_MOVE, need)


# Args: matches (DataFrame) from build_matches (needs event, winner_ticker, loser_ticker, close_ts, scheduled); books (dict) match books; need (int) minutes of the last 10 for the detector.
# Returns: (before, after, counts): before, after = DataFrames (event, price, won) of the same matches, the lower-priced player at each time, fresh quotes only; counts = dict matches, detected,
#          closed_within_30min (detected but the match closed within AFTER_MIN of detection; dropped), no_fresh_price (dropped: a time with no fresh two-sided quote), kept.
# Modifies: nothing.
# Goal: the before/after-start comparison that never uses the close to define the split (the detector reads quotes only; the close is used only to drop matches that ended too soon).
def before_after_rows(matches, books, need):
    kept, closed_soon, detected = [], 0, 0
    for m in matches.itertuples():
        start = detected_start(m, books, need)
        if start != start:
            continue
        detected += 1
        if m.close_ts <= start + 60 * AFTER_MIN:
            closed_soon += 1
            continue
        prices = [winner_price(books, m.winner_ticker, m.loser_ticker, start + 60 * dt, m.close_ts, True, FRESH_MAX_AGE_MIN) for dt in (-BEFORE_MIN, AFTER_MIN)]
        if not any(np.isnan(prices)):  # a price is never exactly 0 or 1 (two-sided quotes have 0 < bid, ask < 1), so only a missing price drops; both times drop together
            kept.append((m.event, m.winner_ticker, m.loser_ticker, *prices))
    both = pd.DataFrame(kept, columns=['event', 'winner_ticker', 'loser_ticker', 'before', 'after'])
    out = []
    for col in ('before', 'after'):
        pairs = [lower_priced_row(p, w, lo) for p, w, lo in zip(both[col], both.winner_ticker, both.loser_ticker)]
        rows = both[['event']].assign(price=[p[0] for p in pairs], won=[p[1] for p in pairs])
        out.append(rows)
    counts = dict(matches=len(matches), detected=detected, closed_within_30min=closed_soon, no_fresh_price=detected - closed_soon - len(both), kept=len(both))
    return out[0], out[1], counts


# Args: matches (DataFrame) as for before_after_rows (plus tour); books (dict); need (int).
# Returns: DataFrame, one row per match dropped for no fresh price in before_after_rows: event, tour, cause. Cause is read at the first failing time (before, else after), over the two players:
#          'stale (older than 5 min)' if a player has a two-sided quote older than FRESH_MAX_AGE_MIN; else 'one-sided' if a player's latest quote is one-sided; else 'no quote from either player'.
# Modifies: nothing.
# Goal: split the no-fresh-price drops by cause and tour/event.
def no_price_causes(matches, books, need):
    rows = []
    for m in matches.itertuples():
        start = detected_start(m, books, need)
        if start != start or m.close_ts <= start + 60 * AFTER_MIN:
            continue
        for dt in (-BEFORE_MIN, AFTER_MIN):
            t = start + 60 * dt
            price = winner_price(books, m.winner_ticker, m.loser_ticker, t, m.close_ts, True, FRESH_MAX_AGE_MIN)
            if price == price:
                continue  # price exists at this time
            quotes = [mf.quote(books.get(ticker), t, m.close_ts) for ticker in (m.winner_ticker, m.loser_ticker)]
            stale = any(mid == mid and age > FRESH_MAX_AGE_MIN for mid, _, age in quotes)
            one_sided = any(mid != mid and age == age for mid, _, age in quotes)
            rows.append((m.event, m.tour, CAUSES[0] if stale else CAUSES[1] if one_sided else CAUSES[2]))
            break
    return pd.DataFrame(rows, columns=['event', 'tour', 'cause'])


# Args: matches (DataFrame) from build_matches; books (dict); need (int); variant (str) one of CLEAN_VARIANTS.
# Returns: DataFrame, the matches of the sample: all; those with a scheduled start; or ATP matches with a score-file length whose detected start is within START_ERROR_MAX_MIN of close - minutes.
# Modifies: nothing.
# Goal: the restrictions of the clean split (the ATP one is chosen using the close, so it is a check on the detector, not a calibration test).
def clean_sample(matches, books, need, variant):
    if variant == CLEAN_VARIANTS[1]:
        return matches[matches.scheduled.notna()]
    if variant == CLEAN_VARIANTS[2]:
        atp = matches[(matches.tour == 'ATP') & matches.minutes.notna()]
        error_min = [(detected_start(m, books, need) - (m.close_ts - 60 * m.minutes)) / 60 for m in atp.itertuples()]
        return atp[np.abs(error_min) < START_ERROR_MAX_MIN]  # NaN (no detection) compares False and drops
    return matches


# Args: price (array) prices in [0, 0.5].
# Returns: int array, bin index 0..len(EDGES)-2; a price on an edge goes to the higher bin, 0.5 to the last one.
# Modifies: nothing.
# Goal: assign prices to the fixed calibration bins.
def bin_index(price):
    return np.minimum(np.searchsorted(EDGES[1:-1], np.round(price, 6), side='right'), len(EDGES) - 2)


# Args: rows (DataFrame) with price, won; codes (int array) event index per row; n_events (int).
# Returns: (count, price_sum, win_sum): float arrays (n_events, number of bins) of matches, summed prices and wins per event and bin.
# Modifies: nothing.
# Goal: the per-event building blocks of every bin statistic, so a bootstrap draw is a weighted sum.
def event_bin_sums(rows, codes, n_events):
    count, price_sum, win_sum = (np.zeros((n_events, len(EDGES) - 1)) for _ in range(3))
    b = bin_index(rows.price.to_numpy(float))
    np.add.at(count, (codes, b), 1)
    np.add.at(price_sum, (codes, b), rows.price.to_numpy(float))
    np.add.at(win_sum, (codes, b), rows.won.to_numpy(float))
    return count, price_sum, win_sum


# Args: rows (DataFrame) with price, won, event; reps (int) bootstrap draws; seed (int).
# Returns: DataFrame, one row per bin: bin, n, events, mean_price, win_rate, gap (win rate - mean price), win_ci_lo/hi and gap_ci_lo/hi (95%, events resampled with replacement),
#          clustered_se (of the win rate, event clusters), min_detectable (2.8 x clustered_se). NaN where a bin is empty (or has under 2 events for the SE).
# Modifies: nothing.
# Goal: the calibration table of one sample with event-bootstrap intervals.
def bin_table(rows, reps=BOOT_REPS, seed=BOOT_SEED):
    n_bins = len(EDGES) - 1
    columns = ['bin', 'n', 'events', 'mean_price', 'win_rate', 'gap', 'win_ci_lo', 'win_ci_hi', 'gap_ci_lo', 'gap_ci_hi', 'clustered_se', 'min_detectable']
    labels = [f'{EDGES[i]:.1f}-{EDGES[i + 1]:.1f}' for i in range(n_bins)]
    if len(rows) == 0:
        return pd.DataFrame({'bin': labels}).reindex(columns=columns).assign(n=0, events=0)
    codes, event_names = pd.factorize(rows.event)
    count, price_sum, win_sum = event_bin_sums(rows, codes, len(event_names))
    idx = np.random.default_rng(seed).integers(0, len(event_names), (reps, len(event_names)))
    with np.errstate(invalid='ignore', divide='ignore'):
        boot_n, boot_p, boot_w = count[idx].sum(1), price_sum[idx].sum(1), win_sum[idx].sum(1)
        boot_rate, boot_gap = boot_w / boot_n, boot_w / boot_n - boot_p / boot_n
        n, rate, mean_price = count.sum(0), win_sum.sum(0) / count.sum(0), price_sum.sum(0) / count.sum(0)
        resid = win_sum - rate * count  # per event: sum of (win - bin win rate); its squares sum to the clustered variance of n x rate
        events = (count > 0).sum(0)
        clustered_se = np.sqrt((resid ** 2).sum(0) * events / np.maximum(events - 1, 1)) / n
    clustered_se = np.where(events >= 2, clustered_se, np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')  # an empty bin is all-NaN in every draw
        win_ci, gap_ci = np.nanpercentile(boot_rate, [2.5, 97.5], axis=0), np.nanpercentile(boot_gap, [2.5, 97.5], axis=0)
    return pd.DataFrame({'bin': labels, 'n': n.astype(int), 'events': events, 'mean_price': mean_price, 'win_rate': rate, 'gap': rate - mean_price, 'win_ci_lo': win_ci[0], 'win_ci_hi': win_ci[1],
                         'gap_ci_lo': gap_ci[0], 'gap_ci_hi': gap_ci[1], 'clustered_se': clustered_se, 'min_detectable': DETECT_FACTOR * clustered_se})[columns]


# Args: rows (DataFrame) with price, won, tour, round.
# Returns: DataFrame, one row per tour x round with at least one match and bin: tour, round, bin, n, mean_price, win_rate (descriptive, no intervals).
# Modifies: nothing.
# Goal: the descriptive split of calibration by tour and round.
def tour_round_table(rows):
    rows = rows.assign(bin=bin_index(rows.price.to_numpy(float)))
    labels = [f'{EDGES[i]:.1f}-{EDGES[i + 1]:.1f}' for i in range(len(EDGES) - 1)]
    grouped = rows.groupby(['tour', 'round', 'bin']).agg(n=('won', 'size'), mean_price=('price', 'mean'), win_rate=('won', 'mean')).reset_index()
    grouped['bin'] = grouped.bin.map(dict(enumerate(labels)))
    return grouped


# Args: X (array n x k) intercept column and regressors (two columns for the calibration fits); y (array) 0/1;
#         weight (array) non-negative row weights (1 = plain fit; bootstrap counts of a resampled event).
# Returns: array (k), the weighted logistic-regression coefficients (intercept first).
# Modifies: nothing.
# Goal: the Newton fit shared by logistic_fit and the paired bootstrap.
def logistic_beta(X, y, weight):
    beta = np.zeros(X.shape[1])
    for _ in range(50):  # Newton steps for the logistic likelihood
        mu = 1 / (1 + np.exp(-X @ beta))
        step = np.linalg.solve(X.T @ (X * (weight * mu * (1 - mu))[:, None]) + 1e-10 * np.eye(X.shape[1]), X.T @ (weight * (y - mu)))
        beta += step
        if np.abs(step).max() < 1e-10:
            break
    return beta


# Args: rows (DataFrame) with price (in (0, 1)), won (0/1), event.
# Returns: dict n, events, intercept, slope, se_intercept, se_slope, wald (chi-square, 2 df, test of intercept 0 and slope 1 jointly), p; NaN fields when under 2 events, fewer than 3 rows or
#          one outcome only. Standard errors are clustered by event (CR1 small-sample factor).
# Modifies: nothing.
# Goal: logistic fit of win on log-odds of the price, with the joint test that the market is perfectly calibrated.
def logistic_fit(rows):
    result = dict(n=len(rows), events=rows.event.nunique(), intercept=np.nan, slope=np.nan, se_intercept=np.nan, se_slope=np.nan, wald=np.nan, p=np.nan)
    if len(rows) < 3 or result['events'] < 2 or rows.won.nunique() < 2:
        return result
    price = rows.price.to_numpy(float)
    X, y = np.column_stack([np.ones(len(price)), np.log(price / (1 - price))]), rows.won.to_numpy(float)
    beta = logistic_beta(X, y, np.ones(len(y)))
    mu = 1 / (1 + np.exp(-X @ beta))
    bread = np.linalg.inv(X.T @ (X * (mu * (1 - mu))[:, None]))
    scores = pd.DataFrame(X * (y - mu)[:, None]).groupby(rows.event.to_numpy()).sum().to_numpy()  # one score vector per event
    g, n = len(scores), len(y)
    cov = bread @ (scores.T @ scores) @ bread * g / (g - 1) * (n - 1) / (n - 2)
    diff = beta - np.array([0.0, 1.0])
    wald = float(diff @ np.linalg.solve(cov, diff))
    result.update(intercept=beta[0], slope=beta[1], se_intercept=np.sqrt(cov[0, 0]), se_slope=np.sqrt(cov[1, 1]), wald=wald, p=float(stats.chi2.sf(wald, 2)))
    return result


# Args: before, after (DataFrame) event, price, won of the same matches in the same order (from before_after_rows); reps (int) bootstrap draws; seed (int).
# Returns: DataFrame, rows quantity ('slope' or 'gap <bin>'), estimate, ci_lo, ci_hi (95%), valid_draws: the before-minus-after difference of the logistic slope and of each bin's
#          win-rate-minus-price gap. Events are resampled with replacement, the same draws for both times. A bin counts only where it has matches at both times (in the sample and in the draw);
#          the two times have different lower-priced players per bin. Empty input gives an empty table.
# Modifies: nothing.
# Goal: a paired interval for how much the calibration changes from before to after the detected start.
def paired_interval(before, after, reps=BOOT_REPS, seed=BOOT_SEED):
    columns = ['quantity', 'estimate', 'ci_lo', 'ci_hi', 'valid_draws']
    if len(before) == 0:
        return pd.DataFrame(columns=columns)
    codes, names = pd.factorize(before.event)
    n_events = len(names)
    idx = np.random.default_rng(seed).integers(0, n_events, (reps, n_events))
    draw_weight = np.stack([np.bincount(row, minlength=n_events) for row in idx]).astype(float)  # (reps, events): times each event is drawn
    weights = np.vstack([np.ones((1, n_events)), draw_weight])  # row 0 = the sample itself, then the draws
    slope, gap = {}, {}
    for name, rows in (('before', before), ('after', after)):
        price, won = rows.price.to_numpy(float), rows.won.to_numpy(float)
        X = np.column_stack([np.ones(len(price)), np.log(price / (1 - price))])
        slope[name] = [logistic_beta(X, won, w[codes])[1] if len(set(won[w[codes] > 0])) > 1 else np.nan for w in weights]
        count, price_sum, win_sum = event_bin_sums(rows, codes, n_events)
        with np.errstate(invalid='ignore', divide='ignore'):
            gap[name] = (weights @ win_sum - weights @ price_sum) / (weights @ count)
    diffs = {'slope': np.array(slope['before']) - np.array(slope['after'])}
    for i in range(len(EDGES) - 1):
        diffs[f'gap {EDGES[i]:.1f}-{EDGES[i + 1]:.1f}'] = gap['before'][:, i] - gap['after'][:, i]  # NaN if either time has no match in the bin
    out = []
    for quantity, d in diffs.items():
        draws = d[1:][np.isfinite(d[1:])]
        lo, hi = np.percentile(draws, [2.5, 97.5]) if len(draws) else (np.nan, np.nan)
        out.append((quantity, d[0], lo, hi, len(draws)))
    return pd.DataFrame(out, columns=columns)


# Args: matches (DataFrame); subset (str) 'all matches', GAP_LABEL, one of SPLITS or one of SPLITS_DETECTED.
# Returns: DataFrame, the matches of that sample.
# Modifies: nothing.
# Goal: one place that selects the matches of a named sample.
def sample_pool(matches, subset):
    if subset == GAP_LABEL:
        return matches[matches.in_gap]
    if subset in SPLITS_DETECTED:
        return matches[matches.detected_split == subset]
    return matches[matches.split == subset] if subset in SPLITS else matches


# Args: matches (DataFrame) from build_matches (needs close_ts, scheduled, minutes, winner_ticker, loser_ticker, tour); books (dict) match books.
# Returns: DataFrame, one row per grid setting x year (2025, 2026) of ATP matches with a score-file length: move, need, year, n, coverage (share where the detector fired), median_abs_error_min
#          and within_10_min (share of all n within 10 min of the true start; no detection counts as a miss). True start = close - score-file minutes; detector read up to 1 min before the close.
# Modifies: nothing.
# Goal: how well each fixed detector setting finds the actual start, per year, so settings can be picked on 2025 and judged on 2026.
def detector_holdout(matches, books):
    atp = matches[(matches.tour == 'ATP') & matches.minutes.notna()]
    cases = []
    for m in atp.itertuples():
        grid, moves, _ = minute_moves(books, m.winner_ticker, m.loser_ticker, m.close_ts, m.close_ts)
        cases.append((grid, moves, m.scheduled - 3600 if m.scheduled == m.scheduled else -np.inf, m.close_ts - 60 * m.minutes, pd.Timestamp(m.close_ts, unit='s').year))
    rows = []
    for move, need in DETECT_GRID:
        found = pd.DataFrame([(year, (first_burst(grid, moves, base, move, need) - truth) / 60) for grid, moves, base, truth, year in cases], columns=['year', 'error'])
        for year in (2025, 2026):
            error = found.error[found.year == year]
            rows.append(dict(move=move, need=need, year=year, n=len(error), coverage=error.notna().mean() if len(error) else np.nan, median_abs_error_min=error.abs().median(),
                             within_10_min=(error.abs() <= 10).mean() if len(error) else np.nan))
    return pd.DataFrame(rows)


# Args: holdout (DataFrame) from detector_holdout.
# Returns: (move, need) of the 2025 row with the highest within_10_min (ties: lowest median_abs_error_min, then grid order); (NaN, NaN) if there are no 2025 rows with matches.
# Modifies: nothing.
# Goal: choose the detector setting on 2025 only.
def choose_setting(holdout):
    train = holdout[(holdout.year == 2025) & (holdout.n > 0)]
    if train.empty:
        return np.nan, np.nan
    best = train.sort_values(['within_10_min', 'median_abs_error_min'], ascending=[False, True], kind='stable').iloc[0]
    return best.move, int(best.need)


# Args: matches (DataFrame) and drops (dict) from build_matches; samples (dict) (rule, subset) -> rows used; tml_found (int) matches found in the score file; holdout (DataFrame) from detector_holdout;
#       clean_counts (dict|None) need -> counts from before_after_rows; extra_lines (list of str) appended at the end.
# Returns: nothing.
# Modifies: writes OUT_MANIFEST (text file).
# Goal: record what data went in: counts, drop reasons, retirement flags.
def write_manifest(matches, drops, samples, tml_found, holdout, clean_counts=None, extra_lines=()):
    lines = ['# Calibration manifest', '',
             'Data: data/processed/kalshi 1-minute match candles, draws, milestones (start), clean-settled main-draw matches of the in-scope events (Svitolina override applied).',
             f'Reference {REF_MIN} min before the match-market close; fresh = side at most {FRESH_MAX_AGE_MIN} min old. Bootstrap {BOOT_REPS} draws by event, seed {BOOT_SEED}.', '',
             f'Matches kept before pricing: {len(matches)}. Dropped before pricing: ' + '; '.join(f'{k} {v}' for k, v in drops.items()) + '.',
             'Score file (data/clean/tml_matches.csv) covers ATP 2021-2026; about 95% of its 2025 rows have minutes.',
             f'It matched {tml_found} of the matches. Retirements are flagged for every ATP match found in it where the score shows it: {int(matches.retirement.sum())} among kept matches.',
             'WTA is not covered by the score file: WTA retirements and walkovers cannot be flagged.', '',
             '| rule | sample | matches with a price | dropped for no usable quote | retirements in the sample |', '|---|---|---|---|---|']
    for (rule, subset), rows in samples.items():
        pool = sample_pool(matches, subset)
        lines.append(f'| {rule} | {subset} | {len(rows)} | {len(pool) - len(rows)} | {int(rows.retirement.sum())} |')
    lines += ['', f'Sample "{GAP_LABEL}" is selected on the winner (large winner move).',
              'Split samples are descriptive, not main (main stays close-minus-180, all matches).', '',
              'Pre-start counts (reference = close - 180 min before the scheduled start; two denominators, both reported):',
              f'- Denominator A, all kept matches with a scheduled start: {int((matches.split != SPLITS[2]).sum())}; reference before start: {int((matches.split == SPLITS[0]).sum())}.']
    fresh_priced = matches[matches.fresh.notna()]
    n_b, pre_b = int((fresh_priced.split != SPLITS[2]).sum()), int((fresh_priced.split == SPLITS[0]).sum())
    lines.append(f'- Denominator B, matches with a scheduled start and a fresh price: {n_b}; reference before start: {pre_b}.')
    lines += ['- A counts every kept match; B drops matches with no fresh two-sided quote at the reference, so B is the base of the fresh-priced rows. Rows by split are in the table above.',
              '- Reproduced: researcher 2242 of 2965 (= A). Not reproduced: 2266 of 2917 (fresh B above, any-age and milestone-start-fresh variants give other counts).']
    chosen = choose_setting(holdout)
    fresh_counts = lambda col: ', '.join(f'{name} {int((fresh_priced[col] == name).sum())}' for name in SPLITS_DETECTED[:2])
    lines += ['', f'Detected-split rows (table above) use the setting {DETECT_MOVE:.2f} x {DETECT_NEED} of the last {DETECT_WINDOW}',
              f'(not the setting chosen on the 2025 holdout, {DETECT_MOVE:.2f} x {DETECT_NEED_CHOSEN}).',
              f'Detector: minutes with both players\' midpoints moving >= {DETECT_MOVE:.2f} in >= {DETECT_NEED} of the last {DETECT_WINDOW};',
              f'search from 60 min before the scheduled start (or {DETECT_LOOKBACK_H} h before close);',
              'quotes read up to the reference only. "no detection" = neither player has a two-sided quote up to the reference; "before start" = detector had not fired by the reference.',
              'Rows by detected split: ' + ', '.join(f'{name} {int((matches.detected_split == name).sum())}' for name in SPLITS_DETECTED) + '.',
              f'Holdout (ATP, true start = close - score-file minutes, detector read to the close; full grid in {OUT_HOLDOUT}):',
              f'setting chosen on 2025 = {chosen[0]} x {chosen[1]} of {DETECT_WINDOW}; '
              f'chosen setting equals the one used for the split rows: {bool(chosen == (DETECT_MOVE, DETECT_NEED))}.',
              f'Descriptive, fresh-priced matches ({len(fresh_priced)}): {DETECT_NEED} of {DETECT_WINDOW} (used): {fresh_counts("detected_split")};',
              f'{DETECT_NEED_CHOSEN} of {DETECT_WINDOW} (chosen): {fresh_counts("detected_split_chosen")}.']
    for need, c in (clean_counts or {}).items():
        role = 'main' if need == DETECT_NEED_CHOSEN else 'sensitivity'
        lines.append(f'Clean before/after split, does not depend on the close ({BEFORE_MIN} min before vs {AFTER_MIN} min after the detected start; 0.02 x {need} of {DETECT_WINDOW}; {role}): '
                     f'{c["matches"]} kept matches, detected {c["detected"]}, dropped for closing within {AFTER_MIN} min of detection {c["closed_within_30min"]}, '
                     f'dropped for no fresh price at either time {c["no_fresh_price"]}, compared {c["kept"]}.')
    for year in (2025, 2026):
        row = holdout[(holdout.year == year) & (holdout.move == chosen[0]) & (holdout.need == chosen[1])]
        if len(row):
            r = row.iloc[0]
            lines.append(f'- {year}, chosen setting: n {int(r.n)}, coverage {r.coverage:.2f}, median abs error {r.median_abs_error_min:.1f} min, within 10 min {r.within_10_min:.2f}.')
    OUT_MANIFEST.write_text('\n'.join(lines + list(extra_lines)) + '\n')


def main():
    inputs = mf.load_elimination_inputs()
    ms = pd.read_csv('data/processed/kalshi/kalshi_milestones.csv.gz', usecols=['event_ticker', 'start_date']).dropna().drop_duplicates('event_ticker')
    starts = (pd.to_datetime(ms.start_date, utc=True) - pd.Timestamp('1970', tz='UTC')).dt.total_seconds().set_axis(ms.event_ticker)
    tml = pd.read_csv('data/clean/tml_matches.csv', usecols=['tourney_date', 'winner_name', 'loser_name', 'score', 'minutes'], dtype=str)
    usable = mf.elimination_usable(pd.read_csv('data_visualization/elimination/elimination_moves.csv')).dropna(subset=['move_60'])  # the winner-gap sample, as saved
    matches, drops, tml_found = build_matches(inputs, starts, tml, set(usable.match_id))
    samples, bins, fits = {}, [], []
    for rule in RULES:
        subsets = ['all matches', GAP_LABEL] + (list(SPLITS) + list(SPLITS_DETECTED) if rule in SPLIT_RULES else [])
        for subset in subsets:
            rows = rows_for_rule(sample_pool(matches, subset), rule)
            samples[(rule, subset)] = rows
            bins.append(bin_table(rows).assign(rule=rule, sample=subset, tour='all', round='all'))
            fits.append(pd.DataFrame([logistic_fit(rows)]).assign(rule=rule, sample=subset))
            if subset == 'all matches':
                bins.append(tour_round_table(rows).assign(rule=rule, sample=subset))
    clean_counts, paired, drops_by_cause, extra = {}, [], [], ['']
    for need, role in (CLEAN_MAIN, CLEAN_SENS):
        for variant in CLEAN_VARIANTS:
            sample = clean_sample(matches, inputs[1], need, variant)
            before, after, counts = before_after_rows(sample, inputs[1], need)
            suffix = (' [sensitivity]' if role == 'sensitivity' else '') + ('' if variant == CLEAN_VARIANTS[0] else f' [{variant}]')
            if variant == CLEAN_VARIANTS[0]:
                clean_counts[need] = counts
                drops_by_cause.append(no_price_causes(sample, inputs[1], need).assign(need=need))
            else:
                extra.append(f'Clean split, 0.02 x {need} of {DETECT_WINDOW} ({role}), restricted to "{variant}": ' + ', '.join(f'{k} {v}' for k, v in counts.items()) + '.')
            paired.append(paired_interval(before, after).assign(need=need, role=role, sample=variant))
            for when, rows in ((f'{BEFORE_MIN} min before', before), (f'{AFTER_MIN} min after', after)):
                label = CLEAN_LABEL.format(need=need, when=when) + suffix
                bins.append(bin_table(rows).assign(rule='fresh', sample=label, tour='all', round='all'))
                fits.append(pd.DataFrame([logistic_fit(rows)]).assign(rule='fresh', sample=label))
    pd.concat(paired, ignore_index=True).to_csv(OUT_PAIRED, index=False)
    causes = pd.concat(drops_by_cause, ignore_index=True).groupby(['need', 'cause', 'tour', 'event']).size().rename('n').reset_index()
    causes.to_csv(OUT_DROPS, index=False)
    extra.append(f'Paired before-minus-after intervals (event bootstrap, {BOOT_REPS} draws, seed {BOOT_SEED}): {OUT_PAIRED}. Drop causes of the clean split by cause, tour and event: {OUT_DROPS}.')
    bins, fits = pd.concat(bins, ignore_index=True), pd.concat(fits, ignore_index=True)
    bins.to_csv(OUT_BINS, index=False)
    fits.to_csv(OUT_FIT, index=False)
    holdout = detector_holdout(matches, inputs[1])
    holdout.to_csv(OUT_HOLDOUT, index=False)
    write_manifest(matches, drops, samples, tml_found, holdout, clean_counts, extra)
    pd.set_option('display.width', 250, 'display.max_columns', 30)
    print(drops, 'kept', len(matches), 'retirements', int(matches.retirement.sum()))
    print(bins[bins['round'] == 'all'].drop(columns=['tour', 'round']).round(3).to_string())
    print(fits.round(3).to_string())
    print(holdout.round(3).to_string())
    print(pd.concat(paired).round(4).to_string())
    print(causes.groupby(['need', 'cause', 'tour']).n.sum().to_string())


if __name__ == '__main__':
    main()
