# Earlier Exploratory Work

Prior to the main study, several smaller analyses were carried out. Code remains in `src/tdm/analysis/` (`lag_regression.py`, `calibration.py`, `trading_check.py`, `b_*.py`) and `src/tdm/entities/elo.py`.

- **Outright versus match prices.** Tournament-winner prices co-move with match prices within about 10 minutes. A true reporting delay could not be separated from infrequently updated quotes: simulated quotes with no delay reproduce most of the effect, so no delay is claimed.
- **Trade on the above.** Buying the tournament price after a large match-price move lost about 4 cents per trade, on a small sample with generous fill assumptions.
- **Calibration.** Match prices appear calibrated before and after the start. With the available sample the test can only exclude gaps above roughly 3 to 6 cents, which exceeds the fee level.
- **Elo comparison.** Implemented but not run; the sample could not detect an edge of tradable size.

These limits motivated the larger pre-registered study in `REPORT.md`.
