"""Tests for name normalization, the one piece of Phase 0 logic that is pure and easy to get wrong."""
from src.matches import norm


def test_norm_strips_accents_hyphens_case():
    assert norm("Félix Auger-Aliassime") == "felix auger aliassime"


def test_norm_dots_apostrophes_spaces():
    assert norm("  Christopher  O'Connell ") == "christopher oconnell"
    assert norm("J.J. Wolf") == "j j wolf"
