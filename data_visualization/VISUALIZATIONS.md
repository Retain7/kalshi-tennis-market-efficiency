# Visualizations guide

Updated whenever figures change. Last update 2026-11-29.

## Folders (one per question; each file name below starts with its folder)
- `market_description/`: what the markets look like (coverage, volume, quote age, spread, overround, close timing). Made by `make_figures.py`.
- `sum_check/`: sum-of-prices check by gap and quote age. Tables by `src/tdm/analysis/b_quality.py`, figures by `make_figures.py`.
- `eligibility/`: eligible minutes and episodes by round and freshness. Table by `b_eligibility.py`, figures by `make_figures.py`.
- `elimination/`: title-price move when a match ends. `make_figures.py`.
- `other_players/`: other players' prices around a close, second formal test, noise control, big moves. `make_figures.py`.
- `lag_regression/`: title-price lag behind match price. `src/tdm/analysis/lag_regression.py`.

## Glossary
- **Outright market**: one Yes/No market per player on "who wins the tournament". **Match market**: one market per match, "does X win this match".
- **Listed vs still in**: listed = the player has an outright market; still in = not yet knocked out. Some players still in are not listed.
- **Candle**: one row per minute with the bid, ask and volume. A row exists only for minutes where the quote changed.
- **Freshness / quote age**: how old the price is. Quiet markets carry the last price forward, so a price can be days old. "Fresh at 5 minutes" = the quote changed in the last 5 minutes.
- **Bid-ask gap**: ask minus bid. **Tight quote**: gap under $0.10 (used in the sum check).
- **Eligibility**: a minute when the prices needed for a test exist, so the test could have been run. Buy-No test: the players still in have quoted No prices. Buy-Yes test: every player still in is listed, has started their first match, and is quoted.
- **Episode**: a run of consecutive eligible minutes in which the test would have paid off before fees. Buy Yes on all players pays $1, so it wins when the Yes asks add to under $1. Buy No on all n players pays n-1, so it wins when the No asks cost less than that.

## Figures

**market_description/coverage_per_event.png**
Per event (33, by tour): players with an outright market against draw size, and the share of draw matches that have a match market. Only 4 events list every draw player. After the intake fix the six low-coverage events became four fixed (French Open 2025 men 125/127 and women 123/127, US Open 2025 men 126/127 and women 123/127) plus Qatar 2025 at 0/55 (Kalshi listed nothing) and Dubai 2025 women at 2/55 (only the semifinals listed). Caveats: coverage above 100% comes from duplicates or void matches, unchecked in some events; name spelling in the draw filter drops some played matches (e.g. Wimbledon 2025 women 122/127), under check.

**market_description/listed_vs_remaining.png**
Over time in two example events (one fully listed, one partly): players listed against players still in. "Quoted" means any price snapshot, including a $0 bid. The extra listed players are old prices on markets Kalshi had not yet closed (median 28 h open after elimination; bid $0 for 98% at elimination), not live quotes: 17% of listed player-minutes (5.15 million), 96.6% reuse a price older than 5 minutes, 99.9% have no bid. Caveat: "still in" depends on the elimination rules; Wimbledon 2025 men shows 4 still in after both semifinals (true 2).

**market_description/volume_per_event.png**
Contracts traded per event, outright against match. Outright volume totals about 440 million contracts; the match total is now about 6.8 billion because it includes French Open and US Open 2025 (previously 6.7 billion). Caveat: volume is split unevenly across events; a few events dominate.

**market_description/quote_age_cdf.png**
Share of carried-forward quotes older than a given age (log axis). 93% of quoted player-minutes are carried forward; the median carried quote is 90 minutes old and the 99th percentile 8.5 days. Caveat: the files cannot show whether an old quote means "unchanged" or "no data".

**market_description/spread_cdf.png**
Bid-ask gap, outright against match. Outright markets have a new candle in 6% of open minutes vs 36% for match, one side of the book empty in 72% vs 1%, and a median two-sided gap of $0.02 vs $0.01. Caveat: stale quotes and real mispricing look the same here.

**market_description/match_overround.png**
Distribution of the sum of the two Yes asks (and of the two bids) in match markets. Asks: median $1.01, below $1 in 0.97% of minutes. Bids: median $0.99, above $1 in 1.29%. Caveat: gross of fees; gaps this small are likely to disappear after fees.

**market_description/price_paths_example.png**
Price paths of example markets over time. Shows how a price jumps to near $0 or $1 as a match ends. Caveat: examples only, not a statistic.

**market_description/match_close_timing.png**
When match-market volume trades relative to the market close. Kalshi closes a match market when the match ends; 53% of volume trades in the last hour before close, and 91% of markets are priced near $0 or $1 at close. Caveat: close time is the end of the match, not the start.

**sum_check/sum_check_vs_gap.png**
Sum-of-prices check as the allowed bid-ask gap goes from 0.01 to 0.15: share of time points available and the median sum, with a 10th-90th percentile band. A wider gap includes more players but looser prices. Caveat: the ask side is checkable at only 0.7-2.4% of time points; an event passes if no point fails, so events with few points pass easily.

**sum_check/sum_check_vs_quote_age.png**
Same check, any-age quotes against fresh quotes (1-10 minutes). At gap 0.10, time points with a tight quote: 35,977 any age vs 21,808 fresh at 5 minutes; median sum 1.025 vs 0.615. Caveat: fresh-only sums are low because few players have a fresh tight quote.

**eligibility/episodes_vs_freshness.png**
Episode counts as the freshness limit goes from 1 to 10 minutes. Any age: 2,007 buy-No and 38 buy-Yes; fresh at 5 minutes: 707 and 24. Caveat: one stale minute drops a whole episode; episodes in one event are not independent (top 3 events hold 32% of buy-No).

**eligibility/episodes_by_round.png**
Episodes by round, fresh against older quotes, buy-No and buy-Yes. Buy-Yes episodes come from 7 events (3 hold 84%) and none before the round of 16. Caveat: gross of fees; round labels were fixed recently, so older readings of this figure no longer apply.

**eligibility/eligible_minutes_heatmap.png**
Eligible minutes by event and round. Dark cells = many minutes when the test could have run; blank cells = none. Caveat: 9 events have zero buy-Yes eligible minutes because a first-round pair is missing from Kalshi.

**elimination/elimination_path.png** (added 2026-11-29)
Median share of the implied move a winner's title price has made, from 180 minutes before to 120 minutes after a match ends, one line per round. Most of the move is already made before the match-market close, because prices jump during the match. Caveat: close is only a proxy for match end; descriptive, 31 events (381 wins with an implied move of $0.02 or more; subtitle counts come from the data).

**elimination/elimination_gap.png** (added 2026-11-29)
Left: each win's actual title-price move against the move implied by the match price, coloured fresh vs stale quotes. Right: the gap between actual and implied at +5 minutes and +2 hours. Median gap is about -0.7 cents, inside the typical $0.02 bid-ask gap. Caveat: stale and one-sided quotes dominate the early rounds.

**other_players/other_players_path.png** (added 2026-11-29)
Per group (winner as control, next-round opponent, same quarter, same half, other half) and sample (all two-sided; also under 5 min old): median title-price change from 3 h before a match close, to +120 min, with the middle half of players (blue) and the same statistics at placebo times (grey, same players, fake closes 60+ min from any real close, 5 draws pooled). n and events at +60 are printed in each panel. Caveat: prices move in $0.005 steps so medians sit at 0; opponent panels have 89-165 player-closes.

**other_players/other_players_updated.png** (added 2026-11-29)
Share of two-sided title quotes with a new candle in each minute from -30 to +30, by group and sample, with the range over placebo draws. Caveat: placebo times can fall at night, when fewer markets trade (invalid comparison; see the time-matched version).

**other_players/other_players_close.png** (added 2026-11-29)
Every remaining player's title midpoint around one close (Wimbledon 2025 men, the close with the winner quoted and most players quoted) and around one placebo time for the same players. Gaps = no two-sided quote.

**lag_regression/lag_regression.png** (added 2026-11-29)
Cumulative response (sum of coefficients up to each lag) of a player's title-price change to his own match-price change, lags 0-10 min (PROJECT_SPEC.md I.1), per round group: live matches (blue) against same players at the same clock hours on other days with no match of the event in progress (grey); bands = 95% intervals clustered by event. Panel titles: lag 0 effect, cumulative at lag 10, delayed part (sum of lags 1-10) and delayed share (delayed / cumulative at lag 10), brackets = 95% wild cluster bootstrap by event. Quotes two-sided and under 5 min old. Caveats: the fake-time comparison does not control the structural slope; lags 1-3 min cannot be told from stale or late 1-minute candles; prices move in $0.005 steps; placebo cells have few events (round of 16: 10).

**Not yet listed on disk:** none beyond the above (all PNGs in this folder are described).

## Tables
- **other_players/other_players_paths.csv**: per group, sample, kind (real, placebo) and offset (-30..+120): n, events, median, q25, q75, mean (with event-clustered interval), share moved $0.01+ of the title change, share of quotes updated; kinds real, placebo (uniform) and time-matched placebo; placebo rows are medians over draws with *_lo and *_hi = lowest and highest draw.
- **other_players/other_players_extremes.csv**: per group, sample, kind: rows, share with a rise (fall), median and 90th (10th) percentile of the largest rise (fall) in dollars, median minute of it.
- **other_players/other_players_rows.csv.gz**: one row per close, kind, draw and player: group, change at +60, largest rise and fall with minutes, both samples.
- **other_players/second_test_results.csv**: both formal tests for every variant run: n, events, statistic, raw and Holm p.
- **elimination/elimination_moves.csv**: one row per win in the elimination study: event, round group (stage), match end time (t0), the winner's title price (mid_N) and quote age in minutes (age_N) at each minute offset N from the match end (-180 to +120), the reference match price, the price-implied title value, and the bid-ask gap at +5 minutes (spread_5). Blank = no usable quote. Behind elimination/elimination_path.png and elimination/elimination_gap.png.
- **sum_check/sum_check_by_gap.csv**: one row per gap 0.01-0.15: events and time points available, share skipped, median and 10th/90th percentile sum, share failing, events passing; fresh-5 columns alongside. The 0.01 row is empty (price step is 0.01).
- **eligibility/freshness_by_minutes.csv**: one row per freshness limit 1-10 minutes and round: buy-No and buy-Yes episodes, eligible minutes, events with an episode, any-age reference.
- **sum_check/sum_check_by_quote_age.csv**: the quote-age version of the sum check (any age vs fresh 1-10 minutes) behind sum_check/sum_check_vs_quote_age.png.
- **lag_regression/lag_regression.csv**: per variant (primary, live window 4 h and 8 h, any quote age, outright changes only, outright trades only: rows are outright candles / trade prices that changed, match change cumulated since the previous one), round group, kind (real, placebo) and lag 0-10: beta, se, cum_at_lag (cumulative response up to that lag) with 95% interval; repeated on every row of the cell: lag0_effect, cum_at_lag10, delayed (sum of lags 1-10) with bootstrap interval, delayed_share with bootstrap interval, lead_sum (title change on match changes 1-10 min later, lag 0 as control) with 95% interval, rows, events. Manifest: reports/lag_regression_manifest.md.

## Time-matched placebo and follow-ups (2026-11-29)
- **other_players/other_players_path_time_matched.png**: mean title change per group, 95% intervals clustered by event; grey = time-matched placebo (fake times take the UTC hour of a real close of the event, 5 draws, 60+ min from any close). Panels print n, events and share of players who moved $0.01 or more at +60.
- **other_players/other_players_updated_time_matched.png**: update share with the time-matched placebo range. The two older figures (`other_players/other_players_path.png`, `other_players/other_players_updated.png`) keep the uniform placebo and are labelled so; the old update-share comparison is invalid (placebo times fell at night).
- **other_players/other_players_jump.png / other_players/other_players_jump.csv**: mean change from -5 to +5 min per group, real vs placebo kinds, with intervals. Unsigned: the next-round opponent is not multiplied by the upset-rule sign used in the formal test.
- **other_players/other_players_dropout.csv**: per group and kind, players with a two-sided quote at the reference but none at +60 (dropout share).
- **other_players/second_test_results.csv**: adds rows labelled "time-matched placebo", winner splits by round and by title price (all labelled exploratory), columns `status`, `buyer_edge_at_ask`, `buyer_edge_net_fee` (positive = buyer gains) and `config` (constants used, JSON). **other_players/override_effect.csv**: player-closes with and without the Svitolina override.
- Elimination study now applies the Svitolina override and drops winner rows with implied value above 1 (one row, 1.076, Rome 2026 men's). The path figure's 381 wins = usable rows with implied move of $0.02 or more; the earlier 382 included that row.
- **other_players/winner_noise_control.csv**: winner gap with other match-price reads (-150, -210, average, winner side alone, 1 - loser side alone: mean gap -0.010 to -0.012, same pattern by price bin) and an efficient-market simulation with noise sd 0.044 (upper bound, drift counted as noise): mean gap -0.0016, so noise explains little of -0.0106. **other_players/big_match_moves.csv**: one-minute match-price moves of $0.18 / $0.43 in live matches outside the last 10 minutes, per round group (share of minutes 0.2-0.45% / 0-0.01%). Cost-view columns in other_players/second_test_results.csv are `cost_view_edge_*` with a `cost_view_definition` text per row (winner: versus implied value, not settlement; opponent: edge if the winner were known at the reference, optimistic bound). Extra rows: opponent test alone (no Holm partner).
- **other_players/big_match_moves.csv (updated)**: adds a filtered count (quotes at the minute before and of the move two-sided, gap at most $0.10) next to the unfiltered one, plus share of player-minutes two-sided (97%) and fresh (95%). Moves of $0.43: 16 unfiltered, 3 filtered; of $0.18: 1,513 unfiltered, 1,009 filtered.
