# Elo vs Kalshi price (registered comparison, run once)

Code commit: d15ab89ce9dfa4740e03dda1e9f8a961e99905ef (uncommitted changes present). Input `data/processed/elo_vs_price_matches.csv`: 2241 matches, 24 events. Event bootstrap 2000 draws, seed 42. D = Elo minus price (negative = Elo better).

## Headline (all matches)

| metric | Elo | price | D mean | 95% interval | smallest gap that matters |
|---|---|---|---|---|---|
| brier | 0.2117 | 0.1953 | 0.0164 | [0.0125, 0.0199] | 0.005 |
| log_loss | 0.6120 | 0.5712 | 0.0408 | [0.0316, 0.0495] | 0.012 |

**Verdict label: Elo adds nothing.** ("Elo beats price" = upper bound below 0 on both metrics; "Elo adds nothing" = lower bound above minus the smallest gap on both; else inconclusive.)

## Trading rule (taker, fresh ask, fee 0.07 x ask x (1 - ask) unrounded, hold to settlement, no threshold)

Trades 1779 of 2241 matches (winner side 719, loser side 1060), events with a trade 24. Mean net profit per trade -2.84 cents, 95% interval [-4.43, -1.07]; mean fee 1.36 cents, mean ask 41.90 cents.

## Holm at 5% (Brier test and trading rule; one-sided bootstrap p-values)

| test | raw p | Holm-adjusted p | rejected at 5% |
|---|---|---|---|
| brier test ("Elo beats price" on Brier: D below 0; "edge": mean net profit above 0) | 1.0000 | 1.0000 | no |
| trading rule ("Elo beats price" on Brier: D below 0; "edge": mean net profit above 0) | 0.9990 | 1.0000 | no |

## Descriptive rows (no verdict)

| sample | n | events | Brier D [95%] | log loss D [95%] |
|---|---|---|---|---|
| ATP | 1378 | 15 | 0.0170 [0.0114, 0.0216] | 0.0435 [0.0296, 0.0554] |
| WTA | 863 | 9 | 0.0154 [0.0101, 0.0202] | 0.0366 [0.0252, 0.0467] |
| retirements excluded | 2180 | 24 | 0.0160 [0.0122, 0.0194] | 0.0400 [0.0307, 0.0490] |

Logit fit, win ~ 1 + logit(price) + logit(Elo) on the lower-priced player of each match (2241 matches, 24 events, 2000 valid draws): price coefficient 1.171; Elo coefficient -0.150, 95% event-bootstrap interval [-0.296, 0.004].
