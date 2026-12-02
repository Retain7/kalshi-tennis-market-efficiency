# Kalshi Tennis Market Efficiency

Can a model of tennis players beat the prices on Kalshi's tennis markets? Pre-registered tests of a results-based Elo rating and a market-fitted strength model against Kalshi match prices (ATP and WTA, 2025 to 2026). Each design was written before its test data was read, and every contract is held to settlement.

**Result: no edge found.** A frozen Elo scores worse than the market price, and a strength model fitted to the market's own earlier prices predicts those prices better than Elo but still loses to the market on outcomes. Full write-ups, with limitations, are in [NOTES.md](NOTES.md).

## Main studies
| Study | Question | Result |
|---|---|---|
| **Elo vs price** | Does a frozen, results-only Elo (tuned on pre-2025 results, surface-aware, passed a validation gate) beat the Kalshi price 15 minutes before the start? 2,241 Slam and 1000 matches, 24 events. | The price scores better: Brier gap 0.016 [0.013, 0.020], log-loss gap 0.041. A rule that traded on Elo-versus-price disagreements lost 2.8 cents per contract after fees. Duplicate results and the 7-14 day look-ahead lag changed the gap by under 0.001. |
| **Market-fitted strength** (bracket engine + ridge fit) | Within a tournament, does a ridge fit of player strengths to earlier-round prices, anchored on Elo, predict the next match's price better than Elo alone? | The pre-registered test failed its kill rule (its target was mostly default 0.50 quotes). A post-hoc test against the pre-start price shows a clear gain over Elo (squared logit error 0.196 vs 0.251, 24 events), but the market still scores better on outcomes (Brier 0.1902 vs 0.1950). Exploratory; no alpha shown. |

![Calibration of price and Elo](data_visualization/elo_vs_price/calibration.png)

Both are roughly calibrated; the price still has the lower Brier score (0.195 vs 0.212). Full tables: [reports/elo_vs_price.md](reports/elo_vs_price.md), [reports/strength_fit.md](reports/strength_fit.md), [reports/strength_fit_run3.md](reports/strength_fit_run3.md), [reports/outright_scan.md](reports/outright_scan.md).

Where Elo is closest to the price (exploratory slices): matches with a top-10 player, experienced players, and matches where Elo and the price agree. It is furthest behind when they pick different favourites. Surface made no visible difference.

## Other work
| Study | Result |
|---|---|
| **Tape study** ([REPORT.md](REPORT.md)): does any price band earn more than its fee? About 33M ATP trades, cells chosen on 2025 and tested once on 2026. | No edge. 2025 winners did not replicate. In-play takers at 50-79 cents lose about 3.6 cents net. |
| **Outright scan**: do tournament-winner prices break no-arbitrage bounds against match prices, net of fees? 31 events. | 151 short episodes in the historical quotes (median about 1 cent, 1-3 minutes). Quotes only: depth, fills and simultaneous legs were not observed, so executability is not established. |
| **Earlier work** ([docs/earlier_work.md](docs/earlier_work.md)): do tournament prices lag match prices? | Co-movement within about 10 minutes; a real delay could not be separated from stale quotes. |

## Limitations
- About 24 independent events in the Elo and strength studies. The strength result is post-hoc.
- The fee coefficients (taker 0.07, maker 0.0175) come from secondary sources; the official fee page could not be retrieved.
- Match start is detected from price activity and agrees only weakly with scheduled starts.
- Elo sees other events' results with a 7-14 day lag; the cost of that lag was bounded (about 0.0005 Brier) with a leaky upper-bound rerun.
- Tour-level splits and per-study caveats are in `NOTES.md`.

## Contents
- `NOTES.md`: pre-registrations and results for every study.
- `src/tdm/entities/elo.py`: Elo. `src/tdm/model/`: bracket engine and ridge strength fit. `src/tdm/analysis/`: the studies (`elo_*.py`, `strength_fit_*.py`, `tape_study.py`, `outright_scan.py`, earlier work). `src/tdm/io/`: downloads and loaders. `src/tdm/fees.py`: fee model.
- `config/default.yaml`: parameters fixed in advance (including the frozen Elo values).
- `tests/`: pytest suite. `data_visualization/`: figures. `docs/`: spec and archived work. `REPORT.md`: tape study report.

## Usage
The raw data is not in the repo (see below), so the pipeline commands only run after you download it. `python -m pytest` runs without it.
```
pip install -r requirements.txt
python -m pytest
# Elo vs price
PYTHONPATH=src python src/tdm/analysis/elo_freeze.py
PYTHONPATH=src python src/tdm/analysis/elo_match_table.py
PYTHONPATH=src python src/tdm/analysis/elo_vs_price.py
# market-fitted strength
PYTHONPATH=src python src/tdm/analysis/strength_fit_table.py
PYTHONPATH=src python src/tdm/analysis/strength_fit_run.py            # registered target
PYTHONPATH=src python src/tdm/analysis/strength_fit_run.py --frozen   # post-hoc, exploratory
# other studies
PYTHONPATH=src python src/tdm/analysis/tape_study.py --stage train
PYTHONPATH=src python src/tdm/analysis/tape_study.py --stage test
PYTHONPATH=src python src/tdm/analysis/outright_scan.py
```
The tape study's test stage runs once on 2026 data and refuses to start until the selected cells are recorded in `NOTES.md`. Outputs go to `reports/` (only the four study reports and the tape-study files are tracked).

Raw data is not included. It is obtained from Kalshi's public API and free tennis results files; see `data/README.md`.

## Data sources
Match results: Jeff Sackmann / Tennis Abstract (CC BY-NC-SA 4.0) and TennisMyLife. Prices and trades: Kalshi public API. For research use only.
