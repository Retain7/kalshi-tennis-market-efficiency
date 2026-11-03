# Hypothesis tests: ratings, form, workload and buying pressure

Code: `src/ratings.py`, `src/flow.py`. Choices: D19 in `docs/decisions.md`. Tables: `data/clean/hypotheses_winner.csv`, `hypotheses_movement.csv`, `ratings_features.csv`.

## Summary
**None of the four hypotheses shows an effect big enough to trade.** The price 30 minutes before play already contains what these features carry, within the limits of about 3,000 matches.
- **Context for all:** the market's Brier score is 0.204; an Elo model alone scores 0.222 (n = 2,961), so Elo is clearly worse than the price.
- **Method:** does the feature predict the winner *beyond* the start price? Logistic regression of the result on the price's log-odds plus the feature, fitted on the first half of the dates, scored by Brier on the second half. The coefficient is per 1 standard deviation of the feature, in log-odds (0.06 is about 1.5 points of win probability at 50%).

## Results
| Hypothesis | Feature | Matches | Coefficient per SD (95% CI) | Brier change on second half, x1000 (95% CI) | Reading |
|---|---|---|---|---|---|
| 1. Market over-weights reputation, under-weights current surface | Surface edge: player A's surface adjustment minus B's | 2,961 | +0.02 (-0.07 to +0.12) | +0.98 (+0.05 to +1.86) | No help; adding it made predictions slightly worse |
| 2. Recent results move perception more than performance warrants | Last 5 results minus how well he played (Markov win probability from his serve-point rates) | 2,892 | -0.06 (-0.14 to +0.02) | -0.29 (-0.68 to +0.06) | Right direction (lucky wins over-priced), within noise |
| 3. Workload not fully priced | Minutes played in the last 7 days plus earlier rounds, A minus B | 2,961 | 0.00 (-0.08 to +0.08) | +0.18 (-0.10 to +0.46) | Nothing; effect under about 2 points |
| 4a. Buying pressure predicts the winner | Net taker buying in the 30 minutes up to the start-price time | 2,837 | -0.05 (-0.14 to +0.03) | -0.21 (-0.50 to +0.10) | Nothing |

A negative Brier change means the feature helped. The positive CI in row 1 means it hurt. Surface edge, form and workload each need 20+ prior tour-level matches for both players.

**4b. Does pressure predict the next price move?** Regression of the next 5- and 15-minute price move on the last 5 minutes of pressure, controlling for the previous 5-minute move:
| Phase | Horizon | Cents per SD of pressure (95% CI) |
|---|---|---|
| Before play | 5 min | +0.012 (+0.004 to +0.019) |
| Before play | 15 min | +0.028 (+0.006 to +0.047) |
| In play | 5 min | +0.04 (-0.02 to +0.10) |
| In play | 15 min | +0.03 (-0.08 to +0.15) |
The pre-match effect has the same sign in both halves of the dates, but it is about **a thirtieth of a cent** against a typical 1-cent spread: statistically visible, economically nothing. In play there is no detectable effect.

## Follow-up on form (hypothesis 2, sharper measures)
Same test, same matches (about 2,890), each feature A minus B over the last 5 matches (within 120 days, at least 3 matches):
| Feature | What it measures | Coefficient per SD (95% CI) | Brier change x1000 (95% CI) |
|---|---|---|---|
| Form (earlier) | Results minus performance | -0.062 (-0.143 to +0.018) | -0.29 (-0.68 to +0.06) |
| Tiebreak luck | Tiebreaks won minus half of those played | -0.056 (-0.137 to +0.025) | -0.07 (-0.14 to -0.00) |
| Results alone | Wins and losses against Elo expectation | -0.041 (-0.122 to +0.041) | +0.90 (+0.36 to +1.48) |
| Break-point luck | Break points converted minus expected (tour-average conversion), minus the same for the opponent | -0.033 (-0.115 to +0.049) | +0.39 (-0.44 to +1.22) |
| Performance alone | Markov win probability from serve-point rates achieved | -0.008 (-0.089 to +0.074) | +1.31 (+0.32 to +2.29) |

- **Pattern:** every luck-type measure leans the way your hypothesis predicts (lucky recent results are slightly over-priced), and performance alone is flat. That consistency is the only encouraging sign.
- **Size:** about 1 to 1.5 points of win probability per SD at a 50% price, with every interval including zero (tiebreak luck's Brier interval just excludes it, one of seven tests). A 2-SD streak would be about 3 points, close to the 2.5 cents of fee plus spread, so even if real it is not tradeable on its own.
- **Not combined:** adding the five into one index after seeing the results would be fishing; I did not.

## Limits
- About 3,000 matches only detect effects of roughly 2 points of win probability or more; smaller effects could exist.
- Workload is approximate: tournament-level dates (not match days), tour-level matches only (no Challengers), missing minutes filled with 100.
- Form uses a Markov "deserved" result that treats every match as best-of-3 (best-of-5 is 100x slower and this only ranks performances).
- Twelve tests in total (eight winner tests, four movement settings). The only ones with a 95% interval excluding zero are the pre-match movement (about 0.03 cents) and surface edge making predictions worse, so no multiple-testing adjustment changes the conclusion.

## Questions for you
1. **Context:** the live logs from tomorrow are the next new data; order agreed: first check how fresh and wide the real book is around reversals, then whether live pressure predicts moves better than the delayed data used here. **Question:** anything to add to what I record besides your notes? (a) No. (b) Also record 30-second price snapshots of the nearest tournaments' pre-match markets.
2. **Context:** the live order-book logs from tomorrow are the next new data. **Question:** what next with them? (a) First check how fresh and wide the real book is around reversals. (b) First look at whether live pressure predicts moves better than the delayed candle data used here.
