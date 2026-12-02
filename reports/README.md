# reports

- `tape_study_cells.csv`: one row per cell (price band, regime, side, stage) with counts, net cents per contract and confidence intervals.
- `tape_study_manifest.md`: code and configuration hashes per run, row counts read and dropped, and the verdict for each selected cell.

## Elo vs Kalshi price study (`src/tdm/analysis/elo_*.py`, tests in `tests/test_elo*.py`)
- `elo_vs_price.md`: registered run 2 result (headline table, verdict, trading rule, Holm). Do not edit. Made by `elo_vs_price.py`.
- `elo_vs_price_manifest.md`: match table drop counts and hashes for run 2. Made by `elo_match_table.py`.
- `elo_gate.md`: validation gate (Elo vs seed-only baseline, 2025-26). Made by `elo_freeze.py`.
- `elo_data_manifest.md`, `elo_results_manifest.md`: results-table inputs and row counts.
- `run1_duplicates_present/`: run 1 copies (comparison, match manifest, gate, results manifest), kept on record.
- `elo_vs_price_lag0.md`, `elo_vs_price_manifest_lag0.md`: exploratory post-hoc rerun with look-ahead lag 0 (flag `--lag0`); not pre-registered.
- Match tables: `data/processed/elo_vs_price_matches.csv` (run 2) and `elo_vs_price_matches_lag0.csv` (lag 0).

## Bracket engine and strength fit study (P4-P5; `src/tdm/model/`, `src/tdm/analysis/strength_fit_*.py`, tests in `tests/test_bracket.py`, `tests/test_strength.py`)
- `strength_fit.md`: registered run 1 (kill rule fired). Do not edit. Made by `strength_fit_run.py`.
- `strength_fit_run3.md`: post-hoc exploratory run 3 (target = frozen pre-start price; `--frozen`). Second comparison is descriptive only. Do not edit.
- `strength_fit_manifest.md`: fit-time table drop counts by cause. Made by `strength_fit_table.py`.
- Fit-time table: `data/processed/strength_fit_table.csv`. Model code: `model/bracket.py` (bracket recursion, hedges), `model/strength.py` (strength fit).
- Registration, review and debate notes: `NOTES.md`.

Outputs of the earlier exploratory work are not stored. The scripts that produce them are in `src/tdm/analysis/` (`a_coverage.py`, `b_*.py`, `calibration.py`, `lag_regression.py`, `trading_check.py`).
