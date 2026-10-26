# Phase 0: Data audit (revised after your review)

Numbers come from Kalshi data downloaded on 2026-10-25 and TennisMyLife (TML) results downloaded the same day. Reproduce with `README.md`. Scope: tour-level ATP match-winner markets (`KXATPMATCH`) only; Challenger and other markets are out of scope (decisions D1b, D2b). Every choice is logged in `docs/decisions.md`.

## What changed since the first version
- Results now come from TML (live to 2026-10-18), so the June-October 2026 gap is closed.
- Each match's two markets are combined into one price series; both raw markets are kept.
- "In play" is a detected window per match, not a fixed 180 minutes. Volume and spread are measured inside it.
- The fee formula is coded and tested. Winner mismatches were traced and mostly fixed.
- Qualifying matches are excluded from Phase 1; a Phase 1 dataset exists.

## Results

| Item | Value |
|---|---|
| Matches / markets | 5,070 / 10,140 (every match has exactly two markets) |
| Date range | 2025-06-18 to 2026-10-25 |
| Matched to a TML result | **94.9%** overall; **97.3%** of matches that actually started |
| Unmatched matches that were played | 132, of which 82 are in October 2026 after TML's last update (2026-10-18) |
| Match rate by month | 95-100% every month except Oct 2026 (71%) |
| Matched by draw | main 3,554, qualifying 1,255 |
| Matched by level | 250: 1,438; Masters: 1,309; Slam: 1,197; 500: 836; Tour Finals 15; other 14 |

**Name matching.** An exact normalized-name pair within a date window, else a fuzzy match (cutoff 90). Every pairing is in `data/clean/name_matches.csv`. TML's 2026 match dates are only approximate (Kalshi's date minus TML's ranged -4 to +1 days) and every other TML file has one date per tournament, so windows are wider than they would otherwise be (D3b).

**Winner cross-check.** Kalshi's winner must equal TML's winner. At first 28 matches disagreed. All 13 that survived the switch to TML were traced: the market's final price agreed with Kalshi's settlement every time, and the cause was my matching picking the wrong meeting between the same two players (e.g. Rublev v Tien three times in three months). After the fix, **4 mismatches remain (0.08%)**, flagged and excluded (D16).

### Retirements, walkovers, fair-price settlements
Settlement rules (verified from the API, D7): a match that never starts settles both markets to a *fair price* strictly between 0 and 1; a player who retires or forfeits after play begins settles **No**.
- Fair-price settlements: 160 matches (3.2%).
- Retirements (TML `RET`/`DEF`): 133; Kalshi paid the retirer No in 132 of them as the rules say.
- Walkovers (`W/O`): 27; all of them settled at a fair price.

### The Phase 1 dataset (`data/clean/phase1_matches.csv`): 3,348 main-draw matches
How the 5,070 matches were reduced (each match counted once, under the first reason that applies):

| Reason | Matches |
|---|---|
| No TML result (never started 129, played but unmatched 132) | 261 |
| Qualifying matches (excluded, see below) | 1,210 |
| Retirement | 132 |
| No usable play window (price never settles at 0.99 / 0.01; 54 of 85 are Jun-Jul 2025 when price history is thin) | 85 |
| Matched but settled at a fair price | 31 |
| Winner mismatch | 3 |
| **Kept** | **3,348** |

Kept: best-of-3 2,623, best-of-5 725; hard 2,055, clay 819, grass 474; Slams 711, Masters 997, 500s 592, 250s 1,019, Finals 15, other 14. Dates 2025-06-18 to 2026-10-18.

**Qualifying matches (your open question 3): excluded.** Only 22% of qualifying matches have two players with at least 20 prior tour-level matches with serve stats since 2021 (median 6), against 78% for main draw (median 67), because qualifiers mostly play Challengers, which are out of scope. Liquidity is fine (median 443 thousand contracts in the window vs 734 thousand, same 1-cent spread), so the reason is player history. One constant (`DRAWS_KEPT`) reverses it.

### Play window (`data/clean/match_windows.csv`)
- **End** = first minute after the combined price last left its final extreme (0.99 or above, or 0.01 or below, on the winner's side; you changed this from 0.97 / 0.03, D10c). **Start** = end minus TML's `minutes`. If `minutes` is missing, start is detected from volume and price activity (D10b). All kept main-draw matches have `minutes`, so the detector only matters for qualifying matches (22% lack it) and is used elsewhere as a check.
- **Check of the start estimate:** for the 3,310 kept matches, the activity-based start minus the TML-based start has quartiles -8 / -4 / +5 minutes (10th to 90th percentile -11 to +29). So the two independent estimates agree within about 10 minutes for most matches, and about one match in ten differs by more than 30 minutes (rain delays and long warm-ups are the likely cause; not checked individually).
- Typical window: 112 minutes (quartiles 87 to 145).
- **Visual check: `figures/phase0_windows.png`** shows 20 random matches (seed 0). In the sample the green start line sits where price and volume start moving, and the red end line sits where the price reaches its final extreme. I looked at all 20 (the sample changed when the end rule changed): 17 look consistent. In two (`25JUL02SONBAS`, `26AUG13ROCMEJ`) the TML-based start and the activity-based start differ by 1 to 1.5 hours and in one (`26MAY16HIJDAN`) by about 30 minutes, consistent with a delay or warm-up; I did not investigate them further. Please check the figure yourself.
- A first version of the start detector fired a median 18 hours too early; I replaced it and tuned the replacement on 300 matches (D10b).

### Price data resolution
- Candlesticks: finest free resolution is **1 minute**, sparse (a candle only where the book or a trade changed). Inside the detected play window the median match has a candle in 100% of minutes (a real bid and ask on both markets in 99%).
- **Trade tape (spike).** Kalshi's public trade endpoints give every trade with a **microsecond** timestamp, price, size and taker side, with no key. A subagent pulled 100 markets (50 events, 2025-07 to 2026-10) into `data/raw/kalshi/trades/` and measured, over each market's busiest 180 minutes (I checked the saved files' format; I did not recompute its figures):
  - Trades per market, quartiles: 661 / 1,613 / 4,530 (live markets about four times denser than historical ones).
  - Median gap between trades: 1.6 s (historical markets), 0.14 s (live). A trade lands in 46% (historical) and 63% (live) of 10-second buckets, and in 83% / 87% of 60-second buckets, which equals the share of candle minutes with volume.
  - The tape's per-minute high and low match the candles' price high and low in 100% of 28,805 minutes, so the two sources agree exactly.
  - Of 1,012 jumps of 5 cents or more, half finished within 10 seconds, 89% within 30 seconds and all within 60 seconds (median 8.8 s). Candles cannot time those moves; the tape can.
  - It gives last-trade prices only (no bid/ask history), so bid-ask bounce adds noise; early and pre-match markets are thin.
  - Full pull estimate from the sample: about 33 million trades, about 40,000 requests, about 1 GB gzipped, roughly 2 hours.
  - **Reading:** this partly answers your resolution worry. Minutes are enough to see games and set ends, but a single break or set-end jump completes in under 30 seconds in about 90% of cases, so the tape is the right data for dating jumps to the second and measuring how fast prices settle. Candles remain fine for Phase 2 swing measures.

### Volume, spread and gap (inside the play window, main-draw matches, n = 3,454)
- **Contracts traded per match** (both markets): median 734 thousand; 10th / 25th / 75th / 90th percentiles 69 thousand / 201 thousand / 1.96 million / 4.08 million. Chart (log scale): `figures/phase0_volume_spread.png`.
- **Spread of the combined book** (ask minus bid, cents): median 1; 75th percentile 1; 90th percentile 2.
- **Gap between the two markets** (ask A + ask B - 1, the round-trip cost of either side): median 1 cent; 75th percentile 2; 90th percentile 3.
- Qualifying matches: median 443 thousand contracts, same spreads.

### Fees
`fee()` in `src/analysis.py` implements your formula (taker 0.07, maker 0.0175, multiplier 1 for ATP, rounded up to the cent) and is tested in `tests/test_fees.py`. The maximum is 1.75 cents per contract taker and 0.44 cents maker at a 50-cent price. It ignores the sub-cent rounding and rebate mechanics in Kalshi's API docs, so it slightly overstates costs on small orders (D8b).

## Limitations
- TML dates are coarse or approximate, so matching relies on a date window; a pair meeting twice close together can be mismatched (4 known, flagged).
- TML coverage ends 2026-10-18, so October 2026 matches are partly unmatched. Phase 1 uses everything kept, which includes some very recent matches.
- Windows depend on TML's `minutes` (play time only); delays shift the start. Matches with no extreme final price have no window.
- Trade-tape numbers come from a 50-event sample, not all matches.
- Raw trade data and the full tape are not downloaded.
- Kalshi markets keep being added; the saved 2026-10-25 files are the reference set.

## How big is a "big moment" in price terms? (your question 2)
No human oversight is needed to set a first threshold; the data and a Markov model answer most of it (`docs/exploratory/`, decisions D18). Provisional results, from throwaway scripts that use rough assumptions (independent points, 33-second points, tiebreak at 6-6 in every set):
- **Theory (best-of-3, evenly matched, 65% serve points).** A break of serve moves the match win probability by about **13 cents** at 0-0, 16 at 2-2, 18 to 21 at 3-3 to 4-4 and 21 at 5-4 (more for big servers). A hold moves it only 2 to 4 cents. Winning the first set moves it **25 cents** from the pre-set price (50 cents between winner and loser; 43 for a 77% favorite).
- **Simulation versus the real price (830 near-50/50 best-of-3 matches, play windows only).** Episodes where the price moved at least X cents in 2 minutes, per match:

| X (cents) | 3 | 5 | 8 | 10 | 12 | 15 | 20 |
|---|---|---|---|---|---|---|---|
| Simulated Markov match | 11.3 | 9.0 | 6.4 | 4.9 | 3.6 | 2.2 | 1.05 |
| Real Kalshi price | 10.6 | 10.0 | 7.0 | 5.5 | 4.4 | 2.8 | 1.2 |

  The real price is only 10 to 25% more volatile than a Markov match at the thresholds that matter, so the market is not noisy at this scale. The average match has 2.4 sets, and episodes of at least 15 cents number 2.8 per match. **Correction (D20):** I first read that near-match as 'big moves are set ends'. It is a coincidence: in the same simulation the price moves a median of only 1.3 cents across the last two minutes of a set, and only 13% of set ends move it 8 cents or more, because the set is usually almost decided before the last game. The big moves are breaks of serve, not set ends.
- **Reading.** A threshold of about **8 to 10 cents within 2 minutes** should capture breaks and set ends but not holds; **15 cents or more** should pick out the biggest breaks (mostly late in a set). Because the market reacts partly before the final point (a break point at 30-40 is already priced), the realized jump on the last point is less than the full swing.
- **Recommendation for Phase 1.** Do not fix one number. Run every analysis at several thresholds (for example 5, 8, 10 and 15 cents) and several windows (one, two and three minutes of tape time), (the set-count check the brief asks for turned out not to be possible from prices, see D20, so the primary setting is fixed in advance instead: 8 cents, 2 minutes, 60 seconds). Use `src/markov.py` (to be built in Phase 1) to replace the rough scripts, using each match's pre-match price to set the serve probabilities. A short human check is optional: you could look at a few recent matches on a live win-probability chart and compare typical break and set-win swings with the table above, but I expect them to agree.

## Open questions for you
1. **Phase 1 plan.** Do you approve starting Phase 1 once the full trade tape finishes downloading (in progress, roughly 1.5 more hours; disk use is trending to about 2 GB, double the earlier estimate)?
2. **Thresholds.** Are you happy with the sweep approach above (several cents and delays, primary chosen by the set-count check) instead of one fixed number?
