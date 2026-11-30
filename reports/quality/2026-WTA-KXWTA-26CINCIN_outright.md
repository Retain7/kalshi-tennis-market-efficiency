# 2026-WTA-KXWTA-26CINCIN: outright quality checks

- Markets: 55; hourly grid points: 316
- Sum of tight quotes (gap < 0.10): points with a tight quote 284; median sum of midpoints 0.935; bid side (sum of bids <= 1) failing points 2; ask side (sum of asks >= 1) failing points 8, share of points skipped 0.696: FAIL
- Candle times strictly increasing: PASS
- Settled-No markets with last tight midpoint <= 0.02 at close (54 checked, 0 unscored): FAIL; failing: KXWTA-26CINCIN-ALE, KXWTA-26CINCIN-STE, KXWTA-26CINCIN-KOS, KXWTA-26CINCIN-ANN, KXWTA-26CINCIN-TJE, KXWTA-26CINCIN-SHN, KXWTA-26CINCIN-NOS
