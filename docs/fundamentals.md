# Fundamentals: looking for patterns in the cleaned data

Code: `src/fundamentals.py` (`python -m src.fundamentals`). Charts: `figures/fund_*.png`. Tables: `data/clean/fund_*.csv`. Method in D21.
Everything here is descriptive or a date-split check (fit on the first half of the dates, score on the second). Nothing is a trading rule.

## Summary
- **No pattern found that survives costs.** Four of five areas are flat; the fifth (luck) shows a real effect against a ratings model but only a weak, uncertain one against the market price.
- **The one pattern that looks real:** the set winner's price keeps drifting up for several minutes after a set ends (about +0.6 cents), and tiebreak sets are twice as volatile in the lead-up. Neither is large enough to trade.
- **Models add nothing:** boosted trees and logistic models with every feature do not beat the market price (they score slightly worse on the second half of the dates).

## 1. Volume imbalance (`fund_imbalance.png`)
- **Left chart:** each dot is a match. Height = how one-sided the order flow typically is in play (0 = buys and sells balanced, 1 = all one direction). Thin matches are one-sided (few trades, so one trader tilts it); busy matches are balanced. Slams are a little more one-sided (median 0.43 vs 0.36 to 0.37) but tournament level explains little beyond volume.
- **Right chart:** the average price move in the next 5 minutes, in the direction of the flow, by how one-sided the 5-minute window was and how much traded. All nine cells are between -0.07 and +0.10 cents and every interval includes zero (`fund_imbalance.csv`; 15-minute horizon is the same).
- **Model:** boosted trees predicting the next 5-minute move from flow, volume, price level, past move and time score R-squared **-0.002** on the second half (the past move alone: -0.001). Nothing is predictable.

## 2. Tiebreaks (`fund_tiebreaks.png`)
There are no set timestamps, so each set's end is placed by spreading the match's playing time over the games in the score (a tiebreak counts as 2.5 games). That is good to a few minutes, so jumps look smoother than they are. The price is shown for the player who won the set, which uses the result, so the lead-up shows sets that turned out to be won.
| Measure (cents) | Other sets | Tiebreak sets |
|---|---|---|
| Lead-up, 25 to 3 min before the end | +11.7 (11.4 to 12.1) | +12.0 (11.1 to 12.9) |
| Around the end (-3 to +3 min) | +2.7 (2.5 to 3.0) | +4.5 (3.9 to 5.2) |
| Drift after (+7 to +15 min) | +0.6 (0.3 to 0.9) | +0.5 (-0.2 to +1.1) |
| Average absolute 1-minute move in the lead-up | 2.0 | 3.1 |
- **Shape:** in ordinary sets the winner's price rises steadily (usually a break earlier); in tiebreak sets it stays flat for the first 15 minutes and then climbs steeply, because the set stays level until the tiebreak. Tiebreak lead-ups are 50% more volatile.
- **Overreaction?** No sign of it. After the end the price keeps moving *toward* the set winner by about half a cent, the opposite of a reversal. With the timing blur this is the most I can say.

## 3. Cycles and "buy low, sell high" (`fund_cycles.png`)
- **Left chart:** average power at each repeat period over the first hour of play (a repeating pattern would be a peak above the blue band). The curve is flat between 0.97 and 1.11 with no peak at any period; the slight rise at long periods is slow trends. **No sinusoidal pattern.**
- **Right chart:** correlation between a price change and later changes. The small negative bars (about -0.01) are what the method creates on 60-minute samples (dashed line), so there is no real autocorrelation.
- **Mean reversion:** each cent the price is away from its trailing 10-minute average, the next 5 minutes move back by **0.043 cents** (CI 0.031 to 0.054; 0.059 in the first half, 0.029 in the second). Statistically real, tiny: a 5-cent excursion reverts 0.2 cents.
- **Trading it** (buy when 2, 3 or 5 cents below the 10-minute mean, sell 5 minutes later at the real bid, taker fees both ways; mirror for sells): **-0.8 to -1.4 cents gross and -3.3 to -4.1 net per contract**, about 14,000 to 24,000 trades per setting, same in both halves. The spread alone costs more than the reversion.

## 4. Start price over time
**What the earlier chart showed** (`start_price_over_time.png`, one small chart per player): each point is "the average of (result minus opening price) over the player's last 15 matches", in points. A player priced 70% who wins scores +30 for that match, one who loses scores -70, so over many matches the average should sit at 0 if the odds are right. A line above 0 means he has been beating his odds recently; below 0, missing them. `fund_startprice_example.png` shows the raw version for the player with the most matches: one dot per match (green win, orange loss) and the 15-match average.
- **By month** (`fund_startprice_months.png`): the average gap of favorites each month. 16 of 17 months include zero; January 2026 (+6.4, CI +1.0 to +11.9) is the one that does not, about what chance gives for 17 months. No drift.
- **Streaks** (`fund_startprice_streaks.png`): the next match's gap against the gap over the previous 5 matches, in deciles. The slope is **-0.045 (CI -0.099 to +0.004)**: if anything a slight tendency to give it back, not significant.
- **Prediction:** R-squared on the second half of the dates for the next gap: -0.0005 (straight line on the streak) and -0.019 (boosted trees using last result, 5- and 10-match gaps, price, matches played). **The next gap is not predictable.**

## 5. Luck, with more data and a model
Same tests as `docs/hypotheses.md`, run on all 9,400 tour-level TML matches since 2023 with the Elo win probability as the baseline (there are no market prices before June 2025), next to the market-price result:
| Feature | Beyond Elo, per SD (95% CI) | Beyond the market price, per SD (95% CI) |
|---|---|---|
| Form (results minus performance) | **-0.140** (-0.184 to -0.097) | -0.062 (-0.143 to +0.018) |
| Tiebreak luck | **-0.069** (-0.113 to -0.026) | -0.056 (-0.137 to +0.025) |
| Performance alone | **+0.114** (+0.069 to +0.158) | -0.008 (-0.089 to +0.074) |
| Results alone | +0.013 (-0.031 to +0.056) | -0.041 (-0.122 to +0.041) |
| Break-point luck | +0.007 (-0.037 to +0.050) | -0.033 (-0.115 to +0.049) |
| Workload | +0.050 (+0.007 to +0.092) | -0.002 (-0.082 to +0.078) |
- **Reading:** a results-only ratings model (Elo) clearly misses performance and luck: players who played better than their results show win more later, lucky ones win less. **The market has already absorbed most of that**: the performance effect goes from +0.114 against Elo to -0.008 against the price, and form from -0.140 to -0.062. Whether the remaining -0.062 is real cannot be told: its interval runs from 0 to the full Elo-sized -0.14.
- **Model:** logistic and boosted-tree models using the market price plus all seven features score Brier 0.2150 and 0.2152 on the second half, against **0.2115 for the price alone**. Combining features only adds noise.

## Limits
- All results come from about 3,000 Kalshi matches (since 2025-06); about 9,400 for the Elo comparison.
- Set timing in section 2 is approximate; the price path is oriented by the set winner (uses the result).
- Twenty-five or so comparisons overall; isolated intervals that exclude zero (January 2026, tiebreak drift) are what chance gives.

## Ideas for future direction (simple)
1. **Real order book (tomorrow's logs):** how wide and deep the book is around reversals and set ends, and whether resting orders get filled. Only then can the 1.4-cent reversal gap be judged for maker orders.
2. **More months of data:** every interval narrows with time. Re-running `src.kalshi`, `src.trades` and the pipeline in 3 months roughly doubles the sample and would settle form (-0.062).
3. **A second price to compare with:** free historical betting odds (for example tennis-data.co.uk, availability not checked yet) would show where Kalshi's opening price differs from a sportsbook's and whether the difference predicts anything.
4. **Where is the book wide?** Descriptive map of spread and depth by time in match and price level, to see when a resting order would earn the most.
5. **Estimate the score during the match** from the price path plus the final score (a hidden-state model), which would give break and set labels that prices alone cannot.

## Questions for you
1. **Context:** the only places the data shows more than noise are small (set-winner drift +0.6 cents, mean reversion 0.04 cents per cent, luck vs Elo). **Question:** which direction next? (a) Wait for the live book and more months before building anything. (b) Check for a free sportsbook odds source (idea 3) now.
2. **Context:** Phase 2 (price swings) is still on hold. **Question:** keep it on hold? (a) Yes. (b) Do it now, since it is descriptive and cheap.
