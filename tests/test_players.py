import numpy as np
import pandas as pd

from src.analysis import boot_means
from src.players import player_matches


def test_each_match_gives_two_mirror_rows():
    """A match's two players have opposite gaps (win rate minus price), so they sum to zero."""
    r = player_matches()
    assert r.groupby("event_ticker").resid.sum().abs().max() < 1e-9
    assert (r.groupby("event_ticker").size() == 2).all()


def test_boot_means_point_estimate_is_plain_mean():
    d = pd.DataFrame({"event_ticker": list("aabbc"), "resid": [1.0, 3.0, 2.0, 2.0, 5.0]})
    pt, draws = boot_means(d, {"all": np.ones(5, bool)}, boot=50)
    assert abs(pt["all"] - 2.6) < 1e-12 and draws.shape == (50, 1)
