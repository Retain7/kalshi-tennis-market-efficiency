# data/clean
Built from `data/raw` by `python3 src/clean.py`. Raw is never edited.

## Files
- `kalshi_markets.csv`: ATP + Challenger contracts (flags: `cancelled`, `doubles`, `qualifying`)
- `kalshi_candles.csv.gz`: ATP 1-minute candles
- `tml_matches.csv`: all TML matches; `tml_matches_with_minutes.csv`: only rows with a duration
- `kalshi_tml_link.csv`: Kalshi UUID to TML ID; `kalshi_unlinked.csv`: no link found
- `kalshi_trades.csv.gz`: ATP trade tape, 33.2M trades (`src/clean_trades.py`); input to the tape study
- `elo_results.csv`: Elo ratings from match results (`src/tdm/io/elo_results.py`)

## Cleaned
- Kalshi: live/historical duplicates merged; unused columns dropped; 62 markets with no trades removed
- Candles: one layout, duplicate timestamps removed, empty head/tail trimmed (blank mid-match prices kept as NaN)
- TML: duplicate matches removed; walkovers have no stats/minutes; 100 blank `minutes` filled from Sackmann
- Names: spelling variants unified; one name per ID in TML; 503 Kalshi players linked to TML

## Unresolved
- Kalshi `occurrence_datetime` blank for 52% (left blank)
- 1,241 TML rows still without `minutes` (mostly 2021-24)
- 10 Kalshi players not in TML (list in `kalshi_unlinked.csv`); Andre Ilagan has two TML IDs
- Challenger and WTA trades are in `data/raw/kalshi/` (downloads in progress), not cleaned
