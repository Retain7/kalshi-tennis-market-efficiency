"""Eligibility table (one row per event and minute) and gross violation episodes for the sum-of-asks and sum-of-No-prices rules (see PROJECT_SPEC).
- Remaining players = draw minus players eliminated at the Kalshi settlement time of the match they lost (clean Yes/No settlements only). A middle-value settlement removes only the player
  who left, at the first Wikipedia walkover mark (both play later = nobody). Locked = Kalshi milestone scheduled start of the player's first main-draw match has passed (scheduled start rule).
- Buy-Yes eligible: every remaining player is listed (open <= t < close, quoted) and locked. Buy-No eligible: at least 2 remaining listed players have a bid.
- Violation episode = run of consecutive violating minutes, counted per event and per round (round at the first minute). Counts only; no p-values, no fees, no model.
- For the 6 events with a manual draw release time, the same counts with every player locked at that time (reports/b9_release_counts.csv).
- Freshness: each quote's age = minutes since its last candle row. An episode is 'fresh' at limit L when every quote used in every minute of it is at most L minutes old (main count L = 5);
  'any' counts all episodes.
- Quoted definitions side by side: 'listed' (any snapshot), 'two-sided' (bid > 0 and ask < $1) and 'fresh two-sided' (two-sided and changed within FRESH_MAIN_MIN minutes). Manual overrides
  (config match_overrides): a cancelled match is dropped; a named player who left a match with no Wikipedia mark is removed at that match's close.
- Events with too few match markets (no elimination times) get listing counts only. Run from the project root: PYTHONPATH=src python3 -m tdm.analysis.b_eligibility.
"""
import json
import re
import unicodedata
import yaml
from pathlib import Path

import numpy as np
import pandas as pd

from tdm.io import kalshi_tables as kt

REPORTS = Path('reports')
DRAWS = Path('data/processed/draws')
WALKOVER_CSV = Path('data/processed/wikipedia_walkover_times.csv')
RELEASE_CSV = Path('data/manual/draw_release_manual.csv')
OUT_TABLE = Path('data/processed/eligibility/eligibility_minute.csv.gz')
NO_ASK = 10000  # centicents: an ask of $1.00 is Kalshi's empty-ask value (no one sells), so that Yes leg is not tradable
SETTLE_YES = 10000  # settle_value of a Yes-settled market in centicents; a match settles cleanly only as {0, SETTLE_YES}
FRESH_MAIN_MIN = 5  # main freshness limit in minutes (user decision on old quotes)
FRESH_LIMITS = range(1, 11)  # limits of the sensitivity table, minutes
FRESHNESS_OUT = Path('data_visualization/eligibility/freshness_by_minutes.csv')
MIN_MATCH_COVERAGE = 0.5  # events with fewer main-draw match markets than this share of (non-bye players - 1) have no usable elimination times
QUOTED_OUT = REPORTS / 'b8_quoted_definitions.csv'
TABLE_COLUMNS = ['event', 'status', 't', 'round_size', 'n_remaining', 'n_listed', 'n_remaining_listed', 'n_remaining_two_sided', 'n_remaining_fresh_two_sided', 'n_remaining_locked',
                 'buy_yes_eligible', 'buy_yes_eligible_two_sided', 'buy_yes_eligible_fresh_two_sided', 'buy_no_eligible', 'n_no_legs', 'sum_ask', 'sum_bid',
                 'yes_violation', 'no_violation', 'yes_max_age', 'no_max_age']
ROUND_SIZE = {'final': 2, 'semifinal': 4, 'quarterfinal': 8}
BEFORE_FIRST, NO_FINAL_MARKET, FINAL_STARTED = 256, 0, 1  # special round_size codes (real rounds are 2..128)


# Args: rules (str) the match market's rules_primary text.
# Returns: int | None, players alive at the start of that round (Round Of 64 -> 64, Quarterfinal -> 8, Semifinal -> 4, Final -> 2); None if no round named.
# Modifies: nothing.
# Goal: read the round of a match market from its rules text. Accepts 'Semifinal', 'Semi-Final', 'Semi Finals', 'Quarter-Final' etc.; semi / quarter are tested before the bare 'Final',
#       and the last mention in the text wins.
def round_size(rules):
    found = re.findall(r'Round Of (\d+)|(Quarter|Semi)[\s-]?Finals?|(Finals?)\b', str(rules), re.I)
    if not found:
        return None
    number, stage, bare = found[-1]
    return int(number) if number else ROUND_SIZE[(stage + 'final').lower() if stage else 'final']


# Args: match_markets (DataFrame) with event_ticker, rules_primary; milestones (DataFrame) kalshi_milestones with event_ticker, round.
# Returns: DataFrame, match_markets with rules_primary replaced by the milestone's round text where the rules name no round (the August 2025 wording, e.g. 241 of 252 US Open men's markets).
# Modifies: nothing.
def fill_round_from_milestones(match_markets, milestones):
    ms_round = match_markets.event_ticker.map(milestones.drop_duplicates('event_ticker').set_index('event_ticker')['round'])
    return match_markets.assign(rules_primary=match_markets.rules_primary.where(match_markets.rules_primary.map(round_size).notna(), ms_round))


# Args: size (int) from round_size.
# Returns: str, readable round name.
# Modifies: nothing.
# Goal: label rounds in reports (special codes BEFORE_FIRST, NO_FINAL_MARKET, FINAL_STARTED have their own names).
def round_name(size):
    special = {BEFORE_FIRST: 'Before first match', NO_FINAL_MARKET: 'Final or later, no final market', FINAL_STARTED: 'Final started (final market exists)'}
    return special.get(int(size)) or {2: 'Final', 4: 'Semifinal', 8: 'Quarterfinal'}.get(int(size), f'Round of {int(size)}')


# Args: stamps (Series[str]) ISO UTC timestamps.
# Returns: Series[float], seconds since 1970-01-01 UTC (independent of pandas' datetime unit).
# Modifies: nothing.
def epoch_seconds(stamps):
    return (pd.to_datetime(stamps, utc=True) - pd.Timestamp('1970-01-01', tz='UTC')).dt.total_seconds()


# Args: name (str) a player name.
# Returns: str, lower case without accents (Joao == João) for matching names across Kalshi and Wikipedia.
# Modifies: nothing.
def fold_name(name):
    return unicodedata.normalize('NFKD', str(name)).encode('ascii', 'ignore').decode().lower().strip()


# Args: walkover_csv (Path) wikipedia_walkover_times.csv; overrides (dict) config match_overrides (left_at_close: match_id -> player_name).
# Returns: dict[str, (str, float | None)], match_id -> (player who left, removal time in epoch seconds; None = the match's Kalshi close).
# Modifies: nothing.
# Goal: walkover removal rule. Status 'found': the leaver (other_player, the one without the w/o mark) is removed at the first Wikipedia revision marking the walkover. 'both play later': nobody
#       left. Manual overrides (matches with no mark) are removed at the match close. The next-round-market fallback is not needed: every leaver has a mark or an override.
def load_left_at(walkover_csv, overrides):
    found = pd.read_csv(walkover_csv).query("status == 'found'")
    stamps = epoch_seconds(found.first_revision_utc)
    left_at = {m: (name, float(ts)) for m, name, ts in zip(found.match_market, found.other_player, stamps)}
    return {**left_at, **{m: (name, None) for m, name in (overrides.get('left_at_close') or {}).items()}}


# Args: match_markets (DataFrame) kalshi_markets_match rows of one event (two rows per match); draw_ids (set[int]) player ids of the main draw; cancelled (iterable[str]) match_ids that were
#       never played; left_at (dict[str, (str, float | None)]) from load_left_at; start_ts (dict[str, float]) match_id -> Kalshi milestone scheduled start (epoch seconds).
# Returns: (DataFrame, DataFrame): matches (match_id, close_ts, size) for main-draw matches; players (player_id, lock_ts, elim_ts), lock_ts = earliest scheduled start of the player's matches
#          (the match close if no start is known, and never later than the close), elim_ts = settle_ts of the match they lost (settle_value 0 against 10000; any middle-value settlement
#          eliminates nobody).
# Modifies: nothing.
# Goal: elimination and slot-lock times from match markets (lock = scheduled start). Matches with a player outside the draw (qualifying) or an unknown id are dropped. Cancelled
#       matches are dropped (no lock, no result). A leaver named in left_at (name compared without accents) is eliminated at the given time, or at close_ts when the time is None; the
#       player stays unremoved if the name is not in that match.
def match_facts(match_markets, draw_ids, cancelled=(), left_at=None, start_ts=None):
    left_at, start_ts = left_at or {}, start_ts or {}
    mm = match_markets[~match_markets.match_id.isin(cancelled)].dropna(subset=['player_id'])
    mm = mm[mm.player_id.astype(int).isin(draw_ids)]
    mm = mm[mm.groupby('match_id').ticker.transform('size') == 2]  # both players must be main-draw players with known ids
    mm = mm.assign(player_id=mm.player_id.astype(int), size=mm.rules_primary.map(round_size))
    clean = mm.groupby('match_id').settle_value.transform(lambda v: set(v) == {0, SETTLE_YES})  # a clean Yes/No settlement is exactly {0, 10000}
    leaver = mm.match_id.map(lambda m: fold_name(left_at[m][0]) if m in left_at else None)
    walked = (mm.player_name.map(fold_name) == leaver) if left_at else pd.Series(False, index=mm.index)  # the named leaver's row
    left_ts = mm.match_id.map(lambda m: left_at[m][1] if m in left_at else None).astype(float).fillna(mm.close_ts)  # None = removed at the close
    mm = mm.assign(lost=clean & (mm.settle_value == 0), elim_ts=np.where(walked, left_ts, mm.settle_ts),
                   lock_ts=np.minimum(mm.match_id.map(start_ts).fillna(mm.close_ts), mm.close_ts))
    mm['lost'] = mm.lost | walked
    matches = mm.groupby('match_id').agg(close_ts=('close_ts', 'max'), size=('size', 'first')).reset_index()
    players = mm.groupby('player_id').agg(lock_ts=('lock_ts', 'min')).join(mm[mm.lost].groupby('player_id').elim_ts.min().rename('elim_ts')).reset_index()
    return matches, players


# Args: grid (np.ndarray[int]) minute timestamps (seconds, step 60); matches (DataFrame) from match_facts.
# Returns: np.ndarray[float], per minute the round label code: BEFORE_FIRST before any match has closed (started); else the largest round size not yet past; after every linked round is
#          past: FINAL_STARTED if the smallest linked round is the final, else NO_FINAL_MARKET (the final or a later round has no market). NaN everywhere if no sizes.
# Modifies: nothing.
# Goal: the "current round" column. Rule: a round is past once more than half of its listed matches have started (closed); the label is the largest round not yet past. One late
#       straggler market cannot hold the label. Uses only closes that already happened at t (count started so far vs matches listed in the round).
def current_round(grid, matches):
    ordered = matches.dropna(subset=['size'])
    if ordered.empty:
        return np.full(len(grid), np.nan)
    label = np.full(len(grid), float(FINAL_STARTED if ordered['size'].min() == 2 else NO_FINAL_MARKET))
    for size, closes in sorted(ordered.groupby('size').close_ts, key=lambda pair: pair[0]):
        past_ts = np.sort(closes.to_numpy())[len(closes) // 2]  # time the (n // 2 + 1)-th match starts: more than half have started
        label[grid < past_ts] = size  # ascending sizes: the largest round not yet past overwrites last
    label[grid < ordered.close_ts.min()] = BEFORE_FIRST
    return label


# Args: grid (np.ndarray[int]) minute timestamps ending each minute; markets (DataFrame) with ticker, open_ts, close_ts, one row per matrix column (None for a player without market);
#       candles (dict[str, DataFrame]) ticker -> end_ts, yes_bid_c, yes_ask_c, sorted by end_ts.
# Returns: (bid, ask, age): float arrays (minutes x markets, NaN = not quoted: outside open <= t < close, before the first candle, or a null side) and a float array of the quote's age
#          in minutes (0 = the minute has its own candle row; NaN outside the window).
# Modifies: nothing.
# Goal: ASSUMPTION carry-forward rule: a minute without a candle row keeps the last known bid and ask (from the latest row at or before it) until the market's close_ts.
def quote_matrix(grid, markets, candles):
    bid = np.full((len(grid), len(markets)), np.nan, np.float32)
    ask, age = bid.copy(), bid.copy()
    for col, mk in enumerate(markets):
        if mk is None or mk['ticker'] not in candles:
            continue
        rows = candles[mk['ticker']]
        pos = ((rows.end_ts.to_numpy() - grid[0]) // 60).astype(int)
        keep = (pos >= 0) & (pos < len(grid))
        pos, rows = pos[keep], rows[keep]
        if len(pos) == 0:
            continue
        last = np.full(len(grid), -1)
        last[pos] = np.arange(len(pos))
        last = np.maximum.accumulate(last)  # index of the latest row at or before each minute (-1 = none yet)
        window = (grid >= mk['open_ts']) & (grid < mk['close_ts']) & (last >= 0)
        bid[:, col] = np.where(window, rows.yes_bid_c.to_numpy(float)[last], np.nan)
        ask[:, col] = np.where(window, rows.yes_ask_c.to_numpy(float)[last], np.nan)
        age[:, col] = np.where(window, np.arange(len(grid)) - pos[np.maximum(last, 0)], np.nan)  # minutes since the latest row
    return bid, ask, age


# Args: grid (np.ndarray[int]); bid, ask, age (np.ndarray) quote matrices from quote_matrix, one column per draw player; elim_ts, lock_ts (np.ndarray[float]) per column, inf = unknown / never.
# Returns: DataFrame, one row per minute: n_remaining, n_listed (all quoted players), n_remaining_listed, n_remaining_two_sided, n_remaining_fresh_two_sided, n_remaining_locked, buy_yes_eligible,
#          buy_yes_eligible_two_sided and _fresh_two_sided (same rule with the stricter quoted definition), buy_no_eligible, n_no_legs, sum_ask,
#          sum_bid, yes_violation, no_violation, yes_max_age / no_max_age (oldest quote among the legs used, minutes; NaN when not eligible). Prices in centicents (10000 = $1).
# Modifies: nothing.
# Goal: the eligibility and gross-violation flags. Yes rule: eligible and every remaining ask is a real ask (< $1.00) and sum of asks < $1.00. No rule: remaining listed players with a bid
#       > 0 (at least 2) and sum of bids > $1.00 (equivalent to sum of No prices < n - 1).
def eligibility(grid, bid, ask, age, elim_ts, lock_ts):
    quoted = ~np.isnan(bid) & ~np.isnan(ask)  # same-minute bid and ask both present
    remaining = grid[:, None] < elim_ts[None, :]
    locked = grid[:, None] >= lock_ts[None, :]
    n_remaining = remaining.sum(1)
    two_sided = quoted & (bid > 0) & (ask < NO_ASK)  # both sides have a real price (an empty bid is stored as 0, an empty ask as $1)
    fresh_two_sided = two_sided & (age <= FRESH_MAIN_MIN)
    def yes_ok(q):  # every remaining player quoted under definition q and locked
        return ((remaining & q & locked).sum(1) == n_remaining) & (n_remaining >= 2)
    yes_eligible = yes_ok(quoted)
    ask_real = remaining & quoted & (ask < NO_ASK)
    sum_ask = np.where(ask_real, ask, 0).sum(1)
    no_legs = remaining & quoted & (bid > 0)
    n_no = no_legs.sum(1)
    sum_bid = np.where(no_legs, bid, 0).sum(1)
    no_eligible = n_no >= 2
    yes_age = np.where(remaining & quoted, age, -1).max(1, initial=-1)  # oldest quote among remaining players (the Yes legs)
    no_age = np.where(no_legs, age, -1).max(1, initial=-1)
    return pd.DataFrame({
        't': grid, 'n_remaining': n_remaining, 'n_listed': quoted.sum(1), 'n_remaining_listed': (remaining & quoted).sum(1), 'n_remaining_locked': (remaining & locked).sum(1),
        'n_remaining_two_sided': (remaining & two_sided).sum(1), 'n_remaining_fresh_two_sided': (remaining & fresh_two_sided).sum(1),
        'buy_yes_eligible': yes_eligible,
        'buy_yes_eligible_two_sided': yes_ok(two_sided), 'buy_yes_eligible_fresh_two_sided': yes_ok(fresh_two_sided), 'buy_no_eligible': no_eligible, 'n_no_legs': n_no,
        'sum_ask': sum_ask, 'sum_bid': sum_bid,
        'yes_violation': yes_eligible & (ask_real.sum(1) == n_remaining) & (sum_ask < NO_ASK), 'no_violation': no_eligible & (sum_bid > NO_ASK),
        'yes_max_age': np.where(yes_eligible, yes_age, np.nan), 'no_max_age': np.where(no_eligible, no_age, np.nan)})


# Args: flag (np.ndarray[bool]) per consecutive minute; grid (np.ndarray[int]) minute timestamps; rounds (np.ndarray[float]) round size per minute; age (np.ndarray[float]) oldest quote used
# per minute.
# Returns: DataFrame (start_ts, end_ts, n_minutes, round_size, max_age_min), one row per run of consecutive True minutes; round_size is the round at the first minute, max_age_min the oldest
# quote used anywhere in the run.
# Modifies: nothing.
# Goal: count episodes, not minutes.
def episodes(flag, grid, rounds, age):
    padded = np.concatenate([[False], flag, [False]]).astype(int)
    starts, ends = np.flatnonzero(np.diff(padded) == 1), np.flatnonzero(np.diff(padded) == -1)  # ends are exclusive
    return pd.DataFrame({'start_ts': grid[starts], 'end_ts': grid[ends - 1] if len(ends) else [], 'n_minutes': ends - starts, 'round_size': rounds[starts],
                         'max_age_min': [age[a:b].max() for a, b in zip(starts, ends)]})


# Args: tourney_id (str); outright (DataFrame) all outright markets; candles (dict[str, DataFrame]) outright candles per ticker; match_markets (DataFrame) all match markets;
#       overrides (dict) config match_overrides; left_at, start_ts as in match_facts.
# Returns: dict with slots (list, draw file), draw_ids (list[int]), n_unknown_ids (int), columns (list, outright market row or None per draw player), grid, bid, ask, age (quote_matrix of the
#          columns), matches, players (match_facts output).
# Modifies: nothing.
# Goal: the per-event arrays shared by build_event and the outright scan (one place reads the draw, builds the minute grid and quote matrices).
def event_arrays(tourney_id, outright, candles, match_markets, overrides=None, left_at=None, start_ts=None):
    overrides = overrides or {}
    slots = json.loads((DRAWS / f'{tourney_id}.json').read_text())['slots']
    draw_ids = [s['player_id'] for s in slots if not s['bye'] and s['player_id'] is not None]
    mk = outright[outright.tourney_id == tourney_id].dropna(subset=['player_id']).drop_duplicates('player_id')
    mk = mk.assign(pid=mk.player_id.astype(int)).set_index('pid')
    columns = [mk.loc[i] if i in mk.index else None for i in draw_ids]
    grid = np.arange(-(-int(mk.open_ts.min()) // 60) * 60, int(mk.close_ts.max()) + 60, 60)
    bid, ask, age = quote_matrix(grid, columns, candles)
    matches, players = match_facts(match_markets[match_markets.tourney_id == tourney_id], set(draw_ids), overrides.get('cancelled', ()), left_at, start_ts)
    return dict(slots=slots, draw_ids=draw_ids, n_unknown_ids=sum(not s['bye'] and s['player_id'] is None for s in slots), columns=columns, grid=grid, bid=bid, ask=ask, age=age,
                matches=matches, players=players)


# Args: event (str), tourney_id (str); outright (DataFrame) all outright markets; candles (dict[str, DataFrame]) outright candles per ticker; match_markets (DataFrame) all match markets;
#       overrides (dict) config match_overrides with key cancelled (list[str]); left_at, start_ts as in match_facts; release_ts (float | None): every player locks at this
#       time instead of their own match start.
# Returns: (DataFrame, dict, DataFrame): the minute table, event facts (counts for the report), the episodes (kind yes / no).
# Modifies: nothing.
# Goal: eligibility for one event. Status 'no elimination times' (listing counts only, flags empty) when main-draw match markets cover less than MIN_MATCH_COVERAGE of the draw's matches.
def build_event(event, tourney_id, outright, candles, match_markets, overrides=None, left_at=None, start_ts=None, release_ts=None):
    arrays = event_arrays(tourney_id, outright, candles, match_markets, overrides, left_at, start_ts)
    draw_ids, n_unknown_ids, columns, grid, bid, ask, age = (arrays[k] for k in ('draw_ids', 'n_unknown_ids', 'columns', 'grid', 'bid', 'ask', 'age'))
    matches, players = arrays['matches'], arrays['players']
    coverage = len(matches) / max(len(draw_ids) - 1, 1)
    facts = {'event': event, 'draw_players': len(draw_ids), 'draw_slots_no_id': n_unknown_ids, 'players_with_outright': sum(c is not None for c in columns), 'main_matches': len(matches),
             'match_coverage': round(coverage, 3), 'quoted_cells_own_row': int(((age == 0) & ~np.isnan(bid)).sum()), 'quoted_cells_carried': int(((age > 0) & ~np.isnan(bid)).sum())}
    if coverage < MIN_MATCH_COVERAGE:
        quoted = ~np.isnan(bid) & ~np.isnan(ask)
        table = pd.DataFrame({'t': grid, 'n_listed': quoted.sum(1)}).assign(event=event, status='no elimination times').reindex(columns=TABLE_COLUMNS)
        return table, {**facts, 'status': 'no elimination times'}, pd.DataFrame()
    info = players.set_index('player_id')
    elim_ts = np.array([info.elim_ts.get(i, np.nan) for i in draw_ids], float)
    lock_ts = np.array([info.lock_ts.get(i, np.nan) for i in draw_ids], float)
    if release_ts is not None:
        lock_ts = np.full(len(draw_ids), float(release_ts))
    never_locked = np.isnan(lock_ts)
    table = eligibility(grid, bid, ask, age, np.nan_to_num(elim_ts, nan=np.inf), np.nan_to_num(lock_ts, nan=np.inf))
    rounds = current_round(grid, matches)
    table = table.assign(event=event, status='ok', round_size=rounds)[TABLE_COLUMNS]
    eps = pd.concat([episodes(table[f'{kind}_violation'].to_numpy(), grid, rounds, table[f'{kind}_max_age'].to_numpy()).assign(kind=kind) for kind in ('yes', 'no')]).assign(event=event)
    return table, {**facts, 'status': 'ok', 'players_never_locked': int(never_locked.sum()), 'players_never_eliminated': int(np.isnan(elim_ts).sum())}, eps


# Args: ok (DataFrame) minute rows of status ok (event, round_size, eligibility flags and max ages); eps (DataFrame) all episodes; limit (float) freshness limit in minutes (np.inf = any age).
# Returns: DataFrame indexed (event, round_size): yes / no eligible minutes whose quotes are all at most `limit` old, and yes / no episodes whose quotes are all at most `limit` old.
# Modifies: nothing.
# Goal: the shared count behind by_round (limit 5 and inf) and the freshness table (limits 1-10). Blank round sizes must already be filled with 0.
def counts_at_limit(ok, eps, limit):
    minutes = ok.assign(yes_eligible_minutes=ok.buy_yes_eligible.astype(bool) & (ok.yes_max_age.fillna(0) <= limit),
                        no_eligible_minutes=ok.buy_no_eligible.astype(bool) & (ok.no_max_age.fillna(0) <= limit))
    counts = minutes.groupby(['event', 'round_size'])[['yes_eligible_minutes', 'no_eligible_minutes']].sum().astype(int)
    eps = eps.reindex(columns=['event', 'kind', 'round_size', 'max_age_min'])  # also valid for an empty frame without columns
    kept = eps[eps.max_age_min <= limit]
    for kind in ('no', 'yes'):
        n_eps = kept[kept.kind == kind].groupby(['event', 'round_size']).size()
        counts = counts.join(n_eps.rename(f'{kind}_episodes'), how='left')
    return counts.fillna(0).astype(int)


# Args: table (DataFrame) concatenated minute tables of status ok; eps (DataFrame) all episodes.
# Returns: DataFrame, per event and round: minutes, eligible minutes and violation episodes for buy-Yes and buy-No; plain columns count any episode / eligible minute (any quote age),
#          '_fresh' columns count only those whose quotes are all at most FRESH_MAIN_MIN minutes old.
# Modifies: nothing.
# Goal: the by-event, by-round counts. Blank round sizes (no sizes at all) are filled with 0 so totals reconcile.
def by_round(table, eps):
    ok = table[table.status == 'ok'].fillna({'round_size': 0})
    eps = eps.fillna({'round_size': 0})
    out = ok.groupby(['event', 'round_size']).agg(minutes=('t', 'size')).join(counts_at_limit(ok, eps, np.inf)).join(counts_at_limit(ok, eps, FRESH_MAIN_MIN).add_suffix('_fresh'))
    return out.reset_index().assign(round=lambda d: d.round_size.map(round_name))


# Args: table, eps as in by_round; limits (iterable[int]) freshness limits in minutes.
# Returns: DataFrame, one row per limit and round: fresh buy-No / buy-Yes episodes, fresh eligible minutes, events with at least 1 fresh episode (either kind), and the any-age episode
# counts as reference.
# Modifies: nothing.
# Goal: the sensitivity of the episode counts to the freshness limit.
def freshness_table(table, eps, limits=FRESH_LIMITS):
    ok = table[table.status == 'ok'].fillna({'round_size': 0})
    eps = eps.fillna({'round_size': 0})
    anyage = counts_at_limit(ok, eps, np.inf)[['no_episodes', 'yes_episodes']].add_suffix('_any_age')
    rows = []
    for limit in limits:
        fresh = counts_at_limit(ok, eps, limit).join(anyage)
        fresh['has_episode'] = (fresh.no_episodes + fresh.yes_episodes) > 0
        by_size = fresh.groupby('round_size').sum().astype(int)
        by_size['events_with_episode'] = fresh.groupby('round_size').has_episode.sum()
        rows.append(by_size.drop(columns='has_episode').reset_index().assign(limit_minutes=limit))
    out = pd.concat(rows)
    return out.assign(round=out.round_size.map(round_name))[['limit_minutes', 'round_size', 'round', 'no_episodes', 'yes_episodes', 'no_eligible_minutes',
                                                                                                         'yes_eligible_minutes', 'events_with_episode', 'no_episodes_any_age', 'yes_episodes_any_age']]


# Args: table (DataFrame) concatenated minute tables of status ok with the n_remaining_* and buy_yes_eligible* columns.
# Returns: DataFrame, one row per round: minutes, remaining-player-minutes quoted under each definition (listed, two-sided, fresh two-sided) and buy-Yes eligible minutes under each.
# Modifies: nothing.
# Goal: how much the quoted definition changes the counts.
def quoted_definitions(table):
    ok = table.fillna({'round_size': 0})
    sums = ok.groupby('round_size')[['n_remaining_listed', 'n_remaining_two_sided', 'n_remaining_fresh_two_sided', 'buy_yes_eligible', 'buy_yes_eligible_two_sided',
                                     'buy_yes_eligible_fresh_two_sided']].sum().astype(int)
    return sums.join(ok.groupby('round_size').size().rename('minutes')).reset_index().assign(round=lambda d: d.round_size.map(round_name))


# Args: table (DataFrame) minute rows of one event, status ok; eps (DataFrame) that event's episodes; lock_rule (str) label.
# Returns: DataFrame, one row: yes / no episodes and eligible minutes at any quote age and fresh (at most FRESH_MAIN_MIN minutes).
# Modifies: nothing.
# Goal: comparison row (slot lock vs draw release time) for one event.
def release_row(table, eps, lock_rule):
    ok, eps = table.fillna({'round_size': 0}), eps.fillna({'round_size': 0})
    row = {'lock_rule': lock_rule}
    for name, limit in (('any', np.inf), ('fresh', FRESH_MAIN_MIN)):
        total = counts_at_limit(ok, eps, limit).sum()
        row.update({f'yes_episodes_{name}': total.yes_episodes, f'no_episodes_{name}': total.no_episodes, f'yes_eligible_minutes_{name}': total.yes_eligible_minutes,
                    f'no_eligible_minutes_{name}': total.no_eligible_minutes})
    return pd.DataFrame([row])


# Args: none. Reads reports/in_scope_events.csv, data/processed/draws, data/processed/kalshi.
# Returns: None.
# Modifies: writes data/processed/eligibility/eligibility_minute.csv.gz, reports/b9_release_counts.csv, reports/b8_quoted_definitions.csv, b8_episodes.csv, b8_by_round.csv, b8_events.csv and
#           data_visualization/eligibility/freshness_by_minutes.csv.
# Goal: run eligibility for every in-scope event.
def main():
    events = pd.read_csv(REPORTS / 'in_scope_events.csv')
    outright = pd.read_csv(kt.OUT / 'kalshi_markets_outright.csv.gz')
    candles = pd.read_csv(kt.OUT / 'kalshi_candles_outright.csv.gz', usecols=['ticker', 'end_ts', 'yes_bid_c', 'yes_ask_c']).sort_values(['ticker', 'end_ts'])
    candles = {tick: g for tick, g in candles.groupby('ticker')}
    overrides = yaml.safe_load(Path('config/default.yaml').read_text())['match_overrides']
    match_markets = pd.read_csv(kt.OUT / 'kalshi_markets_match.csv.gz', usecols=['ticker', 'event_ticker', 'tourney_id', 'match_id', 'player_id', 'player_name', 'close_ts', 'settle_ts',
                                                                                  'settle_value', 'rules_primary'])
    milestones = pd.read_csv(kt.OUT / 'kalshi_milestones.csv.gz', usecols=['event_ticker', 'round', 'start_date']).drop_duplicates('event_ticker')
    match_markets = fill_round_from_milestones(match_markets, milestones)
    start_ts = dict(zip(milestones.event_ticker, epoch_seconds(milestones.start_date)))  # scheduled start, epoch seconds (scheduled start rule)
    left_at = load_left_at(WALKOVER_CSV, overrides)
    OUT_TABLE.parent.mkdir(parents=True, exist_ok=True)
    FRESHNESS_OUT.parent.mkdir(parents=True, exist_ok=True)
    all_facts, all_eps, tables, release_rows = [], [], [], []
    manual = pd.read_csv(RELEASE_CSV)
    release_times = dict(zip(manual.event, epoch_seconds(manual.release_utc)))
    for first, row in enumerate(events.itertuples()):
        table, facts, eps = build_event(row.event, row.tourney_id, outright, candles, match_markets, overrides, left_at, start_ts)
        table.to_csv(OUT_TABLE, mode='w' if first == 0 else 'a', header=first == 0, index=False, compression='gzip')
        tables.append(table[table.status == 'ok'][['event', 'status', 't', 'round_size', 'n_remaining_listed', 'n_remaining_two_sided', 'n_remaining_fresh_two_sided', 'buy_yes_eligible',
                                                   'buy_yes_eligible_two_sided', 'buy_yes_eligible_fresh_two_sided', 'buy_no_eligible', 'yes_max_age', 'no_max_age']])
        if row.event in release_times and facts['status'] == 'ok':  # same counts with every player locked at the draw release time
            rel_table, _, rel_eps = build_event(row.event, row.tourney_id, outright, candles, match_markets, overrides, left_at, start_ts, release_times[row.event])
            both = [release_row(table, eps, 'own match start'), release_row(rel_table, rel_eps, 'draw release')]
            release_rows.append(pd.concat(both).assign(event=row.event))
        all_facts.append(facts)
        all_eps.append(eps)
        print(row.event, facts['status'], facts['match_coverage'])
    eps = pd.concat(all_eps)
    eps.to_csv(REPORTS / 'b8_episodes.csv', index=False)
    by_round(pd.concat(tables), eps).to_csv(REPORTS / 'b8_by_round.csv', index=False)
    freshness_table(pd.concat(tables), eps).to_csv(FRESHNESS_OUT, index=False)
    quoted_definitions(pd.concat(tables)).to_csv(QUOTED_OUT, index=False)
    pd.DataFrame(all_facts).to_csv(REPORTS / 'b8_events.csv', index=False)
    pd.concat(release_rows).to_csv(REPORTS / 'b9_release_counts.csv', index=False)


if __name__ == '__main__':
    main()
