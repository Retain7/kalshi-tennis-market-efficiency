# 2026-ATP-KXATP-26USO: outright quality checks

- Markets: 48; hourly grid points: 2333
- Sum of tight quotes (gap < 0.10): points with a tight quote 2281; median sum of midpoints 1.125; bid side (sum of bids <= 1) failing points 246; ask side (sum of asks >= 1) failing points 0, share of points skipped 0.920: FAIL
- Candle times strictly increasing: PASS
- Settled-No markets with last tight midpoint <= 0.02 at close (47 checked, 0 unscored): PASS
