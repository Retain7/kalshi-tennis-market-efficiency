"""Tests for the Markov win-probability model."""
import pandas as pd
import pytest

from src.markov import game_win, match_win, serve_probs_from_price, serve_probs_from_stats, set_win, tiebreak_win


def closed_form_game(p):
    """Known server-wins-game formula: win 4-0, 4-1, 4-2, or reach deuce (3-3) and win from there."""
    q = 1 - p
    return p**4 * (1 + 4 * q + 10 * q**2) + 20 * p**3 * q**3 * p**2 / (p**2 + q**2)


@pytest.mark.parametrize("p", [0.3, 0.5, 0.62, 0.65, 0.8])
def test_game_layer_matches_closed_form(p):
    assert game_win(p) == pytest.approx(closed_form_game(p), abs=1e-12)


def test_game_known_points():
    assert game_win(0.6, 4, 0) == 1 and game_win(0.6, 0, 4) == 0
    assert game_win(0.5, 0, 0) == pytest.approx(0.5)
    assert game_win(0.6, 3, 3) == pytest.approx(0.36 / (0.36 + 0.16))  # deuce formula p^2/(p^2+q^2)


def test_equal_serve_inputs_give_half_everywhere_pre_match():
    for p in (0.55, 0.65, 0.75):
        assert match_win(p, p, best_of=3) == pytest.approx(0.5, abs=1e-12)
        assert match_win(p, p, best_of=5, final_set="tb10") == pytest.approx(0.5, abs=1e-12)
        assert set_win(p, p, 0, 0, True) == pytest.approx(0.5, abs=1e-12)


def test_symmetry_swapping_players_flips_probability():
    assert match_win(0.68, 0.62) + match_win(0.62, 0.68) == pytest.approx(1.0, abs=1e-12)
    assert tiebreak_win(0.7, 0.6) + tiebreak_win(0.6, 0.7, a_serves_first=False) == pytest.approx(1.0, abs=1e-9)


def test_monotonic_and_best_of_5_favours_the_better_player():
    assert match_win(0.66, 0.62) > match_win(0.65, 0.62) > 0.5
    assert match_win(0.66, 0.62, best_of=5) > match_win(0.66, 0.62, best_of=3)


def test_terminal_and_partial_states():
    assert set_win(0.6, 0.6, 6, 4, True) == 1 and set_win(0.6, 0.6, 4, 6, True) == 0
    assert match_win(0.6, 0.6, 2, 0, best_of=3) == 1 and match_win(0.6, 0.6, 0, 2, best_of=3) == 0
    assert match_win(0.65, 0.65, 1, 0) > 0.5 > match_win(0.65, 0.65, 0, 1)
    assert match_win(0.65, 0.65, 1, 1) == pytest.approx(0.5, abs=1e-12)  # level at one set each, server unknown


def test_known_value_break_swing():
    # Evenly matched, 65% serve points, best of 3: winning the first set takes the match to ~75%.
    assert match_win(0.65, 0.65, 1, 0) == pytest.approx(0.75, abs=0.005)


def test_price_calibration_roundtrip_and_clamp():
    pa, pb = serve_probs_from_price(0.77, 0.64)
    assert match_win(pa, pb) == pytest.approx(0.77, abs=1e-6)
    assert (pa + pb) / 2 == pytest.approx(0.64)
    pa, pb = serve_probs_from_price(0.999, 0.64)  # unreachable price is clamped, not an error
    assert pa > pb


def test_stats_estimate_shrinks_to_average_and_has_no_lookahead():
    rows = [("A", "2025-01-01", "Hard", 1000, 700, 1000, 380, "t1")] * 3 + [("B", "2025-01-01", "Hard", 1000, 600, 1000, 300, "t1")] * 3 + [
        ("C", "2025-01-01", "Hard", 1000, 640, 1000, 360, "t1"), ("A", "2025-06-10", "Hard", 1000, 0, 1000, 0, "t2"),
        ("A", "2025-05-01", "Hard", 1000, 0, 1000, 0, "this")]
    hist = pd.DataFrame(rows, columns=["player", "date", "surface", "sp", "sw", "rp", "rw", "tourney_id"]).assign(date=lambda d: pd.to_datetime(d.date))
    pa, pb, na, nb = serve_probs_from_stats(hist, "A", "B", "Hard", pd.Timestamp("2025-06-12"), tourney_id="this")
    assert na == 3000  # the 06-10 row is inside the 5-day buffer and the 05-01 row is the same tournament: both ignored
    assert pa > pb
    pa2, pb2, na2, _ = serve_probs_from_stats(hist, "Nobody", "Nobody2", "Hard", pd.Timestamp("2025-06-12"))
    assert na2 == 0 and abs(pa2 - pb2) < 1e-12  # unknown players get the tour average


def independent_set_win(pa, pb, a_serves, advantage):
    """Reference calculation written separately from markov.py: first to 6 games with a 2-game lead, service alternating every game."""
    from functools import lru_cache

    @lru_cache(None)
    def go(ga, gb, a):
        if ga >= 6 and ga - gb >= 2:
            return 1.0
        if gb >= 6 and gb - ga >= 2:
            return 0.0
        if advantage and ga + gb >= 60:
            return 0.5
        if not advantage and ga == 6 and gb == 6:
            return tiebreak_win(pa, pb, 0, 0, a, 7)
        if not advantage and (ga == 7 or gb == 7):
            return float(ga == 7)
        won = game_win(pa) if a else 1 - game_win(pb)
        return won * go(ga + 1, gb, not a) + (1 - won) * go(ga, gb + 1, not a)
    return go(0, 0, a_serves)


def test_advantage_set_does_not_end_at_7_6():
    assert set_win(0.7, 0.5, 7, 6, True, None) < 1.0  # with no tiebreak, 7-6 is not a finished set
    assert set_win(0.7, 0.5, 7, 6, True, 7) == 1.0  # with a tiebreak it is
    for pa, pb in [(0.65, 0.60), (0.7, 0.5)]:
        assert set_win(pa, pb, 0, 0, True, None) == pytest.approx(independent_set_win(pa, pb, True, True), abs=1e-9)


def test_tiebreak_set_matches_independent_calculation_for_either_first_server():
    for first in (True, False):
        assert set_win(0.68, 0.55, 0, 0, first, 7) == pytest.approx(independent_set_win(0.68, 0.55, first, False), abs=1e-9)


def test_next_set_server_alternates_across_sets():
    from src.markov import _next_server_after_set
    assert _next_server_after_set(True, tiebreak=False) is True  # the toggled server of the next game just serves it
    assert _next_server_after_set(True, tiebreak=True) is False  # a tiebreak's first server receives first in the next set
