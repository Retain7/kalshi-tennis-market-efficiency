# Coverage manifest: tennis outright events

103 outright events, 3684 markets from hourly candles (`data/raw/kalshi_tdm/`); no usability screen. "Settled or closed" means close date on or before 2026-11-27 (95 events). In scope (D3) = ATP or WTA Slam or 1000 level; 250, 500 and Finals are kept and labelled.

Kill criterion 1: 33 in-scope settled or closed events with candles (ATP 16, WTA 17) against a minimum of 10.

## Events by tour, level and year (settled or closed)

| Tour | Level | Year | Events | Markets | Contracts |
|---|---|---|---|---|---|
| ATP | 1000 | 2026 | 9 | 379 | 23,724,240 |
| ATP | 250 | 2025 | 2 | 21 | 7,064 |
| ATP | 250 | 2026 | 18 | 363 | 11,204,905 |
| ATP | 500 | 2025 | 3 | 64 | 33,897 |
| ATP | 500 | 2026 | 8 | 214 | 9,177,048 |
| ATP | Finals | 2025 | 2 | 18 | 2,284,455 |
| ATP | Finals | 2026 | 2 | 16 | 828,193 |
| ATP | Slam | 2025 | 3 | 594 | 114,670,731 |
| ATP | Slam | 2026 | 4 | 186 | 163,716,191 |
| WTA | 1000 | 2025 | 2 | 41 | 44,658 |
| WTA | 1000 | 2026 | 8 | 249 | 26,084,779 |
| WTA | 250 | 2026 | 14 | 324 | 1,207,438 |
| WTA | 500 | 2026 | 11 | 252 | 7,722,531 |
| WTA | Finals | 2025 | 1 | 7 | 575,173 |
| WTA | Finals | 2026 | 1 | 9 | 242,648 |
| WTA | Slam | 2025 | 3 | 592 | 54,314,445 |
| WTA | Slam | 2026 | 4 | 155 | 56,985,577 |

Per-event volume, markets and distinct traded hours are columns of `reports/coverage_events.csv`. Match links: `reports/match_link.csv`; draw record: `reports/draw_release.csv`.
