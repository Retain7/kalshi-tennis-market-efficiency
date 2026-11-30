# 2026-WTA-KXWTA-26BEIJIN: outright quality checks

- Markets: 32; hourly grid points: 191
- Sum of tight quotes (gap < 0.10): points with a tight quote 183; median sum of midpoints 0.985; bid side (sum of bids <= 1) failing points 27; ask side (sum of asks >= 1) failing points 3, share of points skipped 0.571: FAIL
- Candle times strictly increasing: PASS
- Settled-No markets with last tight midpoint <= 0.02 at close (26 checked, 5 unscored): FAIL; failing: KXWTA-26BEIJIN-SHN, KXWTA-26BEIJIN-GOL
