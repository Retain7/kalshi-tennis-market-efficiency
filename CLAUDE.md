# Kalshi ATP Calibration and Price Swing Study

## Goal
Test whether Kalshi ATP match-winner prices are calibrated after big in-match moments (breaks, break backs, sets won), and measure how much prices swing during matches. Strategy design and market making come later, only after I review these results.

## Core idea
If prices are calibrated, the expected future price equals the current price, so no buy-low strategy can profit on average before fees. An edge only exists if prices systematically overreact or underreact after big moments. Phase 1 tests this directly.

## Working rules
- Work one phase at a time. At the end of each phase, write the phase write-up (see Documentation) and wait for my approval before continuing.
- Use free data sources only. Never add a paid source, paid API tier, or paid tool.
- Verify every external detail (API endpoints, rate limits, fee formula, settlement rules for retirements and walkovers) against current official docs before coding. Do not rely on memory.
- Save raw downloads in `data/raw/` and never edit them. Never redownload something already saved.
- Use stable, fully specified sorts everywhere (`kind="mergesort"`, or sort on a unique key set) so row order is always the same.
- No look-ahead. Anything computed at time t uses only information available at time t. Model inputs for a match come only from matches played before it.
- Split any train and test data by date, never randomly.
- One match can produce several events but has only one result, so compute confidence intervals by resampling whole matches (a bootstrap clustered by match), not single events.
- Write pytest tests for the Markov model, the fee formula, and event detection.
- Do not build anything from "Later phases" until I ask.

## Documentation
An agent writes most of this code, so documentation must let me understand and check every step without reading the code.
- Every function gets a docstring that says, in plain English, what it does, its inputs, its outputs, and any assumptions.
- Comments explain why something is done, not what the code does.
- `docs/decisions.md` logs every choice (thresholds, exclusions, lags, data fixes) with the date, the choice, the reason, and alternatives considered.
- `docs/data.md` describes every table, what each column means, and where it came from.
- After each phase, write `docs/phaseN.md` in plain language covering what was done, why, the results, the limitations, and open questions for me.
- `README.md` explains setup and how to reproduce every result from scratch.

## Repo structure
```
data/raw/          raw downloads, never edited
data/clean/        cleaned and matched tables
src/               all project code ("src" = source)
  kalshi.py        pull and save Kalshi market and price data
  matches.py       load TennisMyLife (TML) data, match players to Kalshi markets, compute Elo
  markov.py        win-probability model
  events.py        find big moments from price jumps
  analysis.py      calibration and swing measurements, fee formula
notebooks/         one notebook per phase presenting results with charts and explanation
figures/
docs/
tests/
README.md
```

## Data

### Kalshi (free API)
- Find the ATP match-winner series through the API. Record ticker, both players, open and close times, and result.
- Pull price history (yes bid, yes ask, last price, volume) at the finest free resolution available.
- Document how retirements and walkovers settle. Flag those matches and exclude them from the main analysis.

### Match data (free)
- Use TennisMyLife (`stats.tennismylife.org/data/`, free CSVs, Sackmann-style columns) for results, set scores, match length, serve stats, surface, round, and rankings. (The original `JeffSackmann/tennis_atp` repo is no longer available; see `docs/decisions.md` D3b.)
- Match Kalshi markets to TML matches by normalized player names and date. Keep a name-matching table and report how many markets could not be matched.
- Compute surface-specific Elo from TML history (2021 onward), using only matches before each date.

## Phase 0. Data audit
Report the number of ATP markets, date range, match rate to TML data, number of retirements, price data resolution, and typical volume and spread per match. Write `docs/phase0.md` and stop.

## Markov model
Layered model built from two inputs, p_A and p_B, each player's probability of winning a point on their own serve. Points are assumed independent.
- Game layer computes the probability the server wins a game from any point score.
- Set layer computes the probability of winning a set from any game score, including tiebreaks.
- Match layer computes the probability of winning the match from any set score.
- Match format is configurable (best-of-3 or best-of-5, final-set rules per tournament, verified per event).
- Estimate p_A and p_B two ways and compare.
  1. From each player's historical serve stats on that surface, pulled toward the tour average when a player has few matches.
  2. Chosen so the model's pre-match win probability equals the pre-match Kalshi price.
- Tests include equal serve inputs giving 0.5, and the game layer matching the known closed-form game formula.

## Phase 1. Calibration after big moments

### Event detection (prices only, no score timestamps)
- Find candidate events as price jumps above a threshold within a short window.
- Check against the final scoreline. The number of detected set-end events must equal sets played, and the order of set winners must match.
- Label events as set won (high confidence) or break / break back (lower confidence), and report the two groups separately.
- Use the Markov model's expected jump size for each event type to help classify jumps.

### Analysis
- Take the price a fixed number of seconds after each jump settles. Make this delay a setting and check whether results change with it.
- Calibration plot comparing price to actual win rate by price bucket.
- Average of (outcome minus price) per bucket.
- Brier score (average squared gap between price and outcome).
- Logistic regression of outcome on the log odds of the price. A slope below 1 means overreaction and above 1 means underreaction. Report slope and intercept with clustered confidence intervals.
- Compare market price to Markov fair value at each event.
- Split results by surface, best-of-3 vs best-of-5, pre-match favorite vs underdog, how close the pre-match price was to 0.50, and tournament tier.

Write `docs/phase1.md` and stop.

## Phase 2. Price swings (description only, no strategy)
- Per match, measure time above and below 0.50, max price, min price, and range (max minus min).
- Count 0.50 crossings, counting a crossing only once the price moves at least 5 cents past 0.50 on the other side, so tiny wiggles are ignored. Make the 5 cents a setting.
- Explain swings using how close the pre-match price was to 0.50 as the baseline, then test what explains the rest (surface, format, Elo difference, average hold rate, individual players).

Write `docs/phase2.md` and stop.

## Fees
Put Kalshi's current published fee formula (verified, including rounding and taker vs maker) in one function in `analysis.py`, so every calculation uses the same version.

## Later phases (do not build yet)
- Strategy design and backtest, based on Phase 1 findings.
- Market-making feasibility.
- Forward logger recording live order book and scores, if a free score source exists.
