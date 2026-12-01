# data

Only the READMEs are stored in the repository. Raw files are downloaded; everything else is built from them.

- `raw/`: downloads, never edited. Kalshi market lists, candles and trades (`kalshi/`, `kalshi_tdm/`), scheduled start times (`kalshi_milestones/`), tournament draws (Wikipedia), match results (TennisMyLife, Jeff Sackmann).
- `clean/`: ATP inputs to the tape study (see `clean/README.md`).
- `processed/`: parsed draws and per-minute tables used by the earlier exploratory work.
- `manual/`: hand-entered corrections.

Challenger and WTA trades are downloaded by `src/download_trades.py` into `raw/kalshi/trades_challenger/` and `raw/kalshi/trades_wta/`. A 500-file Challenger sample used only in the training stage is in `raw/kalshi/trades_challenger_seen/`.
