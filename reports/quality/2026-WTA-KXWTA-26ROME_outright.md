# 2026-WTA-KXWTA-26ROME: outright quality checks

- Markets: 38; hourly grid points: 242
- Sum of tight quotes (gap < 0.10): points with a tight quote 232; median sum of midpoints 0.768; bid side (sum of bids <= 1) failing points 5; ask side (sum of asks >= 1) failing points 0, share of points skipped 0.744: FAIL
- Candle times strictly increasing: PASS
- Settled-No markets with last tight midpoint <= 0.02 at close (35 checked, 2 unscored): FAIL; failing: KXWTA-26ROME-CIR
