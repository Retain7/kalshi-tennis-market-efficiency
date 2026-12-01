# Fee-Adjusted Profitability of Trades in Kalshi Tennis Markets

## Question
Kalshi lists a binary contract for each tennis match, paying $1 if the named player wins. This study tests whether any class of trade, defined only by information available at trade time (price level and whether the match has started), earns more than its fee. Takers (who accept the quoted price) and makers (whose resting orders are filled) are evaluated separately. All contracts are held to settlement.

## Data
About 33 million ATP trades across 4,889 matches, June 2025 to October 2026. Challenger and WTA trades were downloaded later and used for a descriptive check only. Doubles and cancelled matches are excluded.

## Method
- **Profit:** cents per contract net of fee. Taker fee 0.07·p(1−p), maker fee 0.0175·p(1−p), with p the price in dollars.
- **Cells:** 10 price bands × {pre-match, in-play} × {taker, maker} = 40 cells. Match start is detected causally from price activity (both players' prices move 2 cents or more in 3 of the last 10 minutes).
- **Design:** train on 2025, test on 2026. Up to 8 cells were selected on 2025 by a fixed rule, and the list was recorded in `NOTES.md` before the 2026 test was run.
- **Inference:** 95% intervals from a bootstrap that resamples whole matches (20,000 draws). Holm correction across the selected cells. A studentized bootstrap and a re-estimate excluding the 10 largest matches serve as robustness checks.

## Results
Pooled results on the 2026 test, cents per contract net of fees:

| | Pre-match | In-play |
|---|---|---|
| Taker | -2.1 | -1.3 |
| Maker | +0.4 | -0.1 |

- None of the 8 selected cells shows an edge on 2026. The smallest Holm-adjusted p-value is 0.16.
- The 2025 results largely failed to replicate. Pre-match 90-99 cent favourites (taker) returned +4.6 cents in 2025 and -10.8 cents in 2026.
- In-play takers at 50-79 cents lose about 3.6 cents per contract; these intervals exclude zero.
- An independent re-implementation reproduces all 8 test cells exactly.

![Taker net by price band](data_visualization/tape_study/taker_net.png)
![Fee versus observed edge](data_visualization/tape_study/fee_vs_edge.png)

## Limitations
- Most "inconclusive" cells reflect low power. Extreme-price cells depend on a small number of large matches (30 to 95 effective matches), so intervals are wide.
- Maker results describe fills that occurred. Queue position and unfilled orders are not modelled, so they overstate what a new maker could expect.
- The start detector is imperfect (median about 13 minutes late against scheduled starts in 2025), so the pre-match and in-play labels overlap slightly.
- Fee coefficients come from secondary sources; the official fee schedule could not be retrieved.
- A partial Challenger sample showed two positive pre-match cells. These were not pre-specified and are treated as leads only. No WTA result is available.
- The 2026 test stage was run twice with identical ATP results; the second run added robustness columns.

Earlier exploratory work is summarized in `docs/earlier_work.md`.
