# Strength fit vs Elo alone (registered primary comparison, run once)

Commit: d5f2d8e065d193c0119a33fcb6dbc7fe2d3cc473 (uncommitted changes present)
Targets: 1421 (ATP 868, WTA 553), events: 24. Target = first fresh mid after listing; 1157 targets have a target logit of exactly 0 (mid 0.50).

## Primary (D = fit squared logit error - Elo squared logit error; negative = fit better)

Mean D +0.0033, 95% percentile-t interval [-0.0108, +0.0173], one-sided p = 0.6854, t = 0.499, se 0.0067. Mean squared error: fit 1.5294, Elo 1.5260.

**Kill rule: TRIGGERED (p >= 0.05 or mean D >= 0): stop, fix the strength model before any further analysis.**

## Secondary (no verdict; lambda per fold as in the primary)

| row | fit - Elo, mean [95% interval], one-sided p |
|---|---|
| squared error vs frozen pre-start target (n=1291) | -0.0250 [-0.0302, -0.0199], p=0.0001 |
| absolute error vs first-fresh-mid target | +0.0014 [-0.0041, +0.0069], p=0.6959 |
| Brier vs outcomes | -0.0013 [-0.0021, -0.0006], p=0.0001 |
| log loss vs outcomes | -0.0036 [-0.0055, -0.0018], p=0.0001 |
| squared error vs target, ATP (n=868, events 15) | +0.0075 [-0.0143, +0.0294], p=0.7581 |
| squared error vs target, WTA (n=553, events 9) | -0.0031 [-0.0230, +0.0159], p=0.3594 |

## Squared logit error against the first-fresh-mid target over the lambda grid (per-player prior, all targets, no held-out choice)

| lambda | 0.0316 | 0.1 | 0.316 | 1 | 3.16 | 10 | 31.6 | 100 | 316 |
|---|---|---|---|---|---|---|---|---|---|
| mean squared error | 1.6341 | 1.6205 | 1.5944 | 1.5586 | 1.5301 | 1.5211 | 1.5225 | 1.5246 | 1.5255 |

Elo alone: 1.5260.

## Lambda chosen per held-out event

| event | lambda |
|---|---|
| KXAOMEN-26 | 10 |
| KXAOWOMEN-26 | 10 |
| KXATP-26CINCIN | 10 |
| KXATP-26MONTRE | 10 |
| KXATP-26ROME | 10 |
| KXATP-26SHANGH | 10 |
| KXATP-26USO | 31.6 |
| KXATP-26WIM | 10 |
| KXFOMEN-26 | 10 |
| KXFOMENSINGLES-25 | 10 |
| KXFOWOMEN-26 | 10 |
| KXFOWOMENSINGLES-25 | 10 |
| KXIWMEN-26 | 10 |
| KXIWWOMEN-26 | 10 |
| KXMADMEN-26 | 10 |
| KXMADWOMEN-26 | 10 |
| KXMCMMEN-26 | 10 |
| KXMOMEN-26 | 31.6 |
| KXMOWOMEN-26 | 31.6 |
| KXUSOMENSINGLES-25 | 31.6 |
| KXUSOWOMENSINGLES-25 | 10 |
| KXWMENSINGLES-25 | 10 |
| KXWTA-26ROME | 10 |
| KXWWOMENSINGLES-25 | 10 |
