# Outright vs match consistency: scan and residual levels

Events scanned: 31 of 33 in-scope events (the rest have no elimination times). Quotes: fresh (at most 5 min old) two-sided. Fee: taker 0.07 * p * (1 - p) per leg (coefficient user-supplied, unverified), unrounded; "positive_rounded" = episodes still positive at the peak minute with the fee rounded up to a cent on 100 contracts. Sizes are cents per contract set. Fill evidence: an outright trade at a Yes price at or above each leg's bid during the episode.

## Scan: totals

| constraint | events_scanned | gross_episodes | net_episodes | events_with_net | largest_net_c | median_net_c | positive_rounded | all_legs_printed | any_leg_printed | median_minutes | median_days | median_net_per_dollar_day |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C2 every remaining | 31 | 1111 | 62 | 13 | 20.966 | 0.547 | 61 | 36 | 49 | 2.000 | 2.231 | 0.001 |
| C2 all fresh legs (subset) | 31 | 2075 | 129 | 19 | 20.966 | 0.640 | 127 | 70 | 109 | 2.000 | 3.019 | 0.000 |
| C3 outright vs match | 31 | 265 | 85 | 15 | 63.057 | 1.090 | 85 | 48 | 48 | 1.000 | 0.112 | 0.037 |
| C4 same match pair | 31 | 54 | 4 | 3 | 1.551 | 1.187 | 4 | 2 | 4 | 3.500 | 0.044 | 0.271 |
| C5 half | 31 | 0 | 0 | 0 | nan | nan | 0 | 0 | 0 | nan | nan | nan |

Constraints: C2 every remaining = buy No on every remaining player (all must have a fresh quote); C2 subset = buy No on every remaining player with a fresh quote (pays at least k - 1); C3 = outright bid above the match ask, buy match Yes and outright No; C4 = two players of one match with bids summing above 1, buy No on both; C5 = C2 applied to the top half and the bottom half of the draw separately (no half-winner market exists, so the executable form is the buy-No side per half).

## Scan: episodes per event (largest net in cents)

| event | C2 every remaining | C2 all fresh legs (subset) | C3 outright vs match | C4 same match pair | C5 half |
|---|---|---|---|---|---|
| KXFOWOMENSINGLES-25 | 0 | 0 | 0 | 0 | 0 |
| KXFOMENSINGLES-25 | 0 | 0 | 0 | 0 | 0 |
| KXWWOMENSINGLES-25 | 1 (1.0) | 4 (2.3) | 0 | 0 | 0 |
| KXWMENSINGLES-25 | 0 | 0 | 0 | 0 | 0 |
| KXUSOWOMENSINGLES-25 | 2 (0.2) | 3 (0.2) | 0 | 0 | 0 |
| KXUSOMENSINGLES-25 | 0 | 0 | 0 | 0 | 0 |
| KXAOWOMEN-26 | 0 | 1 (1.5) | 0 | 0 | 0 |
| KXAOMEN-26 | 8 (0.8) | 8 (0.8) | 0 | 0 | 0 |
| KXIWWOMEN-26 | 2 (0.5) | 4 (3.4) | 1 (1.6) | 0 | 0 |
| KXIWMEN-26 | 3 (1.2) | 17 (3.1) | 0 | 0 | 0 |
| KXMOWOMEN-26 | 0 | 0 | 0 | 0 | 0 |
| KXMOMEN-26 | 0 | 1 (0.2) | 2 (5.3) | 0 | 0 |
| KXMCMMEN-26 | 4 (1.4) | 7 (1.5) | 15 (9.6) | 1 (0.9) | 0 |
| KXMADWOMEN-26 | 8 (1.6) | 8 (1.6) | 11 (11.7) | 1 (1.6) | 0 |
| KXMADMEN-26 | 13 (12.2) | 13 (12.2) | 9 (1.7) | 2 (1.5) | 0 |
| KXWTA-26ROME | 11 (21.0) | 12 (21.0) | 4 (16.1) | 0 | 0 |
| KXATP-26ROME | 0 | 15 (3.0) | 2 (63.1) | 0 | 0 |
| KXFOWOMEN-26 | 2 (0.2) | 11 (3.0) | 0 | 0 | 0 |
| KXFOMEN-26 | 5 (0.6) | 9 (7.3) | 0 | 0 | 0 |
| KXWTA-26WIM | 0 | 2 (1.5) | 0 | 0 | 0 |
| KXATP-26WIM | 1 (1.2) | 7 (1.2) | 0 | 0 | 0 |
| KXWTA-26TORONT | 0 | 0 | 8 (6.2) | 0 | 0 |
| KXATP-26MONTRE | 0 | 0 | 6 (4.0) | 0 | 0 |
| KXATP-26CINCIN | 0 | 3 (1.2) | 3 (0.6) | 0 | 0 |
| KXWTA-26CINCIN | 0 | 2 (0.7) | 1 (0.7) | 0 | 0 |
| KXWTA-26USO | 0 | 0 | 0 | 0 | 0 |
| KXATP-26USO | 0 | 0 | 2 (0.4) | 0 | 0 |
| KXWTA-26BEIJIN | 2 (0.5) | 2 (0.5) | 6 (4.4) | 0 | 0 |
| KXATP-26SHANGH | 0 | 0 | 7 (22.5) | 0 | 0 |
| KXWTA-26WUHAN | 0 | 0 | 8 (17.8) | 0 | 0 |
| KXATP-26PARIS | 0 | 0 | 0 | 0 | 0 |

## Scan: ten largest episodes

| constraint | event | key | round | start_ts | minutes | peak_net_c | peak_net_rounded_c | n_legs | legs_printed | days_to_settle |
|---|---|---|---|---|---|---|---|---|---|---|
| C3 outright vs match | KXATP-26ROME | KXATP-26ROME-SIN | Round of 16 | 1778513820 | 1 | 63.06 | 63.05 | 1 | 0 | 6.09 |
| C3 outright vs match | KXATP-26SHANGH | KXATP-26SHANGH-ALC | Round of 16 | 1791806400 | 2 | 22.49 | 22.48 | 1 | 1 | 6.05 |
| C2 all fresh legs (subset) | KXWTA-26ROME |  | Semifinal | 1778790780 | 2 | 20.97 | 20.96 | 3 | 2 | 1.94 |
| C2 every remaining | KXWTA-26ROME |  | Semifinal | 1778790780 | 2 | 20.97 | 20.96 | 3 | 2 | 1.94 |
| C3 outright vs match | KXWTA-26WUHAN | KXWTA-26WUHAN-SWI | Semifinal | 1792241880 | 6 | 17.78 | 17.78 | 1 | 1 | 1.04 |
| C3 outright vs match | KXWTA-26ROME | KXWTA-26ROME-SWI | Semifinal | 1778797380 | 1 | 16.11 | 16.09 | 1 | 1 | 1.86 |
| C2 all fresh legs (subset) | KXMADMEN-26 |  | Quarterfinal | 1777516560 | 6 | 12.18 | 12.15 | 6 | 6 | 3.57 |
| C2 every remaining | KXMADMEN-26 |  | Quarterfinal | 1777516560 | 6 | 12.18 | 12.15 | 6 | 6 | 3.57 |
| C3 outright vs match | KXMADWOMEN-26 | KXMADWOMEN-26-MAND | Final | 1777735920 | 2 | 11.68 | 11.67 | 1 | 0 | 0.05 |
| C3 outright vs match | KXMCMMEN-26 | KXMCMMEN-26-JSIN | Final | 1776000000 | 3 | 9.62 | 9.61 | 1 | 1 | 0.09 |

## Residual levels: outright mid minus model title probability

Model: bracket engine, frozen Elo plus strength fit at lambda = 1 (per-player prior weight), inputs at the round start; round start = first round at the first scheduled match start, later rounds at the first minute with at most that many players left. Matches in play at that minute are left out of the fit inputs. Cost = outright spread + one taker fee at the mid. Rows: 512 player-round-starts in 23 events; round starts dropped: 35 missing Elo rating of a remaining player, 2 bracket probabilities not summing to 1; remaining players without a fresh quote at those minutes (not used): 2483; scanned events without Elo-linked matches: 7.

### By price bucket (outright mid, dollars)

| price_bucket | n | mean_residual_c | median_abs_residual_c | median_cost_c | share_exceeding_cost |
|---|---|---|---|---|---|
| 0.01-0.05 | 135 | 0.01 | 0.98 | 1.17 | 0.34 |
| 0.05-0.15 | 159 | -0.08 | 2.12 | 1.82 | 0.45 |
| 0.15-0.4 | 126 | 1.76 | 5.21 | 3.10 | 0.63 |
| 0.4-1 | 92 | 5.00 | 6.04 | 3.72 | 0.63 |

### By round

| round | n | mean_residual_c | median_abs_residual_c | median_cost_c | share_exceeding_cost |
|---|---|---|---|---|---|
| Round of 128 | 20 | 0.59 | 1.38 | 1.49 | 0.40 |
| Round of 96 | 4 | 2.03 | 2.35 | 2.66 | 0.50 |
| Round of 64 | 43 | 4.10 | 2.63 | 2.26 | 0.63 |
| Round of 32 | 93 | 1.18 | 2.84 | 1.87 | 0.57 |
| Round of 16 | 116 | 1.41 | 1.50 | 2.14 | 0.41 |
| Round of 8 | 117 | 0.97 | 2.18 | 2.27 | 0.48 |
| Round of 4 | 78 | 0.85 | 3.17 | 3.33 | 0.53 |
| Round of 2 | 41 | 0.52 | 4.33 | 3.35 | 0.54 |

All rows: share with |residual| > cost = 0.500 (256 of 512).
