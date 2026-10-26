import numpy as np
import pandas as pd

from src.players import boot_means, player_rows


def test_two_players_have_opposite_residuals():
    """Each jump gives the gainer and his opponent exactly opposite residuals and price moves."""
    r = player_rows()
    a = r.groupby(["event_ticker", "t"]).resid.sum().abs().max()
    assert a < 1e-9


def test_boot_means_point_estimate_is_plain_mean():
    d = pd.DataFrame({"event_ticker": list("aabbc"), "resid": [1.0, 3.0, 2.0, 2.0, 5.0]})
    pt, draws = boot_means(d, {"all": np.ones(5, bool)}, boot=50)
    assert abs(pt["all"] - 2.6) < 1e-12 and draws.shape == (50, 1)
