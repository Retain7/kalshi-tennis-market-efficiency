Claude Prompts
Each set indicates when I asked the prompts, and when they should be used; set 1 is all asked at once, and then future sets get asked. Claude uses this document for prompts, as it's easier to have input and output here as opposed to the chat.

## Set 1
    1. Right now all the data is raw. Before I begin working with any of the data, I know it needs to be cleaned and transformed. I know some of the issues will come from the folloowing branches: ensuring match winners are consistent across data sources, making sure longer names match throughout (best done with ID), and NaN values. Before any transforming is done, I want to be able to look at the issues the data has so I can guide the fixes. Specifically, this means I want to decide how to deal with NaN values and name fixing. Right below here, I want you to show me what issues the data has, and then I'll give instruction on how to transform it. Also, this will be an ELT pipeline, for flexibility with future data. Write them below:

    **Claude's output (item 1): data issues, nothing transformed.** Audited 2026-11-15, read-only, on the files in `data/raw/`. "Event" = one match (two markets).

    *Scope of what is on disk*
    - Kalshi ATP tour (`KXATPMATCH`): 10,384 market rows, 10,140 unique tickers, 5,070 events (always 2 markets each), open times 2025-06-18 to 2026-10-24. All have candles (10,140 files) and trade files (10,140 files).
    - Kalshi ATP Challenger (`KXATPCHALLENGERMATCH`): market lists only (21,032 rows, 20,592 unique tickers, 10,296 events, 2026-01-13 to 2026-10-25). No candles or trades saved.
    - TML (TennisMyLife) ATP results: 8 files, 19,783 rows, 51 columns each (2021-2026 main draw, 2025-2026 qualifying). Challenger is not in TML.
    - Sackmann mirror: ATP tour-level 2025-26 (4,393 rows), qualifying and Challenger 2025-26, and a player file (66,912 rows).

    *A. Kalshi markets*
    - 244 ATP tickers (440 Challenger) appear in both the live and historical files. The two copies differ only in `open_interest_fp`.
    - `result` is `yes` 5,020 / `no` 5,028 / `scalar` 336 (ATP). 164 events have no `yes` winner. Scalar markets settle at a fractional price (14 at 0.50, others such as 0.42, 0.58). 160 events have a settlement value strictly between 0 and 1. Fractional settlement means the match was cancelled before it started; it is not a win or loss.
    - Empty or null fields (ATP): `occurrence_datetime` 5,354 of 10,384 (52%), `expiration_value` 887, `subtitle` 10,338 (empty for nearly all). No other column has nulls. `yes_sub_title` always equals `no_sub_title` (both are the contract's player, not the opponent).
    - Kalshi has no match start time. `occurrence_datetime` is blank for about half the markets. Where it exists it can sit after the close: in KXATPMATCH-26OCT25MANMOL it is 16:30, the market closed at 15:56 and settled at 15:58.
    - Draw type (main vs qualifying) is only in the rules text: 2,222 markets say "Qualification", 934 say only "professional tennis tournament" (draw unknown), the rest are main draw.
    - Player ID: `custom_strike.tennis_competitor` is a UUID. It is missing on 2 ATP markets. One UUID has two spellings (Aleksandr / Alexander Shevchenko). In Challenger, 8 UUIDs have two spellings (Diego Dedura / Diego Dedura-Palomero, Jay Friend / Jay Dylan Hara Friend, Bryce Nakashima / Bryce Nakashima Nakashima, Cezar Cretu (b. 2001) / Cezar (2001) Cretu, and others). No name maps to two UUIDs.
    - Names: no accents (all ASCII, so TML accents are stripped on one side only), 254 names with a hyphen, dot or apostrophe.

    *B. Kalshi candles (10,140 files, 8,228,245 candles)*
    - 2 files are empty.
    - Two schemas: 8,842 files use `volume` / `open`..`close`, 1,296 use `volume_fp` / `*_dollars`.
    - 997 files contain duplicate timestamps (chunk boundaries). No file is out of order.
    - `price.*` (last trade) is blank on 4,842,483 candles (59%). That is structural: no trade that minute. Bid and ask have no blanks.

    *C. Kalshi trades (10,140 files, 33,228,569 trades)*
    - 62 markets have zero trades. One schema, no nulls, no duplicate trade IDs.
    - 74.9% of trades are taker-`yes`, 25.1% taker-`no`.

    *D. TML*
    - NaN counts (share of 19,783 rows): `winner_entry` 88.3%, `loser_entry` 82.2%, `loser_seed` 74.7%, `winner_seed` 60.6% (blank = unseeded/no entry code, not missing data); `minutes` 6.8%; `indoor` 4.9%; serve stats (`w_svpt`, `w_1stIn`, `w_ace`, `l_bpFaced`, etc.) 4.0% each, blank together; `loser_rank`/`loser_rank_points` 1.3%; `loser_ht` 1.3%; `loser_hand` 0.9%; `winner_rank` 0.6%; `surface` 0.3% (53 rows); `draw_size`, ages, `*_ioc`, `round` under 0.2%.
    - NaN by file: `minutes` is blank for 22.3% of 2026 qualifying rows, 10.1% of 2022, 3.6% of 2021. `surface` is blank 1.8% in 2023 only.
    - 2 matches (2026-421: Munar d. Hijikata, Shang d. Vallejo) appear in both the 2026 main file and the 2026 qualifying file.
    - `score` has text codes: 553 rows contain RET/DEF, 122 contain W/O. 535 of the 553 RET rows still carry `minutes`, so a retirement's length and stats are for a partial match.
    - Dates: `tourney_date` is one date per tournament for 90.3% of tournaments. The 2026 main file has per-match dates inside a tournament (up to 13 distinct dates), the other files do not.
    - Player IDs are 4-character alphanumeric codes (e.g. PL56); a few are 6 or 9 characters. 1,063 IDs vs 1,072 distinct names. 10 IDs have two spellings (Joaquin Aguilar Cardozo with a double space, Mubarak Shannan Zayid / Mubarak Alharrasi, Andres / Andy Andrade, Gabi Adrian / Adrian Boitan, Diego Dedura / Dedura-Palomero, Younes Lalami / Lalami Laaroussi, Luis Guto / Guto Miguel, Alexander / Aleksandr Shevchenko). 1 name has two IDs (Andre Ilagan: I0A0, I0B0). 4 names have double spaces; 30 have a hyphen, dot or apostrophe; 1 is non-ASCII.

    *E. Sackmann mirror vs TML*
    - Sackmann player IDs are numeric (e.g. 126203), TML's are alphanumeric. 0 of 369 Sackmann winner IDs equal a TML ID. There is no shared player ID between Sackmann, TML and Kalshi (UUID).
    - On 4,393 Sackmann tour-level rows (2025-26), 4,344 found the same winner and loser in TML within 21 days. 56 found the pair reversed; all but 1 have the same-direction match too (rematches in the same window). The 1 is a Davis Cup tie (Pawelski d. Tkemaladze, Georgia v Poland).
    - Score strings differ on 187 of 4,344. Examples are formatting ("7-6(5) 0-0 RET" vs "7-6(5) RET", "7-5 6-1 0-0 RET" vs "7-5 6-1 RET"); some of the 187 are rematches pulled from the wrong row. I did not sort out which.

    *F. Kalshi vs TML: matching and winners (names + date only, since no shared ID exists)*
    - Of 5,070 ATP events: 4,714 match on the exact normalized name pair, 99 match only with fuzzy name matching, 257 do not match. Of the 257: 126 never started (fair-price settlement), 81 are in October 2026, the rest are scattered across 2025-26.
    - The fuzzy matches include risky ones where one side is a subset of the other: "Marcelo Tomas Barrios Vera" matched to "tomas barrios vera", "Luis Carlos Alvarez Valdes" to "luis carlos alvarez", "Martin Damm Jr" to "martin damm", and a spelling variant ("Yusuke" vs "Yosuke" Watanuki). 12 distinct Kalshi names are not found verbatim in TML after normalizing.
    - 121 matched events have more than one candidate TML row (the same pair meets twice within the date window, e.g. Rublev v Tien in Washington and Cincinnati). Name plus date alone cannot choose between them; round or tournament would be needed.
    - The date gap is wide: Kalshi's date minus TML's `tourney_date` runs from -7 to +21 days (main-draw median 0; qualifying median -2).
    - Winner check on matched events where Kalshi has a `yes` winner: 31 disagree with TML under a first-candidate match. 30 of the 31 have more than one candidate TML row, so they are most likely the wrong meeting of the pair, not a real conflict. 1 has a single candidate and is unresolved: KXATPMATCH-26OCT23BASMAN (Mannarino v Basilashvili, TML winner Mannarino).
    - Retirements and walkovers: 34 matched events have no Kalshi `yes` (fair-price); 28 of them are RET or W/O in TML. 133 events have a Kalshi `yes` and a RET in TML (an earlier note said Kalshi paid the retiring player No; I did not recheck that here). 0 events have a Kalshi `yes` with a W/O in TML.

    *Decisions I need from you (nothing has been changed)*
    1. NaN handling, by group: (a) seed/entry blanks, (b) `minutes`, (c) serve stats, (d) rank/height/hand/age, (e) `surface`, (f) Kalshi `occurrence_datetime`, (g) blank candle `price.*`, (h) the 160 fractional-price events, (i) the 62 markets with no trades and 2 empty candle files.
    2. Name fixing: which key links Kalshi to TML (name plus date, a hand-built UUID-to-TML-ID table, or something else), what to do with the 99 fuzzy matches, the 121 events with several candidate rows, the duplicate spellings in A and D, and the one TML name with two IDs.
    3. Winner consistency: which source is the truth when Kalshi and TML disagree, and what to do with retirements (Kalshi and TML disagree by design there).
    4. ELT: where raw files get loaded as-is (the "L" step) before any transform.

    2. As it is right now, I can't actually visalize the Kalshi data for trades and candles. Come up with 3 ideas for data visualization, and put a (*) around your most recommended one. Focus on making the visualization at the most basic level as possible, and make sure the ways to visualize it are fundamentally different from each other. Write them below:

    **Claude's output (item 2): three ways to see the Kalshi candles and trades.** Nothing is built yet.

    **(\* A. One match, price over time \*)** (recommended)
    - What it shows: for one chosen match, a line of the price against clock time, with the bid and ask as a shaded band and the volume per minute as bars underneath. Source: that match's candle file.
    - Pros: the simplest picture of the data; one file, one match, no aggregation; shows jumps, spreads and the pre-match/in-play difference directly; a reader can check it against what they know happened in the match.
    - Cons: one match says nothing about the other 10,139; the match has to be picked by hand or at random.

    **B. Every match at once, price against time to the end of the match (heatmap)**
    - What it shows: x = minutes before the market closed, y = price (0 to 1), colour = how many matches (or contracts) sit in each cell. Source: all candle files.
    - Pros: shows the typical shape of a match across all 10,140 markets; no cherry-picking.
    - Cons: needs one clock for all matches (time to close, since there is no start time); hides single matches; needs all 8.2 million candles loaded.

    **C. One match, every trade (scatter)**
    - What it shows: one dot per trade, x = time, y = trade price, dot size = contracts, colour = taker side (yes or no). Source: that match's trade file.
    - Pros: shows the unsmoothed tape (millisecond-level timing, trade sizes, who crossed the spread), which the candles hide; the three encodings give more detail than A.
    - Cons: a busy match has tens of thousands of dots, so dots overlap; harder to read than a line; one match only.

    3. Look at research question 1 in "research_questions.md", and before developing anything around calibration, I want to understand the distribution of implied odds / prices at the beginning of the match for players. This involves incrementing the data at both 5 and 10 percent intervals from 0 to 100. Make a folder called "calibration" and keep these in a subfolder called "data_visualization". Name these files "calibration_graph_5_interval" and "calibration_graph_10_interval".

    4. I need more data to work with. Specifically, Kalshi and also general data for the ITF / WTF tours; begin by sourcing these. Next, we will work to build a python script to extract the data, but for now just worry about finding viable sources. Write them below:

    **Claude's output (item 4): sources found. Nothing downloaded.** I read "WTF" as WTA. Tell me if you meant something else.

    *Kalshi (free, no login). Checked 2026-11-15 against the live series list (`GET /trade-api/v2/series?category=Sports&tags=Tennis&include_volume=true`, 145 tennis series).*

    | Series ticker | What it is | Total volume (contracts) | Already on disk? |
    |---|---|---|---|
    | `KXITFMATCH` | ITF men's match winner | 4.41 billion | No |
    | `KXITFWMATCH` | ITF women's match winner | 4.69 billion | No |
    | `KXWTAMATCH` | WTA tour match winner | 5.65 billion | No |
    | `KXWTACHALLENGERMATCH` | WTA Challenger match winner | 1.66 billion | No |
    | `KXATPMATCH` | ATP tour match winner | 8.36 billion | Yes (markets, candles, trades) |
    | `KXATPCHALLENGERMATCH` | ATP Challenger match winner | 8.19 billion | Market lists only |

    - Other tennis series also exist (set winner, game winner, total games, exact score, doubles, Davis Cup, Laver Cup, United Cup, exhibitions, tournament winners). Match winner is the only one Q1 and Q2 need.
    - The API serves the same three things as the ATP data: market lists, 1-minute candles and the trade tape.
    - Not verified: how ITF and WTA matches settle on cancellation (your Q2 says 50-50). I have not read their rules text. I also have not checked how far back the ITF and WTA history goes.
    - The ATP files show the data is split into a live and a historical endpoint at a cutoff date, so ITF and WTA will probably need both. Not checked for these series.

    *Match results (free). From one web search; none of these have been opened or downloaded, so coverage and terms below are what the sites say about themselves.*

    | Source | Covers | Terms and access | Gap |
    |---|---|---|---|
    | [Live Tennis API academic dataset](https://livetennisapi.com/data/academic) | 173,571 completed matches, 2023-01-01 to 2026-08-13, ATP, WTA, Challenger and ITF | Free for non-commercial academic research and teaching; needs an application; 7-day embargo; a public sample is on Zenodo | The only source in the search that lists ITF. Needs approval, so access is not guaranteed |
    | [TennisMyLife](https://stats.tennismylife.org/tennis-match-database) | ATP matches (already used); site also lists WTA player stats | Personal, educational, non-commercial research only | Whether it has WTA or ITF match results is not confirmed |
    | [Valuebet](https://www.valuebetennis.com/en/donnees.htm) | 474,268 ATP and WTA singles matches since 2021-01-01, one file per season | CC BY 4.0 | No ITF. Whether it includes 2026 is not stated |
    | [tennisdata.app](https://tennisdata.app/downloads/) | ATP and WTA season CSVs, each including Challenger events | Free CSV downloads; terms not read | No ITF |
    | [tennis-data.co.uk](http://www.tennis-data.co.uk/alldata.php) | ATP and WTA results with betting odds | Free; terms not read | Coverage of 2025-26 and ITF not checked |
    | [Kaggle WTA/ATP datasets](https://www.kaggle.com/datasets/taylorbrownlow/atpwta-tennis-data/data) | WTA 2007-2026, said to update daily | Licence not checked | ITF not confirmed |

    - Jeff Sackmann's `tennis_wta` repo did not come up in the search. I have not checked whether it exists. Your notes say the ATP repo is gone.
    - For ITF results the only listed option is the Live Tennis API.
    - Sources: [CryptoStruct Kalshi tennis index](https://cryptostruct.com/prediction-markets/topic/tennis) and the search results above for the series names; the series list itself was read straight from Kalshi's API.


## Set 2

1. Set 1 was done rather badly. Too much information, the relevant actions for me were not there, and just overall bad output. Output as if you are my assistant, and I can't spend all my time reading your output. For example, it's difficult to understand how to answer the NaN handling question because you've given me too much to work with, talk about each row in the abstract, and haven't visualized anything for me or at least shown me a row without NaNs and a row with NaNs. Before I do NaN handling, show me this so I can actually answer the NaN handling question. Give me all the names I'll need to reconcile, and for each data set, it should be a quick list of what needs fixing for NaN, a short one sentence summary of what the column means, and finally a what a row might look like.

2. For the ELT pipeline, use the data/raw folder and make a data/clean folder, and we will use those going forward.

3. It seems like the Sackmann dataset is useless, or redundant to TML. If it has use, then let keep it, but if not, remove it. If it has use, tell me what said use is.

4. Pick one random match, name it the first 3 letters of the UUID/name of the first player, then a slash, then of the second player, then "_match_price". 

5. I'm not seeing a folder named calibration. Read through set 1 instructions again.

6. Use this Kaggle site for the ITF data. https://www.kaggle.com/datasets/ehallmar/a-large-tennis-dataset-for-atp-and-itf-betting


**Claude's output (Set 2)**

**1. NaN review (nothing changed)**

*Kalshi markets* (one row = one player's yes/no contract; two per match)
- Meaning: the contract "Player X wins", with its open/close times and settlement.
- NaN to fix: `occurrence_datetime` blank 52%; `expiration_value` blank 887; `subtitle` blank ~100%; 160 matches settle at a fractional price (cancelled pre-match, not a win/loss).
- No NaN: `{ticker: KXATPMATCH-26FEB08TSIRIN-TSI, yes_sub_title: Stefanos Tsitsipas, open_time: 2026-02-08T..., occurrence_datetime: 2026-02-08T14:00Z, result: yes, expiration_value: Stefanos Tsitsipas}`
- With NaN: `{ticker: KXATPMATCH-26OCT25MANMOL-MAN, yes_sub_title: ..., occurrence_datetime: "", expiration_value: "", result: scalar, settlement: 0.42}`

*Kalshi candles* (one row = one minute of one market)
- Meaning: that minute's bid, ask, last-trade price and volume.
- NaN to fix: `price.*` (last trade) blank 59% (no trade that minute); 2 files empty; duplicate timestamps in 997 files; two column layouts.
- No NaN: `{ts: 1754072940, yes_bid: 0.46, yes_ask: 0.47, price.close: 0.47, volume: 12}`
- With NaN: `{ts: 1754049660, yes_bid: 0.04, yes_ask: 1.00, price.close: null, volume: 0}`

*Kalshi trades* (one row = one trade)
- Meaning: time, price, size, and which side crossed the spread.
- NaN to fix: none. 62 markets have no trades at all.
- Example: `{created_time: 2025-08-01T23:00:43Z, yes_price: 0.99, count: 39, taker_side: no}`

*TML* (one row = one finished match, winner/loser columns)
- Meaning: tournament, round, both players' rank/seed/height, score, length, serve stats.
- NaN to fix: `seed`/`entry` blank 60-88% (blank = unseeded/no entry code, not missing); `minutes` 6.8%; serve stats 4.0% (blank together, mostly W/O and RET); `rank`/`ht`/`hand`/`age` 0.6-1.3%; `surface` 53 rows; `indoor` 4.9%.
- No NaN: `{Baez d. Munar, United Cup RR, rank 45 v 33, loser_ht 183, 6-4 6-4, minutes 103, w_svpt 71, Hard}` (seeds/entry are blank here too, they are normal)
- With NaN: `{Vacherot d. Kokkinakis, Adelaide R16, winner_seed 5, score W/O, minutes NaN, w_svpt NaN, w_ace NaN}`

*Sackmann Challenger* (same layout as TML, Challenger + qualifying)
- NaN to fix: same as TML; also `winner_ht` 10%, `loser_ht` 17%, `loser_rank` 3.6%, seeds/entry 47-80%.

**Names to reconcile**
- Kalshi, same UUID, two spellings (ATP): Aleksandr / Alexander Shevchenko.
- Kalshi Challenger, same UUID: Jay Friend / Jay Dylan Hara Friend; Cezar (2001) Cretu / Cezar Cretu (b. 2001); Diego Dedura / Diego Dedura-Palomero; Alexander / Alexandr Binda; Bryce Nakashima / Bryce Nakashima Nakashima; Nikita Belozertsev / Bilozertsev; Aleksandr / Alexander Shevchenko; Aditya Balsekar / Aditya Vishal Balsekar.
- Kalshi doubles pairs in the singles series (drop?): Jasika & Tomic; Sock & Ackman.
- Kalshi names with no TML match: James Kent Trotter; Jeffrey John Wolf; Kenta Miyoshi (b. 2004); Luis Carlos Alvarez Valdes; Marcelo Tomas Barrios Vera; Martin Damm Jr; Nicolas Villalon Valdes; Rafael Alfonso De Alba Valdes; Yusuke Watanuki; Zangar Nurlanuly.
- TML, same ID, two spellings: Joaquin (double space) Aguilar Cardozo; Mubarak Alharrasi / Mubarak Shannan Zayid; Andres / Andy Andrade; Adrian Boitan / Gabi Adrian Boitan; Diego Dedura / Dedura-Palomero; Younes Lalami / Lalami Laaroussi; Luis Guto Miguel / Guto Miguel; Aleksandr / Alexander Shevchenko; Martin Antonio Vergara Del / del Puerto; Adolfo Daniel Vallejo / Daniel Vallejo.
- TML, one name with two IDs: Andre Ilagan (I0A0, I0B0).

**2. Folders.** `data/clean/` created (empty). `data/raw/` untouched.

**3. Sackmann.** Useful: `atp_matches_qual_chall_2025/2026.csv` hold 15,541 Challenger matches (TML has none), which Kalshi's Challenger markets need. Redundant: `atp_matches_2025.csv`, `atp_matches_2026.csv` (duplicate TML), `atp_players.csv` (IDs match nothing). The delete was blocked by permissions, so those three are still there. Say "delete" and I'll retry, or run `rm data/raw/sackmann/{atp_matches_2025,atp_matches_2026,atp_players}.csv`.

**4. Random match.** `data_visualization/ste/art_match_price.png` (Tsitsipas v Rinderknech, 2026-02-08, Tsitsipas won). Line = bid/ask midpoint, band = bid to ask. Named by player names, not UUIDs.

**5. Calibration.** Folder was missing; now `calibration/data_visualization/calibration_graph_5_interval.png` and `..._10_interval.png`. Histograms of contract counts by implied probability. Start = `occurrence_datetime` (the only start time Kalshi has); price = bid/ask midpoint at the last candle before it. n = 3,490 contracts (matches without that field are excluded).

**6. Kaggle ITF.** Not downloaded: Kaggle returns 404 without login. Download the dataset zip from the link into `data/raw/itf/` and I'll continue, or put your Kaggle API token in `~/.kaggle/kaggle.json`.

## Set 3

    NaN fixes:
    - Names:
        - Alexander Shevchenko
        - Jay Friend
        - Cezar Cretu
        - Diego Dedura
        - Alexander Binda
        - Bryce Nakashima
        - Nikita Belozertsev
        - Aditya Balsekar
    - Kalshi Markets:
        - 

    Claude's output (Set 3 build)
    Run: `python3 src/clean.py` (raw → `data/clean/`, raw untouched).
    - `kalshi_markets.csv`: ATP + Challenger, merged live/historical, dropped `expiration_value`/`subtitle`, flags `cancelled`, `doubles`, `qualifying`; Set 3 names applied. 62 ATP markets with no trades/candles removed.
    - `kalshi_candles.csv.gz`: ATP, one schema, deduped, trimmed to first–last candle with volume. 7.77M of 8.23M rows kept.
    - `tml_matches.csv`: main + qualifying, 2 duplicate matches removed, stats/minutes blank for W/O, names unified by ID. `tml_matches_with_minutes.csv`: 18,540 of 19,781 rows have minutes (100 filled from Sackmann; 2021-24 gaps remain).
    - `review_surface_indoor.csv`: 318 tournament-year rows with blank surface/indoor, for your guidance.
    - `kalshi_tml_link.csv`: 503 UUID → TML ID. 1 conflict: Andre Ilagan (I0A0 vs I0B0).
    - `kalshi_unlinked.csv`: 10 names with no TML match (Geerts, Vasami, Leach, Villalon Valdes, De Alba Valdes, Martineau, Trotter, Watanuki (Yusuke), Nurlanuly, Gadamauri).

## Set 4

    import kagglehub

    # Download latest version
    path = kagglehub.dataset_download("ehallmar/a-large-tennis-dataset-for-atp-and-itf-betting")

    print("Path to dataset files:", path)

## Set 5