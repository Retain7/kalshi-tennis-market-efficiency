# Tennis and prediction markets (Kalshi)

Goal: use free tennis and Kalshi data to test whether Kalshi tennis markets (ATP and WTA Slams and 1000s) leave prices that could be traded after fees. Questions are in `research_questions.md`; the governing plan is `PROJECT_SPEC.md`. The ideas are the owner's; the data decides.

## Folder map
- `src/tdm/io/`: download and load data (Kalshi, Wikipedia draws and walkovers). `src/tdm/entities/`: player ids. `src/tdm/analysis/`: coverage, eligibility, quality and lag analyses. `src/tdm/fees.py`: fee formula.
- `src/clean.py`, `clean_trades.py`, `download_challenger.py`, `viz.py`: older ATP-only cleaning and charts (output in `data/clean/`, `calibration/`).
- `config/default.yaml`: constants fixed before tests were run.
- `data/raw/`: raw downloads, never edited. `data/manual/`: hand-sourced inputs. `data/processed/`: built tables. `data/clean/`: older cleaned ATP files.
- `reports/`: per-step data reports (coverage, eligibility, match quality; `quality/` per event). `data_visualization/`: figures and result tables, one subfolder per question; index in `data_visualization/VISUALIZATIONS.md`.
- `tests/`: pytest suite (see `tests/README.md`). `docs/`: settlement rules, project ideas, `archive/` (old status sections).

## Run (from the project root; each module's docstring lists its inputs)
Tests: `python -m pytest`. Lint: `ruff check .`. Modules run as `PYTHONPATH=src python3 -m tdm.<package>.<module>`.
1. `tdm.io.kalshi_milestones`, `tdm.io.wikipedia_draws`, `tdm.io.wikipedia_walkover`, `tdm.entities.players`
2. `tdm.analysis.a_coverage`, `tdm.analysis.b_events`
3. `tdm.io.kalshi_minute`, `tdm.io.kalshi_match ATP` (then `WTA`), `tdm.io.kalshi_tables` (then `match`)
4. `tdm.analysis.b_eligibility`, `b_quality`, `b_match_quality`
5. `python3 data_visualization/make_figures.py`, then `python3 src/tdm/analysis/lag_regression.py`

## Where things live
- Status and next steps: `STATUS.md` (old sections: `docs/archive/`). Coder notes: `NOTES.md`.
- Decisions (open and answered): `DECISIONS.md`. Research log: `RESEARCH_LOG.md`.
- Results: `data_visualization/` (see `VISUALIZATIONS.md`) and `reports/`.
- Agent roles: `.claude/agents/`; working rules: `CLAUDE.md`.
