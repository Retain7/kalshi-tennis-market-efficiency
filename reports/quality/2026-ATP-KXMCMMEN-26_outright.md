# 2026-ATP-KXMCMMEN-26: outright quality checks

- Markets: 12; hourly grid points: 144
- Sum of tight quotes (gap < 0.10): points with a tight quote 143; median sum of midpoints 1.070; bid side (sum of bids <= 1) failing points 34; ask side (sum of asks >= 1) failing points 0, share of points skipped 0.667: FAIL
- Candle times strictly increasing: PASS
- Settled-No markets with last tight midpoint <= 0.02 at close (11 checked, 0 unscored): PASS
