# Run 3 (post-hoc, exploratory): strength fit vs Elo alone, target = frozen pre-start price

Commit: 95c1f69fa82c1eb5bfd7b4986b3ebe910565b10e (uncommitted changes present)
Targets: 1291 (ATP 802, WTA 489), events: 24. Target = frozen pre-start price; 130 of 1421 targets have none and are dropped.

## Primary (D = fit squared logit error - Elo squared logit error; negative = fit better)

Mean D -0.0549, 95% percentile-t interval [-0.0712, -0.0385], one-sided p = 0.0001, t = -7.060, se 0.0078. Mean squared error: fit 0.1959, Elo 0.2508.

**Kill rule: passed (p < 0.05 and mean D < 0).**

## Second comparison (per-player prior weight minus single lambda, squared logit error vs target)

-0.0051 [-0.0097, -0.0005], p=0.0181

## Secondary (no verdict; lambda per fold as in the primary)

| row | fit - Elo, mean [95% interval], one-sided p |
|---|---|
| absolute error vs frozen pre-start target | -0.0511 [-0.0648, -0.0374], p=0.0001 |
| Brier vs outcomes | -0.0037 [-0.0066, -0.0007], p=0.0088 |
| log loss vs outcomes | -0.0100 [-0.0177, -0.0025], p=0.0065 |

| mean score vs outcomes (same matches) | fit | Elo | frozen market price |
|---|---|---|---|
| Brier | 0.1950 | 0.1986 | 0.1902 |
| log loss | 0.5723 | 0.5823 | 0.5598 |

| row | fit - Elo, mean [95% interval], one-sided p |
|---|---|
| squared error vs target, ATP (n=802, events 15) | -0.0637 [-0.0859, -0.0419], p=0.0001 |
| squared error vs target, WTA (n=489, events 9) | -0.0406 [-0.0710, -0.0101], p=0.0065 |

## Squared logit error against the frozen pre-start target over the lambda grid (per-player prior, all targets, no held-out choice)

| lambda | 0.0316 | 0.1 | 0.316 | 1 | 3.16 | 10 | 31.6 | 100 | 316 |
|---|---|---|---|---|---|---|---|---|---|
| mean squared error | 0.2210 | 0.2138 | 0.2033 | 0.1959 | 0.2021 | 0.2208 | 0.2376 | 0.2460 | 0.2492 |

Elo alone: 0.2508.

## Lambda chosen per held-out event

| event | lambda |
|---|---|
| KXAOMEN-26 | 1 |
| KXAOWOMEN-26 | 1 |
| KXATP-26CINCIN | 1 |
| KXATP-26MONTRE | 1 |
| KXATP-26ROME | 1 |
| KXATP-26SHANGH | 1 |
| KXATP-26USO | 1 |
| KXATP-26WIM | 1 |
| KXFOMEN-26 | 1 |
| KXFOMENSINGLES-25 | 1 |
| KXFOWOMEN-26 | 1 |
| KXFOWOMENSINGLES-25 | 1 |
| KXIWMEN-26 | 1 |
| KXIWWOMEN-26 | 1 |
| KXMADMEN-26 | 1 |
| KXMADWOMEN-26 | 1 |
| KXMCMMEN-26 | 1 |
| KXMOMEN-26 | 1 |
| KXMOWOMEN-26 | 1 |
| KXUSOMENSINGLES-25 | 1 |
| KXUSOWOMENSINGLES-25 | 1 |
| KXWMENSINGLES-25 | 1 |
| KXWTA-26ROME | 1 |
| KXWWOMENSINGLES-25 | 1 |
