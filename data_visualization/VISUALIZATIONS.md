# Figures

Produced by `make_tape_figures.py` from `reports/tape_study_cells.csv`. Bars show cents per contract net of fees with 95% intervals. Blue: 2025 training data. Orange: 2026 test. Black outline: the 8 cells selected on 2025. Axes are capped at ±15 cents; arrows mark intervals extending beyond the cap.

- `tape_study/taker_net.png`: taker profit by price band, pre-match and in-play. In-play bands at 50-79 cents net about -3.2 to -3.6 cents, with intervals excluding zero.
- `tape_study/maker_net.png`: maker profit by band, labelled by the price the maker pays. Results describe fills that occurred, not a strategy. No selected cell passes the Holm test on 2026 (smallest p = 0.16).
- `tape_study/fee_vs_edge.png`: taker and maker fee by price against the observed gross edge per band. The widest intervals reach about ±25 cents in the extreme price bands.

`make_figures.py` contains loader helpers from the earlier exploratory work; figures from that work are not stored.
