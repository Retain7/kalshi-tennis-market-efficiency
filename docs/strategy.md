# Strategies

## Crossed books (tested, D26): no.
Buying or selling both players when the quotes cross is profitable after fees in only about 1,000 of 3.8 million minutes (0.03%), median net 0.3-0.6 cents per pair, and real trades hit both legs at the quoted price in only 16% (buy both) and 8% (sell both) of those minutes. Not worth pursuing. Much larger apparent profits appear in matches that ended in a retirement (excluded from this screen): a lead for the retirement idea below.

## Tested: bet against the player who just gained after a reversal (taker only)
**Summary: every taker version loses money, so no strategy so far.** Backtest in `src/reversals.py` (`python -m src.reversals`), results in `data/clean/reversal_backtest.csv`, rules in D17.

- **Rule:** 3-12 minutes after a reversal jump (8 cents in 2 minutes, or 15), buy the *other* player 30 or 60 seconds after detection at the real ask, then either hold to the result or sell 180 seconds after detection. Taker fees on every fill. Trade skipped if the book is crossed or wider than 3 cents.
- **Result per contract, cents:**

| Version | Trades | Gross | Fee | Net (95% CI) |
|---|---|---|---|---|
| 8c, buy at 60 s, hold | 5,552 | +0.1 | 1.4 | **-1.35** (-2.25 to -0.46) |
| 8c, buy at 30 s, hold | 5,497 | -0.2 | 1.5 | -1.67 (-2.60 to -0.76) |
| 8c, buy at 60 s, sell at 180 s | 5,552 | -1.4 | 2.8 | -4.20 (-4.47 to -3.92) |
| 15c, buy at 60 s, hold | 1,146 | -1.5 | 1.4 | -2.92 (-5.21 to -0.60) |
| Control: same rule on ordinary jumps ("fresh") | 7,461 | -1.9 | 1.3 | -3.22 (-4.18 to -2.34) |
| Control: jumps in the same direction as the last one | 4,213 | -1.7 | 1.3 | -2.95 (-4.29 to -1.74) |

- **Both halves of the dates agree** (second-half net for the main version: -1.38, CI -2.54 to -0.29), so nothing is hiding in one period.
- **Why it fails:** the earlier +1.4-cent edge was measured against the last trade price; buying at the ask gives away about 1.4 cents of spread, and the fee is another 1.4. The reversal does beat the control trades by about 2 cents gross, so the overshoot exists but is smaller than the cost of taking it.
- **Caveat:** the quotes come from one-minute candles, so they are up to 60 seconds old (median 30 s). The live logger (below) will show whether a fresher book changes this.

## Not yet tested
- **Resting (maker) orders on a reversal: tested by replaying the trade tape (D25, `reversal_maker.csv`).** Fills are frequent (78-84% within 2 minutes) but a filled order nets -0.8 to -1.0 cents per contract after the maker fee (CI -2.1 to +0.2); first half of dates -1.9 to -2.5, second half about -0.2 (CI includes 0). Orders fill mostly when the price moves against them. Still no strategy; the live book would only add queue position, which cannot turn this positive.
- **Retirements and walkovers (lead from D26):** these matches were excluded everywhere, yet they show the largest crossed-book gaps. Look at what the price did before each of the 133 retirements and whether the late price implied retirement risk. Sportsbook odds benchmark: needs a free source (tennis-data.co.uk returned 403).
- **Fade the largest jumps of any kind:** the sweep shows the largest gaps at big sizes and short windows.
- **Market making:** needs the live order book.

## Live order-book logger (`src/live.py`)
**No input needed while it runs.** In `all` mode it checks every open market every 30 seconds and records, about every 2 seconds (slower when many matches are live), the full order book and every trade of each market that is trading. Markets dated today, yesterday or tomorrow that are not trading yet get a full book snapshot every 30 seconds, so pre-match books are recorded too.
```
caffeinate -i .venv/bin/python -m src.live all       # start it and leave the terminal open; Ctrl-C to stop
.venv/bin/python -m src.live list                    # (optional) open matches and prices
.venv/bin/python -m src.live note "Sheng breaks"     # (optional) timestamped note
# scores: the same command also logs ESPN game/set scores to scores.jsonl (D24); no extra step
```
Output goes to `data/raw/kalshi/live/<UTC date>/<event>.jsonl` (not in git). Tested for a minute on today's markets: pre-match snapshots and live polling both write files. Expect roughly 10-20 MB per match-hour (an estimate). Trade logging has not been exercised on a live match yet, so the first minutes of a real match are the real test. Scores come from TML afterwards (final score only), so reversals are found from the price, as before.
