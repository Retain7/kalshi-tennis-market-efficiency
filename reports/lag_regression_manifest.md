# Lag regression manifest

Data: data/processed/kalshi 1-minute candles (match and outright), draws, milestones (scheduled start). Clean-settled main-draw matches before the final; players with an outright market.
Lags 0-10 min, no intercept, event-clustered. Fresh = two-sided and under 5 min old at both ends of each change.
Bootstrap: wild cluster bootstrap by event, 9999 draws, seed 42. Lead check: title change on match change at lag 0 plus match changes 1-10 min later.

The fake-time comparison does not control the structural slope (the title price depends on the match price by construction); lags 1-3 min cannot be told from stale or late 1-minute candles.
Change-event variants (outright changes only, outright trades only): one row per outright candle / trade price that differs from the previous one (trades: last trade of each second), previous one at most 30 min earlier; match change cumulated over that stretch; lags 1-10 count minutes before the previous change. Trade prices include bid-ask bounce. Lead check as for the others. Their minute counts below are not minutes of two-sided quotes (trades variant: trade records).

| variant | matches used | dropped (start missing, after close or over the cap) | player windows | placebo windows | matches with no placebo window | real rows | placebo rows | outright minutes two-sided / one-sided / no quote (live windows) |
|---|---|---|---|---|---|---|---|---|
| primary | 2739 | 478 | 3086 | 9258 | 0 | 88,359 | 10,034 | 143,977 / 226,250 / 69,214 |
| live window 4 h | 2586 | 631 | 2885 | 8655 | 0 | 78,908 | 8,548 | 131,642 / 188,897 / 62,336 |
| live window 8 h | 2790 | 427 | 3154 | 9462 | 0 | 89,672 | 10,356 | 147,842 / 249,308 / 70,735 |
| any quote age (two-sided) | 2739 | 478 | 3086 | 9258 | 0 | 128,940 | 50,459 | 143,977 / 226,250 / 69,214 |
| outright changes only | 2739 | 478 | 3086 | 9258 | 0 | 20,688 | 434 | 143,977 / 226,250 / 69,214 |
| outright trades only | 2739 | 478 | 3086 | 9258 | 0 | 25,268 | 735 | 291,421 / 0 / 148,020 |

## Delayed part, delayed share and lead check (live matches)

| variant | group | lag 0 | cumulative at lag 10 | delayed (lags 1-10) [95% bootstrap] | delayed share [95% bootstrap] | lead sum [95%] |
|---|---|---|---|---|---|---|
| primary | All rounds | 0.049 | 0.142 | 0.093 [0.081, 0.105] | 66% [57, 75] | -0.009 [-0.017, -0.001] |
| primary | Earlier rounds | 0.018 | 0.069 | 0.051 [0.037, 0.064] | 73% [65, 83] | -0.007 [-0.013, -0.000] |
| primary | Round of 16 | 0.014 | 0.085 | 0.071 [0.057, 0.085] | 83% [78, 90] | -0.003 [-0.007, 0.001] |
| primary | Quarterfinal | 0.070 | 0.185 | 0.116 [0.089, 0.143] | 62% [53, 73] | -0.027 [-0.053, -0.000] |
| primary | Semifinal | 0.159 | 0.384 | 0.225 [0.184, 0.267] | 59% [47, 72] | 0.003 [-0.029, 0.036] |
| live window 4 h | All rounds | 0.046 | 0.139 | 0.094 [0.080, 0.108] | 67% [58, 77] | -0.008 [-0.017, 0.001] |
| live window 4 h | Earlier rounds | 0.018 | 0.068 | 0.050 [0.035, 0.065] | 73% [62, 86] | -0.007 [-0.014, 0.000] |
| live window 4 h | Round of 16 | 0.012 | 0.083 | 0.071 [0.059, 0.083] | 85% [80, 91] | -0.003 [-0.007, 0.001] |
| live window 4 h | Quarterfinal | 0.064 | 0.178 | 0.114 [0.085, 0.143] | 64% [53, 75] | -0.022 [-0.049, 0.005] |
| live window 4 h | Semifinal | 0.152 | 0.387 | 0.235 [0.191, 0.279] | 61% [47, 76] | 0.008 [-0.030, 0.045] |
| live window 8 h | All rounds | 0.048 | 0.141 | 0.093 [0.081, 0.105] | 66% [58, 75] | -0.009 [-0.017, -0.001] |
| live window 8 h | Earlier rounds | 0.018 | 0.068 | 0.050 [0.037, 0.063] | 74% [65, 83] | -0.006 [-0.012, 0.001] |
| live window 8 h | Round of 16 | 0.014 | 0.085 | 0.071 [0.057, 0.084] | 83% [78, 90] | -0.003 [-0.007, 0.001] |
| live window 8 h | Quarterfinal | 0.070 | 0.185 | 0.116 [0.089, 0.143] | 62% [53, 73] | -0.027 [-0.053, -0.000] |
| live window 8 h | Semifinal | 0.159 | 0.384 | 0.225 [0.184, 0.267] | 59% [47, 72] | 0.003 [-0.029, 0.036] |
| any quote age (two-sided) | All rounds | 0.036 | 0.110 | 0.074 [0.065, 0.083] | 67% [60, 76] | -0.007 [-0.013, -0.001] |
| any quote age (two-sided) | Earlier rounds | 0.011 | 0.047 | 0.035 [0.025, 0.045] | 75% [67, 84] | -0.004 [-0.008, 0.001] |
| any quote age (two-sided) | Round of 16 | 0.011 | 0.070 | 0.058 [0.047, 0.070] | 84% [79, 91] | -0.002 [-0.005, 0.001] |
| any quote age (two-sided) | Quarterfinal | 0.059 | 0.166 | 0.106 [0.079, 0.133] | 64% [54, 75] | -0.025 [-0.047, -0.003] |
| any quote age (two-sided) | Semifinal | 0.148 | 0.365 | 0.217 [0.177, 0.259] | 60% [48, 74] | 0.003 [-0.025, 0.031] |
| outright changes only | All rounds | 0.103 | 0.327 | 0.224 [0.193, 0.254] | 69% [61, 76] | -0.030 [-0.058, -0.001] |
| outright changes only | Earlier rounds | 0.056 | 0.238 | 0.182 [0.152, 0.212] | 76% [69, 84] | -0.030 [-0.065, 0.004] |
| outright changes only | Round of 16 | 0.044 | 0.271 | 0.227 [0.183, 0.270] | 84% [80, 88] | -0.005 [-0.026, 0.015] |
| outright changes only | Quarterfinal | 0.119 | 0.335 | 0.216 [0.163, 0.268] | 64% [56, 73] | -0.063 [-0.131, 0.005] |
| outright changes only | Semifinal | 0.196 | 0.488 | 0.292 [0.215, 0.370] | 60% [47, 72] | -0.009 [-0.058, 0.040] |
| outright trades only | All rounds | 0.106 | 0.207 | 0.101 [0.056, 0.147] | 49% [36, 58] | 0.058 [0.031, 0.084] |
| outright trades only | Earlier rounds | 0.065 | 0.161 | 0.096 [0.046, 0.146] | 60% [41, 71] | 0.019 [-0.032, 0.071] |
| outright trades only | Round of 16 | 0.059 | 0.213 | 0.154 [0.076, 0.232] | 72% [53, 83] | 0.045 [0.017, 0.073] |
| outright trades only | Quarterfinal | 0.116 | 0.225 | 0.109 [0.054, 0.164] | 48% [33, 59] | 0.035 [-0.014, 0.085] |
| outright trades only | Semifinal | 0.221 | 0.299 | 0.078 [0.020, 0.138] | 26% [10, 38] | 0.104 [0.058, 0.151] |
