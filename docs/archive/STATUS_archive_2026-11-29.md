# STATUS archive (sections moved out of STATUS.md on 2026-11-29)

Old progress log, completed plans and the earlier "Done this step" list. Not edited; for history only.

## Done this step (2026-11-29)
- Round-label fix done (coder). Rule: a round is past once more than half its listed matches have closed. New labels: 'Before first match', 'Final started', 'Final or later, no final market'. 89 tests pass.
- Figures by the quant researcher (`data_visualization/make_figures.py`): `coverage_per_event`, `listed_vs_remaining`, `quote_age_cdf`, `spread_cdf`, `match_overround`, `price_paths_example`, `volume_per_event`, `match_close_timing`. Statistician's: `sum_check_vs_gap`, `episodes_vs_freshness`, `episodes_by_round`, `eligible_minutes_heatmap`.
- Facts from the figures:
  - Only 4 events list every draw player (French Open 2025 and Wimbledon 2025, both tours). Paris 2026 lists 55 of 56, Shanghai 2026 87 of 96.
  - Match markets cover 95-104% of draw matches in 27 events and 0-4% in 6.
  - Outright vs match: new candle in 6% vs 36% of open minutes; only one side of the book in 72% vs 1% of open minutes; median two-sided gap $0.02 vs $0.01; volume about 440 million vs 6.7 billion contracts.
  - Match two Yes asks sum: median $1.01, below $1 in 0.97% of minutes. Bids: median $0.99, above $1 in 1.29%.
  - Kalshi closes a match market when the match ends: 91% priced near $0 or $1 at close; 53% of volume in the last hour; settlement about 2 min after close (see D18).
  - Wimbledon 2025 men shows 4 still in after both semifinals (true 2); two never eliminated because of the middle-value rule.
  - Some events have more linked match markets than draw matches (Madrid women 97 draw matches over, Wuhan 57, four at 101%); probably duplicates or reschedules, unchecked.

## 3. Progress log (newest first)

### Statistician reading of B7b/B8b (2026-11-29)
Figures made (`data_visualization/make_figures.py`): `data_visualization/sum_check/sum_check_vs_gap.png`, `data_visualization/eligibility/episodes_vs_freshness.png`, `data_visualization/eligibility/episodes_by_round.png`, `data_visualization/eligibility/eligible_minutes_heatmap.png`.
Round labels wrong in some events (coder fixing now):
- Hyphenated names like Semi-Final read as Final (Paris 2026).
- One late first-round market holds the first-round label, so Rome 2026 women's never shows early rounds.
- Only 13 of 29 events have a final market, so 'after last match' is mostly an unlinked final.
- 'First round' includes pre-tournament time.
Episodes are not independent:
- Buy-No: 21% start within 2 min of the previous one in the same event, 56% within 10; 29% last 1 minute; top 3 events hold 32%.
- Buy-Yes: all 38 come from 7 events; 3 hold 84%.
- Unit for inference is event or tournament week, under 27 clusters.
- Fresh count drops a whole episode if one minute is stale.
Sum-of-prices caveats:
- Medians cover only tight-quoted players.
- Pooled percentiles are weighted by autocorrelated hourly points.
- An event passes if no point fails, so events with few points pass easily (Dubai 2025 passes with median 0.215).
- Ask side checked at only 0.7-2.4% of time points.
- Uses any-age quotes (see D17).
- `events_with_episode` is per round and double counts across rounds.

### B7b, B8b done; B9 sourcing done (2026-11-29)
Done (debugger-passed):
- Checks rebuilt under the answered rules. Run order: `b_eligibility` then `b_quality`.
- Bug found and fixed: tight quotes from eliminated players were counted in the sell-side (ask) check; 68% of ask-checked points were wrong.
- Sum-of-prices after fix: about 2.2% of time points can be ask-checked. At gap 0.10, 4 of 33 events pass. Passing events by gap 0.02 to 0.15: 12, 8, 7, 6, 5, 5, 5, 4, then 4. The 0.01 row is empty (price step is 0.01).
- Middle-value settlements now eliminate nobody. Hand-check on Inglis (2026 Australian Open women's) ok; 3 players never eliminated in that event (e.g. Osaka).
- Violation episodes, any quote age: buy-No 2,007, buy-Yes 38. Fresh at 5 minutes: 707 and 24.
- B9 sourcing: `data/manual/draw_release_manual.csv` has release times for 6 events from official pages (Wikipedia edit history agrees). Times are scheduled ceremony starts, not publish times.
Caveats:
- Shanghai: scheduled time only (medium confidence). Paris: sources conflict, 18:30 vs 19:00 local; file uses 19:00.
- Paris 2026 (55/56 listed) and Shanghai 2026 (87/96 listed) are not fully listed.
- Fee page still HTTP 429; fee unverified.
Next: statistician reading, B10 figures, B9 counts comparison.

### Next steps after user answers D11, D12, D14, D15 (2026-11-29)
Open: D13, D16. Steps run in order; each is a verifiable haul.

**B7b. Outright quality rerun - DONE, debugger-passed 2026-11-29** (coder -> debugger -> statistician reads) - `src/tdm/analysis/b_quality.py`
- Goal: sum-of-prices uses only quotes with gap under 0.10. Bid side: sum of best bids at most 1, valid at any time. Ask side: sum of best asks at least 1, valid only when every player still in is listed and tight-quoted; otherwise counted as skipped. Remove the hand-picked 1.25/0.90 cutoffs; keep the hourly grid. Lost-player check: last quote with gap under 0.10 before close, pass if midpoint at most 0.02; no tight quote = unscored.
- Output: `data_visualization/sum_check/sum_check_by_gap.csv`, gaps 0.01 to 0.15 step 0.01. Columns: gap, events with at least 1 tight quote, markets with at least 1 tight quote, time points with at least 1 tight quote, share of time points skipped, sum of midpoints median/p10/p90, share failing bid side, events passing. Updated `reports/quality/`.
- Done when: table has 15 rows, no cutoff constants left in code, tests pass, ruff clean.
- User verifies: the table (availability and sum by gap).

**B8b. Eligibility rerun - DONE, debugger-passed 2026-11-29** (coder -> debugger) - `src/tdm/analysis/b_eligibility.py`
- Goal: (1) middle-value settlements eliminate nobody (drop lower-value-loser logic). (2) Main count = episodes where every quote used has a candle row in the last 5 minutes; second count = episodes using any older quote. Both as columns in `reports/b8_by_round.csv` and `b8_episodes.csv`. (3) `data_visualization/eligibility/freshness_by_minutes.csv`: limits 1 to 10 minutes, one row per limit and round: buy-No episodes, buy-Yes episodes, eligible minutes, events with at least 1 episode, plus the any-older-quote reference column.
- Done when: rerun complete; debugger hand-checks 2 events, one with a middle-value settlement (e.g. Inglis, 2026 Australian Open women's, must stay in the field); tests pass.
- User verifies: the two hand-checks; the freshness table.

**B10. Figures** (quant researcher writes `data_visualization/make_figures.py` after B8b; dataviz skill; PNGs in `data_visualization/`; plain-language titles; statistician adds its own figures later)
1. Coverage per event, 33 rows by tour: outright players listed vs draw size, share of matches with a match market.
2. Players listed vs still in over time, 2 example events (full and partial listing).
3. Age of reused quotes, CDF, log axis.
4. Bid-ask gap, outright vs match, CDF.
5. Sum check vs gap limit: share available, median sum with p10-p90 band.
6. Episodes vs freshness limit 1-10.
7. Episodes by round, fresh vs older, buy-No and buy-Yes.
8. Eligible minutes by event and round, heatmap.
9. Match overround distribution.
- Done when: 9 PNGs generated by one script from files on disk; statistician writes a one-paragraph plain reading of each.
- User verifies: figures and readings.

Not attainable: timestamps of withdrawals from Kalshi chat (no endpoint) or news/live-score feeds for the 2025-26 events on disk (see D16).

### B8 eligibility table (2026-11-29)
Done:
- Built `src/tdm/analysis/b_eligibility.py`. Outputs: `data/processed/eligibility/eligibility_minute.csv.gz` (2.24M event-minute rows), `reports/b8_by_round.csv`, `reports/b8_episodes.csv`, `reports/b8_events.csv`. 82 tests pass, ruff clean.
- Rules: last bid/ask carried forward until close (93% of quoted player-minutes are carried). A Yes leg needs ask below 1.00; a No leg needs bid above 0. Buy-No uses only the remaining listed players (at least 2). Lock = first match close (about 2 min before settlement). Elimination = match settlement time.
- Events with under 50% match coverage are marked 'no elimination times' and get listing counts only: 2025 French Open ATP/WTA, Qatar 2025, Dubai 2025, US Open 2025 ATP/WTA.
- Debugger hand-check matched on 3 events. No look-ahead found. Buy-No payoff arithmetic correct. Fees excluded.
- Gross counts (not interpreted): 2,007 buy-No and 90 buy-Yes episodes. 63 buy-No and 14 buy-Yes fall after the last match closes (own 'after last match' row). Buy-Yes appears at final, semifinal, quarterfinal and round of 16; none earlier.
- Fix: Vallejo player id override (Daniel Vallejo -> 209226); also repaired Wimbledon and Madrid draws. Roland Garros men 2026 now 126 matches, coverage 0.992.
Debugger findings needing user decisions:
- D14: middle-value (scalar) settlement eliminates the wrong player in 16 matches. If nobody is eliminated, buy-Yes episodes fall to about 38 and 8 events go from 51 to 0.
- D15: old quotes. Median carried quote is 90 min old, 99th percentile 8.5 days. 1,346 of 2,096 episodes use a quote older than 5 minutes; only 366 use fresh quotes only.
Unaddressed (sixth question, waiting for a free slot under the max-five rule):
- Players who never lock (first-round pair missing from Kalshi, not fixable by linking: Cincinnati ATP, US Open ATP 2026, Wimbledon ATP/WTA 2026, Roland Garros WTA 2026, Wimbledon 2025 ATP/WTA, Beijing WTA) leave 9 of 27 events with zero buy-Yes eligible minutes. Cincinnati WTA also has zero because the outright listing never covers both finalists.
Open: D11, D12, D13, D14, D15. B9 candidates (outright markets cover the whole draw): Roland Garros 2025 men/women, Wimbledon 2025 men/women, Shanghai 2026, Paris 2026.

### B5, B6, B7 (2026-11-29)
Done:
- B5 (debugger-passed): 5,500 linked main-draw match markets (ATP 2,794, WTA 2,706). 2,690 ATP reused from `data/raw/kalshi` (already 1-minute); 2,810 downloaded to `data/raw/kalshi_tdm`. Files: `reports/b5_*`.
- Beijing 2026 WTA 36-market gap fixed (live endpoints return the full window).
- 52 'scalar' results = void or fair-price settlement for 26 matches (walkovers etc.). Coverage above 100% is explained by these void matches.
- 559 reused ATP candle files hold exact duplicate rows (593 rows). Raw untouched; duplicates dropped at load.
- US Open 2025 shows 4% coverage: the known August 2025 reschedule problem. About 94% recoverable by date window plus draw players (D13 open).
- Events with no match markets: 2025 French Open ATP/WTA, Qatar 2025, Dubai 2025.
- B6 (outrights and match): `data/processed/kalshi/kalshi_{markets,candles,trades}_{outright,match}.csv.gz`. Gzip CSV; no Parquet, not needed. Match candles 6,129,863 rows; match trades 25,455,961 rows; 800 MB. Rebuild: `PYTHONPATH=src python3 -m tdm.io.kalshi_tables match`.
- B7 outright sum-of-mids check: one real bug (window ignored settlement time), fixed. It mostly fails because of empty-book quotes. The settled-No near-zero check mostly measures the empty-book last candle. The coder chose thresholds after seeing results, so D11 and D12 fix the rule before rerun.
- B7 match overround and match coverage produced as distributions (`reports/quality/match_overround.*`, `match_coverage.csv`). Debugger review of the match part is running.
- Fee: formula still unverified (official page HTTP 429). `src/tdm/fees.py` plus 3 tests. The rounding unit of one cent is a guess.
Open: D11, D12, D13 (waiting on user).

### B4 and WTA player ids (2026-11-29)
Done:
- B4 (debugger-passed): 2,196 in-scope outright markets (1,959 historical, 237 live), each with a 1-minute candle file (3,961,911 candles, 28 MB) and a trade file (1,148,966 trades, 44 MB). No gaps. 788 empty trade files are markets that never traded. Module `src/tdm/io/kalshi_minute.py`, 7 tests, suite 39 pass, ruff clean.
- WTA player_id (debugger-passed): 1,734 of 1,736 non-bye draw slots matched, using the mirror github.com/Aneeshers/tennis-sackmann-archive (CC BY-NC-SA 4.0; credit needed in RESEARCH_LOG). Raw in `data/raw/sackmann_wta/`. 10 manual overrides in `data/manual/player_overrides.csv`; 3 inferred from names alone (Sherif, Xu, Lin).
Facts for later steps:
- Candles are not a full minute grid: rows exist only for minutes with a quote change; trade price is null when no trade; bid and ask are filled; gaps of 2-3 minutes occur. B8 must decide how a missing minute counts.
- Live markets use volume_fp and open_interest_fp; historical markets use volume and open_interest.
- The API omits some trades: candle volume exceeds trade volume by 6-2,000 contracts in 10 markets. Unfixable.
Open (ratings step only, not blocking):
- Rakotomanga Rajaonah has two Sackmann ids (239456 chosen; 266531 holds some matches).
- Sobolieva unmatched (three candidate ids).
- Serena Williams unmatched (no 2025-26 matches).

### Plan B (2026-11-27)
Done:
- B0: 392 new ATP match markets (to 2026-11-22); Paris 2026 pairs 24/24.
- B1: `reports/in_scope_events.csv` (ATP 16, WTA 17, all with draws).
- B2: ATP 370 names, 0 unmatched. WTA: no id source at the time (Sackmann repos 404); solved later via mirror (see above).
- B3: `reports/match_link_main.csv` (qualifying removed); `draw_release.csv` has `draw_release_date` (first-open proxy) and `listing_round`. Unlinked now: 9 before 2025-06-18, 8 not yet closed.
- Run order: a_coverage, wikipedia_draws, entities.players, analysis.b_events.
Open:
- WTA ids/history (D7 = C search). Spec 6.6 zero-unmatched rule cannot hold for WTA until then.
- `listing_round` computed from markets open by `draw_release_date` (24 of 33 non-null), but `draw_release_date` is the first outright open (invalid proxy); superseded by D8 (in discussion).
- B4-B8 not started.

### Draws, part of P3 (2026-11-27)
Done:
- 33/33 in-scope tournaments parsed: `data/processed/draws/`, `reports/draws_validation.json`; 23 tests pass; byes verified; 2 parser bugs fixed.
- Kalshi first-round pairs missing: 118 after name-matching fix. Beijing's 9 are true absences (Chinese players not on Kalshi). J.J. Wolf vs Jeffrey John Wolf unmatched, left.
- Lead decision (small): extend ATP match list past 2026-10-25 as B0.
- User answered: Parquet/duckdb allowed if necessary/helpful; added at B6 only if coder justifies under the four-question check.
Open:
- 'Alt' and 'SE' entry types stored null. `player_id` null pending mapping (spec 6.6).
- `no_kalshi_data`: 2025 French Open ATP/WTA, Qatar 2025, Dubai 2025 (ATP raw list starts 2025-06-18; not attainable), ATP Paris 2026 (resolved by B0).

### Plan A (2026-11-27)
Done: A1-A8.
- P1 discovery: 103 outright events / 3,684 markets, hourly candles saved; ATP match candles on disk; WTA match market list saved (candles not downloaded). Kill criterion 1 met on the old screen (21 of 103); screen dropped.
- Lint 0 errors; 11 pytest tests pass. Coverage manifest without screen: 33 in-scope events with candles (kill criterion 1, min 10).
- Match markets linked by tournament name (`reports/match_link.csv`); `reports/draw_release.csv`; `docs/settlement_rules.md`; collector marked dropped (D5).
- Debugger fix: Eastbourne WTA relabelled 250 to 500 (WTA 250: 15 to 14; WTA 500: 10 to 11). In-scope stays 33.
- 22 events unlinked: 9 pre-date match data, 8 not-yet-closed 2027 events, 5 with no match market naming them (6 events listed: 2025 ATP and WTA Finals, 2026 Vienna, Paris, Stockholm, ATP Finals; count to be reconciled 5 vs 6).
- Statistician step skipped (no inference).
Open: fee verification (A3, see below).

## 6. Completed plans (collapsed)

### Plan A: P0/P1 close-out (A1-A8 done)
- A1 Lint: ruff clean on four files; no behaviour change. Done.
- A2 Minimal pytest: `kalshi_client` cutoff routing (live vs `/historical`, empty live response before cutoff raises) and candle reader parsing; mocked, no network. Done.
- A3 Fee formula verification (UNFINISHED, see D9). Goal: confirm formula, coefficients and per-series multipliers from official sources. Inputs: kalshi.com/fee-schedule (retry with backoff, spaced), docs.kalshi.com fee pages, `/series/fee_changes`. Done when: formula, coefficients, rounding, KXATP/KXWTA/match multipliers and the 2025-11-15 match-fee change are in `RESEARCH_LOG.md` with source URL and date, and in `config/default.yaml`; if blocked after retries mark "unverified", do not guess. User verifies: sourced figures (spot check on the page). Now also compare against the user-supplied D9 formula.
- A4 Settlement rules: `docs/settlement_rules.md` per spec 3.4 (retirement, walkover, withdrawal, lucky loser; quoted rule lines; differing texts listed). Done; retirement-after-first-ball gap noted.
- A5 Coverage outputs without usability screen: `a_coverage.py` reports all events by tour, tier, year; no usable flag; kill criterion 1 as count of in-scope events with candles. Done.
- A6 Tournament-matched match-market check: link by tournament identity, not dates; unmatched listed with reason. Done (`match_link.csv`).
- A7 Draw-release and listing-depth record: `reports/draw_release.csv`; blanks marked blank. Done (revised in B3, D8 open).
- A8 Collector: marked "dropped, D5" in RESEARCH_LOG.md; H1 executable size and H6 capacity not measurable with depth (spec 16.4). Done.

### Plan B, completed items (B0-B3)
- B0 Extend ATP match-market list: new raw file after 2026-10-25, no overlap; 2025 French Open, Qatar 2025, Dubai 2025 stay `no_kalshi_data` (not attainable). Done.
- B1 In-scope event list: 33 events with tour, tier, tourney_id; ATP Finals KXATP-26FINALS / -26WORLD flagged for de-duplication. Done.
- B2 Sackmann player_id mapping (spec 6.6): normalized string, rapidfuzz at high threshold, then `data/manual/player_overrides.csv`; check repos current for 2026 (spec 6.4.5). ATP done; WTA open under D7 = C. User verifies a sample of 20 fuzzy matches and the overrides file once WTA is mapped.
- B3 Fix match_link qualifying rounds: separated via draws and dates; fills `draw_release_date` and `listing_round`. Done (known proxy flaw, see D8). User verifies AO 2026 ATP count and first_match.

