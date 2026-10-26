# Phase 1 follow-up: per-player calibration, start vs end, over time, and the reversal lead

Code: `src/players.py` (`python -m src.players`). Choices: D25-D28 in `docs/decisions.md`. Same jump events as Phase 1 (primary setting 8 cents / 2 min), 39 players with median rank <= 40 and at least 15 matches in the data (Kalshi's ATP series starts 2025-06, so there is no older data to add).

## 1. Per-player calibration
**Why two tests.** A player has only 15 to 99 matches, so only that many independent results. The win/lose test (result minus price) therefore has a typical 95% interval of **+-13 cents per player**: it can only detect a bias of more than about 13 cents, and real calibration errors are far smaller. I added a test that needs no result: *price-path*, the change in the player's price from 30 s to 180 s after a jump. If the price is a fair bet it averages 0 whatever happens later. Its typical interval is **+-0.9 cents**.

| Test | Players individually off (95%) | Expected by chance | Do players differ more than chance? (permutation p) |
|---|---|---|---|
| win/lose | 3 of 39 | about 2 | p = 0.31 (spread of player means 8.4 vs 7.8 expected) |
| price-path | 2 of 39 | about 2 | p = 0.41 (0.54 vs 0.54 cents) |

- Same answer with all 131 players with >= 15 matches (p = 0.85 / 0.53) and with the 5-cent jumps (p = 0.22 / 0.82).
- Price-path outliers: Valentin Vacherot +1.1 [0.1, 2.2], Learner Tien +0.7 [0.0, 1.4] (price kept rising after jumps in their favor); Tomas Machac -1.0 and Lorenzo Musetti -0.9 (late third -2.7) lean the other way. With 39 players two or three such cases are expected by luck; none is a finding. Table: `data/clean/price_player_calibration.csv` and `data/clean/player_calibration.csv`.
- **Style does not explain differences** (Spearman, 39 players): serve points won, ace rate, double-fault rate, jumps per match and rank all have |rho| <= 0.12, p >= 0.47 (`player_style_corr.csv`). With 39 players this only rules out strong relationships.

## 2. Start vs end of the match
First third vs last third of play (`figures/price_player_start_vs_end.png` price-path, `figures/player_start_vs_end.png` win/lose). Late-minus-early differences are inside their intervals for almost every player. Sinner (+2.3 early, -2.3 late, difference CI [-6.3, -2.2]), Musetti and Shapovalov have price-path differences that exclude 0 in the "worse late" direction, Vacherot and Rinderknech in the other: 5 of 39, about what chance gives (2 expected). One pooled flag: the *first-third* price-path test across players is heterogeneous (permutation p = 0.01, spread 0.88 vs 0.72 cents), but it is one of 10 heterogeneity tests and the first third is where the estimated play start (+-10 minutes) bites hardest, so I do not read it as real.

## 3. Over time
`figures/price_player_over_time.png` (price-path) and `figures/player_over_time.png` (win/lose): rolling 15-match averages per player. Lines wander by about +-1 cent (price-path) and +-20 cents (win/lose) around zero without a consistent direction. Linear trends over match number are significant (|t| > 2) for 2 of 39 players in each test, which is what chance gives (about 2). So I see no evidence that any top player is drifting toward better or worse calibration in this window. (The rolling charts have no interval bands; use the dot plot for scale.)

## 4. The reversal lead, in depth
A reversal is a jump against the previous jump of the match within 12 minutes (`data/clean/reversal_*.csv`).
- **It is not an artifact of one setting.** The gainer after a reversal is over-priced at 30-60 s in 33 of 80 settings (CI below 0), under-priced in none; plain "continuation" jumps show it in 2 of 80 and fresh jumps in 0.
- **It is a short-lived overshoot.** Averaged over settings the gap is -0.9 cents at 30 s, -0.6 at 60 s, -0.2 at 120 s, 0.0 at 180 s: the price comes back within about 3 minutes. It is biggest for large, fast moves (15 cents in 1 minute: -3 cents).
- **Quick wobbles are not the cause.** Reversals within 3 minutes of the previous jump show nothing (+0.2). The effect is in reversals 3-12 minutes after the previous jump (closest to "break, then break back"): **-1.4 cents [-2.2, -0.7]** at the primary setting, 7,731 events in 2,154 matches; negative in 22 of 80 settings and positive in none.
- **Out of sample it weakens.** Date split: first half -2.2 [-3.4, -1.1], second half **-0.6 [-1.6, +0.4]**; across the 20 (size, window) settings the second-half mean is -0.3 vs -1.3 in the first, negative in 13 of 20 vs 19 of 20. Same sign, but about a third of the size and no longer significant. The 3-minute subgroup was picked after looking, so the in-sample figure is optimistic.
- **Where:** hard and grass courts, low-volume matches, price before the jump under 50% show larger gaps (all with wide intervals; no split flips sign). The `peak_size` split in the file uses the future and is not tradable.
- **Trading it:** betting against the gainer 60 s after a reversal earns a gross 1.4 cents per contract; the taker fee is 1.44 cents, so **net about 0 before spreads and -0.5 cents with a half-cent of slippage**. A buy-then-sell version (buy the other side at 30 s, sell at 180 s) earns +0.78 cents [+0.50, +1.05] gross but pays about 2.8 cents of taker fees for two fills. With maker fees (0.36 cents) the 60-second version would net about +1.05 cents *if* resting orders fill, but a resting order fills when the market moves against you, and this study cannot measure that (it needs the order book; Later phases).
- **My reading.** A small, real-looking, short-lived overreaction to a swing-back, plausibly because traders pile into the player who has just broken back, but it is the size of a fee, it shrinks out of sample, and it is one subgroup of a data-snooped search. It is not yet evidence of a tradable edge. The cleanest next test is forward data (Later phase: a live logger) or at least more months of history as they accrue.

## 5. Serve rate for the Markov scratch work
TML says tour players win 63.8% of serve points. The share of simulated sets that reach a tiebreak is 23.9% at 64.5%, 22.6% at 63.8% and 20.5% at 62.5%, against about 19.6% in real sets (real matchups are less even than the equal-player simulation, which adds tiebreaks). Swing sizes barely move: a break now moves the price 12 / 15 / 17 / 20 cents at 0-0 / 2-2 / 3-3 / 4-4 (was 13 / 16 / 18 / 21), and simulated episodes per match at 3 / 5 / 8 / 10 / 15 / 20 cents are 11.4 / 9.3 / 6.5 / 4.8 / 2.3 / 1.0 (0.638) and 11.5 / 9.8 / 6.9 / 4.8 / 2.2 / 0.9 (0.625), against real 10.6 / 9.9 / 7.1 / 5.5 / 2.8 / 1.2. Conclusion unchanged: the real price is about as volatile as a Markov match, only slightly more. The tiebreak worry did not affect any Phase 1 result (Phase 1 does not use the simulation).

## Limitations
- Per-player win/lose calibration is too noisy to say anything below about 13 cents; the price-path test is informative but tests only whether the price drifts after a jump, not whether it is right.
- Start/end splits use the ex-post play window (D23).
- Many tests (39 players x 2 tests x splits); I count them against the expected false positives rather than adjusting.

## Open questions for you
1. The price-path test is a martingale check rather than a result-based one. Are you comfortable using it as the main player-level test?
2. Reversal gap cut of 3 minutes was chosen after seeing data. Should I treat the second-half result (-0.6, not significant) as the honest estimate?
3. Do you want me to wait for more months of data (the Kalshi pull can be re-run later) before judging the reversal lead, or look for a second independent check now (for example the same analysis on the first 2025 matches vs 2026)?
