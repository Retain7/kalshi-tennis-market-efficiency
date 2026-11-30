# 2026-ATP-KXATP-26PARIS: outright quality checks

- Markets: 59; hourly grid points: 211
- Sum of tight quotes (gap < 0.10): points with a tight quote 210; median sum of midpoints 1.067; bid side (sum of bids <= 1) failing points 0; ask side (sum of asks >= 1) failing points 0, share of points skipped 0.991: PASS
- Candle times strictly increasing: PASS
- Settled-No markets with last tight midpoint <= 0.02 at close (58 checked, 0 unscored): FAIL; failing: KXATP-26PARIS-MED, KXATP-26PARIS-TIA, KXATP-26PARIS-DE, KXATP-26PARIS-DJO, KXATP-26PARIS-FRI, KXATP-26PARIS-HAL, KXATP-26PARIS-STR, KXATP-26PARIS-HIJ, KXATP-26PARIS-SON, KXATP-26PARIS-JAC, KXATP-26PARIS-DRO, KXATP-26PARIS-BOR, KXATP-26PARIS-VAL, KXATP-26PARIS-TIR
