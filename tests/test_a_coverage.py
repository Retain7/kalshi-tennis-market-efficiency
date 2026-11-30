"""Tests for the A5-A7 helpers in tdm.analysis.a_coverage: tournament keys, match-to-outright linking, draw-release record, tier labels."""
import pandas as pd

from tdm.analysis import a_coverage as cov


def test_place_key_aligns_outright_and_match_names():
    assert cov.place_key('2026 ATP Madrid Open') == cov.place_key('ATP Madrid') == 'madrid'
    assert cov.place_key('2026 ATP Monte-Carlo Masters') == cov.place_key('ATP Monte Carlo') == 'monte carlo'
    assert cov.place_key("2026 US Open Men's Singles") == cov.place_key('US Open Men Singles') == 'us open'  # Slam keeps 'open'
    assert cov.place_key('ATP Almaty round of 32') == 'almaty'
    assert cov.place_key('Nitto ATP Singles Finals') == cov.place_key('ATP World Tour Finals Men Singles Group A') == 'season finals'
    assert cov.place_key('Next Gen ATP Finals Men Singles') != 'season finals'
    assert cov.place_key('') == '' and cov.place_key(None) == ''


def test_match_tournament_skips_qualifying_and_undated_rules():
    ok = {'rules_secondary': 'refers to the Van Assche vs Kovacevic professional tennis match in the 2026 ATP Winston Salem Round Of 32 after a ball has been played.'}
    assert cov.match_tournament(ok) == ('2026', 'winston salem')
    qual = {'rules_secondary': 'refers to x vs y professional tennis match in the 2026 ATP Rome Qualification Round 1 after a ball has been played.'}
    assert cov.match_tournament(qual) is None
    assert cov.match_tournament({'rules_secondary': 'originally scheduled for Aug 1, 2025 after a ball has been played.'}) is None
    assert cov.match_tournament({'rules_secondary': None}) is None


def test_link_matches_by_name_not_date_and_reasons():
    g = pd.DataFrame({'tour': ['ATP', 'ATP', 'WTA'], 'level': ['1000', '1000', 'Slam'], 'title': ['ATP Rome Winner', 'ATP Paris Winner', 'x'],
                      'sub_title': ['2026 ATP Rome', '2026 ATP Paris', 'On Feb 22, 2025'],
                      'close_date': pd.to_datetime(['2026-05-15', '2026-11-01', '2025-02-22'])}, index=['E_ROME', 'E_PARIS', 'E_OLD'])
    mt = pd.DataFrame({'ticker': ['a', 'b', 'c'], 'event': ['m1', 'm1', 'm2'], 'tour': ['ATP'] * 3, 'year': ['2026'] * 3, 'key': ['rome', 'rome', 'madrid'],
                       'match_date': pd.to_datetime(['2026-05-06', '2026-05-06', '2026-04-22'])})
    out = cov.link_matches(g, mt).set_index('event')
    assert (out.match_events['E_ROME'], out.match_markets['E_ROME']) == (1, 2)  # Madrid market inside the date window is not linked
    assert out.first_match['E_ROME'] == pd.Timestamp('2026-05-06')
    assert out.unmatched_reason['E_PARIS'] == 'no match market names this tournament and year'
    assert out.unmatched_reason['E_OLD'] == 'no match markets on disk before 2025-06-18'


def test_draw_release_first_open_and_blanks():
    d = pd.DataFrame({'event': ['S', 'S', 'S', 'M'], 'ticker': list('abcd'),
                      'open': ['2026-02-06T15:00:00Z', '2026-02-06T23:59:00Z', '2026-02-07T00:00:00Z', '2026-03-01T10:00:00Z']})
    g = pd.DataFrame({'level': ['Slam', '1000']}, index=['S', 'M'])
    out = cov.draw_release(d, g).set_index('event')
    assert out.markets_open_first_day['S'] == 2 and out.markets_total['S'] == 3  # 00:00 next UTC day is the boundary, not counted
    assert out.first_open['S'].startswith('2026-02-06T15:00')
    assert out.draw_size['S'] == 128 and pd.isna(out.draw_size['M'])
    assert out.listing_round.isna().all() and out.draw_release_date.isna().all()


def test_tour_level_labels():
    assert cov.tour_level('Wimbledon Men Singles Winner', 'KXATP') == ('ATP', 'Slam')
    assert cov.tour_level('WTA Madrid Winner', 'KXWTA') == ('WTA', '1000')
    assert cov.tour_level('ATP Hamburg Finals: X vs Y', 'KXATP') == ('ATP', '500')
    assert cov.tour_level('ATP Stockholm Winner', 'KXATP') == ('ATP', '250')
    assert cov.tour_level('WTA Eastbourne Winner', 'KXWTA') == ('WTA', '500') and cov.tour_level('ATP Eastbourne Winner', 'KXATP') == ('ATP', '250')  # same place, different tier by tour


def test_match_tournament_primary_rules_fallback_french_open_and_dubai():
    fo = {'rules_primary': 'If Jannik Sinner advances past the semifinal in the 2025 French Open Men Singles, then the market resolves to Yes.', 'rules_secondary': ''}
    assert cov.match_tournament(fo) == ('2025', 'french open')
    dubai = {'rules_primary': 'If Clara Tauson is a 2025 winner of the semifinal of WTA Dubai, then the market resolves to Yes.', 'rules_secondary': ''}
    assert cov.match_tournament(dubai) == ('2025', 'dubai')
    qual = {'rules_primary': 'If X advances past the round of 128 in the 2025 French Open Qualifying Men Singles, then the market resolves to Yes.'}
    assert cov.match_tournament(qual) is None
    # a 2026 outright winner market ('wins the 2026 French Open professional tennis tournament') has no 'in the <year>' and names no match
    assert cov.match_tournament({'rules_primary': 'If X wins the 2026 French Open professional tennis tournament, then the market resolves to Yes.', 'rules_secondary': ''}) is None
    # the primary text of an 'originally scheduled' market names no tournament either
    aug = 'If A wins the A vs B professional tennis match originally scheduled for Aug 29, 2025 after a ball has been played, then x'
    assert cov.match_tournament({'rules_primary': aug, 'rules_secondary': ''}) is None


def test_link_by_event_and_milestone_us_open_and_event_level():
    mt = pd.DataFrame({'event': ['E1', 'E1', 'E2', 'E2', 'E3', 'E3', 'E4'], 'year': [None, None, '2025', None, None, None, '2025'],
                       'key': [None, None, 'us open', None, None, None, 'toronto']})
    out = cov.link_by_event_and_milestone(mt, {'E1'})
    assert list(out.key[:4]) == ['us open'] * 4 and out.key[4:6].isna().all() and out.key[6] == 'toronto'  # E1 by milestone, E2 by its named market, E3 stays unlinked
    assert list(out.year[:2]) == ['2025', '2025'] and pd.isna(out.year[4])
    assert mt.key.isna().sum() == 5  # input untouched
    # a milestone event never overrides a market that already names another tournament
    mt2 = pd.DataFrame({'event': ['E1', 'E1'], 'year': ['2025', None], 'key': ['toronto', None]})
    assert list(cov.link_by_event_and_milestone(mt2, {'E1'}).key) == ['toronto', 'toronto']
    assert cov.link_by_event_and_milestone(mt.iloc[0:0], {'E1'}).empty


def test_match_table_french_open_dates_and_milestone(tmp_path, monkeypatch):
    from tdm.io import kalshi_match, kalshi_milestones as kms
    fo = dict(ticker='KXFOMEN-25AAABBB-AAA', event_ticker='KXFOMEN-25AAABBB', yes_sub_title='A', close_time='2025-05-26T10:00:00Z', _tour='ATP',
              rules_primary='If A advances past the round of 128 in the 2025 French Open Men Singles, then x', rules_secondary='')
    us = dict(ticker='KXATPMATCH-25AUG24CCCDDD-CCC', event_ticker='KXATPMATCH-25AUG24CCCDDD', yes_sub_title='C', close_time='2025-08-24T20:00:00Z', _tour='ATP',
              rules_primary='If C wins the C vs D professional tennis match originally scheduled for Aug 24, 2025 after a ball has been played, then x', rules_secondary='')
    monkeypatch.setattr(kalshi_match, 'match_market_lists', lambda: {fo['ticker']: fo, us['ticker']: us})
    table = pd.DataFrame({'event_ticker': [us['event_ticker']], 'tour': ['ATP'], 'round': ['Round Of 128'], 'players': ['C vs D'], 'tournament_name': ['US Open Singles'],
                          'start_date': ['2025-08-24T15:00:00Z']})
    path = tmp_path / 'ms.csv'
    table.to_csv(path, index=False)
    monkeypatch.setattr(kms, 'OUT', path)
    out = cov.match_table().set_index('ticker')
    assert out.loc[fo['ticker'], 'match_date'] == pd.Timestamp('2025-05-26') and out.loc[fo['ticker'], 'key'] == 'french open'  # no date in ticker: close date
    assert out.loc[us['ticker'], 'match_date'] == pd.Timestamp('2025-08-24') and out.loc[us['ticker'], 'key'] == 'us open'
