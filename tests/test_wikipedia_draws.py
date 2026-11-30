"""Tests for tdm.io.wikipedia_draws: wikitext parsing (plain and "Byes" brackets), name normalisation and draw validation."""
from tdm.io.wikipedia_draws import normalize, parse_draw, player_name, same_name, validate


def block(template, rd1, rd2=''):
    """Build a bracket template from RD1 lines (n, seed, name) and RD2 lines, mimicking Wikipedia wikitext."""
    lines = [f'{{{{{template}', '| RD1=First round']
    lines += [f'| RD1-seed{n:02d}={seed}\n| RD1-team{n:02d}={team}' for n, seed, team in rd1]
    lines += [f'| RD2-seed{n:02d}={seed}\n| RD2-team{n:02d}={team}' for n, seed, team in rd2]
    return '\n'.join(lines) + '\n}}\n'


def link(name, tail=''):
    return f"{{{{flagicon|XXX}}}} [[{name}{tail}|X Abbrev]]"


def test_player_name_link_bye_and_plain():
    assert player_name("'''{{flagicon|ITA}} [[Jannik Sinner|J Sinner]]'''") == 'Jannik Sinner'
    assert player_name('{{flagicon|USA}} [[Ann Li (tennis)|A Li]]') == 'Ann Li'  # disambiguation dropped
    assert player_name(' Bye ') == 'Bye'
    assert player_name('{{Bye}}') == 'Bye'
    assert player_name('Qualifier') == 'Qualifier'
    assert player_name('') == ''


def test_parse_plain_16_bracket_seeds_and_entry_types_and_skips_finals():
    finals = block('8TeamBracket-Tennis5', [(1, 1, link('Finalist One'))])  # finals bracket must be ignored
    rd1 = [(n, '', link(f'Player {n}')) for n in range(1, 17)]
    rd1[0] = (1, '1', link('Player 1'))
    rd1[1] = (2, 'WC', link('Player 2'))
    rd1[2] = (3, 'Q', link('Player 3'))
    rd1[3] = (4, 'LL', link('Player 4'))
    rd1[4] = (5, 'PR', link('Player 5'))
    rd1[5] = (6, 'Alt', link('Player 6'))  # not one of Q/LL/WC/PR: no entry type, no seed
    slots = parse_draw(finals + block('16TeamBracket-Compact-Tennis5', rd1))
    assert len(slots) == 16
    assert [s['slot'] for s in slots] == list(range(1, 17))
    assert slots[0]['seed'] == 1 and slots[0]['entry_type'] is None
    assert [s['entry_type'] for s in slots[1:6]] == ['WC', 'Q', 'LL', 'PR', None]
    assert slots[5]['seed'] is None
    assert not any(s['bye'] for s in slots)


def test_parse_byes_template_fills_absent_pair_with_rd2_seed_and_bye():
    # slots 1-2 and 15-16 absent in RD1: seeds 1 and 7 have byes and appear in RD2 teams 01 and 08
    rd1 = [(n, '', link(f'Player {n}')) for n in range(3, 15)]
    rd2 = [(1, '1', link('Top Seed')), (8, '7', link('Late Seed'))]
    slots = parse_draw(block('16TeamBracket-Compact-Tennis3-Byes', rd1, rd2))
    assert len(slots) == 16
    assert (slots[0]['player'], slots[0]['seed'], slots[0]['bye']) == ('Top Seed', 1, False)
    assert slots[1]['bye'] and slots[1]['player'] == 'Bye'
    assert (slots[14]['player'], slots[14]['seed']) == ('Late Seed', 7)
    assert slots[15]['bye']


def test_parse_ignores_small_qualifier_brackets_and_empty_text():
    small = block('4TeamBracket-Tennis3', [(1, '', link('A')), (2, '', link('B'))])
    assert parse_draw(small) == []
    assert parse_draw('') == []
    assert parse_draw('no brackets here') == []


def test_parse_two_blocks_keep_page_order_and_continue_slot_numbers():
    first = block('16TeamBracket-Compact-Tennis5', [(n, '', link(f'A{n}')) for n in range(1, 17)])
    second = block('16TeamBracket-Compact-Tennis5', [(n, '', link(f'B{n}')) for n in range(1, 17)])
    slots = parse_draw(first + second)
    assert [s['slot'] for s in slots] == list(range(1, 33))
    assert slots[16]['player'] == 'B1'


def test_normalize_accents_hyphen_case_and_disambiguation():
    assert normalize('Iga Świątek') == 'iga swiatek'
    assert normalize('Tseng Chun-hsin') == 'tseng chun hsin'
    assert normalize('Ann Li (tennis)') == 'ann li'
    assert normalize("  Christopher  O'Connell ") == 'christopher oconnell'
    assert normalize('') == ''


def slots_of(*names):
    return [{'slot': i + 1, 'player': n, 'bye': n == 'Bye'} for i, n in enumerate(names)]


def test_validate_good_draw_with_kalshi_pairs_and_one_missing():
    slots = slots_of('Ann A', 'Bye', 'Cat C', 'Dee D')
    kalshi = {frozenset(('cat c', 'dee d'))}
    result = validate(slots, kalshi)
    assert result['size_ok'] and result['n_byes'] == 1 and result['r1_pairs'] == 1
    assert result['kalshi_found'] == 1 and result['kalshi_missing'] == [] and result['kalshi_status'] == 'checked'
    result = validate(slots, {frozenset(('x', 'y'))})  # pair not on Kalshi
    assert result['kalshi_missing'] == ['Cat C vs Dee D'] and result['kalshi_status'] == 'no_kalshi_data'


def test_validate_pair_order_and_accent_insensitive():
    slots = slots_of('Iga Świątek', 'Ann A')
    assert validate(slots, {frozenset(('ann a', 'iga swiatek'))})['kalshi_found'] == 1


def test_validate_flags_bad_size_duplicates_bye_vs_bye_and_empty():
    result = validate(slots_of('A', 'B', 'C'), None)
    assert not result['size_ok']
    result = validate(slots_of('A', 'B', 'A', 'C'), None)
    assert result['duplicates'] == ['A']
    result = validate(slots_of('Bye', 'Bye', 'A', 'B'), None)
    assert result['bye_vs_bye'] == 1 and result['n_byes'] == 2
    assert validate(slots_of('A', 'B'), None)['kalshi_status'] == 'no_kalshi_data'
    assert validate([], None)['size_ok'] is False
    assert validate(slots_of('A', 'B'), set())['kalshi_status'] == 'no_kalshi_data'  # empty Kalshi window


def test_parse_combined_seed_and_entry_type_and_wiki_markup():
    rd1 = [(n, '', link(f'Player {n}')) for n in range(1, 17)]
    rd1[0] = (1, '<small>20/WC</small>', link('Player 1'))
    rd1[1] = (2, '&nbsp;', link('Player 2'))
    slots = parse_draw(block('16TeamBracket-Compact-Tennis5', rd1))
    assert (slots[0]['seed'], slots[0]['entry_type']) == (20, 'WC')
    assert (slots[1]['seed'], slots[1]['entry_type']) == (None, None)


def test_same_name_middle_names_and_short_first_names():
    assert same_name('Daniel Vallejo', 'Adolfo Daniel Vallejo')
    assert same_name('Dan Evans', 'Daniel Evans') and same_name('Daniel Evans', 'Dan Evans')  # symmetric, also at equal token count
    assert same_name('Ann Li', 'ann li')
    assert not same_name('Ann Li', 'Ann Lee')
    assert not same_name('Wang Xinyu', 'Wang Xiyu')
    assert not same_name('', 'Ann Li')


def test_validate_matches_kalshi_name_with_middle_name():
    kalshi = {frozenset(('adolfo daniel vallejo', 'grigor dimitrov'))}
    assert validate(slots_of('Daniel Vallejo', 'Grigor Dimitrov'), kalshi)['kalshi_found'] == 1
