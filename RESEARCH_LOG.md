# Research log

Dated record of design decisions, data problems and deviations from `PROJECT_SPEC.md`.

## 2026-11-26: P1 started

**Deviations from the spec (all to keep to `CLAUDE.md`: minimal code, reuse before writing, no unrequested extras)**
- HTTP uses `requests` (already installed, used by the earlier downloader) with exponential backoff and jitter, not `httpx` and `tenacity`.
- No P0 scaffolding beyond `config/default.yaml`, `src/tdm/io/` and this log: no CI, no `pydantic`, no `polars`, `duckdb` or Parquet yet (not needed before P2).
- Repository stays `Tennis_Kalshi_Bot`; `src/tdm/` is added next to the existing `src/clean.py`. `CLAUDE.md` is not edited to reference the spec (that is the user's file).
- Coverage uses hourly candles (one call per market), not 1-minute candles. Hourly is enough to decide go/no-go; 1-minute candles are a P2 task.

**API facts verified against docs.kalshi.com on 2026-11-26**
- Public endpoints work without a key: `/series`, `/events`, `/markets`, `/historical/cutoff`, `/historical/markets`, candlesticks. The docs do not say whether a key is required; unauthenticated calls succeeded.
- `/historical/cutoff`: `market_settled_ts` = trades_created_ts = 2026-09-26T00:00:00Z. Markets settled before it are only under `/historical/markets`.
- Candlesticks: at most 5,000 periods per request, `period_interval` 1, 60 or 1440. Live fields end in `_dollars` and `_fp`; historical fields do not.
- Series metadata carries `fee_type` and `fee_multiplier`. Tennis match and Slam series have `quadratic_with_maker_fees`; tournament winner series `KXATP` and `KXWTA` have `quadratic` with multiplier 1.
- **Not verified:** the fee formula and coefficients. `kalshi.com/fee-schedule` returned HTTP 429, and the API docs only list the `fee_type` names. The spec's formula must not be used until this is resolved.

**Discovery findings**
- 17,139 series in total; 207 look tennis-related; 79 are non-match candidates, searched for outrights.
- Tournament winner events sit in `KXATP` (40 events) and `KXWTA` (37) plus single-tournament series from 2025 (French Open women, Wimbledon, US Open, Madrid, Monte Carlo, Dubai, Doha, Rio, Marseille, Indian Wells and Finals). 80 outright events were selected by title (regexes in `kalshi_ingest.py`); 3,684 unique markets after the correction.
- **Corrected 2026-11-26 (user recalled trading a Roland Garros outright):** the first version of this entry said no 2026 Australian Open, Roland Garros, Wimbledon, Indian Wells, Miami or Rome outrights exist. That was wrong. Kalshi renames a tournament-winner event once the final is set (for example `KXFOMEN-26` is titled "Men's French Open Final: Zverev vs Cobolli" but has 68 player markets), and the first title filter excluded 'vs' and 'final'. Outrights are now chosen by structure: mutually exclusive and at least 6 player markets, among non-match events of the tennis series. This finds 103 events (was 80), 3,684 markets. Corroborated on the web: Kalshi's French Open men's market page `kalshi.com/markets/kxfomen/french-open-mens/kxfomen-26` and Deadspin's quotes of Kalshi tournament-winner odds. The 'Qualifiers' props (`KXATPADVANCE`, `KXWTAADVANCE`) are a different contract type and are not used.
- Two outright events can exist for one tournament (the 2026 ATP Finals appears as `KXATP-26FINALS` and `KXATP-26WORLD`); de-duplicate by tournament in P3 before clustering.
- Series that look like outrights but are not: `KXFOMEN`, `KXFOWOMEN`, `KXATPIT`, `KXATPMIA` and similar hold match and advancement markets.

**Fee facts (API, 2026-11-26)**
- `GET /series/fee_changes`: `KXATPMATCH` and `KXWTAMATCH` moved to `quadratic_with_maker_fees` (multiplier 1) from 2025-11-15, inside the study period, so fees differ before and after that date. `KXATP`, `KXWTA` and `KXFOMEN` have no fee changes on record.
- The official fee-schedule page returned HTTP 429 twice. The fee formula remains unverified; retry before any P&L work.

**Coverage results (P1; hourly candles; `reports/coverage_manifest.md`, `reports/coverage_events.csv`; recomputed after the 2026-11-26 correction)**
- 103 outright events, 3,684 markets; hourly candles saved for all (`data/raw/kalshi_tdm/candles_60m/`; 8 orphan files from events dropped by the correction). Of the 95 events settled or closed, 35 traded under 50,000 contracts in total. Match markets have a 0.01 median spread (ATP, 1-minute candles).
- Usable events (at least 8 markets that each traded in at least 24 distinct hours), settled: 21 (ATP 12, WTA 9): 14 Slam events (2025 French Open, Wimbledon, US Open and 2026 Australian Open, French Open, Wimbledon, US Open, each for men and women) and 7 1000-level events (Indian Wells women and men, Miami men, Montreal, Cincinnati men and women, Shanghai). Median total volume 14.7M contracts. The 2026 French Open men's event (`KXFOMEN-26`) has 68 markets and 63.5M contracts, the most traded.
- Thresholds: 1 market x 8 hours gives 91 events; 8 x 5 hours gives 44; 8 x 24 gives 21; 16 x 24 gives 14. With a match-market date window: 19 of the 21.
- WTA match market list saved (10,720 markets; candles not downloaded). ATP match candles exist for 2025-06-18 to 2026-10-25.
- Outright events that exist but miss the 8 x 24 threshold while passing 8 x 5: Miami women, Monte Carlo, Madrid (men and women), Rome (men and women, both heavily traded but in few distinct hours), Toronto, Paris, Beijing women and Wuhan.

**Kill criterion 1 (min_tournaments = 10): met.** 21 usable events at the primary threshold (19 with match markets in the date window) and 14 at the strict threshold (16 markets x 24 hours), against a minimum of 10. Clusters are still few: the primary tests would use about 21 tournaments, below the spec's 30-cluster threshold for analytic standard errors, so the wild cluster bootstrap and the power simulation apply. The first version of this section (11 usable events, borderline) was based on the faulty event filter and is superseded.

**Collector**
- `src/tdm/io/collector.py` written and tested for 2 minutes (12 batch calls, 200 tickers per cycle, test snapshots kept in `data/raw/kalshi_book/`). It is not running: where to host it (open decision 5) is not settled, and no tennis tournaments are in play between now and the start of the 2027 season.
