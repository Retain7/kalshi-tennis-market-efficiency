# 2026-ATP-KXATP-26MONTRE: outright quality checks

- Markets: 46; hourly grid points: 316
- Sum of tight quotes (gap < 0.10): points with a tight quote 313; median sum of midpoints 1.005; bid side (sum of bids <= 1) failing points 5; ask side (sum of asks >= 1) failing points 0, share of points skipped 1.000: FAIL
- Candle times strictly increasing: PASS
- Settled-No markets with last tight midpoint <= 0.02 at close (45 checked, 0 unscored): FAIL; failing: KXATP-26MONTRE-ETC, KXATP-26MONTRE-COL
