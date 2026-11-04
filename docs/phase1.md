# Phase 1: Calibration after big price moves, plus follow-ups

3,348 tour-level main-draw matches (2025-06 to 2026-10), full trade tape. Design in D12, audit in D14, follow-ups in D15-D16 (`docs/decisions.md`).

## Summary
- **After a big price jump the market is calibrated.** Primary setting (8 cents in 2 minutes, price read 60 s later; 28,570 jumps in 3,038 matches): average price 0.583, the player who gained won 0.582 of the time; gap -0.05 cents (95% CI -0.36 to +0.29).
- **Logistic slope 1.05 (CI 0.98 to 1.12).** Slope means: if the price moves 1 unit in log-odds, the win rate moves `slope` units. 1 = prices exactly right; below 1 = prices too extreme (overreaction); above 1 = not extreme enough (underreaction). Ours includes 1.
- **Across all 80 settings** the gap runs from -1.8 to +0.6 cents; 11 settings are significantly positive, 7 negative (not adjusted for 80 tests; a few are expected by chance).
- **Opening odds are calibrated too** (follow-up below): a favorite priced 60% wins about 60%.
- **One lead:** after a *reversal* (a jump against the previous jump) 3 to 12 minutes later, the player who just gained is over-priced by about 1.4 cents; the gap is gone by 3 minutes. It is about the size of the taker fee, and weaker in the later half of the data.
- **Not tradable on this evidence.** Gaps are 0.3 to 1.4 cents, below a taker fee of up to 1.75 cents plus a median 1-cent market gap.

## Method in short
Trades from both markets are merged into one price for player A, smoothed with a trailing 60-second median. A jump is a move of at least X cents within W minutes, timed at its first crossing. Prices are taken for the player who gained; y = 1 if he won. Intervals resample whole matches. Primary setting fixed before any outcome was seen.

## Results at the primary setting
| Quantity | Value |
|---|---|
| Average price vs win rate | 0.583 vs 0.582 (gap -0.05 cents, CI [-0.36, +0.29]) |
| Brier score: after jump / before jump / coin flip | 0.191 / 0.209 / 0.250 |
| Gap by delay (30 / 60 / 120 / 180 s) | -0.15 / -0.05 / +0.24 / +0.33 cents |
| Splits (surface, best-of, favorite or not, near 50%, tier, side) | all within about 0.6 cents; CIs include 0 |
Charts: `figures/phase1_calibration.png`, `figures/phase1_sweep_residual.png`. Tables: `data/clean/calibration_*.csv`.

## Look-ahead audit (D14)
Four leaks were found and fixed; the biggest was timing events at the peak of the move, which flipped the average drift after a jump from negative to +2 cents. Shifting the play start by 20 minutes changes nothing; "jumps near the end" are flagged, not filtered. Disclosed limits: play start/end and the outcome-based exclusions use information a live trader would not have.

## Follow-up 1: do opening odds match win rates, per player?
Price 30 minutes before play (`src/players.py`, `data/clean/start_price_*.csv`, `figures/start_price_players.png`).
- **Pooled, favorite side:** 50-60%: win rate 56.4% vs price 55.8%; 60-70%: 65.6% vs 64.9%; 70-80%: 73.6% vs 74.9%; 80-90%: 82.4% vs 84.5%; 90-100%: 94.3% vs 93.9%. Every gap is within its CI (+-2 to 4 cents).
- **Per player (39 players ranked 40th or better):** 1 of 39 has a CI excluding 0 (about 2 expected by chance); players do not differ from each other more than chance allows (p = 0.28). Each player has only 15 to 99 results, so each CI is about +-11 cents: **this can only detect large biases**.
- **Over time:** a rolling 15-match average per player was noise around zero (chart removed; the monthly and streak charts in `docs/fundamentals.md` cover it).
- **Start vs end of match:** not done. The only clean "end" clock I had uses the match end, which leaks the result.

## Follow-up 2: the reversal lead (`src/reversals.py`, `data/clean/reversal_*.csv`)
- Reversals within 3 minutes of the previous jump show nothing. Reversals 3-12 minutes later: -1.4 cents (CI -2.2 to -0.7) at the primary setting, 7,731 jumps in 2,154 matches; negative in 22 of 80 settings, positive in none. The 3-minute cut was chosen after seeing the data.
- **Out of sample it shrinks:** first half of dates -2.2 (CI -3.4 to -1.1); second half -0.6 (CI -1.6 to +0.4).
- **Short-lived:** averaged over settings -0.9 cents at 30 s, -0.2 at 120 s, 0.0 at 180 s.
- **Economics (betting against the gainer 60 s after):** gross 1.42 cents, taker fee 1.44, net about 0. Buy at 30 s and sell at 180 s: gross +0.78 (CI +0.49 to +1.04) minus 2.83 of fees. A resting (maker) order was replayed against the trade tape afterwards (D25, `docs/strategy.md`): filled orders net -0.8 to -1.0 cents after the maker fee, so neither the taker nor the maker version is profitable.

## Limitations
- Prices alone cannot count set ends (D11), so there are no "set won" or "break" classes, only price jumps.
- Markov fair value is compared only before the match (market Brier 0.203 beats the model's 0.226).
- Qualifying matches are excluded (D9).

## Questions for you (status 2026-11-03)
Both questions from this write-up are answered by later work; nothing is open here.
1. **Reversal gap:** treated as a strategy candidate and tested in `docs/strategy.md` (taker backtest D17, resting-order replay D25). Net result is negative in every version.
2. **Per-player calibration:** closed by the Elo-based tests of the start price in `docs/hypotheses.md` (D19-D20), which also found nothing beyond the price.
