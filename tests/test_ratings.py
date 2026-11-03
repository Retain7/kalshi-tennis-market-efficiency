import numpy as np
import pandas as pd

from src.ratings import elo_p, logit_fit, sweep


def _tml():
    d = pd.Timestamp
    rows = [("S1", d("2025-01-01"), d("2025-01-08"), 4, "Hard", "ann", "bob", 90.0, 0.7, 0.0, 0.0, 1),
            ("S2", d("2025-01-04"), d("2025-01-11"), 4, "Hard", "cat", "dee", 90.0, 0.6, 0.0, 0.0, 1),
            ("S3", d("2025-01-08"), d("2025-01-15"), 4, "Hard", "cat", "dee", 90.0, 0.6, 0.0, 0.0, 1)]
    return pd.DataFrame(rows, columns=["tid", "start", "end", "order", "surface", "w", "l", "minutes", "perf_w", "bp_w", "tb_w", "match_num"])


def _targets(tid):
    return pd.DataFrame([dict(event_ticker="x", tid=tid, round_order=5, surface="Hard", a="ann", b="bob")])


def test_equal_ratings_give_one_half():
    assert elo_p(0) == 0.5


def test_a_tournament_still_in_progress_is_not_used():
    """S1 (Jan 1-8) is still being played when S2 starts (Jan 4), so a match at S2 must see no S1 results; S3 (Jan 8) sees them."""
    in_progress, _ = sweep(_tml(), _targets("S2"), 0.25)
    after, _ = sweep(_tml(), _targets("S3"), 0.25)
    assert in_progress.na.iloc[0] == 0 and in_progress.ra.iloc[0] == 1500
    assert after.na.iloc[0] == 1 and after.ra.iloc[0] > 1500 > after.rb.iloc[0]


def test_logit_fit_recovers_a_slope():
    rng = np.random.default_rng(0)
    x = rng.normal(size=20000)
    y = (rng.random(20000) < 1 / (1 + np.exp(-0.7 * x))).astype(float)
    b, se = logit_fit(x[:, None], y)
    assert abs(b[0] - 0.7) < 4 * se[0]
