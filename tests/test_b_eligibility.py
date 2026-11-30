"""Tests for src/tdm/analysis/b_eligibility.py (B8): round parsing, elimination and lock times, carry-forward quotes, eligibility flags, episodes. No network."""
import numpy as np
import pandas as pd

from tdm.analysis import b_eligibility as be


def _match_rows(match_id, a, b, close_ts, settle_ts, value_a, value_b, rules='x Round Of 64 after a ball'):
    return [{'ticker': f'{match_id}-{p}', 'match_id': match_id, 'player_id': p, 'close_ts': close_ts, 'settle_ts': settle_ts, 'settle_value': v, 'rules_primary': rules}
            for p, v in ((a, value_a), (b, value_b))]


def test_round_size_names_and_missing():
    assert be.round_size('in the 2026 Beijing Round Of 64 after') == 64
    assert be.round_size('Quarterfinal') == 8 and be.round_size('advances past the semifinal in') == 4 and be.round_size('the Final') == 2
    for text in ['2026 ATP Paris Semi Finals after', 'Paris Semi-Final after', 'the Semifinal', 'SEMI FINAL']:
        assert be.round_size(text) == 4  # hyphen / space / plural variants must not read as Final
    assert be.round_size('Quarter-Finals') == 8 and be.round_size('Madrid Final after a ball') == 2 and be.round_size('Round of 128') == 128
    assert be.round_name(be.BEFORE_FIRST) == 'Before first match' and be.round_name(be.FINAL_STARTED).startswith('Final started')
    assert be.round_size(None) is None and be.round_size('no round here') is None  # NaN / unnamed -> None
    assert be.round_name(8) == 'Quarterfinal' and be.round_name(32.0) == 'Round of 32'


def test_fill_round_from_milestones_only_where_rules_name_no_round():
    mk = pd.DataFrame({'event_ticker': ['a', 'a', 'b', 'c'], 'rules_primary': ['Originally scheduled for Aug 24', 'Originally scheduled for Aug 24', 'x Quarterfinal y', None]})
    ms = pd.DataFrame({'event_ticker': ['a', 'b', 'b'], 'round': ['Round Of 128', 'Final', 'Final']})  # duplicated milestone rows must not duplicate markets
    out = be.fill_round_from_milestones(mk, ms)
    assert out.rules_primary.map(be.round_size).fillna(0).tolist() == [128, 128, 8, 0]  # b keeps its own rules round; c has no milestone


def test_match_facts_lock_elimination_and_filters():
    rows = _match_rows('m1', 1, 2, 100, 110, 10000, 0) + _match_rows('m2', 1, 3, 300, 310, 0, 10000, 'Round Of 32') + _match_rows('q', 4, 99, 50, 60, 10000, 0)  # 99 not in draw = qualifying
    matches, players = be.match_facts(pd.DataFrame(rows), {1, 2, 3, 4})
    assert sorted(matches.match_id) == ['m1', 'm2'] and 4 not in set(players.player_id)  # qualifying match dropped
    p = players.set_index('player_id')
    assert p.loc[1, 'lock_ts'] == 100 and p.loc[1, 'elim_ts'] == 310  # locked at first match close, out at the settlement of the lost match
    assert p.loc[2, 'elim_ts'] == 110 and np.isnan(p.loc[3, 'elim_ts']) and p.loc[3, 'lock_ts'] == 300


def test_match_facts_middle_value_tie_null_ids_and_empty():
    scalar = pd.DataFrame(_match_rows('s', 1, 2, 10, 20, 2600, 7400))
    _, players = be.match_facts(scalar, {1, 2})
    assert players.elim_ts.isna().all() and set(players.player_id) == {1, 2}  # middle-value settlement (walkover) eliminates nobody, locks still recorded
    tie = pd.DataFrame(_match_rows('t', 1, 2, 10, 20, 5000, 5000))
    assert be.match_facts(tie, {1, 2})[1].elim_ts.isna().all()  # tie eliminates nobody
    unsettled = pd.DataFrame(_match_rows('u', 1, 2, 10, 20, np.nan, np.nan))
    assert be.match_facts(unsettled, {1, 2})[1].elim_ts.isna().all()  # unsettled / NaN eliminates nobody
    nullid = pd.DataFrame(_match_rows('n', 1, None, 10, 20, 10000, 0))
    assert be.match_facts(nullid, {1, 2})[0].empty  # a match with an unknown id is dropped (not half-counted)
    assert be.match_facts(nullid.iloc[:0], {1})[0].empty


def _named(rows):
    return pd.DataFrame(rows).assign(player_name=lambda d: 'P' + d.player_id.astype(str))


def test_match_facts_cancelled_match_dropped_and_leaver_removed_at_close():
    rows = _match_rows('c', 1, 2, 10, 20, 5000, 5000) + _match_rows('w', 3, 4, 100, 110, 3400, 3400) + _match_rows('ok', 5, 6, 50, 60, 10000, 0)
    matches, players = be.match_facts(_named(rows), {1, 2, 3, 4, 5, 6}, cancelled=['c'], left_at={'w': ('P4', None)})
    p = players.set_index('player_id')
    assert set(matches.match_id) == {'w', 'ok'} and not {1, 2} & set(p.index)  # cancelled: no match, no lock, nobody removed
    assert p.loc[4, 'elim_ts'] == 100 and np.isnan(p.loc[3, 'elim_ts'])  # leaver out at close_ts (not settle_ts 110); the advancer stays
    assert p.loc[6, 'elim_ts'] == 60  # normal rule untouched
    unmatched = be.match_facts(_named(rows), {1, 2, 3, 4, 5, 6}, left_at={'w': ('Nobody', None)})[1].set_index('player_id')
    assert np.isnan(unmatched.loc[4, 'elim_ts'])  # a name not in the match removes nobody
    assert be.match_facts(_named(rows).iloc[:0], {1}, cancelled=['c'], left_at={'w': ('P4', None)})[0].empty


def test_match_facts_leaver_removed_at_wikipedia_time_accent_safe_and_start_lock():
    rows = _match_rows('w', 3, 4, 100, 110, 3400, 3400) + _match_rows('s', 1, 2, 500, 510, 10000, 0) + _match_rows('late', 5, 6, 300, 310, 10000, 0)
    named = _named(rows).assign(player_name=lambda d: d.player_name.replace({'P4': 'João'}))
    _, p = be.match_facts(named, {1, 2, 3, 4, 5, 6}, left_at={'w': ('joao', 70.0)}, start_ts={'s': 400.0, 'late': 900.0})
    p = p.set_index('player_id')
    assert p.loc[4, 'elim_ts'] == 70.0 and np.isnan(p.loc[3, 'elim_ts'])  # removed at the Wikipedia time (before close 100 and settle 110), accent ignored
    assert p.loc[1, 'lock_ts'] == 400.0  # locked at the scheduled start, not the close 500
    assert p.loc[3, 'lock_ts'] == 100  # no scheduled start known: close
    assert p.loc[5, 'lock_ts'] == 300  # a start after the close is capped at the close
    assert be.fold_name('Linda Nosková ') == 'linda noskova'
    _, late = be.match_facts(_named(rows), {1, 2, 3, 4, 5, 6}, left_at={'w': ('P4', 250.0)})  # mark after the close (Vondrousova): not removed before it is public
    assert late.set_index('player_id').loc[4, 'elim_ts'] == 250.0


def test_load_left_at_found_both_later_not_found_and_override(tmp_path):
    csv = tmp_path / 'w.csv'
    pd.DataFrame({'match_market': ['a', 'b', 'c', 'd'], 'other_player': ['A1', None, None, None], 'first_revision_utc': ['1970-01-01T00:01:40Z', None, None, None],
                  'status': ['found', 'both play later (nobody left)', 'not found', 'not found']}).to_csv(csv, index=False)
    out = be.load_left_at(csv, {'left_at_close': {'d': 'D1'}})
    assert out == {'a': ('A1', 100.0), 'd': ('D1', None)}  # b: nobody left; c: unresolved, no override, nobody removed
    assert be.load_left_at(csv, {}) == {'a': ('A1', 100.0)}


def test_eligibility_two_sided_and_fresh_two_sided_definitions():
    grid = np.array([0, 60])
    bid = np.array([[3000, 0], [3000, 3000]], float)  # player 2 has an empty bid in minute 0
    ask = np.array([[4000, 5000], [4000, 10000]], float)  # and an empty ask ($1.00) in minute 1
    age = np.array([[0, 0], [9, 0]], float)  # player 1's quote is 9 minutes old in minute 1
    out = be.eligibility(grid, bid, ask, age, np.array([np.inf, np.inf]), np.array([0, 0]))
    assert out.n_remaining_listed.tolist() == [2, 2] and out.n_remaining_two_sided.tolist() == [1, 1] and out.n_remaining_fresh_two_sided.tolist() == [1, 0]
    assert out.buy_yes_eligible.all() and not out.buy_yes_eligible_two_sided.any() and not out.buy_yes_eligible_fresh_two_sided.any()


def test_quoted_definitions_sums_by_round():
    cols = ['n_remaining_listed', 'n_remaining_two_sided', 'n_remaining_fresh_two_sided', 'buy_yes_eligible', 'buy_yes_eligible_two_sided', 'buy_yes_eligible_fresh_two_sided']
    table = pd.DataFrame([[4, 2, 1, True, False, False], [4, 3, 3, True, True, True]], columns=cols).assign(round_size=[np.nan, 8])
    out = be.quoted_definitions(table).set_index('round_size')
    assert out.loc[0, 'n_remaining_two_sided'] == 2 and out.loc[8, 'buy_yes_eligible_fresh_two_sided'] == 1 and out.minutes.sum() == 2  # blank round filled with 0


def test_match_facts_inglis_stays_in_field_after_walkover():
    rows = _match_rows('w', 1, 2, 10, 20, 2600, 7400) + _match_rows('next', 1, 3, 300, 310, 10000, 0)  # player 1 settles low in a walkover, then plays and wins
    _, players = be.match_facts(pd.DataFrame(rows), {1, 2, 3})
    p = players.set_index('player_id')
    assert np.isnan(p.loc[1, 'elim_ts']) and np.isnan(p.loc[2, 'elim_ts']) and p.loc[3, 'elim_ts'] == 310


def test_current_round_majority_rule():
    # 3 first-round matches close at 100, 200, 5000 (straggler); 1 semifinal-size pair at 300, 400
    matches = pd.DataFrame({'close_ts': [100, 200, 5000, 300, 400], 'size': [64, 64, 64, 4, 4]})
    out = be.current_round(np.array([0, 99, 100, 199, 200, 299, 300, 399, 400, 6000]), matches)
    assert out[0] == out[1] == be.BEFORE_FIRST  # before the first close (t == close counts as started)
    assert out[2] == out[3] == 64  # 1 of 3 started
    assert out[4] == out[5] == 4  # 2 of 3 started: round of 64 past although the straggler is still open
    assert out[6] == out[7] == 4  # semifinal stays until both started
    assert out[8] == out[9] == be.NO_FINAL_MARKET  # smallest linked round is 4: final unlinked
    assert np.isnan(be.current_round(np.array([0]), pd.DataFrame({'close_ts': [], 'size': []}))[0])


def test_current_round_final_linked_and_single_match():
    out = be.current_round(np.array([0, 50, 100, 101]), pd.DataFrame({'close_ts': [100], 'size': [2]}))
    assert out.tolist() == [be.BEFORE_FIRST, be.BEFORE_FIRST, be.FINAL_STARTED, be.FINAL_STARTED]  # before first match wins at the start
    out = be.current_round(np.array([0, 100, 150, 200]), pd.DataFrame({'close_ts': [100, 200], 'size': [4, 2]}))
    assert out.tolist() == [be.BEFORE_FIRST, 2, 2, be.FINAL_STARTED]  # semifinal-size match is past once it started


def test_quote_matrix_carry_forward_window_and_nulls():
    grid = np.arange(60, 60 * 8, 60)  # minutes ending 60..420
    candles = {'A': pd.DataFrame({'end_ts': [120, 300], 'yes_bid_c': [100.0, 300.0], 'yes_ask_c': [200.0, np.nan]})}
    mk = [{'ticker': 'A', 'open_ts': 60, 'close_ts': 360}, None, {'ticker': 'B', 'open_ts': 0, 'close_ts': 9999}]  # None = player without market; B has no candles
    bid, ask, age = be.quote_matrix(grid, mk, candles)
    assert np.isnan(bid[0, 0]) and bid[1, 0] == 100 and bid[2, 0] == 100 and bid[3, 0] == 100  # nothing before the first row; then carried forward
    assert bid[4, 0] == 300 and np.isnan(ask[4, 0]) and np.isnan(ask[5, 0])  # a null side is carried as null (not tradable)
    assert np.isnan(bid[5:, 0]).all()  # minute ending 360 == close_ts is outside the window
    assert age[1, 0] == 0 and age[2, 0] == 1 and age[3, 0] == 2 and age[4, 0] == 0  # own row = 0, then minutes since the last row
    assert np.isnan(age[0, 0]) and np.isnan(age[5:, 0]).all() and np.isnan(age[:, 1:]).all()  # not quoted -> no age
    assert np.isnan(bid[:, 1:]).all()


def _flags(bid, ask, elim, lock, grid=None, age=None):
    grid = np.array([0, 60]) if grid is None else grid
    age = np.zeros(np.shape(bid)) if age is None else age
    return be.eligibility(grid, np.array(bid, float), np.array(ask, float), np.array(age, float), np.array(elim, float), np.array(lock, float))


def test_eligibility_yes_violation_and_requirements():
    out = _flags([[3000, 3000], [3000, 3000]], [[4000, 5000], [4000, 6000]], [np.inf, np.inf], [0, 0])
    assert out.buy_yes_eligible.all() and out.yes_violation.tolist() == [True, False]  # 0.90 < 1, then 1.00 is not below 1
    unlocked = _flags([[3000, 3000]] * 2, [[4000, 5000]] * 2, [np.inf, np.inf], [0, 120])
    assert not unlocked.buy_yes_eligible.any() and not unlocked.yes_violation.any()  # second player not locked yet
    empty_ask = _flags([[3000, 3000]] * 2, [[4000, 10000]] * 2, [np.inf, np.inf], [0, 0])
    assert empty_ask.buy_yes_eligible.all() and not empty_ask.yes_violation.any()  # eligible but the Yes leg is not tradable
    missing = _flags([[3000, np.nan]] * 2, [[4000, 5000]] * 2, [np.inf, np.inf], [0, 0])
    assert not missing.buy_yes_eligible.any()  # a remaining player without a bid/ask pair is not listed


def test_eligibility_no_rule_and_eliminated_players():
    out = _flags([[6000, 5000, 0]] * 2, [[6100, 5100, 100]] * 2, [np.inf, np.inf, np.inf], [0, 0, 0])
    assert out.n_no_legs.tolist() == [2, 2] and out.no_violation.all() and out.buy_yes_eligible.all()  # bid 0 is no No-leg (but the player is quoted); sum of bids 1.10 > 1 -> violation
    gone = _flags([[6000, 5000, 5000]] * 2, [[6100, 5100, 5100]] * 2, [np.inf, np.inf, 30], [0, 0, 0])
    assert gone.n_remaining.tolist() == [3, 2] and gone.n_no_legs.tolist() == [3, 2]  # a player eliminated at t=30 is still in at t=0, out at t=60
    one = _flags([[6000, np.nan]] * 2, [[6100, np.nan]] * 2, [np.inf, np.inf], [0, 0])
    assert not one.buy_no_eligible.any() and not one.no_violation.any()  # needs at least 2 legs


def test_eligibility_empty_grid():
    out = be.eligibility(np.array([], int), np.zeros((0, 2)), np.zeros((0, 2)), np.zeros((0, 2)), np.array([np.inf, np.inf]), np.array([0.0, 0.0]))
    assert out.empty


def test_eligibility_max_age_of_legs_used():
    out = _flags([[6000, 5000, 0]] * 2, [[6100, 5100, 100]] * 2, [np.inf] * 3, [0, 0, 0], age=[[3, 7, 50], [1, 2, 4]])
    assert out.no_max_age.tolist() == [7, 2]  # bid-0 player is no No-leg, its age 50 is ignored
    assert out.yes_max_age.tolist() == [50, 4]  # Yes eligibility needs every remaining player, so all ages count
    off = _flags([[6000, np.nan]] * 2, [[6100, np.nan]] * 2, [np.inf, np.inf], [0, 0], age=[[3, np.nan]] * 2)
    assert off.no_max_age.isna().all() and off.yes_max_age.isna().all()  # not eligible -> NaN


def test_episodes_counts_runs_not_minutes():
    grid = np.arange(0, 600, 60)
    rounds = np.array([64, 64, 64, 64, 32, 32, 32, 32, 32, 32], float)
    age = np.array([0, 9, 0, 1, 2, 0, 0, 0, 0, 4], float)
    eps = be.episodes(np.array([1, 1, 0, 1, 1, 1, 0, 0, 0, 1], bool), grid, rounds, age)
    assert eps.n_minutes.tolist() == [2, 3, 1] and eps.start_ts.tolist() == [0, 180, 540] and eps.end_ts.tolist() == [60, 300, 540]
    assert eps.round_size.tolist() == [64, 64, 32]  # round at the first minute
    assert eps.max_age_min.tolist() == [9, 2, 4]  # oldest quote inside each run (minute 2 is outside any run)
    assert be.episodes(np.zeros(5, bool), grid[:5], rounds[:5], age[:5]).empty and be.episodes(np.array([], bool), grid[:0], rounds[:0], age[:0]).empty
    assert be.episodes(np.ones(3, bool), grid[:3], rounds[:3], age[:3]).n_minutes.tolist() == [3]  # run touching both ends


def _ok_table():
    return pd.DataFrame({'event': 'E', 'status': 'ok', 't': [0, 60, 120], 'round_size': [64.0, 64.0, np.nan], 'buy_yes_eligible': [True, False, True], 'buy_no_eligible': [True, True, True],
                         'yes_max_age': [2.0, np.nan, 8.0], 'no_max_age': [3.0, 6.0, 8.0]})


def test_by_round_counts_any_and_fresh():
    eps = pd.DataFrame({'event': ['E', 'E'], 'kind': ['no', 'yes'], 'round_size': [64.0, np.nan], 'max_age_min': [3.0, 8.0]})
    out = be.by_round(_ok_table(), eps).set_index('round')
    assert out.loc['Round of 64', 'minutes'] == 2 and out.loc['Round of 64', 'yes_eligible_minutes'] == 1 and out.loc['Round of 64', 'no_episodes'] == 1
    assert out.loc['Final or later, no final market', 'minutes'] == 1 and out.loc['Final or later, no final market', 'yes_episodes'] == 1  # blank-round minutes and episodes kept
    assert out.minutes.sum() == 3 and out[['no_episodes', 'yes_episodes']].sum().sum() == 2  # totals reconcile with the inputs
    assert out.loc['Round of 64', 'no_episodes_fresh'] == 1 and out.loc['Final or later, no final market', 'yes_episodes_fresh'] == 0  # 3 <= 5 fresh; 8 > 5 not
    assert out.loc['Round of 64', 'no_eligible_minutes_fresh'] == 1 and out.loc['Round of 64', 'no_eligible_minutes'] == 2  # minute with age 6 drops out
    assert out.loc['Final or later, no final market', 'yes_eligible_minutes'] == 1 and out.loc['Final or later, no final market', 'yes_eligible_minutes_fresh'] == 0


def test_by_round_no_episodes_at_all():
    eps = pd.DataFrame({'event': [], 'kind': [], 'round_size': [], 'max_age_min': []})
    out = be.by_round(_ok_table(), eps)
    assert out[['no_episodes', 'yes_episodes', 'no_episodes_fresh', 'yes_episodes_fresh']].sum().sum() == 0 and out.minutes.sum() == 3


def test_freshness_table_limits_and_boundary():
    eps = pd.DataFrame({'event': ['E', 'E'], 'kind': ['no', 'no'], 'round_size': [64.0, 64.0], 'max_age_min': [3.0, 5.0]})
    out = be.freshness_table(_ok_table(), eps, limits=range(1, 11))
    r64 = out[out['round'] == 'Round of 64'].set_index('limit_minutes')
    assert len(r64) == 10 and r64.no_episodes_any_age.eq(2).all()  # any-age reference does not move
    assert r64.loc[2, 'no_episodes'] == 0 and r64.loc[3, 'no_episodes'] == 1 and r64.loc[4, 'no_episodes'] == 1 and r64.loc[5, 'no_episodes'] == 2  # age == limit counts as fresh
    assert r64.loc[2, 'events_with_episode'] == 0 and r64.loc[3, 'events_with_episode'] == 1
    assert r64.loc[2, 'no_eligible_minutes'] == 0 and r64.loc[3, 'no_eligible_minutes'] == 1 and r64.loc[6, 'no_eligible_minutes'] == 2


def test_release_row_counts_any_and_fresh():
    table = pd.DataFrame({'event': 'e', 'round_size': [8.0, 8.0, np.nan], 'buy_yes_eligible': [True, True, False], 'buy_no_eligible': [True, False, False],
                          'yes_max_age': [1.0, 9.0, np.nan], 'no_max_age': [0.0, np.nan, np.nan]})
    eps = pd.DataFrame({'event': 'e', 'kind': ['yes', 'yes'], 'round_size': [8.0, 8.0], 'max_age_min': [1.0, 9.0]})
    row = be.release_row(table, eps, 'x').iloc[0]
    assert row.yes_episodes_any == 2 and row.yes_episodes_fresh == 1 and row.no_episodes_any == 0  # the 9-minute-old episode is not fresh
    assert row.yes_eligible_minutes_any == 2 and row.yes_eligible_minutes_fresh == 1 and row.no_eligible_minutes_fresh == 1
    empty = be.release_row(table.iloc[:0], pd.DataFrame(), 'x').iloc[0]
    assert empty.yes_episodes_any == 0 and empty.no_eligible_minutes_any == 0  # empty input gives zeros
