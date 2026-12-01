"""Tests for src/tdm/model/bracket.py (spec 11.1 items 1-7, plus hedges and input checks). Synthetic brackets only."""
import numpy as np
import pytest

from tdm.model.bracket import hedge_ratios, reach_probs


def random_model(players, rng):
    """Random strengths -> p(i beats j) = sigmoid(theta_i - theta_j)."""
    theta = dict(zip(players, rng.normal(0, 1.2, len(players))))
    return lambda i, j: 1 / (1 + np.exp(theta[j] - theta[i]))


def titles(slots, p, **kw):
    return {i: r[-1] for i, r in reach_probs(slots, p, **kw).items()}


def test_two_players_return_p_and_complement():
    out = titles(['a', 'b'], lambda i, j: 0.7 if i == 'a' else 0.3)
    assert out['a'] == pytest.approx(0.7) and out['b'] == pytest.approx(0.3)


def test_four_players_match_closed_form():
    rng = np.random.default_rng(1)
    p = random_model('ABCD', rng)
    out = titles(['A', 'B', 'C', 'D'], p)
    assert out['A'] == pytest.approx(p('A', 'B') * (p('C', 'D') * p('A', 'C') + p('D', 'C') * p('A', 'D')))


def test_titles_sum_to_one_for_random_brackets_with_byes():
    rng = np.random.default_rng(2)
    for _ in range(200):
        size = int(rng.choice([2, 4, 8, 16, 32]))
        n_players = int(rng.integers(max(2, size // 2 + 1), size + 1)) if size > 2 else 2   # at most half the slots are byes, never two byes in a pair
        slots = [f'p{k}' for k in range(n_players)] + [None] * (size - n_players)
        slots = [slots[i] for i in rng.permutation(size)]
        assert sum(titles(slots, random_model([s for s in slots if s], rng)).values()) == pytest.approx(1.0)


def test_reach_probabilities_are_non_increasing_and_start_at_one():
    rng = np.random.default_rng(3)
    slots = [f'p{k}' for k in range(16)]
    reach = reach_probs(slots, random_model(slots, rng))
    for r in reach.values():
        assert r[0] == 1.0 and all(later <= earlier + 1e-12 for earlier, later in zip(r, r[1:]))
    assert sum(r[1] for r in reach.values()) == pytest.approx(8)       # 8 first-round winners


def test_bye_advances_the_opponent_with_probability_one():
    p = lambda i, j: 0.6 if i < j else 0.4                              # noqa: E731  (alphabetically earlier player is the favourite)
    reach = reach_probs(['a', None, 'b', 'c'], p)
    assert reach['a'][1] == 1.0 and set(reach) == {'a', 'b', 'c'}
    assert reach['a'][2] == pytest.approx(0.6)                          # a is favoured over both b and c
    assert reach['b'][2] == pytest.approx(0.6 * 0.4)                    # b wins the title by beating c (0.6) and then a (0.4)


def test_pair_of_byes_leaves_the_other_half_unopposed():
    reach = reach_probs(['a', 'b', None, None], lambda i, j: 0.5)
    assert reach['a'][-1] == pytest.approx(0.5) and reach['b'][-1] == pytest.approx(0.5)


def test_resolved_nodes_give_zero_to_eliminated_players_and_one_to_the_winner():
    rng = np.random.default_rng(4)
    slots = [f'p{k}' for k in range(8)]
    reach = reach_probs(slots, random_model(slots, rng), winners={(1, 0): 'p1', (2, 1): 'p5'})
    assert reach['p0'][1] == 0 and reach['p0'][-1] == 0                 # lost the resolved first-round match
    assert reach['p1'][1] == 1.0 and reach['p5'][2] == 1.0              # winners carry probability 1 at their node
    assert reach['p6'][2] == 0 and reach['p7'][2] == 0 and reach['p4'][2] == 0
    assert reach['p2'][1] + reach['p3'][1] == pytest.approx(1.0)
    assert sum(r[-1] for r in reach.values()) == pytest.approx(1.0)


def test_resolved_final_is_indicator():
    reach = reach_probs(['a', 'b'], lambda i, j: 0.5, winners={(1, 0): 'b'})
    assert reach['a'][-1] == 0 and reach['b'][-1] == 1.0


def test_resolved_winner_must_be_in_the_node():
    with pytest.raises(ValueError):
        reach_probs(['a', 'b', 'c', 'd'], lambda i, j: 0.5, winners={(1, 0): 'c'})


def test_bad_brackets_raise():
    for bad in (['a'], ['a', 'b', 'c'], ['a', 'a'], []):
        with pytest.raises(ValueError):
            reach_probs(bad, lambda i, j: 0.5)


def test_live_price_replaces_the_model_in_either_order():
    p = lambda i, j: 0.5                                                # noqa: E731
    assert titles(['a', 'b'], p, live={('a', 'b'): 0.9})['a'] == pytest.approx(0.9)
    assert titles(['a', 'b'], p, live={('b', 'a'): 0.9})['a'] == pytest.approx(0.1)


def test_recursion_matches_monte_carlo_within_four_standard_errors():
    rng = np.random.default_rng(5)
    slots = [f'p{k}' for k in range(8)]
    p, n = random_model(slots, rng), 100_000
    exact = titles(slots, p)
    prob = np.array([[p(i, j) for j in slots] for i in slots])         # prob[i, j] = P(i beats j) (diagonal unused)
    current = np.tile(np.arange(8), (n, 1))                             # each row is one simulated tournament
    while current.shape[1] > 1:
        left, right = current[:, 0::2], current[:, 1::2]
        current = np.where(rng.random(left.shape) < prob[left, right], left, right)
    freq = np.bincount(current[:, 0], minlength=8) / n
    for k, s in enumerate(slots):
        assert abs(freq[k] - exact[s]) < 4 * np.sqrt(exact[s] * (1 - exact[s]) / n)


def test_hedge_ratio_is_the_exact_affine_slope_and_sums_to_zero():
    rng = np.random.default_rng(6)
    slots = [f'p{k}' for k in range(8)]
    p = random_model(slots, rng)
    h = hedge_ratios(slots, p, 'p2', 'p3')                              # the live match is p2 v p3 (first round)
    assert sum(h.values()) == pytest.approx(0.0)
    low, high = titles(slots, p, live={('p2', 'p3'): 0.0}), titles(slots, p, live={('p2', 'p3'): 1.0})
    for price in (0.1, 0.35, 0.8):
        now = titles(slots, p, live={('p2', 'p3'): price})
        for s in slots:
            assert now[s] == pytest.approx(low[s] + price * h[s])       # affine in the match price
    assert h['p2'] > 0 > h['p3']
    assert h['p2'] == pytest.approx(high['p2'])                         # for a: P(title | a wins now) - 0


def test_hedge_ratio_with_other_live_prices_and_resolved_nodes():
    rng = np.random.default_rng(7)
    slots = [f'p{k}' for k in range(8)]
    p = random_model(slots, rng)
    h = hedge_ratios(slots, p, 'p4', 'p5', live={('p6', 'p7'): 0.3}, winners={(1, 0): 'p0'})
    assert h['p1'] == 0 and sum(h.values()) == pytest.approx(0.0)
