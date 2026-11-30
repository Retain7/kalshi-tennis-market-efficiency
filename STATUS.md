# STATUS

Older sections (progress log, completed plans) are archived in `docs/archive/STATUS_archive_2026-11-29.md`.

## 1. Where we are (2026-11-29)
- Governing: PROJECT_SPEC.md. Scope: ATP+WTA Slams and 1000s, 33 in-scope events. Collector not run.
- Answered: D21-D26. Open: D27 (winner test status), D28 (main quote rule), D29 (time-matched placebo as main), D30 (trading-check size and fee), D31 (stronger control before any "delay" claim). Fee verified by the user (D9).
- Data: 31 events, 804 wins. Svitolina override applied; the 1.076 row dropped. Haddad Maia v Cristian cancelled, nobody removed.

**Price-move results (31 events; all means, $ per contract; descriptive)**
- **Headline (next-round opponent's price):** +$0.0091 from -180 to -5 min (during the match), -$0.0002 around the close (-5..+5), +$0.0031 from +5 to +60 (same 158 closes; total +$0.0121). No jump at the close; most of the rise is before it.
- Signed-move test at +60 (positive = price moved the way the result implies): time-matched placebo +$0.0164 (139 closes); uniform placebo +$0.0116 (147; the placebo choice drops 8 real closes); fresh +$0.0210 (62); known by close +$0.0102 (281). Adjusted p 0.0002 within the two-test family, but the winner test is exploratory (D27 open), so also report the opponent test alone. No variant is "main" until D29 is answered. Meaning: an efficient market also gives a positive signed move (the sign is set by who won; placebo times have no result), so this shows prices react, not a misprice.
- Opponent buyer edge versus implied value: at the ask -$0.0146, net of fee -$0.0415. It assumes knowing who wins at the reference (direction from the winner's price): an optimistic bound, not a tradable result.
- Winner gap at +60 (title price minus implied value): -$0.0106 (798; exploratory). By round -0.0101/-0.0133/-0.0107/-0.0075 (semifinal p 0.51). By title price: under 0.02 -0.0004 (p 0.88), 0.02-0.15 -0.0083, 0.15 or more -0.0183. Winner buyer edge (ask versus implied value, not settlement) -$0.0043, net -$0.0178. Winner -5..+5 min +$0.0059 (CI 0.0041-0.0077).
- Unresolved artefact risk: the winner gap by reference match price shrinks as the price rises (0-0.3 -$0.028 (21), 0.3-0.5 -$0.023 (63), 0.5-0.7 -$0.014 (160), 0.7-0.85 -$0.007 (247), 0.85-0.95 -$0.006 (248)). It tracks 1/match price. Noise control done: the gap stays -0.0102 to -0.0121 across five match-price reads; a simulated efficient market with noise sd 0.0435 (upper bound) gives -0.0016, so noise explains about 15% of the mean gap, but all of the lowest bin (match price under 0.3: simulated -0.0258 vs real -0.0279).
- Dropout (real closes, any age): winner 2.7%, opponent 2.4%, same quarter 6.7%, same half 6.0%, other half 3.8%.
- Caveats: 6 variants x 2 placebo kinds are forking paths (Holm only within pairs); opponent test covers 139-149 of 2,397 closes (later rounds); implied value from title/match price is noisy; quote rule any age pending D28.

**Eligibility (removal rule, 16 middle-value leavers)**
- Buy-Yes episodes 97/45 -> 157/73 (any age / fresh). Lock adds about 2,000 minutes, no episodes.
- 39 of the 60 added episodes (65%) come from 2 events (Shanghai 23, Montreal 16); independent units about 16 removals in 11 events. Gross of fees; episodes recounted each round a removal persists.
- 269 of 3,260 matches have no milestone start (close used as lock; understates eligibility); rescheduled matches use the final start only.

**Match-to-outright lag (fresh two-sided)**
- Cumulative response at lag 10: 0.142 (CI 0.123-0.161); any age 0.110; placebo 0.016. By round 0.069/0.085/0.185/0.384 (62/62/73/82% of the benchmark 0.111/0.137/0.254/0.467). Delayed part (lags 1-10) 0.093 (0.080-0.106) = 66%; lag 0 0.049.
- Lead check FAILED: leads -0.009 [-0.017, -0.001]; quarterfinal -0.027 [-0.053, 0.000]. Nonzero leads mean the regression is not clean.
- Changes-only variant (outright change cumulated since the previous candle): lag 0 0.103, cumulative at lag 10 0.327, delayed part 0.224 [0.193, 0.254] (20,688 rows, 29 events); lead -0.030 [-0.058, -0.001]. Trades-only: lag 0 0.106, cumulative 0.207, delayed 0.101 [0.056, 0.147] (25,268 rows); lead +0.058 [0.031, 0.084] (probably the match mid up to 60 s old, untested).
- Debugger simulation: with no true delay, changes-only gives about 0 delayed part (the regular grid gives a spurious 0.06-0.07), so it removes the stale-quote artefact. With a true delay of 0.07 it reports 0.13-0.17 (about 2x too high: evidence of delay, not its size); lag 0 is inflated 20-30% (tick dead zone). Trade bounce attenuates the trades-only delayed part (same-side trades 0.16-0.17, taker buys 0.173, taker sells 0.156 vs 0.101 all trades).
- Verdict (qualified): the delay is not just stale quotes; a delayed part exists after removing stale-quote artefacts, size uncertain, about 0.07 to 0.17 per $1 of match move.
- A debater simulation with an instant title response (true slope 0.15, match noise $0.005) gives cumulative 0.124 (83% of true), delayed share 17% and lead +0.021: noise alone makes part of the delayed share and pulls the slope below the benchmark. The fresh rule allows quotes up to 4 min old, so lags 0-4 are contaminated. Cumulative at lag 4 is 0.120 of 0.142, so lags 5-10 add only about 0.022 (16%): that is the part the data can show.
- The lag placebo has no match in progress, so it does not control (10,034 rows vs 88,359; round of 16 placebo -0.50, lead +0.59); de-emphasised. "Delay" not identified; say "the 1-minute title price lags" (D31).
- Trading check break-even before any grid: round trip at P=0.10 is about $0.02 spread + 2 x $0.01 rounded-up taker fee = about $0.04. With a delayed response of 0.093 per $1 of match move (semifinal 0.225), break-even needs a match move of about $0.43 (semifinal $0.18) in the signal minute. Threshold/hold grid fixed in advance (about 15 events to choose, about 14 to test); enter at the first ask after the signal minute; fills checked against outright trade records (1.15M trades, 1,408 tickers; 88% of outright candles have zero volume), not candle asks.

**D21 (Qatar 2025, Dubai 2025):** unresolved from web. Kalshi general match series first market 2025-06-27; Dubai used series KXWTADDF with only 4 semifinal markets. User steps: (1) kalshi.com/calendar/sports/tennis, filter Feb 2025; (2) public API `GET /markets?series_ticker=KXQOWOMENSINGLES` and `GET /events?series_ticker=KXWTADDF`; (3) Kalshi support.

**Next steps (coder, debugger after)**
1. Coder: commit the config; reconcile path figure 381 vs 382 wins if still present.
2. Coder: break-even count done. Moves of $0.43 or more in one minute occur 16 times in all live windows (unfiltered) and 3 times after the spread filter; also $0.18: 1,513 unfiltered, 1,009 filtered. Read `data_visualization/other_players/big_match_moves.csv`. It decides whether the full trading check is built.
3. Coder: (a) descriptive +5..+60 min opponent move vs time-matched fake close times, labelled exploratory, registered test unchanged; (b) pair check for the winner: winner's new title price vs winner's plus loser's old title prices (no match-price denominator).
4. Statistician: say what separates "match market wrong" from "outright under-reacts"; plain readings of the new figures.
5. After D28/D29: set the main quote rule and placebo, and state which variant answers the user's second-test question.
6. After D30/D31 and step 2: trading check on the pre-fixed grid, first ask after the signal minute, net of the verified fee; log every try.
7. After D27: label the winner test.

## Intake fix and Wikipedia walkover collector (2026-11-29)
**(a) Match-intake fix done.** Coverage (matches with a market / draw matches): French Open 2025 men 125/127, women 123/127; US Open 2025 men 126/127, women 123/127 (linked by Kalshi milestone at event level); Dubai women 2/55 (Kalshi listed only the semifinals); Qatar 0/55 (nothing listed). Markets 5,500 -> 6,478 (736 new: French Open men 250, women 246, WTA US Open 236, Dubai 4). Processed match tables: 6.81M candle rows, 25.9M trades; 655 duplicate candle rows dropped. Buy-No episodes after the fix, any age / fresh: round of 16 278/53, quarterfinal 694/236, semifinal 485/343, final 63/46, final-or-later-no-final-market 71/62; earlier rounds nearly unchanged. Buy-Yes unchanged (semifinal 20/8, final 4/3, final-or-later 14/13). `volume_per_event` and `coverage_per_event` now reflect the fix. Open: name spelling in the draw filter drops some played matches (Sherif, McNally, Cirstea; Wimbledon 2025 women 122/127); debugger checking.

**(b) Wikipedia walkover collector built and run** on all 26 middle-value matches (`src/tdm/io/wikipedia_walkover.py`, `data/processed/wikipedia_walkover_times.csv`; 208 requests, 2 s pause, no 429; 118 tests pass). Result: 16 found; 8 both play later (nobody left); 2 not found (Wang v Svitolina, Cincinnati 2026 women; Haddad Maia v Cristian, Rome 2026). Of the 16, 14 marks fall before the Kalshi close by 0.06 to 24 h (median about 3.4 h), Rinderknech +0.01 h, Vondrousova +5.27 h. Arnaldi v Cobolli resolved: Cobolli carries w/o, so Arnaldi left, 0.38 h before close. The w/o mark sits on the advancing player. Generic User-Agent used on purpose (no personal details); Wikimedia asks for contact info; nothing blocked (D24). Two unresolved matches: D23.
- Answered 2026-11-29: D19 = A (milestones, not too data-heavy), D20 = A (milestone scheduled start).
- Milestone download done: 3,354 events; 2,749 of 2,750 linked have tournament and start time; US Open 2025 preview 126 of 127 per tour. Module `src/tdm/io/kalshi_milestones.py`, 96 tests.

## Direction changes (2026-11-29)
**(a) Buy-Yes-on-every-player sum test: CLOSED (dropped in the plan).** User's judgement: little merit. Supporting numbers: 38 gross episodes at any quote age, 24 at 5-minute fresh; all from 7 events, 3 hold 84%; none before the round of 16; gross of fees; only 0.4-2.2% of time points are ask-checkable; any-age Yes-ask sum sits about 2% above $1. Code and figures kept. PROJECT_SPEC.md flagged (note under section 5.6; affects C1 buy-Yes, Yes side of C5, Analysis C). The buy-No test stays.

**(b) New idea (user): outright markets look less efficient than match markets.** Outright vs match: new candle in 6% vs 36% of open minutes; one side of the book empty 72% vs 1%; median two-sided gap $0.02 vs $0.01. Possible inefficiency to explore. Caveats: stale quotes vs real mispricing; whether one can trade at the quoted prices; fees. A researcher will supply a fuller paragraph.

**(c) User investigations in progress (to be integrated into spec and plan):** six low-coverage events; listed vs remaining players; price moves when another player loses; volume per event. Figure readings for these are marked "under investigation" in `data_visualization/VISUALIZATIONS.md`.

## User investigations, results (2026-11-29; spec: PROJECT_SPEC.md H.1)

**Price move on elimination.** Figures `data_visualization/elimination/elimination_path.png`, `data_visualization/elimination/elimination_gap.png`; table `data_visualization/elimination/elimination_moves.csv`. Extension of the price-adjustment study, spec H.1 (user-directed). Descriptive, 27 events, 695 wins, 3-hour reference: median gap -0.7 cents at +5 min, unchanged to +120; adjustment ratio 0.74 (0.87 fresh, 0.43 stale); 95% of the move happened before close. Researcher reading: no over-reaction or snap-back shown.

**Listed vs remaining.** The extra listed players are open markets Kalshi had not closed: median 28 h open after elimination; bid $0 for 98% at elimination; 5.15 million player-minutes = 17% of listed; 96.6% reuse a price older than 5 min; 99.9% no bid; fresh-only cuts the excess 97%; both sides quoted in only 581 minutes. Led to D22.

**Australian Open 2026 men's.** 105 of 128 had no market at the first match (Cilic listed 23 Jan, Darderi 26 Jan); 52% of minutes one-sided. Buy-No on the 8 listed legs at first match needs about 3% chance the winner is outside (about 7% after fees). Across 16 events the winner was outside once (interval 0.2-30%). Researcher: nothing exploitable shown.

**Episode facts (buy-No per eligible day).** Quarterfinal 13.3, semifinal 11.7, final 4.0, round of 16 5.7, round of 32 3.3, round of 64 0.5, before first match 0.4. Passing the 5-minute freshness: 69% of semifinal and 73% of final episodes vs 4% before first match. Top 5 events hold 44%. Buy-Yes 38 from 7 events. Median duration 3 min; median excess $0.02. 7.3% of buy-No episodes start within 10 min of a match close vs 2.9% base rate.

**Outright inefficiency (possible, not a finding).** Outrights: new snapshot in 6% of open minutes vs 36% match; one side empty 72% vs 1%; median two-sided gap $0.02 vs $0.01; volume 440M vs 6.7B. Caveats: an old price usually means no trading; one-sided books and no depth, so quoted prices may not be fillable; taker fees unverified and large relative to $0.01-0.02 gaps.

**Six low-coverage events, cause per event (fixed, see intake fix above).**
- French Open 2025 men and women: intake gap; markets exist in series KXFOMEN and KXFOWOMEN, never downloaded.
- US Open 2025: linking dropped 242 of 252 per tour because of the August wording; now linked by milestone (D19).
- Qatar 2025: Kalshi listed nothing.
- Dubai 2025 women: only the 2 semifinals listed. (D21 asks what to do.)

## Research findings (2026-11-29)
**August 2025 wording (D13).** "Originally scheduled for <date>" is Kalshi's standard rules wording for every tennis match market that closed 28 Jul-2 Sep 2025 (604 events, 8 tournaments: Toronto, Montreal, Cincinnati, Winston-Salem, Cleveland, Monterrey, US Open men and women). Not reschedules. Before: "advances past <round> in <tournament>"; from 1 Sep 2025 it names the 2025 US Open. Kalshi gives no note (from market files). Kalshi's public milestones API (free, no login, docs.kalshi.com) has tournament, round and scheduled start for 2,749 of 2,750 linked match events; all 604 in the window have one; 242 tagged "US Open Singles"; with name-carrying markets men 127/127, women about 126/127.

**Middle-value settlements (D16).** No middle-value settlement is a retirement: all 64 Sackmann retirements with a Kalshi market settled cleanly, retiring player at No; a middle value happens only when no ball was played. 26 middle-value matches: 16 one player left (Sackmann walkover agrees in all 9 it covers), 8 both play later matches in that event (pairing listed, never played, nobody left), 2 unresolved (Arnaldi v Cobolli, Haddad Maia v Cristian). Signals: settlement value equals the pre-match price (lower-priced player left in 13 of 16); match price does not drift before close; last-trade timing shows no pattern; Kalshi live match record names the advancing player in 3 of 26, no timestamp; outright close identifies the player who left in 7 of 16 within 5h; Sackmann walkover correct but untimed, covers 11 of 26, free copy ends late May 2026. Wikipedia edit history (4 tested): walkover mark 8.0h, 6.6h, 0.25h before Kalshi close and 5.3h after (Vondrousova, US Open 2025). Wikipedia returned HTTP 429 after quick paged requests: pace slowly.

**Start times (D18, D20).** Wikipedia and Sackmann have none; atptour.com 403, US Open robots.txt disallows all, Wimbledon disallows schedule files. Kalshi milestone start_date covers 2,749 of 2,750 (gap: Rome 2026 women's); about 1 request per second worked. Error vs reference (close minus Sackmann match length, 1,420 matches): scheduled start typically 17 min early, 13% within 10 min, 81% within 30, worst 10% over 295 min, 74% on a :00/:10 grid. Price-change point from minute data: typical error 8 min, 59% within 10, 73% within 30, worst 10% over 106 min. Quote-gap or volume versions off by 1-13 hours. Milestone downloads are only in the scratchpad; save to data/raw/ if used.

**Quote-age sum check (D17), built, debugger-passed, 90 tests.** Gap 0.10, any age vs 5 min fresh: time points with a tight quote 35,977 vs 21,808; skipped share 0.978 vs 0.992; median sum 1.025 vs 0.615; events passing 4 vs 7 (8, 8, 7... for fresh ages 1-10). Files: `data_visualization/sum_check/sum_check_by_quote_age.csv`, fresh-5 columns in `data_visualization/sum_check/sum_check_by_gap.csv`.

## 2. Decisions (DECISIONS.md)
| ID | Topic | Answer |
|---|---|---|
| D1 | Governing agenda | A: PROJECT_SPEC; ignore research_questions.md |
| D2 | Usability screen | Dropped; all outright events kept; liquidity checked by visualization later |
| D3 | Scope | A: ATP+WTA, Slams and 1000s |
| D4 | Power simulation | B: at P7 |
| D5 | Live collector | C: not run |
| D6 | Events without every player listed | A: test sum rules only from the round where every remaining player is listed (reversed by the round decision, last row) |
| D7 | WTA ids and history | Use mirror github.com/Aneeshers/tennis-sackmann-archive (WTA ids). No free WTA results after about early June 2026 |
| D8 | When the field is 'known' | Slot lock at first ball for all events: a player counts in the field only once their first match has started (Kalshi close time of that match as proxy). Plus a small separate study of the 6 events with full outright listing, using manually sourced release times in each event's local time zone from official sites |
| D9 | Fee | User supplied: taker = ceil(0.07*C*P*(1-P)), maker = ceil(0.0175*C*P*(1-P)), ATP/WTA, rounded up. Not yet verified against official docs |
| D11 | Sum-of-prices check | Use only quotes with bid-ask gap under 0.10; sensitivity table for gaps 0.01-0.15 |
| D12 | Lost-player near-zero check | Last quote with gap under 0.10 before close; pass if midpoint at most 0.02; no tight quote = unscored |
| D14 | Middle-value settlement | Nobody is eliminated (lower-value-loser rule dropped) |
| D15 | Old quotes | Report fresh (row in last 5 min) as main count and any-older as second; sensitivity 1-10 min |
| D13 | August 2025 linking | Do not link yet; research first (done); now D19 |
| D16 | Who really left a middle-value match | Wikipedia draw-page edit time; next-round market opening as fallback for players without an outright; quant researcher to think more on who retires |
| D17 | Quote age in sum check | Report both (any age and fresh), with sensitivity table of quote age vs sums |
| D18 | When a first match counts as started | Scheduled start from a free source; estimate from Kalshi data as alternative (refined by D20) |
| D19 | Link US Open 2025 matches | A: Kalshi milestone record (C if too data-heavy; it was not) |
| D20 | Scheduled start for the field lock | A: Kalshi milestone scheduled start |
| D21 | Qatar 2025, Dubai 2025 | Open |
| D22 | What counts as a quoted player | Open |
| D23 | Two middle-value matches with no walkover mark found | Open |
| D24 | Contact address in Wikipedia request header | Open |
| D10 | Which rounds to test | User reversed the earlier 'full-list rounds only' decision: test buy-Yes at every round interval and report by round (this checks whether the old decision was sensible). Buy-No tests run whenever the listed markets are quoted |

## 4. Open issues
match_link.csv:
1. Kalshi labels some Slam qualifying rounds "Round Of 128" without "Qualif": AO 2026 (ATP 192, WTA 191), FO 2026 WTA 190, US Open 2026 (ATP 196, WTA 192) have inflated counts and wrong first_match. Text cannot separate them; B3 uses draws and dates (output in `match_link_main.csv`).
2. Slam finals missing from linked matches (ATP match list ended 2026-10-25; no Wimbledon or AO final market). 561 of 569 non-qualifying unlinked ATP markets are Aug 2025 "originally scheduled for" reschedules, so US Open 2025 shows only 11-12 linked.
3. 250/500 labels beyond Eastbourne unverified against a calendar (out-of-scope tiers, low priority).
- 22-vs-unlinked reconciliation: 5 vs 6 unlinked-without-market count.

Other:
- Fee formula (D9): user-supplied, unverified. Fee page returned HTTP 429; docs give rounding only. Keep retrying (A3); log source URL and date when confirmed.
- Retirement-after-first-ball settlement not stated in saved rules text.
- Outrights lack an "Other" market (D6 = A handles). Clusters few (33 in-scope events, fewer distinct tournaments), so wild cluster bootstrap applies.
- tennis-data.co.uk returned 403 (unverified WTA results source).
- Elimination time must come from Kalshi match settlement/close time.
- Intentional NaNs: first_match/last_match for the 22 unlinked; draw_size for non-Slams; draw_release_date and listing_round (superseded by slot lock; manual release times only for the 6-event study).

## 5. Plan B remaining (ordered)
Next loop (from quant-researcher):
- B5 pulls candles, trades and settlement times only for in-scope linked markets, both tours.
- Inference later: cluster by tournament-week (about 17-20 real clusters), wild cluster bootstrap, count episodes not minutes.
- Fix C1-C5 primary metrics in PREREGISTRATION.md before Analysis C; log every specification tried.
- Keep retrying the fee page.

**B4. 1-minute outright candles and trades** (coder) - DONE, debugger-passed (2026-11-29; see log)
- Goal: re-pull 1-minute candles (chunks under 5,000 periods) and trades for in-scope outright markets, routed by cutoff; raw saved unmodified in `data/raw/`; reuse hourly files for listing and settle times.
- Done when: every in-scope market has a candle file or a logged reason; no duplicates.
- User verifies: market counts and file sizes.

**B5. Match candles and trades** (coder) - DONE, debugger-passed (2026-11-29; see log)
- Goal: ATP candles exist (to 2026-10-25, plus B0); download WTA match candles and trades only for markets linked to in-scope events (after B3), not all 10,720. Per-tour batches.
- Done when: per-event coverage reported (draw matches with a Kalshi market, spec 6.11 item 3).
- User verifies: coverage table.

**B6. Processed tables** (coder; user allowed Parquet/duckdb if necessary or helpful)
- Goal: `kalshi_markets`, `kalshi_candles`, `kalshi_trades` (spec 6.8, integer centicents). Add Parquet/duckdb only if the coder justifies it under the four-question check; otherwise keep CSV.
- Done when: tables load, row counts match raw; the justification is in the log.
- User verifies: row counts; justification.

**B7. Quality checks (spec 6.11)** (coder, debugger, statistician reads)
- Goal: items 1, 2, 3, 5, 6 (sums of mids, match overround, draw matches have markets, timestamps monotonic, report per tournament in `reports/quality/`). Item 4 (eliminated players near zero) uses Kalshi match settlement times as elimination time.
- Done when: pass or fail per event with failures listed.
- User verifies: failure list.

**B8. Eligibility table** - BUILT, debugger-reviewed (2026-11-29); provisional until D14 and D15 (see log) (coder; depends on B4 and B5 for elimination times; follows the field and round decisions)
- Goal: one row per event and minute: players still in, players listed, and eligibility, which differs for buy-Yes and buy-No.
  - Buy-Yes: tested at every round interval; reported per round (no full-list-only filter). Field counts a player only from the first ball of their first match (slot lock).
  - Buy-No: eligible whenever the listed markets are quoted.
  - 'Still in' = draw minus players eliminated by Kalshi match settlement (elimination times from B5).
  - 'Listed' test: open_ts <= t < close_ts with a quote that minute.
- Inputs: draws, B4 candles, B5 settlement times.
- Known gap: first-round-only markets are missing for 2025 French Open, Qatar 2025, Dubai 2025, and US Open 2025 mostly.
- Done when: counts of eligible minutes by round and gross violation episodes at quoted bid/ask (same-minute bid and ask; missing quote = fail). No p-values.
- User verifies: counts for 2 events by hand.

**B9. Release-time study, 6 events with full outright listing** - sourcing DONE (`data/manual/draw_release_manual.csv`); counts comparison not built (coder plus user-sourced data; after B8)
- Goal: small separate study of the 6 events where every player is listed. Manually sourced draw release times from official sites, in each event's local time zone, stored under `data/manual/`; run the same eligibility and violation counts with this release time instead of slot lock.
- Done when: release times with source URLs for all 6; counts side by side with the slot-lock result.
- User verifies: release times against the cited pages.

Not attainable: order-book depth, tick data, sharp-book odds (Pinnacle API closed; access needs the user to apply).

## Coder run: fee check, other-players grid, second formal test (2026-11-29)
- **Fee (goal 2): still UNVERIFIED.** kalshi.com/docs/kalshi-fee-schedule.pdf: HTTP 429 (WebFetch and curl, 2026-11-29). help.kalshi.com/en/articles/13823805-fees (page dated 19 Apr 2026) loads but gives no formula, only "charged when a trade is executed", and points to the PDF. A web search summary of the PDF ("Fee Schedule for July 2026 - 7.7.26 Update") and third-party sites give taker = round-up(0.07 x contracts x P x (1-P)), maker 0.0175, with disagreement on rounding (cent vs centicent); not official text, not relied on. `config/default.yaml` stays `formula_verified: false`.
- **Counts (goal 1):** elimination figures now take counts from data: 31 events; 804 usable wins (title and match price at reference, quotes 5 min before and after the close; the 797 in older notes came from a table made before the latest data refresh); 381 wins with implied move of $0.02 or more (path figure); 799 with a +60 quote (winner test). Table `data_visualization/elimination/elimination_moves.csv` now also has match_id and winner columns.
- **Other-players grid (goals 3-4):** `other_players_grid()` in `data_visualization/make_figures.py`. 2,397 real closes (31 events), 5 placebo times per close, 559k player-rows. Reference = 3 h before the close (same as the winner study). Next-round opponent counted only if the other match of the pairing had closed by the reference (no look-ahead): 406 closes have one. Outputs: `data_visualization/other_players/other_players_paths.csv`, `data_visualization/other_players/other_players_extremes.csv`, `data_visualization/other_players/other_players_rows.csv.gz`, figures `data_visualization/other_players/other_players_path.png`, `data_visualization/other_players/other_players_updated.png`, `data_visualization/other_players/other_players_close.png`. Hand-checked 2 events (French Open 2025 women, Wimbledon 2025 men): 6 players x 80 grid points each equal an independent recomputation from the raw candles; placebo times 60.2 and 60.6 min or more from every close.
- **Second formal test (goal 5), constants in config `other_players` fixed before running.** Variants run (all in `data_visualization/other_players/second_test_results.csv`): primary (two-sided, any age, opponent known by reference); fresh under 5 min; opponent known by close. Statistic: mean over wins (winner gap) or closes (opponent minus placebo), wild cluster bootstrap by event, 10,000 reps, seed 42; Holm over the two tests within each variant.
  - Primary: winner gap at +60 = -$0.0113 (n 799, 31 events), p 0.0001, Holm 0.0002. Opponent signed move minus placebo = +$0.0114 (n 149 closes, 31 events), one-sided p 0.0060, Holm 0.0060.
  - Fresh: winner -$0.0106 (n 340, 30 events), Holm 0.0010; opponent +$0.0135 (n 62, 25 events), Holm 0.0102.
  - Opponent known by close: winner unchanged; opponent +$0.0064 (n 305, 31 events), p 0.0513 (Holm 0.0513).
- Spec conflict resolved by the task text: PROJECT_SPEC H.1 item 10 says two-sided and under 5 min old; the run used two-sided (any age) as primary and fresh as a variant.
