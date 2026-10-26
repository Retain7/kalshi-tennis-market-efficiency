# Phase 1: Calibration after big price moves

Data: 3,348 tour-level main-draw ATP matches (2025-06-18 to 2026-10-18), full Kalshi trade tape, TML results. Every choice is in `docs/decisions.md` (D15-D24). Reproduce with `README.md`. **Results are from the final, look-ahead-audited run (D23).**

## What I did
1. **Price series.** Trades from both markets of a match are merged into one price for player A (a trade in B's market at y counts as 1-y), median per 10-second cell (cells labelled by their END so a value at time T uses only trades up to T), then a trailing 60-second median to damp stray prints (D21).
2. **Event = price jump.** A jump is |p[t] - p[t-window]| of at least X cents. Nearby hits in the same direction form one event, **timed at the first crossing** (the first moment a live observer could know). Prices are oriented to the player who gained; y = 1 if he won the match. If the market is calibrated, E[y] = price.
3. **Sweep.** 4 sizes (5, 8, 10, 15 cents) x 5 windows (1, 2, 3, 5, 8 min) x 4 read delays (30, 60, 120, 180 s after detection) = 80 settings. **Primary setting, fixed before I saw any outcome results: 8 cents, 2 minutes, 60 s** (28,570 events in 3,038 matches).
4. **Statistics.** Mean(y - price) per bucket and overall, Brier score (also for the price before the jump), drift = average price change after detection, and a logistic regression of y on logit(price) (slope below 1 = overreaction, above 1 = underreaction). Confidence intervals: bootstrap resampling whole matches (300 draws; 1,000 for the primary buckets and splits).
5. **Markov model** (`src/markov.py`, tested): compared with the market at the pre-match price only, because set ends are not price jumps and the game score is unknown during play (D20, D22).

## Results (primary setting, 8 cents / 2 min / 60 s)
| Quantity | Value |
|---|---|
| Mean price vs win rate | 0.583 vs 0.582; residual **-0.05 cents**, 95% CI [-0.36, +0.29] |
| Logistic slope | **1.051**, CI [0.980, 1.119]; intercept -0.014 |
| Brier, price after the jump | 0.191 (price before the jump: 0.209; coin flip 0.25) |
| Drift after detection | +2.0 cents on average (the price keeps moving the same way) |

- **Calibration by bucket** (`figures/phase1_calibration.png`): residuals sit between -2.3 and +1.3 cents; CIs include 0 in 9 of 10 buckets (0.2-0.3 is -2.3 cents, CI [-4.5, +0.3], borderline). There is no systematic pattern across buckets.
- **Delay:** the residual is -0.15 / -0.05 / +0.24 / +0.33 cents at 30 / 60 / 120 / 180 s. So the price at one minute is calibrated, and at three minutes the gainer wins 0.3 cents more often than the price says (CI [+0.02, +0.66], barely excludes 0).
- **Whole sweep** (`figures/phase1_sweep_residual.png`, `data/clean/calibration_sweep.csv`): residual ranges from -1.8 to +0.6 cents. In 11 of 80 settings the CI sits above 0 (small underreaction) and in 7 below. Slope is 1.01 to 1.08 everywhere (CI excludes 1 from above in 5 settings, never from below). Settings are strongly overlapping and **not adjusted for multiple testing**; with 80 correlated tests a handful of "significant" cells is expected by chance. 5- and 8-minute windows were added after a first look (D24).
- **Splits** (primary): surface, best-of, favorite/underdog, closeness to 50%, tier and which side gained all give residuals within about +-0.6 cents with CIs including 0, and slopes 0.98 to 1.11 with CIs including 1. **One exception:** "reversal" jumps (a move against the previous jump within 12 minutes) have residual **-0.68 cents, CI [-1.03, -0.34]**: after a swing back, the gainer is slightly over-priced. "Move" jumps are +0.55 [-0.19, +1.23]. Small and one of many splits, so treat as a lead, not a finding.

## Is it tradable?
Not from this evidence. Calibration errors are at most about 0.3-0.7 cents with wide intervals; a taker round trip costs up to 1.75 cents of fee per trade at 50 cents (`fee()`), plus a median 1-cent combined gap (D5). Even the largest sweep deviations (~1.8 cents) are below the costs. A maker strategy faces adverse selection that this study does not measure.

## Look-ahead audit (D23) - what was wrong and fixed
Real leaks, now fixed: (1) events were timed at the jump's **peak** (future price); now the first crossing; (2) 10-second cells were labelled by their start (up to 10 s of future trades); now by their end; (3) events near the match end were dropped using the known end; now only a causal "market already at 2% / 98%" rule; (4) the pre-match price was taken at the estimated play start; now 30 minutes before it. The first biased run showed negative drift; after the fixes it is positive (+2 cents), the opposite sign, which shows how much those leaks mattered.

Sensitivity (`calibration_lookahead_checks.csv`): shifting the play start by +-20 minutes changes the residual by under 0.1 cent and slope by 0.02; dropping events near the end changes the slope to 1.02. Jumps within 3 minutes of the end alone (1,012 events) have slope 4.2 and residual +1.7 cents: those are mostly decided matches, so they stay in as a flagged group (`near_end`) rather than being filtered with future knowledge. Smoothing 1 / 3 / 6 / 9 cells: residual about 0 throughout, but drift goes -0.7 / +0.1 / +2.0 / +2.7 cents, i.e. **drift depends on the smoothing**, partly because the smoothed price lags the true move. The residuals (the calibration test) do not.

**Inherent ex-post information** that cannot be removed from a historical study: play start and end come from the final price and TML's minutes; and retirements, walkovers, fair-price settlements and mismatches are excluded using outcomes. A live trader would not know these in advance. The outcome-based exclusions are small (about 5% of matches).

## Pre-match: Markov model vs the market (n = 3,333)
Brier: market **0.203**, Markov from serve stats **0.226**, coin flip 0.250. Correlation between the two probabilities 0.71; mean absolute difference 12.5 cents. Method 1 (serve stats) and method 2 (fitted to the market) give serve-gap estimates correlating at 0.71. The market is clearly better, as expected (it uses rankings, form, injuries). Table: `data/clean/pre_match_model.csv`. The Markov model reproduces a simulated set tiebreak rate of 24% against 19.6% in real sets at a 64.5% serve rate (a 62-63% rate would match better; not re-run).

## Limitations
- **Set wins and breaks are not labelled.** Prices alone cannot count set ends (a set end moves the price a median 1.3 cents, D20), so the brief's "number of detected set-end events equals sets played" check and the set-won / break event classes are not possible. Events are generic jumps. Events per match (9.4 at the primary setting) correlate 0.54 with games played and 0.44 with sets played.
- Markov fair value is compared only before the match, not at each event.
- Qualifying matches excluded (D15); results are tour-level main draw only.
- Jump-time smoothing lag, sweep not multiple-test adjusted, and one primary setting chosen before results but on a sample that I had already looked at for volatility (D18).
- TML dates are approximate, and October 2026 matches are partly unmatched (D16).

## Open questions for you
1. Do you accept "calibrated within about 0.5 cents, below costs" as the Phase 1 answer, or do you want the "anomaly" version (moves scaled by how large moves usually are at that stage) tried before moving on?
2. Should I re-run the Markov swing table at a 62-63% serve rate?
3. Is the "reversal" lead worth a closer look in Phase 2, or is it noise to you?
4. Approve Phase 2 (price swings, description only)?
