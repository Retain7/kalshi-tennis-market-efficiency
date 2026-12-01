# Kalshi Tennis Markets: Fee-Adjusted Trade Profitability

Pre-registered out-of-sample test of whether trades in Kalshi's tennis match-winner markets earn more than their fees. Taker trades (accepting the quoted price) and maker fills (resting orders) are evaluated separately, with every contract held to settlement.

**Finding:** no fee-clearing edge. Cells selected on 2025 data did not replicate on 2026 data. Across roughly 33 million ATP trades, takers lose about the fee on average, and in-play takers at mid prices lose about 3.6 cents per contract net of fees. See [REPORT.md](REPORT.md).

![Taker net by price band](data_visualization/tape_study/taker_net.png)

## Contents
- `REPORT.md`: one-page summary of question, method, results and limitations.
- `NOTES.md`: pre-registration (cells, split, verdict rules), written before the 2026 test stage was run.
- `src/tdm/analysis/tape_study.py`: the study. `src/tdm/io/`: Kalshi data download and loaders. `src/tdm/fees.py`: fee model.
- `tests/`: pytest suite. `config/default.yaml`: parameters fixed in advance.
- `reports/`, `data_visualization/`: study outputs and figures.
- `docs/earlier_work.md`: summary of earlier exploratory work.

## Usage
```
pip install -r requirements.txt
python -m pytest
PYTHONPATH=src python src/tdm/analysis/tape_study.py --stage train
PYTHONPATH=src python src/tdm/analysis/tape_study.py --stage test
```
The train stage selects cells on 2025 data. The test stage runs once on 2026 data and refuses to start until the selected cells are recorded in `NOTES.md`.

Raw data is not included. It is obtained from Kalshi's public API and free tennis results files; see `data/README.md`.

## Data sources
Match results: Jeff Sackmann / Tennis Abstract (CC BY-NC-SA 4.0) and TennisMyLife. Prices and trades: Kalshi public API. For research use only.
