# Exploratory scripts (not part of the pipeline)

Throwaway scripts behind decisions D18 (how big is a "big moment" in price terms). They are NOT the project's Markov model (`src/markov.py` has not been built yet) and their assumptions are rough: independent points, tiebreak at 6-6 in every set, 33-second points. Redo the study with `src/markov.py` in Phase 1.

- `markov_swings.py`: win-probability change after a hold, a break and a set end, best-of-3, for three player types. Run: `.venv/bin/python -I docs/exploratory/markov_swings.py`
- `simulate_jump_counts.py`: simulates 600 matches between equal players (p = 0.645 each on serve), samples the match win probability every minute, and counts "episodes" (a minute where the price moved at least X cents versus 2 minutes earlier, clusters within 2 minutes merged). Compares with the same count on the real combined price series of 830 near-50/50 best-of-3 matches from `data/clean/phase1_matches.csv` (pre-match price 0.40 to 0.60). Run from the project root: `.venv/bin/python -I docs/exploratory/simulate_jump_counts.py`
