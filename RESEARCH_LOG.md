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

## 2026-11-27: Plan A close-out (P0/P1)

- **A1 lint:** `ruff check .` 0 errors (file opens via `Path.read_*`, loop-variable closure bound, long line removed). No behaviour change.
- **A2 tests:** `tests/test_p0.py` (6 tests: 429 retry and give-up, live vs `/historical` candle routing with 5,000-period chunking and no re-download, candle reader under live `*_dollars`/`*_fp` and historical field names, empty candles). Mocked, no network. The plan mentions "empty live response before cutoff raises" and "Decimal/centicents" parsing; neither exists in the code (routing is by market tier, prices are floats), so neither is tested. Centicent integers are a P2 task.
- **A3 fee formula: UNVERIFIED.** `kalshi.com/fee-schedule` and `kalshi.com/docs/kalshi-fee-schedule.pdf` returned HTTP 429 again on 2026-11-27 (three attempts, spaced); `docs.kalshi.com/getting_started/fee_rounding.md` gives rounding only (`trade_fee = ceil_6dp(model_fee)`; net fee = trade fee + rounding fee - rebate; precision $0.0001 direct members, $0.01 others) and no coefficients; no docs page states the formula. Not guessed. `config/default.yaml` records `formula_verified: false`, the API-sourced fee types (KXATP/KXWTA `quadratic` x1; KXATPMATCH/KXWTAMATCH `quadratic_with_maker_fees` x1 from 2025-11-15). Retry before any P&L work.
- **A4 settlement:** `docs/settlement_rules.md`. Retirement after the first ball is not covered by any saved rules text; the Kalshi contract-terms document was not retrieved (docs page lacks cancel/void rules). Open item.
- **A5 coverage:** usability screen and thresholds removed; `reports/coverage_events.csv` and `coverage_manifest.md` regenerated. 103 events, 95 settled or closed by 2026-11-27; in-scope (ATP+WTA Slam or 1000) settled events with candles: 33 (ATP 16, WTA 17) against the minimum of 10 (kill criterion 1 restated as a count; the earlier "met on 21 usable events" used the dropped screen).
- **A6 match link:** `reports/match_link.csv`; linked by tournament name and year from match-market rules text, not dates. 15 events unlinked before 2026 or lacking match data: 9 pre-date match markets on disk (before 2025-06-18), 5 have no match market naming them (2025 ATP/WTA Finals; 2026 Vienna, Paris, Stockholm, ATP Finals; ATP list ends 2026-10-25), 8 not yet closed (2027 Slams). Matches whose rules name no tournament (qualifying rounds, "originally scheduled for" reschedules; about 1,200 markets) are not linked. Spot-check pending by the user.
- **A7 draw record:** `reports/draw_release.csv`: first market open time (proxy for draw release), markets opened that UTC day, total markets, draw size 128 for Slams only. Draw-release date and listing round left blank (need P3 draws; no draw dates on disk). KXFOMEN-26: first open 2026-02-06, 25 of 68 markets opened that day.
- **A8 collector:** P1 collector acceptance: dropped, D5. H1 executable size and H6 capacity are not measurable with depth (spec 16.4).

## 2026-11-27: Plan A debugger corrections
## 2026-11-27: Draws done and debugged
- 33/33 in-scope tournaments parsed (`data/processed/draws/`, `reports/draws_validation.json`); 23 tests pass; byes verified; 2 parser bugs fixed.
- Kalshi first-round pairs missing: 118 after name-matching fix; Beijing's 9 are true absences (Chinese players not on Kalshi). J.J. Wolf vs Jeffrey John Wolf unmatched, left.
- 'Alt'/'SE' entry types stored null. `player_id` null everywhere pending Sackmann mapping (spec 6.6).
- `no_kalshi_data`: 2025 French Open ATP/WTA, Qatar 2025, Dubai 2025 (ATP raw list starts 2025-06-18), ATP Paris 2026 (raw list ends 2026-10-25).
- Plan B step B0 (lead decision): extend ATP match list past 2026-10-25 by appending a new raw file. User: Parquet/duckdb allowed if necessary or helpful.

## 2026-11-27: Plan A debugger corrections (continued)
- A6 correction: 22 events unlinked (9 pre-date match data, 8 not-yet-closed 2027, 5 with no match market naming them; that group lists 6 events, count unreconciled), not 15. Eastbourne WTA relabelled 250 to 500 (WTA 250 14, 500 11); in-scope stays 33.
- match_link.csv open: Slam qualifying rounds labelled "Round Of 128" inflate AO 2026, FO 2026 WTA, US Open 2026 counts (needs P3 draws); Slam finals and Aug 2025 reschedules (561 ATP markets) unlinked; 250/500 labels beyond Eastbourne unverified.

## 2026-11-27: Plan B, B0-B3
- **B0:** `GET /markets` (series KXATPMATCH, `min_close_ts` 2026-10-25; docs.kalshi.com get-markets checked today: status filter optional, results sorted by close time, dedupe by ticker). New raw file `data/raw/kalshi/markets_KXATPMATCH_since_2026-10-25.json`: 392 markets, 196 events, close 2026-10-25 to 2026-11-22, all finalized, no overlap with the old lists. ATP Paris 2026: 24 of 24 first-round pairs found, 110 linked match markets. Candles for these not downloaded (B5).
- **B1:** `reports/in_scope_events.csv`: 33 settled or closed Slam and 1000 events (ATP 16, WTA 17), every one with a draw file. ATP Finals KXATP-26FINALS and KXATP-26WORLD (identical, 58 markets each) are level Finals, out of scope, so not in the file.
- **B2:** `src/tdm/entities/players.py`, `data/processed/player_map.csv`. Sackmann `tennis_atp` and `tennis_wta` repos return 404 on GitHub today (only MatchChartingProject is listed under that account); the saved `atp_players.csv` (ids to 214629) is used; saved ATP match files end 2026-05-25 (TML mirror to 2026-10-18). ATP: 370 names (draws plus Kalshi outright names), 0 unmatched (351 exact, 7 surname-first rotation, 10 prefix, 1 initials J.J. Wolf, 1 fuzzy: Khumoyun Sultanov -> Khumoun Sultanov). WTA: 387 names, no id source, `no_source`, `player_id` stays null. `data/manual/player_overrides.csv` is empty (header only). `normalize` now maps o-slash, ae, l-stroke, d-stroke, sharp s (NFKD leaves them); Kalshi first-round pairs missing fell 94 to 89.
- **B3:** `reports/match_link_main.csv`: Kalshi match events whose two players are both in the draw. AO 2026 ATP 192 -> 126 (first main match 2026-01-17 by event-ticker date), WTA 191 -> 126; FO 2026 WTA 190 -> 124; US Open 2026 ATP 196 -> 125, WTA 192 -> 127. Largest possible (players - 1) is 127 for Slams. Not reached: Wimbledon and US Open 2025 (ATP/WTA 5 to 124 of 127; Aug 2025 reschedule markets carry no tournament name), Slam finals missing, 2025 events pre-2025-06-18. `draw_release.csv`: `draw_release_date` = UTC date of first outright market open (proxy, Wikipedia has no release time) and `listing_round` (1 = first round; round 2 from the bracket fields RD2-RD4 and the finals bracket) filled for all 33; computed against all players ever listed, not the listing at draw release.

## 2026-11-29: B4 and WTA ids
- **B4:** 1-minute candles (3,961,911) and trades (1,148,966) for all 2,196 in-scope outright markets, `data/raw/kalshi_tdm/candles_1m/` and `trades/`; module `src/tdm/io/kalshi_minute.py`. Debugger passed; no gaps. API omits a few trades (candle volume exceeds trade volume by 6-2,000 contracts in 10 markets).
- **WTA player ids:** from the Sackmann mirror github.com/Aneeshers/tennis-sackmann-archive (checked 2026-11-28; credit: Jeff Sackmann, Tennis Abstract data, licence CC BY-NC-SA 4.0, non-commercial use only). Raw in `data/raw/sackmann_wta/`. 1,734 of 1,736 non-bye draw slots matched; 10 manual overrides (3 inferred from names alone).

## 2026-11-29: A3 fee check (still UNVERIFIED against official sources)

- **Official sources:** `kalshi.com/fee-schedule` and `kalshi.com/docs/kalshi-fee-schedule.pdf` returned HTTP 429 on 4 tries (WebFetch and curl, one with a 60 s gap). `docs.kalshi.com/getting_started/fee_rounding.md` (read 2026-11-29): trade fee = model fee rounded up to 6 decimals, no coefficients. `docs.kalshi.com/api-reference/events/get-event-fee-changes.md`: fee types `quadratic`, `quadratic_with_maker_fees`, `quadratic_with_combo_maker_fees`, `flat`; no formula. Saved `/series/fee_changes`: match series moved to `quadratic_with_maker_fees` x1 on 2025-11-15 (API fact, unchanged).
- **User formula (not altered):** taker = ceil(0.07*C*P*(1-P)), maker = ceil(0.0175*C*P*(1-P)). Implemented as `src/tdm/fees.py`, tested in `tests/test_fees.py`. Rounding unit is not stated by the user; the code defaults to one cent (parameter).
- **The two ranges, by arithmetic on the user formula:** per 100 contracts, taker runs 0.07 (at 1 cent or 99 cents) to 1.75 (at 50 cents); maker 0.02 to 0.44 (0.4375 rounded up). They are dollar fees per 100 contracts, so they match the user formula's coefficients.
- **Unsourced (search snippets, not official, not relied on):** third-party pages and a search summary of the July 2026 schedule PDF agree on 0.07 and 0.0175 and on rounding disagreement (cent vs centicent). Per-series maker multipliers and the pre-2025-11-15 match fee are not confirmed.
- **Status:** coefficients, rounding unit and multipliers: unverified. Retry the page before any P&L work.

## 2026-11-29: B6 processed tables format (outright part) and B7 outright quality checks

- **Format: gzip CSV, no Parquet or duckdb.** Necessary: no. Neither pyarrow nor duckdb is installed; adding one is a new dependency. Largest table is 3.96M candle rows (17 MB gzipped, read by pandas in seconds), so no query speed need. Cons of CSV: no types (nulls are empty fields, ints parse as float when nulls exist), accepted.
- **Layout:** `data/processed/kalshi/kalshi_{markets,candles,trades}_outright.csv.gz`; match markets will be written by the same functions as `..._match.csv.gz`; `read_table()` unions parts. Prices in integer centicents, counts in hundredths of a contract. Row counts equal raw: 2,196 markets, 3,961,911 candles, 1,148,966 trades.
- **Nulls kept, not filled:** trade price null in 3,615,156 of 3,961,911 candles (no trade that minute); 2 markets have empty player_id (unmatched or ambiguous name in player_map). No duplicate trade_ids or tickers.
- **B7 thresholds are the coder's choice** (spec gives no numbers): raw mid sum max 1.25 (fail above), share of hourly points below 0.90 reported only; settled-No market last mid at close <= 0.02. Elimination times are not derivable from outrights (every outright market closes at event end), so item 4 here is the end-of-event version only.
