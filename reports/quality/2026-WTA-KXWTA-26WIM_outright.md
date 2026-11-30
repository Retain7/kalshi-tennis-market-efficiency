# 2026-WTA-KXWTA-26WIM: outright quality checks

- Markets: 40; hourly grid points: 794
- Sum of tight quotes (gap < 0.10): points with a tight quote 790; median sum of midpoints 1.035; bid side (sum of bids <= 1) failing points 54; ask side (sum of asks >= 1) failing points 5, share of points skipped 0.744: FAIL
- Candle times strictly increasing: PASS
- Settled-No markets with last tight midpoint <= 0.02 at close (39 checked, 0 unscored): PASS
