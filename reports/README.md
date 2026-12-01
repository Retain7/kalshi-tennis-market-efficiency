# reports

- `tape_study_cells.csv`: one row per cell (price band, regime, side, stage) with counts, net cents per contract and confidence intervals.
- `tape_study_manifest.md`: code and configuration hashes per run, row counts read and dropped, and the verdict for each selected cell.

Outputs of the earlier exploratory work are not stored. The scripts that produce them are in `src/tdm/analysis/` (`a_coverage.py`, `b_*.py`, `calibration.py`, `lag_regression.py`, `trading_check.py`).
