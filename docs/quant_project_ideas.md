# Quant project ideas (three, fleshed out)

Requested 2026-11-21. Nothing here is built. No ranking between ideas. All three use `data/clean/` plus the raw trade tape.

## Shared prerequisites (all three ideas)

| Item | Status |
|---|---|
| Trades cleaned to one typed table (option A: ticker, time, yes price, no price, contracts, taker outcome side, block flag, trade_id) | not done |
| Event table: event, two tickers, winner, settlement value, tier (main/qualifying/Challenger), TML link, cancelled/retirement flags | partly in `kalshi_markets.csv` |
| Causal in-play start detector (first minute where volume or price movement exceeds a multiple of the market's own pre-match level) | not done; start time is postponed, see below |
| Fee model (Kalshi fee schedule, maker and taker) | must be verified against the current Kalshi docs before use; not stated here |
| Challenger candles and trades (`src/download_challenger.py`) | written, not run |

**Taker-side field.** The Kalshi docs mark `taker_side` deprecated ("not removed before May 14, 2026"). The saved ATP files carry both fields. Cleaning code should read `taker_outcome_side`, and the Challenger files should be checked for the field.

**Start-time feasibility checks (read-only, run 2026-11-21).**
- `occurrence_datetime` is not usable as a start. Compared with (close time − TML `minutes`) on 1,997 events: residual median +77 min, range −44,920 to +4,638 min, correlation with match length −0.04.
- Kalshi close time is close to the end of activity. The last candle is a median 1.3 min before close (n=399).
- Start estimated as close time − TML `minutes`: the share of total absolute mid-price movement occurring after it has median 0.79 (IQR 0.65–0.90, n=399). Shifting the estimate 30 min earlier gives 0.86, and 30 min later gives 0.56. The estimate is roughly right but noisy. About a fifth of price movement happens before it.
- **Look-ahead problem:** (close − `minutes`) uses the match length, which is only known after the match, and long matches tend to be close ones. It can label regimes descriptively, but it cannot choose a snapshot time for a test. Tests that need a start use the causal detector. The TML-derived start is kept as a sensitivity check.
- Trade tape, 300 random ATP markets: median 1,467 trades per market (p10 168, p90 8,821), median 290k contracts.

---

## Idea 1. Who pays for liquidity? Taker/maker P&L and the favorite–longshot bias, pre-match vs in-play

**Question.** On Kalshi tennis, how much do liquidity takers lose per contract, how does that vary with price, and does it differ before the match vs during it?

**Hypotheses** (primary, declared in advance; Holm correction across these three):
- H1a. Mean taker gross P&L per contract is below 0.
- H1b. Taker gross P&L is increasing in taker price (longshot contracts lose more per dollar than favorite contracts).
- H1c. Taker loss differs between pre-match and in-play.

Everything else (price bins, tiers, sizes, periods) is descriptive.

**What it would show.**
- The size and shape of the wealth transfer from takers to makers, with intervals.
- How much of the taker loss is spread and fees versus something beyond them (bias or adverse selection).
- A null or positive taker result is also a finding.

**Data.**
- Trade tape for the ATP markets: about 33M trades, 5,043 events.
- Settlement values from the market files.
- Candle bid/ask for the effective spread.
- Start regime from the causal detector.
- Challenger tape after download. Candles and trades cover 2026 only, so the tier comparison uses 2026 for all tiers.

**Cleaning and transformation.**
1. Typed trade table, deduplicated by `trade_id`, ordered by (time, id).
2. Taker price: yes price if taker outcome side is yes, else no price.
3. Taker payoff per contract: settlement value of the taker's side minus taker price. Fractional settlements (153 cancelled ATP events) pay their settlement value. Report results with them included and excluded.
4. Maker gross P&L is the negative of taker gross P&L before fees.
5. Flag block trades. Report their share and run results with and without.
6. Join each trade to the candle mid and spread of its minute.
7. Assign regime: pre-match, in-play, last-5-minutes-before-close.

**Method.**
- Average taker gross P&L by taker price bin (5c), regime, size tercile, tier and period.
- Unit of observation is the event. Both contracts and all trades of an event share one outcome, so use a cluster bootstrap by event, and by tournament-week as a robustness check.
- Report contract-weighted and equal-weighted versions.
- Decompose taker loss into effective half-spread (trade price vs candle mid), fee, and residual.
- Simultaneous confidence bands for the bin curve.

**Sensitivity.**
- Regime definition: causal detector vs TML-derived start, and ±30/60 min shifts.
- Drop trades priced at or above 0.95 or at or below 0.05, and drop the last 5 minutes (outcome nearly known).
- Bin width 1c / 5c / 10c.
- Fee on and off.
- Block trades in and out.
- Sub-periods (2025 H2, 2026 H1, 2026 H2).
- Main vs qualifying vs Challenger.
- Trim the top 1% of markets by volume.
- Winner source: Kalshi settlement vs TML (5 events disagree).

**Pitfalls.**
- Effective sample is about 4,900 events, not 33M trades.
- Heavy volume sits at extreme prices, so contract-weighted averages can be dominated by near-certain contracts.
- Takers and makers are not observed as people. The result is about order type, not trader skill.
- Known prior work on Kalshi maker/taker transfers exists, so the new part is the pre-match vs in-play split and the tier comparison.

**Feasibility.**
- Needs only data on disk (ATP).
- Compute is moderate (33M rows, chunked).
- Largest uncertainty is the fee model.

---

## Idea 2. Does a fundamentals model add information beyond the market price?

**Question.** Given Kalshi's pre-match price, do Elo-type or Markov serve-stat model probabilities predict the winner better than the price alone, and by enough to survive costs?

**Models** (three, fixed before touching the Kalshi sample):
- M0. Rank-based logistic baseline.
- M1. Surface-blended Elo (overall and surface ratings, blend weight chosen on 2021–24 only).
- M2. Markov match-win probability from serve and return point rates (empirical-Bayes shrinkage to the tour average, surface-specific, best-of-3 / best-of-5, iid points).

**Test.** Logistic regression of outcome on logit(market) and logit(model), with no intercept: `logit P(win) = b·logit(mkt) + c·logit(model)`. Swapping the two players flips the sign of both logits and the outcome, so an intercept has no meaning. One randomly oriented row per event (fixed seed). Under "price is efficient": b=1, c=0. Also report log loss and Brier score differences versus market with clustered inference. The primary family is c for M1 and c for M2 (Holm over two); M0 is a reference only.

**What it would show.**
- Whether any of the models carries information the price lacks (c ≠ 0).
- Whether the market is miscalibrated in slope (b ≠ 1).
- Whether any gap exceeds spread plus fees.
- If c = 0 (the market encompasses the models), that is a defined, reportable result.

**Power (placeholder, to be measured).** SE(c) ≈ 1/√(Σ p(1−p)·r²), where r is the residual of logit(model) after regressing it on logit(market), and p is the market probability. If the residual standard deviation is about 0.3 and N=3,800, SE(c) ≈ 0.12 and the minimum detectable c at 80% power is about 0.34. A model weight of that size corresponds to a typical edge of roughly 2–3 cents per contract, near the cost level. The 0.3 is an assumption; it is measured outcome-blind once M1 and M2 exist (this replaces the earlier version that used the raw model-minus-market difference, which overstates the information because the two logits are highly collinear).

**Data.**
- TML: 19,781 matches (rank, age, height, hand, surface, round, serve stats, minutes). Elo burn-in runs from 2021.
- Kalshi pre-start price for about 3,800 main-draw and 1,081 qualifying matches (2025-06 onward).
- Kalshi–TML link: 503 players linked, 10 unlinked (some fixable by name variants).

**Cleaning and transformation.**
1. Match each Kalshi event to its TML row by player IDs, date window and round. The row is used only to find the tournament and round, which set the information cutoff. Events with several candidates after round/date disambiguation are dropped from the primary sample.
2. Primary pre-match snapshot: the quote just before in-play onset, taken at (causal detected onset − detection lag), so it contains no in-play information. Causal alternatives: open + 1h and open + 6h. A snapshot placed at a fixed lead before the detected onset uses the onset time ex-post and is kept only as a non-causal sensitivity. Filter on spread.
3. Market probability: average of contract A's mid and 1 − contract B's mid, filtered on both spreads and on |mid_A + mid_B − 1|.
4. Ordering: sort by (tournament start, `tourney_id`, round order Q1 < Q2 < Q3 < R128 … F). `tourney_date` is week-level for most tournaments but per-match in 2026, so the tournament start is the minimum `tourney_date` per `tourney_id`.
5. Information cutoff per event: all matches from tournaments starting strictly before this tournament, plus earlier rounds of the same tournament. Matches from other tournaments starting the same week are excluded, because their dates within the week are unknown.
6. Drop cold-start matches (few prior matches), or shrink to prior.
7. Retirements and walkovers: keep for outcome (Kalshi settlement) but exclude from serve-rate updating where stats are partial.

**Method.**
- Walk-forward: parameters on 2021–24, model frozen, then evaluate on Kalshi 2025-06 onward.
- Trading simulation as a separate step: trade only when |model − market| exceeds half-spread plus fee. The threshold is set on 2025-06 to 2025-12 and evaluated once on 2026.

**Sensitivity.**
- Snapshot rule (pre-onset primary; open + 1h; open + 6h; non-causal 15 / 60 / 180 min before detected onset).
- Elo K-factor and surface blend, tested only on 2021–24.
- Main vs qualifying.
- Exclude retirements.
- Rank-only baseline.
- Bootstrap by tournament-week.
- Spread filter width.
- Mid vs executable ask/bid price in the simulation.
- Drop matches with unlinked or low-history players.

**Pitfalls.**
- Many model and threshold variants on one small sample inflate false positives; keep the model list at three.
- Market price already contains rank and recent form, so the information in the models is mostly overlap.
- Players recur across matches, so observations are not independent.
- The edge that is detectable at this N is near the cost level.

**Feasibility.**
- Data on disk.
- Compute is trivial.
- Power is the limit (see above).

---

## Idea 3. Martingale restrictions on in-play prices: a variance-bound test and post-jump drift

**Question.** If in-play prices are a martingale with respect to public information, certain exact restrictions hold. Do they?

**The restriction.** For a binary outcome Y and a martingale price p_t starting at p_s, the expected sum of squared price increments from s to the end equals the expected squared error of p_s: `E[Σ(Δp)²] = E[(Y − p_s)²]`. This holds for any sampling grid, for any start s that is a stopping time (decided without knowing the future), and does not need the score feed.

**Hypotheses.**
- H3a. The ratio `Σ QV / Σ (Y − p_s)²` (ratio of sums over events) equals 1. Above 1 means prices move more than information justifies (overreaction or excess volatility). Below 1 means prices are too smooth (stale quotes, underreaction, or missed jumps).
- H3b. After large one-minute jumps, subsequent price changes (signed by jump direction) average zero relative to matched non-jump controls.
- H3c. After a jump to price q, the winner frequency equals q.

**What it would show.**
- A model-free test of in-play efficiency that uses only prices and outcomes.
- A volatility signature plot: the ratio against the sampling interval Δ (1, 2, 5, 10, 15, 30 min). Microstructure noise (bid-ask bounce) inflates the ratio at fine Δ and should fade at coarser Δ. The coarse-Δ level is the clean estimate. A ratio far from 1 at coarse Δ is the finding.

**Data.**
- ATP tape and candles (4,889 played events).
- Trade-price series preferred over quote mid, to avoid bid-ask bounce. 59% of candles have no trade price, so the tape is the source.
- Settlement outcomes.
- Challenger tape later, for the tier comparison.

**Cleaning and transformation.**
1. Build per-event price series on regular grids from the tape (last trade or volume-weighted price per interval, forward-filled with a staleness limit).
2. Causal start s: first minute where in-play activity is detected from volume or price movement relative to the market's own pre-match level. Check against the TML-derived start (agreement rate and bias).
3. Terminal step: include the final move from the last price to the settlement value (Y) as an increment.
4. Jump definition: absolute change over 1 minute at or above 5 / 10 / 15 cents and persisting at least 2 minutes (threshold also scaled to pre-match volatility).
5. Matched controls: same event, similar elapsed time and price level, no jump.
6. Cancelled events (fractional settlement) are excluded from this test and reported separately.

**Method.**
- Ratio of sums with event-cluster bootstrap, per Δ, per tier and per regime.
- Event study of post-jump drift over 1–15 minutes, with spread cost shown so tradability is visible.
- Conditional calibration after jumps (outcome vs price), clustered by event.
- Optional comparison with the Markov match model: simulate iid-point matches with p calibrated to the opening price, compute the model's price variance by match progress, and compare to observed. This uses match progress and so inherits the duration look-ahead; treat as descriptive.

**Sensitivity.**
- Sampling grid Δ (the signature plot).
- Trade price vs mid, and spread filter.
- Causal detector vs TML-derived start (the latter is not causal; used only as a check), and ±30 min.
- Jump thresholds and persistence.
- Include or exclude the terminal step.
- Price range filter (very high and very low prices have bounded moves).
- Main vs qualifying vs Challenger.
- Sub-period stability.

**Pitfalls.**
- The identity needs a stopping-time start. Using the ex-post match length to pick s biases the test (long matches are close matches).
- Thin trading makes staleness look like smoothness.
- Per-event ratios are very noisy; use ratio of sums.
- Jumps are not labeled as breaks of serve, because there is no score feed. They are price events only.
- Several jump definitions are several tests; declare one primary.

**Feasibility.**
- Data on disk (ATP).
- Compute is moderate.
- Largest dependency is the causal start detector, which does not exist yet.

---

## Comparison (objective)

| | Idea 1 | Idea 2 | Idea 3 |
|---|---|---|---|
| Needs score feed | no | no | no |
| Needs start time | regime split (causal detector preferred) | snapshot before start (causal) | start of window (causal, required) |
| Effective N | about 4,900 events | about 3,800–4,900 matches | about 4,900 events |
| Main statistical risk | extreme-price weighting; event clustering | low power at realistic effect sizes | microstructure noise; stopping-time bias |
| External data needed | none (ATP); Challenger download for tiers | none | none (ATP); Challenger download for tiers |
| Cost sensitivity | high (fee model) | high (edge near cost level) | medium (tradability of drift) |
