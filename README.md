# Kalshi ATP Calibration and Price Swing Study

Are Kalshi's ATP match-winner prices calibrated, including after big in-match moves, and how much do they swing? `CLAUDE.md` holds the brief and the phase plan.

**Status (2026-11-03).** Phases 0 (data audit), 1 (calibration) and 2 (price swings) are built, with several follow-up studies. Finding: prices are calibrated at the start, through the match and after big jumps, and nothing tested is profitable after fees (reversals as taker and maker, longshots, crossed books, buying pressure, ratings and form, mean reversion). Details: `docs/strategy.md`. Next: pre-match price drift, fatigue, and the WTA markets. Their data is partly saved (see "Saved but not yet used").

## Where to read what
| Want to read | File |
|---|---|
| Data audit | `docs/phase0.md` |
| Calibration after big moves, opening odds, the reversal lead | `docs/phase1.md` |
| Price swings | `docs/phase2.md` |
| Ratings, form, workload and buying-pressure tests | `docs/hypotheses.md` |
| Pattern search: imbalance, tiebreaks, cycles, start price, luck | `docs/fundamentals.md` |
| Strategy tests, ideas not yet tested, live logger | `docs/strategy.md` |
| Why each choice was made (D1-D28) | `docs/decisions.md` |
| Every table, column and figure; which command makes it | `docs/data.md` |

Notebooks (`notebooks/phase0|1|2.ipynb`) show each phase's tables and charts; they need `jupyter`, which is not in `requirements.txt`.

## Code map (`src/`)
| Module | What it does | Run as |
|---|---|---|
| `kalshi.py` | Download Kalshi market lists, 1-minute candles; read saved trades (`load_trades`) | `python -m src.kalshi markets\|candles [SERIES]` |
| `trades.py` | Download the full trade tape | `python -m src.trades` |
| `matches.py` | Load TennisMyLife (TML) results, match Kalshi markets to real matches | `python -m src.matches` |
| `analysis.py` | Fee formula, combined price series, play windows, Phase 0 audit, Phase 1 calibration, shared bootstrap helpers | `python -m src.analysis [audit\|phase1]` |
| `events.py` | Detect price jumps in the trade tape | `python -m src.events` |
| `markov.py` | Point-game-set-match win-probability model | (library) |
| `players.py` | Per-player calibration of the opening price | `python -m src.players` |
| `reversals.py` | Reversal study, taker backtest, resting-order replay | `python -m src.reversals` |
| `ratings.py` | Elo with surface adjustment; surface, form and workload tests | `python -m src.ratings` |
| `flow.py` | Buying-pressure tests | `python -m src.flow` |
| `fundamentals.py` | Pattern search (imbalance, tiebreaks, cycles, start price, luck) | `python -m src.fundamentals` |
| `swings.py` | Phase 2 swing measures | `python -m src.swings` |
| `overview.py` | Plain pictures of the data | `python -m src.overview` |
| `longshots.py`, `crossed.py` | Longshot-bias table; crossed-book screen | `python -m src.longshots`, `python -m src.crossed` |
| `live.py` | Live order-book and score logger | `python -m src.live all` (see `docs/strategy.md`) |

## Setup
```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt          # add requirements-dev.txt for the optional linter
```
Python 3.14 was used. Everything uses free, unauthenticated sources: the Kalshi public market-data API, TennisMyLife's ATP CSVs (D2), and a GitHub mirror of Sackmann's WTA CSVs (D27). Never add a paid source.

## Reproduce every result from scratch
Run from the project root. Each download skips files that already exist, so a stopped run can simply be started again.
```
# 1. Kalshi ATP market lists (seconds) and 1-minute candles (~1-2 hours at the free rate limit)
.venv/bin/python -m src.kalshi markets
.venv/bin/python -m src.kalshi candles

# 2. TennisMyLife ATP results (2021 on, plus 2025-26 qualifying), saved untouched in data/raw/tml/
mkdir -p data/raw/tml/quali && cd data/raw/tml
for y in 2021 2022 2023 2024 2025 2026; do curl -sfO https://stats.tennismylife.org/data/$y.csv; done
cd quali && for y in 2025 2026; do curl -sfO https://stats.tennismylife.org/data/atp_quali/${y}_atp_quali.csv; done
cd ../../../..

# 3. Match Kalshi markets to TML results (events.csv, name_matches.csv)
.venv/bin/python -m src.matches

# 4. Candle table, combined series, play windows, Phase 1 dataset, Phase 0 audit numbers and figures
#    (~5 min to build the candle table, ~2 min after; delete a data/clean file to force its rebuild)
.venv/bin/python -m src.analysis

# 5. Full trade tape (~10,000 markets, ~2 GB, ~2 hours; re-run until it reports 0 failures)
.venv/bin/python -m src.trades

# 6. Phase 1: jump events (minutes), then the calibration sweep, splits, look-ahead checks, Markov comparison (~30-60 min)
.venv/bin/python -m src.events
.venv/bin/python -m src.analysis phase1

# 7. Follow-ups. Order matters for the middle three: ratings creates hypotheses_winner.csv, flow adds a row, fundamentals reads it.
.venv/bin/python -m src.players
.venv/bin/python -m src.reversals
.venv/bin/python -m src.ratings       # ~30 s
.venv/bin/python -m src.flow          # ~2 min first run
.venv/bin/python -m src.fundamentals  # ~8 min
.venv/bin/python -m src.swings        # Phase 2, ~1 min
.venv/bin/python -m src.overview
.venv/bin/python -m src.longshots
.venv/bin/python -m src.crossed

# Tests and lint
.venv/bin/pytest -q
.venv/bin/ruff check src tests         # needs requirements-dev.txt
```
The Kalshi lists grow daily and TML updates as matches finish, so a fresh run gives different numbers from the write-ups. The reference raw files were saved on 2026-10-25 (Kalshi, TML); every number in `docs/` comes from them. All random draws use fixed seeds, so re-running on the same raw files reproduces every table (checked after the 2026-11-03 cleanup, D28).

## Saved but not yet used
Downloaded on 2026-11-03 for the next studies (D27); no code reads them yet, and ATP results are unaffected because code only reads the series in `kalshi.SERIES`.
```
# Kalshi WTA market lists and candles (candles took ~1.5 hours)
.venv/bin/python -m src.kalshi markets KXWTAMATCH KXWTACHALLENGERMATCH
.venv/bin/python -m src.kalshi candles KXWTAMATCH
# WTA results (Sackmann archive mirror, CC BY-NC-SA 4.0, personal research use)
mkdir -p data/raw/sackmann_wta && cd data/raw/sackmann_wta
for y in 2025 2026; do for f in wta_matches wta_matches_qual_itf; do curl -sfO https://raw.githubusercontent.com/Aneeshers/tennis-sackmann-archive/main/wta/${f}_$y.csv; done; done
cd ../../..
```
Also in `data/raw/`: the Challenger market lists (D1) and `sackmann/` (an ATP cross-check copy that no code reads).

## Layout
`data/raw/` untouched downloads (not in git) · `data/clean/` derived tables (the `.gz` ones are not in git; rebuild them with the commands above) · `src/` code · `tests/` pytest · `docs/` decisions, data dictionary, phase write-ups · `notebooks/` one per phase · `figures/` charts.
