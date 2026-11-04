# Phase 2: Price swings (description only)

Code: `src/swings.py` (`python -m src.swings`). Table: `data/clean/swings.csv`. Chart: `figures/phase2_swings.png`. Choices: D22.

## Summary
- **A typical match moves the favorite's price about 50 cents from low to high** (range median 50, 25th to 75th percentile 33 to 67) and crosses 0.50 about **1.5 times** (median 1; 48% of matches never cross, 24% cross 3 or more times).
- **The pre-match price explains most of what can be explained, and it is not much.** How close the favorite's price is to 0.50 accounts for 6% of the variation in crossings and 15% of the variation in range. Surface, format, rating gap, serve strength and individual players add under 0.3 points of R-squared together.
- **Individual players add nothing detectable** (128 players with 15+ matches; permutation p = 0.54 for crossings, 0.21 for range).
- Nothing here is a strategy; it is a baseline for how much a price moves.

## Definitions
Measured on the **pre-match favorite's** price (the side above 50% 30 minutes before play), from the start of play until the last minute the combined mid is between 0.05 and 0.95 (afterwards the match is decided and the price just runs to 0 or 1). A crossing counts only once the price is at least **5 cents** past 0.50 on the other side (`CROSS` in the code). 3,255 matches.

## Results
| Favorite's pre-match price | Matches | Average crossings | Average range (cents) | Share of time above 0.50 |
|---|---|---|---|---|
| 50-55% | 395 | 2.27 | 57.6 | 56% |
| 55-60% | 550 | 2.10 | 57.4 | 68% |
| 60-65% | 562 | 1.76 | 55.4 | 74% |
| 65-70% | 485 | 1.51 | 52.0 | 80% |
| 70-80% | 709 | 1.21 | 47.2 | 86% |
| 80-100% | 554 | 0.70 | 33.6 | 95% |

- **Baseline:** one standard deviation (0.11) more favored means 0.6 fewer crossings and an 8-cent smaller range. Even-money matches cross about 2.3 times; heavy favorites 0.7 times.
- **What else explains it (n = 2,894 with all variables):**
| Variables added in order | R-squared, crossings | R-squared, range |
|---|---|---|
| Closeness to 50% | 0.062 | 0.150 |
| + surface and best-of-5 | 0.063 | 0.151 |
| + rating gap (Elo, absolute) | 0.063 | 0.151 |
| + the match's serve-point win rate (known only afterwards) | 0.064 | 0.152 |
- **Surface and format:** clay 1.65 crossings, hard 1.50, grass 1.51; best-of-5 1.36 vs best-of-3 1.59 (fewer crossings per match despite more time, because best-of-5 favorites win more reliably). None adds to the explanation once the price is known.
- **Players:** the spread of player-average residuals is 0.36 crossings against 0.36 expected by chance (p = 0.54); for range 3.6 vs 3.4 cents (p = 0.21). The most volatile and least volatile players in the list are unremarkable at these sample sizes.
- **Most of the swing is match randomness:** over 93% of the variation is not explained by anything measured before or during the match setup.

## Limits
- The window end (last minute between 0.05 and 0.95) and the serve rate use information known only afterwards; this is description, not prediction.
- R-squared values are in-sample; they are tiny, so overfitting is not the concern.
- One-minute quotes, forward-filled, so very fast reversals inside a minute are not counted as crossings.

## Questions for you (status 2026-11-03)
1. **Context:** the baseline is simple: price closeness explains most, and nothing else adds. **Question (open):** is that enough for Phase 2? (a) Yes, close it. (b) Test a nonlinear model of range and crossings (trees) to see if any interaction appears.
2. The live-logger question is moved to `docs/strategy.md` (the logger is built, `src/live.py`, and has not yet been run through a full day of matches).
