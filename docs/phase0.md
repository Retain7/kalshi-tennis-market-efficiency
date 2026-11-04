# Phase 0: Data audit

Scope: tour-level ATP match-winner markets (`KXATPMATCH`), Kalshi data and TML results downloaded 2026-10-25. Choices are in `docs/decisions.md`; reproduction in `README.md`.

## Summary
- **5,070 matches / 10,140 markets**, 2025-06-18 to 2026-10-25; every match has exactly two markets.
- **94.9%** matched to a TML result (97.3% of matches that actually started). 132 played matches are unmatched, 82 of them in October 2026 after TML's last update (2026-10-18).
- **Settlement:** 160 fair-price settlements (match never started), 133 retirements (Kalshi paid the retirer No in 132), 27 walkovers (all fair-price). Winner cross-check: 4 mismatches remain (0.08%), excluded.
- **Prices:** finest free candle is 1 minute (sparse). The full trade tape (microsecond timestamps) is also downloaded; it agrees with the candles' high/low in 100% of 28,805 sampled minutes. In play, half of jumps of 5+ cents finish within 10 seconds.
- **Cost of trading** inside the play window (main draw, n = 3,454): median spread 1 cent, median gap between the two markets 1 cent (75th pct 2, 90th pct 3); contracts traded per match median 734 thousand (10th pct 69 thousand, 90th pct 4.1 million). Chart: `figures/phase0_volume_spread.png` (log scale).
- **Fees:** `fee()` implements your formula; maximum 1.75 cents taker, 0.44 maker per contract at 50 cents.

## The Phase 1 dataset (`data/clean/phase1_matches.csv`): 3,348 matches
| Dropped | Matches |
|---|---|
| Qualifying (D9) | 1,210 |
| No TML result | 261 |
| Retirement | 132 |
| No usable play window | 85 |
| Fair-price settlement (matched) | 31 |
| Winner mismatch | 3 |
| **Kept** | **3,348** |

Kept: best-of-3 2,623, best-of-5 725; hard 2,055, clay 819, grass 474; Slams 711, Masters 997, 500s 592, 250s 1,019.

## Play window
End = price stays at 0.99/0.01; start = end minus TML `minutes` (D8). Median window 112 minutes. Against an independent activity-based start estimate the difference has quartiles -8 / -4 / +5 minutes; about 1 match in 10 differs by more than 30 minutes (rain delays and warm-ups are the likely cause). `figures/phase0_windows.png` shows 20 random matches: 17 look right, 3 differ by 30 to 90 minutes between the two estimates. Please check it.

## Limitations
- TML dates are coarse, so matching depends on a date window; 4 repeat-meeting mismatches remain.
- 17 TML matches are claimed by more than one Kalshi event (4 of them inside the 3,348-match Phase 1 set, about 0.1%), so those 4 are counted twice. There is no one-to-one rule yet; see D28.
- TML ends 2026-10-18, so October 2026 is partly unmatched.
- Play windows use information known only afterwards (D14).

## Questions for you
None open. Phase 1 results are in `docs/phase1.md`.
