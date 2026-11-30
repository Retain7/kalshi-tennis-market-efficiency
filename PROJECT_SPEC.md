# Draw-Structure Mispricing in Tennis Prediction Markets

Project specification for implementation by Claude Code. Place this file in the repository root and reference it from `CLAUDE.md`.

---

## 0. Instructions for Claude Code

### 0.1 Guardrails

1. Never fabricate data. Synthetic data is allowed only in tests and power simulations, and must live under `data/synthetic/` with `synthetic` in every filename.
2. Never place orders, create accounts, generate API keys, or call any trading or portfolio endpoint.
3. Ask Rayaan before using any paid data source, any service that needs signup, or any scraping of a site whose terms are unclear.
4. Verify every API detail in this spec against official docs before writing client code. API notes here were checked in November 2026 and may be stale.
5. Raw data is immutable. Write raw API responses to `data/raw/` exactly as received. All cleaning happens downstream.
6. No look-ahead. Every join between prices, results, and model outputs is an as-of join using only data with timestamp $\le$ the decision time. Enforce this with tests (Section 11).
7. Determinism. Every random process takes a seed from config. Every analysis run logs its config hash, git commit, and data snapshot date.
8. Keep `RESEARCH_LOG.md` updated with every design decision, data problem, and deviation from this spec, dated.
9. Before running the core hypothesis tests (Analyses E, G, H), commit `PREREGISTRATION.md` stating exact specifications. Anything not in that file is labeled exploratory in the write-up.
10. Respect rate limits. Use exponential backoff with jitter on HTTP 429 and 5xx.

### 0.2 Tech stack

| Purpose | Tool |
|---|---|
| Language | Python 3.11+ |
| Environment | `uv` (or `pip` + `venv`) with a locked `requirements.txt` |
| HTTP | `httpx` + `tenacity` for retries |
| Data | `polars` or `pandas`, `pyarrow`, `duckdb` |
| Numerics | `numpy`, `scipy` |
| Statistics | `statsmodels`, `linearmodels` (clustered SEs) |
| Config | `pydantic` + YAML |
| Name matching | `rapidfuzz` |
| HTML parsing | `lxml` or `beautifulsoup4`; prefer the MediaWiki API for Wikipedia |
| Testing | `pytest`, `hypothesis` (property-based tests) |
| Plots | `matplotlib` |

---

## 1. Summary

A tournament-winner ("outright") contract is a compound bet on a player winning every remaining match. Its fair price is determined by three things: current match prices, the strength of possible future opponents, and the draw structure that determines who can meet whom and when.

Kalshi lists both match-winner markets and tournament-winner markets for ATP and WTA events. Match markets are liquid. Outright markets are thin. The hypothesis is that outright prices are not kept consistent with match prices and the draw, especially after draw shocks such as upsets, retirements, and walkovers.

The project builds a bracket pricing engine, fits player strengths to match prices, computes model-implied outright probabilities, and tests whether gaps between market and model outrights are (a) arbitrageable, (b) predictive of future outright price changes, and (c) tradeable after fees, spreads, and realistic fills.

A null result (markets are consistent) is a valid outcome and must be written up with the same rigor.

---

## 2. Research Questions and Hypotheses

| ID | Hypothesis | Type |
|---|---|---|
| H1 | Kalshi outright prices violate model-free consistency constraints (Section 5.6) by more than fees and spreads at a non-trivial frequency. | Primary |
| H2 | The residual $r_i = P_i^{\text{mkt}} - P_i^{\text{model}}$ predicts future outright price changes in the direction of the model (mean reversion of the residual). | Primary |
| H3 | H2 survives controls for price level, so the effect is not just favorite-longshot bias. | Primary |
| H4 | Outright prices of players indirectly affected by a match (section-mates) under-react to that match's price changes and results, relative to model-implied changes. Players directly in the match react more completely. | Primary |
| H5 | Price discovery runs from match markets to outright markets (match prices lead outright prices), not the reverse. | Secondary |
| H6 | A hedged strategy trading on $r_i$ earns positive expected P&L net of fees and spreads, with non-trivial capacity. | Secondary |

---

## 3. Market Background

### 3.1 Kalshi contract mechanics

Each contract pays \$1 if the event occurs and \$0 otherwise. Price is quoted in dollars from \$0.01 to \$0.99. A "No" bid at price $q$ is equivalent to a "Yes" ask at $1 - q$.

Outright markets list one binary contract per player ("Player X wins Tournament Y"). Match markets list one binary contract per player per match.

### 3.2 Relevant series (verify via `GET /series`)

| Series ticker | Content |
|---|---|
| `KXATP` | ATP tournament winner |
| `KXWTA` | WTA tournament winner |
| `KXATPMATCH` | ATP match winner |
| `KXWTAMATCH` | WTA match winner |
| `KXATPWTA` | Combined men's and women's tournament winners (verify contents) |

Also search for Challenger, ITF, and set-winner series. They are out of scope for the core analysis but may be useful later.

### 3.3 Fees

From the Kalshi fee schedule effective July 7, 2026 (verify current version at kalshi.com/fee-schedule):

$$\text{fee}_{\text{taker}} = \left\lceil M_{\text{taker}} \cdot 0.07 \cdot C \cdot P(1-P) \right\rceil$$

$$\text{fee}_{\text{maker}} = \left\lceil M_{\text{maker}} \cdot 0.0175 \cdot C \cdot P(1-P) \right\rceil$$

$C$ is contract count, $P$ is execution price in dollars, and $M$ is a per-series multiplier. Default $M_{\text{taker}} = 1$ and $M_{\text{maker}} = 0$. Some series override this, and `KXATPMATCH` was listed with a maker multiplier of 1 in the July 2026 schedule. Rounding precision differs by account type.

There is no settlement fee. Holding to settlement pays one fee. Exiting before settlement pays two.

Store all multipliers in config, per series, and never hardcode them.

### 3.4 Settlement rules

Retirements, walkovers, withdrawals before the tournament, and lucky-loser substitutions change outright payoffs. Pull the rules text for every market (the `rules_primary` and `rules_secondary` fields of the market object; verify field names) and store it. Write a short summary of how each case settles in `docs/settlement_rules.md`. Misread rules are a known source of mispricing and must be handled explicitly in the model.

---

## 4. Notation

| Symbol | Meaning |
|---|---|
| $N$ | Draw size, a power of 2 after adding byes ($N = 2^D$) |
| $D$ | Number of rounds |
| $v$ | A node in the bracket tree. Leaves are draw slots. The root is the final. |
| $L(v), R(v)$ | Left and right children of node $v$ |
| $\mathcal{S}(v)$ | Set of slots (players) in the subtree under $v$ |
| $W_v(i)$ | Probability player $i$ wins the sub-bracket under $v$ |
| $p_{ij}$ | Probability $i$ beats $j$ in a single match |
| $\theta_i$ | Latent strength of player $i$ |
| $\sigma(x)$ | Logistic function $1/(1+e^{-x})$ |
| $\ell(p)$ | Logit, $\ln\!\big(p/(1-p)\big)$ |
| $P_i^{\text{model}}$ | Model title probability, $W_{\text{root}}(i)$ |
| $P_i^{\text{mkt}}$ | Market title probability (mid, raw or normalized; see 6.9) |
| $r_i$ | Residual $P_i^{\text{mkt}} - P_i^{\text{model}}$ |
| $h_{ik}$ | Sensitivity of $P_i^{\text{model}}$ to the price of live match $k$ |
| $t$ | Decision time (UTC) |

---

## 5. Model

### 5.1 Bracket representation

Represent each tournament as a complete binary tree of depth $D$. Each leaf is a draw slot holding a player ID or `BYE`.

Rules:

1. A player facing `BYE` wins with probability 1.
2. Qualifier and lucky-loser slots that are not yet filled hold a placeholder with a strength prior equal to the average strength of the remaining qualifying field (config option).
3. Each internal node has a status: `unplayed`, `live`, or `resolved`.

### 5.2 Bracket recursion

For a node $v$ with children $L$ and $R$, and a player $i \in \mathcal{S}(L)$:

$$W_v(i) = W_L(i) \sum_{j \in \mathcal{S}(R)} W_R(j)\, p_{ij}$$

The symmetric formula holds for $i \in \mathcal{S}(R)$. At a leaf, $W_{\text{leaf}}(i) = 1$ for the player in that slot.

Node status overrides:

1. `resolved`: $W_v$ is an indicator on the actual winner.
2. `live` (both players known and a Kalshi match market exists): use the de-vigged Kalshi match mid for $p_{ij}$ instead of the strength model.
3. `unplayed`: use the strength model for $p_{ij}$.

Output for each player:

1. Title probability $P_i^{\text{model}} = W_{\text{root}}(i)$.
2. Probability of reaching each round, read from the node at that level containing $i$.

Complexity is $O(N^2)$ per evaluation, which is fast enough to recompute every minute.

### 5.3 Why the recursion is correct (for the write-up appendix)

Prove these formally in `docs/proofs.md`:

1. Lemma 1. $\sum_{i \in \mathcal{S}(v)} W_v(i) = 1$ for every node. Proof by induction on depth.
2. Lemma 2. Under the model (match outcomes independent given $\theta$), the winner of $\mathcal{S}(L)$ and the winner of $\mathcal{S}(R)$ are independent, because the two subtrees share no matches.
3. Proposition 1. The recursion follows from Lemma 2 and the law of total probability over the identity of the opponent.

### 5.4 Hedge ratios

Let live match $k$ at node $v$ be between players $a$ and $b$, with price $p_k = P(a \text{ wins})$. Every $W$ above $v$ is linear in the distribution at $v$, so $P_i^{\text{model}}$ is affine in $p_k$. The sensitivity is therefore exact:

$$h_{ik} = P_i^{\text{model}}\big|_{a \text{ wins}} - P_i^{\text{model}}\big|_{b \text{ wins}}$$

For $i = a$ this equals $P(\text{title} \mid a \text{ wins now})$.

Uses:

1. Hedging an outright position with match contracts.
2. Computing model-implied outright changes from match price changes (Analysis G).

Prove the affine property in `docs/proofs.md` as Proposition 2.

### 5.5 Strength model

Single-match probability:

$$p_{ij} = \sigma(\theta_i - \theta_j)$$

So $\theta_i - \theta_j = \ell(p_{ij})$. The strength gap is the log-odds of the match.

#### 5.5.1 Identification problem

Only differences in $\theta$ matter. Early in a tournament the priced matches form disjoint pairs, so match prices only identify $\theta_a - \theta_b$ within each pair. Gaps between players in different matches are not identified from match prices alone. A prior is required.

#### 5.5.2 Prior from Elo

Compute surface-specific Elo ratings from historical results (Section 6.5). Convert to the logit scale:

$$\theta_i^{0} = \kappa_f \cdot \frac{\ln 10}{400} \cdot \text{Elo}_i$$

$\kappa_f$ is a format scaling factor. $\kappa_f = 1$ for best-of-3. For best-of-5, estimate $\kappa_5$ by regressing $\ell(\text{pre-match price})$ in best-of-5 matches on the Elo-implied best-of-3 logit, using historical Slam data.

#### 5.5.3 Anchored fit

At each decision time $t$, solve:

$$\hat\theta = \arg\min_{\theta} \sum_{(i,j) \in \mathcal{M}_t} w_{ij}\,\big(\ell_{ij} - (\theta_i - \theta_j)\big)^2 + \lambda \sum_i \big(\theta_i - \theta_i^{0}\big)^2$$

$\mathcal{M}_t$ is the set of matches with a listed Kalshi market at time $t$ (including matches already played in this tournament, using their last pre-match price). $\ell_{ij}$ is the logit of the de-vigged mid. $w_{ij}$ is a liquidity weight, inverse squared spread by default.

This is a ridge-type linear least squares problem with a closed-form solution. Solve with a sparse linear system.

Choose $\lambda$ by validation: fit at time $t$, predict next-round match prices before those markets list, and minimize RMSE on the logit scale (Analysis B).

### 5.6 Model-free constraints

These require no strength model. Violations net of fees and spreads are true arbitrage.

| ID | Constraint | Executable trade if violated |
|---|---|---|
| C1 | $\sum_i P_i^{\text{title}} = 1$ | If $\sum_i \text{ask}_i + \text{fees} < 1$, buy Yes on every remaining player. |
| C2 | Same as C1 | If $\sum_i (1 - \text{bid}_i) + \text{fees} < n - 1$ for $n$ remaining players, buy No on every remaining player. |
| C3 | $P_i^{\text{title}} \le p_i^{\text{now}}$ | If outright bid $>$ match ask $+$ fees, buy match Yes and buy outright No. Payoff is at least \$1 in every state. |
| C4 | Players $a$, $b$ in the same current match: $P_a^{\text{title}} + P_b^{\text{title}} \le 1$ | Buy No on both if the sum of bids exceeds 1 plus fees. |
| C5 | Top-half title probabilities plus bottom-half title probabilities $= 1$ | Same structure as C1 and C2, applied by half. |

> **Planner note (2026-11-29): the buy-Yes-on-every-player test is dropped (user's judgement, little merit).** Affects C1 (buy-Yes), the Yes side of C5, and Analysis C step 1 for those constraints. Text kept; C2 and the buy-No side stay. Code and figures kept.

Notes:

1. C3 locks capital until the outright settles, even though the match settles early. Record lock-up duration and compute return per day of capital.
2. Players already eliminated must have outright prices near zero. Treat any residual price on an eliminated player as a data or settlement-rule issue to investigate, not as arbitrage.

### 5.7 Model variants

| ID | Description | Purpose |
|---|---|---|
| M0 | $\theta = \theta^0$ (Elo only), live matches from market | Naive baseline |
| M1 | Anchored fit (5.5.3) | Main model |
| M2 | M1 with $\theta$ refit after each result, using the winner's next match price when listed | Captures the information content of upsets |
| M3 | M1 with parameter uncertainty: $\theta_i \sim \mathcal{N}(\hat\theta_i, s_i^2)$, title probability averaged over draws | Correct null for longshot tests |
| M4 | Fatigue adjustment: $\theta_i$ reduced by $\phi \cdot$ (minutes played in previous match above median) | Robustness |

#### 5.7.1 Why M3 matters

Title probability is a nonlinear function of $\theta$. Averaging over uncertainty in $\theta$ can raise title probabilities for low-rated players compared with plugging in point estimates. If so, M1 will make longshot outrights look overpriced when the real problem is the model. Every longshot-related claim must be checked against M3.

Estimate $s_i$ from the posterior of the ridge fit plus a term that shrinks with the number of historical matches for player $i$.

Investigate formally for the appendix: prove the direction of the effect for a 4-player bracket, and verify numerically for $N = 128$.

### 5.8 Shock decomposition

When a match resolves, decompose the change in model title probability for every remaining player $j$:

$$\Delta P_j^{\text{total}} = \underbrace{P_j(\text{new state}, \hat\theta_{\text{old}}) - P_j(\text{old state}, \hat\theta_{\text{old}})}_{\Delta P_j^{\text{struct}}} + \underbrace{P_j(\text{new state}, \hat\theta_{\text{new}}) - P_j(\text{new state}, \hat\theta_{\text{old}})}_{\Delta P_j^{\text{info}}}$$

"Old state" uses the pre-match price for that match. $\Delta P^{\text{struct}}$ needs no new parameters. $\Delta P^{\text{info}}$ requires refitting $\theta$ (M2).

### 5.9 Monte Carlo cross-check

Implement an independent simulator that draws match outcomes from $p_{ij}$ and plays out the bracket. With $10^6$ simulations, title probabilities must match the recursion within Monte Carlo error. This is a required test.

---

## 6. Data

### 6.1 Source overview

| Data | Primary source | Backup | Cost |
|---|---|---|---|
| Kalshi outright prices (1-min bid/ask OHLC) | Kalshi API candlesticks | None | Free |
| Kalshi match prices (1-min bid/ask OHLC) | Kalshi API candlesticks | None | Free |
| Kalshi trades | Kalshi API trades | None | Free |
| Kalshi order book depth | Own live collector (start immediately) | Third-party tick archives (requires approval) | Free / paid |
| Draws | Wikipedia via MediaWiki API | ATP/WTA official sites | Free |
| Historical results (for Elo) | Jeff Sackmann `tennis_atp`, `tennis_wta` on GitHub | tennis-data.co.uk | Free |
| Sharp-book reference odds | See 6.3 | | Varies |

### 6.2 Kalshi API

Facts to verify against docs.kalshi.com before coding:

1. Production base URL is `https://external-api.kalshi.com/trade-api/v2`. The host `api.elections.kalshi.com` serves the same API.
2. Market data endpoints (series, events, markets, trades, candlesticks, current order book) are public and need no key.
3. Data is split into a live tier and a historical tier by a moving cutoff. Call `GET /historical/cutoff` at the start of every run. Route each request to `/historical/...` or the live endpoint by comparing the target date to the cutoff.
4. Live endpoints past the cutoff return HTTP 200 with an empty array, not an error. Treat empty responses for dates before the cutoff as a routing bug and raise.
5. Candlestick intervals are 1, 60, or 1440 minutes. Each candle has Yes bid OHLC, Yes ask OHLC, trade price OHLC, volume, and open interest. Candles do not paginate. Chunk `start_ts` and `end_ts` so each request stays under the per-request candle limit.
6. List endpoints (markets, trades) use cursor pagination.
7. Prices are fixed-point dollar strings. Parse to `Decimal` or integer centicents, never float, at ingestion.
8. The order book endpoint returns only the current book. There is no historical depth from Kalshi.
9. HTTP 429 responses may lack `Retry-After` headers. Use exponential backoff.

Ingestion steps:

1. `GET /series` and filter to tennis. Save the full list.
2. For each target series, list all events and markets (live and historical). Save raw JSON.
3. Build the coverage manifest (Phase 1).
4. For each in-scope market, pull 1-minute candles from listing to settlement, and all trades.

### 6.3 Sharp-book reference

Pinnacle closed its public API on July 23, 2025. Its documentation states that academic projects can apply for access by email (api@pinnacle.com). Rayaan should decide whether to apply.

Options, in order of preference:

1. Use Kalshi match markets as the strength input. They are liquid, on the same venue, and require no external data. This is the default design.
2. Pinnacle academic access, if granted.
3. tennis-data.co.uk historical closing odds (free). Its sister site football-data.co.uk warns that Pinnacle odds after July 23, 2025 became stale. Check whether the same warning applies to the tennis data before using post-July-2025 rows.
4. Betfair Exchange historical data. Verify current plans and pricing.
5. Paid odds APIs. Only with explicit approval.

Sharp-book data is used only for robustness (Analysis K), not for the core tests.

### 6.4 Draws and results

1. For each in-scope tournament, parse the draw from its Wikipedia page using the MediaWiki API. Extract slot order, seeds, entry type (Q, LL, WC, PR), and byes.
2. Store the draw as JSON in `data/processed/draws/{tourney_id}.json`.
3. Validate each draw: correct size, no duplicate players, first-round pairs consistent with Kalshi first-round match markets.
4. Pull match results with timestamps. Kalshi match settlement time is the primary result timestamp. Sackmann data provides scores and match duration (`minutes`).
5. Check whether Sackmann's repos are current for 2026. If not, fall back to Wikipedia results plus Kalshi settlement.
6. Flag retirements and walkovers explicitly.

### 6.5 Elo ratings

1. Compute Elo from Sackmann historical results, ATP and WTA separately.
2. Use a decaying K-factor, $K = 250/(n_i + 5)^{0.4}$ where $n_i$ is player $i$'s career match count (the FiveThirtyEight tennis convention).
3. Maintain overall and surface-specific ratings. Blend as $\text{Elo}^{\text{blend}} = \alpha\,\text{Elo}^{\text{overall}} + (1-\alpha)\,\text{Elo}^{\text{surface}}$, with $\alpha$ in config (default 0.5).
4. Ratings used on date $d$ must only use matches completed before $d$. Test this.
5. Validate Elo on held-out historical matches with Brier score and log loss before using it as a prior.

### 6.6 Entity resolution

Kalshi identifies players by name strings in market titles. Sackmann and Wikipedia use their own names and IDs.

1. Use Sackmann player IDs as the canonical key.
2. Match Kalshi names by normalized string (lowercase, strip accents, handle "Last, First"), then `rapidfuzz` with a high threshold.
3. Keep `data/manual/player_overrides.csv` for hard cases.
4. Fail loudly on any unmatched player in an in-scope tournament. The analysis set must have zero unmatched players.

### 6.7 Storage

1. `data/raw/`: immutable raw responses, partitioned by source and date.
2. `data/processed/`: Parquet tables.
3. `data/warehouse.duckdb`: DuckDB views over the Parquet files.

### 6.8 Schema

| Table | Key columns |
|---|---|
| `tournaments` | `tourney_id`, `name`, `tour`, `level`, `surface`, `start_date`, `draw_size`, `best_of`, `kalshi_outright_event_ticker` |
| `draw_slots` | `tourney_id`, `slot`, `player_id`, `seed`, `entry_type` |
| `matches` | `match_id`, `tourney_id`, `round`, `node_id`, `player_a`, `player_b`, `winner`, `score`, `minutes`, `retired`, `walkover`, `start_ts`, `end_ts` |
| `players` | `player_id`, `name`, `tour`, `kalshi_name_variants` |
| `kalshi_markets` | `ticker`, `event_ticker`, `series_ticker`, `market_type`, `tourney_id`, `match_id`, `player_id`, `open_ts`, `close_ts`, `settle_value`, `rules_primary`, `rules_secondary` |
| `kalshi_candles` | `ticker`, `end_ts`, `yes_bid_o/h/l/c`, `yes_ask_o/h/l/c`, `price_o/h/l/c`, `volume`, `open_interest` |
| `kalshi_trades` | `trade_id`, `ticker`, `ts`, `price`, `count`, `taker_side` |
| `kalshi_book_snapshots` | `ticker`, `ts`, `side`, `price`, `size` (collector only) |
| `ref_odds` | `source`, `match_id`, `ts`, `odds_a`, `odds_b`, `p_a_devig` |
| `elo` | `player_id`, `date`, `surface`, `rating`, `n_matches` |
| `model_snapshots` | `tourney_id`, `ts`, `model_version`, `player_id`, `theta`, `theta_sd`, `p_title_model`, `p_title_mkt_mid`, `p_title_mkt_bid`, `p_title_mkt_ask`, `residual` |
| `hedges` | `tourney_id`, `ts`, `player_id`, `match_ticker`, `h` |
| `events` | `event_id`, `tourney_id`, `ts`, `type`, `match_id`, `pre_match_price_winner` |

### 6.9 Price conventions

1. Mid $= (\text{bid} + \text{ask})/2$ from the last candle with end time $\le t$.
2. Match de-vig: normalize the two players' Yes mids to sum to 1. Store the raw overround.
3. Outright: store raw mids, and normalized mids ($\text{mid}_i / \sum_j \text{mid}_j$ over remaining players). Use raw bid/ask for anything executable. Report results for both mid conventions.
4. Mark a quote as stale if no candle shows any bid or ask change in the last `stale_minutes` (config). Exclude stale quotes from signal generation but keep them in descriptives.
5. Exclude quotes with spread above `max_spread` (config) from signal generation.

### 6.10 Live collector

Kalshi provides no historical depth, so start a collector in Phase 1 and leave it running.

1. During tournaments, poll the order book for every open in-scope outright and match market every `collector_interval_s` seconds (config, default 30).
2. Respect the read rate budget. Reduce frequency for markets with no recent trades.
3. Write raw snapshots to `data/raw/kalshi_book/`.
4. Log gaps and restarts.
5. Provide a run script for a small cloud VM or a local machine. Do not set up paid infrastructure without approval.

### 6.11 Data quality checks

1. Every outright event: sum of normalized mids is 1, sum of raw mids is within a plausible overround range. Log outliers.
2. Every match market pair: overround within a plausible range.
3. Every match in the draw has a Kalshi market, or is logged as missing.
4. Every eliminated player's outright price is near zero within `elim_check_minutes` of elimination.
5. Candle timestamps are monotonic with no duplicates.
6. Write a per-tournament quality report to `reports/quality/{tourney_id}.md`.

---

## 7. Repository Structure

```
tennis-draw-mispricing/
  CLAUDE.md
  PROJECT_SPEC.md
  PREREGISTRATION.md
  RESEARCH_LOG.md
  README.md
  config/
    default.yaml
  data/
    raw/
    processed/
    manual/
    synthetic/
  docs/
    proofs.md
    settlement_rules.md
    data_dictionary.md
  src/tdm/
    config.py
    io/
      kalshi_client.py
      kalshi_ingest.py
      collector.py
      wikipedia_draws.py
      sackmann.py
      ref_odds.py
    entities/
      players.py
    ratings/
      elo.py
    model/
      bracket.py
      recursion.py
      montecarlo.py
      strength_fit.py
      hedges.py
      uncertainty.py
      shocks.py
    prices/
      conventions.py
      asof.py
      fees.py
    analysis/
      a_coverage.py
      b_validation.py
      c_model_free.py
      d_residuals.py
      e_predictability.py
      f_longshot.py
      g_comovement.py
      h_event_study.py
      i_lead_lag.py
      j_backtest.py
      k_robustness.py
    stats/
      clustering.py
      bootstrap.py
      multiple_testing.py
      power.py
    report/
      figures.py
      tables.py
  tests/
  notebooks/
  reports/
    quality/
    figures/
    tables/
  scripts/
    run_ingest.sh
    run_collector.sh
    run_all_analyses.sh
```

---

## 8. Analyses

Each analysis writes figures to `reports/figures/`, tables to `reports/tables/`, and a short markdown summary to `reports/{analysis_id}.md`.

### A. Coverage and liquidity

Question: is there enough data to run the study?

1. Count tournaments with both outright and match markets, by tour, level, and year.
2. For outright markets: spread distribution, top-of-book size (collector data only), volume, number of minutes with a valid quote.
3. Compare with match markets on the same measures.

A third-party tick archive reported a turnover-weighted spread of about 3.7 cents and roughly \$360 of top-of-book depth per side for Kalshi combined tournament-winner contracts in August and September 2026. Treat that as a prior to confirm.

### B. Model validation

Question: does the model price matches it has not seen?

1. At time $t$, fit M0 and M1 using only data before $t$.
2. Predict prices of next-round matches before those markets list.
3. Compare with the Kalshi price when the market lists. Metric: RMSE and mean absolute error on the logit scale.
4. Also score predictions against outcomes: Brier score, log loss, calibration plot.
5. Run the Monte Carlo cross-check (5.9).
6. Tune $\lambda$, $\alpha$, $\kappa_5$ here, using only a training period. Freeze them before Analyses D through J.

### C. Model-free arbitrage scan (H1)

1. At every minute, evaluate constraints C1 to C5 using executable bid and ask and the fee formula.
2. Record each violation: size in cents, duration, executable size (collector data only), capital lock-up.
3. Report frequency per tournament and total theoretical profit at a fixed size.

### D. Residual levels

1. Compute $r_i(t)$ for M0, M1, M3 on the minute grid.
2. Plot residual distributions by price bucket, round, tour, and days to tournament end.
3. Plot residual time series for a few illustrative tournaments.

### E. Residual predictability (H2)

Regression on a snapshot grid (default every 30 minutes, to reduce overlap):

$$P_i^{\text{mkt}}(t+h) - P_i^{\text{mkt}}(t) = \alpha + \beta\, r_i(t) + \gamma^\top x_i(t) + \varepsilon$$

1. Horizons $h \in \{5\text{m}, 30\text{m}, 2\text{h}, 1\text{d}\}$ and "until next match start".
2. Controls $x_i(t)$: price-level bucket dummies, round, tour, time to next match.
3. H2 predicts $\beta < 0$ (the residual shrinks).
4. To isolate draw mispricing from match mispricing, repeat with the hedged outcome: the change in a portfolio of one outright minus $h_{ik}$ units of each live match contract.
5. Standard errors clustered by tournament. Use wild cluster bootstrap if there are fewer than 30 tournaments.

### F. Longshot control (H3)

1. Re-run E with flexible price-level controls (decile dummies) and with residuals from M3.
2. H3 holds if $\beta$ remains significantly negative under both.
3. Separately, estimate a pure favorite-longshot curve on outright settlements as a descriptive benchmark.

### G. In-play co-movement (H4)

On 1-minute data during live matches:

$$\Delta P_j^{\text{mkt}}(t) = \sum_{\ell=0}^{L} \beta_\ell \sum_k h_{jk}(t-\ell)\,\Delta p_k(t-\ell) + \varepsilon_j(t)$$

1. Run separately for three groups: players in match $k$ (direct), players in the same section who could meet the winner (indirect), and players in the other half (distant).
2. Full, immediate adjustment means $\beta_0 = 1$ and $\beta_\ell = 0$ for $\ell > 0$.
3. H4 predicts $\sum_\ell \beta_\ell$ is closer to 1 for direct than for indirect, and $\beta_0 < 1$ for indirect.
4. Report the cumulative adjustment curve $\sum_{\ell=0}^{m} \beta_\ell$ against $m$.

### H. Event studies (H4)

Event types:

1. Upset: winner's pre-match price below `upset_threshold` (config, default 0.35).
2. Top-seed loss: a top-8 seed loses, regardless of price.
3. Retirement or walkover.

For each event and each remaining player $j$:

1. Compute $\Delta P_j^{\text{struct}}$ and $\Delta P_j^{\text{info}}$ (5.8).
2. Measure actual $\Delta P_j^{\text{mkt}}$ from pre-match to $t_0 + h$ for $h \in \{0, 5\text{m}, 30\text{m}, 2\text{h}, 1\text{d}\}$, where $t_0$ is result time.
3. Pooled regression of actual change on implied change, by horizon and by group (direct, indirect, distant). Report the adjustment ratio and its half-life.
4. Placebo test: replace the true draw with random draws that keep the same players, recompute implied changes, and confirm the true draw explains market moves better than placebo draws. Report the distribution of placebo $R^2$ against the true $R^2$.

#### H.1 Price move on elimination, model-free yardstick (added 2026-11-29, user-directed)

Extension of H (event study of price adjustment after a match result) and of G (in-play co-movement).

1. Yardstick: after player W beats L, W's fair title price = W's title price / W's match price, both at a reference time before the result. Match price = average of W's match midpoint and 1 minus L's.
2. Event time = match-market close. Reference = 3 h before close, or the scheduled start once that is decided (D20 = Kalshi milestone start).
3. Data: 1-minute outright and match candles, draws, eligibility-table elimination rule (clean settlements only; middle-value settlements excluded).
4. Eligibility: winner's title quote two-sided at the reference and at 5 min before and after the close. Current practice: two-sided, any age, with the fresh (under 5 min old) count alongside; which is the main rule is pending the user's answer on quote rule (D28 in DECISIONS.md).
   - Selection: the implied value is defined for 1,559 of 2,397 winner rows; 94% of the missing rows are early rounds, so results cover later rounds. Players going one-sided before +60 min drop out; report the dropout share.
5. Pre-registered metrics:
   - (1) gap = title midpoint minus implied value at +5, +60, +120 min;
   - (2) adjustment ratio = slope of actual on implied move, by round and fresh vs stale;
   - (3) reversal = share of jumps of $0.02 or more retracing half or more;
   - (4) group moves for next-round opponent, same quarter, same half, other half.
6. Inference: events as clusters, wild cluster bootstrap. Two tests, Holm-corrected: the winner's gap at +60 min (labelled exploratory, pending the user's answer on D27: the idea came from looking at 27 of the 31 events) and the next-round opponent test in 10. Summaries use means (event-clustered errors) and the share of changes of at least $0.01; medians are uninformative because prices move in $0.005 steps and 35-65% of changes are zero.
7. Risks: close is only a proxy for match end; stale and one-sided quotes (59% of winner quotes one-sided); ratio biased toward zero by noisy prices; news from other matches in the window; gap (about 1 cent) is inside the bid-ask gap and fees.
8. Log every variant tried. Variants so far: 5-min reference (uninformative), both-player match price, 3-hour reference (main), fresh-only.
9. Exploratory result (descriptive, not the test; first run on 27 events, 695 usable wins, 3-hour reference; current data 31 events, 804 wins, figures being refreshed):
   - Median gap -0.7 cents at +5 min (event-bootstrap -1.0 to -0.5), unchanged through +120 min; 26 of 27 event medians negative.
   - Adjustment ratio 0.74 (0.62 to 0.87); 0.87 with fresh quotes only, 0.43 with stale. By round at +60 min: early rounds 0.14, round of 16 0.63, quarterfinal 0.82, semifinal 0.90.
   - Of 306 jumps of at least $0.02: median retracement 0; 4% retrace half or more by +30 min, 10% by +120.
   - 95% of the move to +5 min had already happened 5 min before close (jumps occur during the match).
   - Bid-ask gap after close median $0.02. Title volume within +-60 min median about 2,100 contracts. (Other players: see 10; the earlier "$0.00" figure was a single pooled median and is superseded.)
   - Researcher's reading: no over-reaction or snap-back shown; winners end about 0.6-0.7 cents below price-implied value, concentrated in stale quotes and early rounds.
   - Current data (31 events, 804 wins): winner gap at +60 -$0.0106 (798, exploratory); by title price under 0.02 -$0.0004, 0.15 or more -$0.0183; winner buyer edge at the ask -$0.0043, net of fee -$0.0178. Opponent: price +$0.0091 from -180 to -5 min, -$0.0002 from -5 to +5, +$0.0031 from +5 to +60 (no jump at the close). Signed move at +60 +$0.0164 (139 closes, time-matched placebo; uniform +$0.0116, 147); a positive signed move is also what an efficient market gives, so it shows prices react, not a misprice. Buyer edge versus implied value at the ask -$0.0146, net -$0.0415, assuming the winner is known at the reference (optimistic bound). Winner gap by match price tracks 1/match price (noisy-denominator artefact risk, unresolved). The 27/695 figures are superseded; details in STATUS.md.
10. Other players (observation, D22, D25, D26 = A; no expected-move sizing):
   - Groups from the draw: next-round opponent, same quarter, same half, other half, whole remaining field; winner = positive control.
   - Grid: every minute -30..+30 around match-market close, then every 5 min to +120. Last candle carried forward; quote age recorded. Every metric for all two-sided quotes and for two-sided quotes under 5 min old.
   - Per player and event: title-price change from the reference; largest rise and fall within +-120 min and their minute; whether the quote changed each minute.
   - Placebo: fake close times in the same event, at least 60 min from any real close, same players, drawn to match the real close-hour distribution (real closes are 72% in 12-24 UTC, earlier placebos only 42%); shown as a band on every figure. Whether this time-matched placebo is the main comparison or a logged variant for the opponent test is pending the user's answer (D29).
   - Figures: median path with middle-half band per group; share of quotes updated per minute by group; one event with all remaining players around one close (style of `data_visualization/market_description/price_paths_example.png`).
   - Second formal test: next-round opponent's move to +60 min times +1 if the winner's pre-match price is below 0.5 (upset, opponent should rise), else -1, versus the same statistic at placebo times. One-sided, event bootstrap, Holm correction together with the winner's +60 gap test. Offset (+60), quote rule (two-sided, under 5 min old) and the 0.5 cut-off are fixed before running; variants logged.

### I. Lead-lag (H5)

1. On 1-minute data, regress outright residual changes on lagged match price changes, and match price changes on lagged outright residual changes.
2. Report which direction has predictive power, by lag.

#### I.1 Do match prices move outright prices with a delay, and is it tradable? (added 2026-11-29, user-requested)

Uses the I regression with the G cumulative-response curve; clusters by event.
1. Data: 1-minute candles, both players of live matches (match open to close), outright and match markets, same quote rules as H.1 (two-sided; fresh = under 5 min old). Outright trade records exist (1.15M trades, 1,408 tickers). Result so far (fresh two-sided): cumulative response at lag 10 is 0.142 (CI 0.123-0.161), placebo 0.016; lags 1-10 are 66% of it; lead check failed (-0.009). Changes-only variant: delayed part 0.224 [0.193, 0.254]; trades-only 0.101 [0.056, 0.147]. Simulation shows changes-only removes the stale-quote artefact but overstates a true delay about 2x. Qualified verdict: a delayed part exists beyond stale quotes, size uncertain (about 0.07-0.17 per $1 of match move); see D31. Moves of $0.43 or more in one minute: 16 in all live windows, 14 of them quote artefacts. Trading check: enter at the first ask after the signal minute; threshold/hold grid fixed before running.
2. Regression: outright title change on match-price changes at lags 0-10 min; report the cumulative response by lag with event-clustered intervals.
3. Trading check: after a match-price move at or above a threshold, buy the outright at the ask, sell at the bid h minutes later; quotes two-sided and under 5 min old; subtract the Kalshi fee (verified by the user, D9: taker ceil(0.07*C*P*(1-P)), maker ceil(0.0175*C*P*(1-P)), to the cent). Order size and taker vs maker pending the user's answer (D30). Threshold and h chosen on earlier events, tested on later events (time split fixed before running).
4. Quote age: requiring outright quotes under 5 min old keeps only minutes when the outright has just updated, so the lag test is also run on all quote ages, reporting how one-sided books are handled. Whether an old outright ask was fillable needs outright trade records (coder to check whether downloaded; otherwise state candles only).
5. Risks: stale outright quotes (6% of open minutes see a new candle), one-sided books (72%), no depth so fills are unproven, fees large against $0.01-0.02 gaps, few clusters, threshold/h search is multiple testing (log all tried).

### J. Strategy backtest (H6)

See Section 9.

### K. Robustness

1. ATP vs WTA. Slams vs other events. Surface. Round.
2. Fatigue model M4.
3. Raw vs normalized outright mids.
4. Sharp-book strengths instead of Kalshi match prices, where available.
5. Alternative $\lambda$, $\alpha$, $\kappa_5$ within a range.
6. Excluding the first and last hour of each match day.
7. Results using only the period after the parameter freeze (true out-of-sample).

---

## 9. Backtest and Execution Model

### 9.1 Signal

At each decision time, for each player with a valid, non-stale outright quote:

1. Buy outright Yes if $P_i^{\text{model}} - \text{ask}_i > \tau + \text{fee}(\text{ask}_i)$.
2. Buy outright No if $\text{bid}_i - P_i^{\text{model}} > \tau + \text{fee}(1 - \text{bid}_i)$.

$\tau$ is a threshold set on the training period only.

### 9.2 Hedge

1. Hold $-h_{ik}$ units of each live match contract $k$ per unit of outright exposure.
2. Rebalance when the hedge drifts by more than `hedge_rebalance_threshold`.
3. Include hedge fees and spreads in P&L.
4. Run both hedged and unhedged versions.

### 9.3 Exit

1. Residual falls below $\tau_{\text{exit}}$.
2. Next match of player $i$ starts (config option).
3. Settlement.

### 9.4 Fill models

1. Taker: fill at the touch. With collector data, cap size at displayed depth. Without depth data, assume a fixed size (`default_fill_size`, config) and report sensitivity.
2. Maker: assume a resting order fills only if a later trade prints at or through the order price. This is conservative on queue position.
3. Latency: add a configurable delay between signal and order.

### 9.5 Accounting

1. Mark to market at mid every minute.
2. Report: total P&L, P&L per tournament, hit rate, average edge per contract, turnover, fees paid, max drawdown, P&L by event type, and Sharpe computed on per-tournament returns.
3. Capacity curve: P&L as a function of position size, using depth data.
4. Capital lock-up and return per day of capital.

---

## 10. Statistical Design

### 10.1 Unit of observation and clustering

Observations are player-tournament-time snapshots. They are strongly correlated within a tournament. The effective sample size is close to the number of tournaments. Cluster every standard error by tournament.

### 10.2 Few clusters

If there are fewer than 30 tournaments, use wild cluster bootstrap (Rademacher weights) for p-values.

### 10.3 Multiple testing

1. Primary tests (H1 to H4) are fixed in `PREREGISTRATION.md` before running.
2. Exploratory tests are corrected with Benjamini-Hochberg at $q = 0.10$ and labeled exploratory.
3. Keep a count of every specification tried, in `RESEARCH_LOG.md`.

### 10.4 Power

Before running the primary tests:

1. Simulate synthetic tournaments with the real draw sizes and spreads.
2. Inject a known under-reaction (for example, indirect adjustment ratio of 0.7) plus noise.
3. Estimate the probability of detecting it given the actual number of tournaments.
4. Report the minimum detectable effect. If it is larger than any plausible effect, say so and treat the study as descriptive.

---

## 11. Testing Plan

### 11.1 Bracket engine

1. 2-player bracket returns $(p_{ab}, 1 - p_{ab})$.
2. 4-player bracket matches the closed form $P(A) = p_{AB}\,[\,p_{CD}\,p_{AC} + p_{DC}\,p_{AD}\,]$.
3. Title probabilities sum to 1 for random brackets (property test with `hypothesis`).
4. Reach-round probabilities are non-increasing across rounds for every player.
5. Byes handled correctly.
6. Resolved nodes produce zero probability for eliminated players.
7. Recursion matches Monte Carlo within 4 standard errors.

### 11.2 Strength model

1. Adding a constant to all $\theta$ leaves every $p_{ij}$ unchanged.
2. With $\lambda \to \infty$, the fit returns the prior.
3. With $\lambda = 0$ and a connected comparison graph, the fit reproduces input logits exactly.

### 11.3 Hedges

1. Finite-difference sensitivity equals the exact $h_{ik}$.
2. For player $a$ in match $k$, $h_{ak} = P(\text{title} \mid a \text{ wins})$.

### 11.4 Data and leakage

1. As-of join never returns a row with timestamp after the decision time (property test).
2. Elo for date $d$ is unchanged when matches after $d$ are deleted.
3. Strength fit at time $t$ is unchanged when data after $t$ is deleted.
4. De-vigged match probabilities sum to 1.
5. Fee function matches worked examples from the fee schedule.

### 11.5 End-to-end

1. Synthetic tournament with a known injected mispricing: the pipeline detects it in Analyses C, E, and H.
2. Synthetic tournament with no mispricing: Analyses C, E, and H find nothing beyond the expected false-positive rate.

---

## 12. Phases

| Phase | Work | Deliverable | Acceptance criteria |
|---|---|---|---|
| P0 | Repo, environment, config, CI, test scaffold | Working repo | `pytest` runs, lint passes |
| P1 | Kalshi API client, series discovery, coverage manifest. Start live collector. | `reports/coverage_manifest.md`, running collector | Manifest lists every tennis outright event with candle coverage. Go/no-go decision recorded. |
| P2 | Historical ingestion of outright and match candles and trades | Parquet tables | Quality checks pass for all in-scope tournaments |
| P3 | Draw parsing, results, entity resolution, Elo | Draw JSONs, `players`, `elo` | Zero unmatched players. Elo Brier score beats a seed-only baseline. |
| P4 | Bracket engine, Monte Carlo, hedges | `model/` modules | All tests in 11.1 and 11.3 pass |
| P5 | Strength fit, validation, parameter freeze | Analysis B report, frozen params in config | M1 beats M0 on next-round price prediction |
| P6 | Analyses A, C, D | Reports | Reproducible from one command |
| P7 | Write and commit `PREREGISTRATION.md`. Power simulation. | Committed file, power report | Committed before P8 |
| P8 | Analyses E, F, G, H, I | Reports | Reproducible from one command |
| P9 | Backtest (J) | Report | Includes fee, fill, and latency sensitivity |
| P10 | Robustness (K) | Report | All listed checks run |
| P11 | Figures and tables for write-up | `reports/figures/`, `reports/tables/` | Every item in Section 14 exists |

---

## 13. Kill Criteria

1. After P1: fewer than `min_tournaments` (config, default 10) tournaments with usable outright and match candles. Action: stop historical work, keep the collector running, revisit after more tournaments.
2. After P5: M1 does not beat M0 out of sample. Action: fix the strength model before any further analysis.
3. After P8: no model-free violations net of costs, $\beta$ in Analysis E not distinguishable from zero with a tight confidence interval, and adjustment ratios near 1. Action: write up as an efficiency result. Skip trading.
4. After P9: expected net P&L is not positive, or capacity is below `min_capacity_usd`. Action: no live trading. Report the result.

---

## 14. Figures and Tables for the Write-Up

### Figures

1. Example bracket with model title probabilities overlaid.
2. Outright spreads and depth vs match spreads and depth.
3. Model-predicted vs actual next-round match prices (Analysis B).
4. Calibration plot of model match predictions.
5. Residual distribution by price bucket for M1 and M3.
6. Residual time series for two illustrative tournaments, with match results marked.
7. Analysis E coefficient $\beta$ by horizon, with confidence intervals.
8. Cumulative adjustment curves for direct, indirect, and distant groups (Analysis G).
9. Event study: actual vs implied change by horizon (Analysis H).
10. Placebo $R^2$ distribution with the true $R^2$ marked.
11. Backtest cumulative P&L, hedged and unhedged.
12. Capacity curve.

### Tables

1. Data coverage by tour, level, year.
2. Model-free violation counts and sizes.
3. Model validation metrics (M0 to M3).
4. Analysis E regressions (main and hedged).
5. Analysis F regressions with longshot controls.
6. Analysis G and H adjustment ratios.
7. Backtest summary statistics.
8. Robustness summary.

---

## 15. Write-Up Skeleton

1. Abstract.
2. Introduction: the question, why tournament structure creates testable restrictions, summary of findings.
3. Related literature: prediction market efficiency, favorite-longshot bias, tennis match modeling, tournament simulation.
4. Market and data: Kalshi contracts, fees, settlement rules, data construction, coverage.
5. Model: bracket recursion, strength model, identification, hedge ratios, shock decomposition. Proofs in the appendix.
6. Empirical design: model-free tests, residual predictability, co-movement, event studies, pre-registration.
7. Results: one subsection per hypothesis.
8. Trading strategy: rules, execution assumptions, results, capacity.
9. Robustness.
10. Limitations.
11. Conclusion.
12. Appendix A: proofs (Lemmas 1 and 2, Propositions 1 and 2, M3 uncertainty result).
13. Appendix B: data dictionary and quality reports.
14. Appendix C: pre-registration and full list of specifications tried.

---

## 16. Risks and Limitations

1. Small sample. Few tournaments may make every test underpowered. Mitigate with pooling and the power simulation.
2. Model risk. Independence of matches and fixed $\theta$ within a tournament are approximations. M3 and M4 address part of this.
3. Thin outright markets. Real edges may have tiny capacity.
4. No historical depth. Fill assumptions before the collector starts are unverifiable.
5. Settlement rule edge cases. Retirements, withdrawals, and lucky losers can invalidate naive comparisons.
6. Timestamp alignment. Candle end times, trade times, and result times come from different clocks. Use Kalshi settlement time as the result clock and test sensitivity to a few minutes of offset.
7. Regime change. Kalshi's fee schedule, liquidity, and participants change over time. Split results by period.
8. Legal and access. Kalshi availability and terms can change. Check before any live trading.

---

## 17. Configuration Example

```yaml
seed: 42

scope:
  tours: [ATP, WTA]
  levels: [grand_slam, masters_1000, wta_1000, atp_500, wta_500]
  start_date: "2025-01-01"
  end_date: null

kalshi:
  base_url: "https://external-api.kalshi.com/trade-api/v2"
  outright_series: [KXATP, KXWTA]
  match_series: [KXATPMATCH, KXWTAMATCH]
  candle_interval_min: 1
  max_retries: 8
  backoff_base_s: 1.0

collector:
  interval_s: 30
  idle_interval_s: 300

fees:
  taker_coef: 0.07
  maker_coef: 0.0175
  multipliers:
    default: {taker: 1.0, maker: 0.0}
    KXATPMATCH: {taker: 1.0, maker: 1.0}
  # verify every in-scope series against the current schedule

prices:
  stale_minutes: 30
  max_spread: 0.10
  outright_mid_convention: [raw, normalized]

elo:
  k_numerator: 250
  k_offset: 5
  k_exponent: 0.4
  surface_blend_alpha: 0.5

strength_fit:
  lambda: null        # set in P5, then frozen
  kappa_bo5: null     # estimated in P5, then frozen
  weight: inverse_spread_sq

uncertainty:
  n_draws: 2000

events:
  upset_threshold: 0.35
  top_seed_cutoff: 8
  horizons: ["0m", "5m", "30m", "2h", "1d"]

analysis_e:
  snapshot_every: "30m"
  horizons: ["5m", "30m", "2h", "1d", "next_match"]

analysis_g:
  max_lag_min: 30

backtest:
  tau: null           # set on training period
  tau_exit: null
  default_fill_size: 10
  latency_s: 5
  hedge_rebalance_threshold: 0.05

stats:
  cluster: tournament
  min_clusters_for_analytic_se: 30
  bh_q: 0.10

kill:
  min_tournaments: 10
  min_capacity_usd: 500
```

---

## 18. Literature (verify every citation before use)

1. Wolfers and Zitzewitz (2004), "Prediction Markets," Journal of Economic Perspectives.
2. Manski (2006), "Interpreting the Predictions of Prediction Markets," Economics Letters.
3. Snowberg and Wolfers (2010), "Explaining the Favorite-Long Shot Bias: Is it Risk-Love or Misperceptions?" Journal of Political Economy.
4. Forrest and McHale (2007), on favorite-longshot bias in tennis betting, European Journal of Finance.
5. Klaassen and Magnus (2001), "Are Points in Tennis Independent and Identically Distributed?" Journal of the American Statistical Association.
6. Klaassen and Magnus (2003), "Forecasting the Winner of a Tennis Match," European Journal of Operational Research.
7. Newton and Keller (2005), "Probability of Winning at Tennis I. Theory and Data," Studies in Applied Mathematics.
8. Barnett and Clarke (2005), "Combining Player Statistics to Predict Outcomes of Tennis Matches," IMA Journal of Management Mathematics.
9. Clarke and Dyte (2000), "Using Official Ratings to Simulate Major Tennis Tournaments," International Transactions in Operational Research.
10. Kovalchik (2016), "Searching for the GOAT of Tennis Win Prediction," Journal of Quantitative Analysis in Sports.

Search for recent work on Kalshi and Polymarket efficiency and on cross-market consistency in prediction markets.

### API and data references (checked November 2026)

1. Kalshi API docs: https://docs.kalshi.com
2. Kalshi fee schedule: https://kalshi.com/fee-schedule
3. Pinnacle API documentation (access status): https://github.com/pinnacleapi/pinnacleapi-documentation
4. Jeff Sackmann tennis data: https://github.com/JeffSackmann
5. tennis-data.co.uk

---

## 19. Open Decisions for Rayaan

1. Scope: ATP only, WTA only, or both.
2. Scope: Slams only, or Slams plus 1000-level events.
3. Whether to apply for Pinnacle academic API access.
4. Budget, if any, for paid tick or depth archives.
5. Where to host the live collector.
6. Whether live trading is ever in scope, and at what size.
