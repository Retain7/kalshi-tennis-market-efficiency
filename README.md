# Kalshi ATP Calibration and Price Swing Study

See `CLAUDE.md` for the project goal and phases. Phases 0 (data audit) and 1 (calibration) are built. Results are in `docs/phase0.md` and `docs/phase1.md`.

## Setup
```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```
Everything uses free, unauthenticated sources: the Kalshi public market-data API and TennisMyLife's ATP CSVs (`docs/decisions.md` D3b).

## Reproduce Phase 0 from scratch
Run from the project root. Each download step skips files that already exist.
```
# 1. Kalshi market lists (seconds) and 1-minute candles for tour-level markets (saved as .json.gz;
#    ~1-2 hours at the free rate limit; if it stops on a network error, just re-run, it resumes)
.venv/bin/python -m src.kalshi markets
.venv/bin/python -m src.kalshi candles

# 2. TennisMyLife ATP results (2021 on, plus 2025-26 qualifying), saved untouched in data/raw/tml/
mkdir -p data/raw/tml/quali && cd data/raw/tml
for y in 2021 2022 2023 2024 2025 2026; do curl -sfO https://stats.tennismylife.org/data/$y.csv; done
cd quali && for y in 2025 2026; do curl -sfO https://stats.tennismylife.org/data/atp_quali/${y}_atp_quali.csv; done
cd ../../../..
# (the Sackmann mirror files in data/raw/sackmann are only a cross-check and are not needed to reproduce results)

# 3. Match Kalshi to TML results (writes data/clean/events.csv and name_matches.csv)
.venv/bin/python -m src.matches

# 4. Combined price series, match windows, Phase 1 dataset, audit numbers (printed) and figures.
#    First run ~2 minutes after the candle table is built (the table itself takes ~5 minutes).
#    Delete a data/clean file to force a rebuild; the audit skips files that exist.
.venv/bin/python -m src.analysis

# 5. Full trade tape (~10,000 markets, ~1 GB, ~2 hours; re-run until it reports 0 failures)
.venv/bin/python -m src.trades all

# 6. Phase 1: 10-second price table and jump events (a few minutes), then the calibration sweep,
#    splits, look-ahead checks and Markov comparison (~30-60 minutes, mostly bootstraps)
.venv/bin/python -m src.events
.venv/bin/python -m src.analysis phase1

# 7. Player and reversal follow-up (seconds)
.venv/bin/python -m src.players

# Tests
.venv/bin/pytest -q
```
The Kalshi lists grow daily and TML updates as matches finish, so a re-run after 2026-10-25 will give different numbers than `docs/phase0.md`. The raw files saved on 2026-10-25 are the reference set; TML files were downloaded the same day.

## Layout
`data/raw/` untouched downloads · `data/clean/` derived tables · `src/` code · `docs/` decisions, data dictionary, phase write-ups · `notebooks/` one per phase · `figures/` charts · `tests/` pytest.

The Phase 0 notebook is `notebooks/phase0.ipynb` (needs `jupyter`, not in requirements.txt; the write-up is `docs/phase0.md`).
