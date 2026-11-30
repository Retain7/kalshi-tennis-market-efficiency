# 2026-ATP-KXATP-26ROME: outright quality checks

- Markets: 36; hourly grid points: 264
- Sum of tight quotes (gap < 0.10): points with a tight quote 262; median sum of midpoints 1.240; bid side (sum of bids <= 1) failing points 24; ask side (sum of asks >= 1) failing points 0, share of points skipped 1.000: FAIL
- Candle times strictly increasing: PASS
- Settled-No markets with last tight midpoint <= 0.02 at close (35 checked, 0 unscored): FAIL; failing: KXATP-26ROME-KHA
