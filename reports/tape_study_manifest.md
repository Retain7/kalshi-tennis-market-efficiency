# Tape study manifest (train stage)

Run commit: 7d33e32+dirty; sha256 of tape_study.py: 175ccb688bf4a918; sha256 of the tape_study config block: ab8b8ab3c9ef5b0d.

## Interpretation
- Band label = the taker price band for both sides (a maker pays 100 minus that price).
- Week = Monday-start calendar week of the event date (not the tournament week); weeks are the clusters of the week bootstrap.
- Real counts: seen Challenger events are 250 (500 ticker files), not the 217 in the pre-registration; ATP train events are 1,236 after exclusions, not 1,255.

## Inputs
- ATP tape data/clean/kalshi_trades.csv.gz, markets data/clean/kalshi_markets.csv (series ATP and ATPCHALLENGER), WTA lists data/raw/kalshi_tdm/match_lists/KXWTAMATCH_*.jsonl
- Challenger tape: 500 ticker files from data/raw/kalshi/trades_challenger_seen (500 tickers of kept events)

## Dropped, by cause
- ATP: doubles: 2
- ATP: cancelled (singles): 31
- ATP: result not yes/no (scalar), not cancelled: 0
- ATP: contracts in events without exactly two clean tickers: 3
- Challenger: doubles: 0
- Challenger: cancelled (singles): 0
- Challenger: result not yes/no (scalar), not cancelled: 0
- Challenger: contracts in events without exactly two clean tickers: 0

## Rows read from tapes (kept = tickers of kept events)
- ATP: read 33228569, kept 2178280
- Challenger: read 1162312, kept 1162312

## Detector coverage and contamination
- ATP: events 1236, detector fired 1190 (96.3%); in-play lag 1 min; share of pre-match contracts within 10 min before detection 20.2%; prints dropped {'prints with yes price outside 1-99 cents': 0, 'prints with count <= 0': 0}; scheduled-start agreement {'events with scheduled start and detection': 401, 'median detected minus scheduled (min)': 13.0, 'quartiles (min)': [6.0, 21.0], 'share early (detected before scheduled)': 0.14463840399002495, 'share late (detected after scheduled)': 0.8453865336658354, 'share within 10 min': 0.2743142144638404}
- Challenger: events 250, detector fired 214 (85.6%); in-play lag 1 min; share of pre-match contracts within 10 min before detection 37.8%; prints dropped {'prints with yes price outside 1-99 cents': 0, 'prints with count <= 0': 0}; scheduled-start agreement not checked

Carried list (written before test run):
- pre-match | band 10-19 | maker
- pre-match | band 90-99 | taker
- pre-match | band 80-89 | taker
- pre-match | band 1-9 | maker
- pre-match | band 20-29 | taker
- in-play | band 50-59 | maker
- in-play | band 30-39 | maker
- pre-match | band 70-79 | maker

# Tape study manifest (test stage)

Run commit: 7d33e32+dirty; sha256 of tape_study.py: 175ccb688bf4a918; sha256 of the tape_study config block: ab8b8ab3c9ef5b0d.

## Interpretation
- Band label = the taker price band for both sides (a maker pays 100 minus that price).
- Week = Monday-start calendar week of the event date (not the tournament week); weeks are the clusters of the week bootstrap.
- Real counts: seen Challenger events are 250 (500 ticker files), not the 217 in the pre-registration; ATP train events are 1,236 after exclusions, not 1,255.

## Inputs
- ATP tape data/clean/kalshi_trades.csv.gz, markets data/clean/kalshi_markets.csv (series ATP and ATPCHALLENGER), WTA lists data/raw/kalshi_tdm/match_lists/KXWTAMATCH_*.jsonl
- Challenger tape: 8705 ticker files from data/raw/kalshi/trades_challenger (19694 tickers of kept events)
- WTA tape: 0 ticker files from data/raw/kalshi/trades_wta (10170 tickers of kept events)

## Dropped, by cause
- ATP: doubles: 0
- ATP: cancelled (singles): 270
- ATP: result not yes/no (scalar), not cancelled: 0
- ATP: contracts in events without exactly two clean tickers: 0
- Challenger: doubles: 0
- Challenger: cancelled (singles): 398
- Challenger: result not yes/no (scalar), not cancelled: 0
- Challenger: contracts in events without exactly two clean tickers: 0
- WTA: doubles: 0
- WTA: cancelled (singles): 0
- WTA: result not yes/no (scalar), not cancelled: 366
- WTA: contracts in events without exactly two clean tickers: 0

## Rows read from tapes (kept = tickers of kept events)
- ATP: read 33228569, kept 30986639
- Challenger: read 18973878, kept 18973878
- WTA: read 0, kept 0

## Detector coverage and contamination
- ATP: events 3650, detector fired 3637 (99.6%); in-play lag 1 min; share of pre-match contracts within 10 min before detection 23.8%; prints dropped {'prints with yes price outside 1-99 cents': 0, 'prints with count <= 0': 0}; scheduled-start agreement {'events with scheduled start and detection': 1198, 'median detected minus scheduled (min)': 7.0, 'quartiles (min)': [-366.25, 13.0], 'share early (detected before scheduled)': 0.3831385642737897, 'share late (detected after scheduled)': 0.6135225375626043, 'share within 10 min': 0.25626043405676124}
- Challenger: events 9847, detector fired 3866 (39.3%); in-play lag 1 min; share of pre-match contracts within 10 min before detection 39.0%; prints dropped {'prints with yes price outside 1-99 cents': 0, 'prints with count <= 0': 0}; scheduled-start agreement not checked
- WTA: events 5085, detector fired 0 (0.0%); in-play lag 1 min; share of pre-match contracts within 10 min before detection nan%; prints dropped {'prints with yes price outside 1-99 cents': 0, 'prints with count <= 0': 0}; scheduled-start agreement not checked

## Test stage: carried cell-sides on ATP 2026 (cents per contract; maker rows = fills that happened, net of maker fee, including the adverse selection those fills suffered)
- pre-match | band 10-19 | maker: events 717, effective events 69.9, net 5.17 [-0.34, 9.45], normal p 0.0201, Holm p 0.1608, bootstrap-t p 0.0653, bootstrap-t Holm p 0.3921, week lower -1.07, rounded-fee lower -0.34, top-10-removed lower -1.17 -> inconclusive
- pre-match | band 90-99 | taker: events 724, effective events 47.4, net -10.80 [-25.01, 0.51], normal p 0.9460, Holm p 1.0000, bootstrap-t p 0.9728, bootstrap-t Holm p 1.0000, week lower -28.02, rounded-fee lower -25.01, top-10-removed lower -12.03 -> inconclusive
- pre-match | band 80-89 | taker: events 1193, effective events 94.4, net 1.41 [-6.70, 7.88], normal p 0.3548, Holm p 1.0000, bootstrap-t p 0.4067, bootstrap-t Holm p 1.0000, week lower -6.15, rounded-fee lower -6.70, top-10-removed lower -4.38 -> inconclusive
- pre-match | band 1-9 | maker: events 213, effective events 30.7, net -11.06 [-27.26, 2.37], normal p 0.9217, Holm p 1.0000, bootstrap-t p 0.9529, bootstrap-t Holm p 1.0000, week lower -25.76, rounded-fee lower -27.26, top-10-removed lower -9.14 -> inconclusive
- pre-match | band 20-29 | taker: events 1392, effective events 201.2, net -0.84 [-6.53, 5.16], normal p 0.6111, Holm p 1.0000, bootstrap-t p 0.6038, bootstrap-t Holm p 1.0000, week lower -5.57, rounded-fee lower -6.53, top-10-removed lower -5.48 -> inconclusive
- in-play | band 50-59 | maker: events 2652, effective events 620.1, net 1.44 [-0.09, 2.94], normal p 0.0322, Holm p 0.2257, bootstrap-t p 0.0328, bootstrap-t Holm p 0.2432, week lower -0.24, rounded-fee lower -0.09, top-10-removed lower -0.51 -> inconclusive
- in-play | band 30-39 | maker: events 3179, effective events 807.6, net -2.10 [-4.22, 0.03], normal p 0.9734, Holm p 1.0000, bootstrap-t p 0.9776, bootstrap-t Holm p 1.0000, week lower -4.56, rounded-fee lower -4.23, top-10-removed lower -3.37 -> inconclusive
- pre-match | band 70-79 | maker: events 1950, effective events 283.9, net 5.11 [-0.54, 10.79], normal p 0.0385, Holm p 0.2312, bootstrap-t p 0.0304, bootstrap-t Holm p 0.2432, week lower 0.06, rounded-fee lower -0.54, top-10-removed lower -1.18 -> inconclusive
