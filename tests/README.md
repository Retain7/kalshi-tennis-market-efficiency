# Tests

Run from the project root: `python -m pytest` (config in `pyproject.toml` puts `src` on the path). One test file per source module (`test_<module>.py`); `test_p0.py` covers the Kalshi client, ingest and coverage basics (mocked, no network), `test_make_figures.py` covers `data_visualization/make_figures.py`.
