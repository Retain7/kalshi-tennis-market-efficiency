# Decisions

Newest batch first. New batches go under "Open decisions", above older batches.
Write your answer on each "Answer:___" line. Max 5 open at once.

Contents: D1 PROJECT_SPEC | D2 drop screen | D3 ATP+WTA | D4 power at P7 |
D5 no collector | D6 full-list rounds only | D7 WTA ids/history (open) |
D8 when the field is 'known' (revised, open) | D9 fee (answered) | D10 buy-No test before full listing (answered) | D11 sum-of-prices check (answered: gap under 0.10 plus sensitivity 0.01-0.15) | D12 near-zero check (answered: last tight quote, midpoint at most 0.02) | D13 link August 2025 rescheduled matches (answered: do not link yet, research why first; research done, now D19) | D14 who loses a middle-value match (answered: nobody is eliminated) | D15 old quotes in the eligibility counts (answered: report fresh and older counts, sensitivity 1-10 minutes) | D16 remove the player who really left a middle-value match (answered: Wikipedia draw-page edit time, next-round market opening as fallback for players without an outright; quant researcher to think more on who retires) | D17 quote age in the sum-of-prices check (answered: report both, with a sensitivity table of quote age vs sums) | D21 Qatar and Dubai 2025 (answered: research why first) | D22 what counts as quoted (answered: two-sided and fresh-two-sided, compare) | D23 two matches with no walkover mark (answered: Svitolina left, Haddad Maia match cancelled) | D24 Wikipedia contact (answered: keep generic) | D18 when a player's first match counts as 'started' for the field lock (answered: scheduled start from a free source, estimate from Kalshi data as the alternative; refined by D20) | D19 how to link US Open 2025 match markets (answered: Kalshi milestone record, unless too data-heavy) | D20 which scheduled start time for the field lock (answered: Kalshi milestone scheduled start) | D25 expected move for other players (answered: no sizing, observe where prices go, peaks and troughs; add a big part on how match markets move outright markets and whether that is exploitable) | D26 next-round opponent as a second formal test (answered: yes) | D27 status of the winner's +60 minute test (open) | D28 quote rule for both tests (open)

## Open decisions

D27, D28, D29, D30, D31

<details open>
<summary>Batch 13 (2026-11-29): how to treat the two price-move tests - open</summary>

Context: the coder ran both tests on 31 events. Winner's price gap at +60 min: -$0.0113 (799 wins, adjusted p 0.0002). Next-round opponent's signed move versus fake close times: +$0.0114 (149 closes, adjusted p 0.006). The statistician flagged that the winner test idea came from looking at 27 of the 31 events, and that the main quote rule used (two-sided, any age) differs from the written one (two-sided and under 5 minutes old).

## D27

**How should the winner's price-gap test (price 60 minutes after a match ends versus the price the match result implies) be treated?** Example: the idea came from looking at the first 27 events, so those events cannot also confirm it.

A. Label it exploratory
- Pros: honest about how the idea arose; no new split
- Cons: no confirmatory p-value for the winner

B. Test it again only on the 4 events not among the first 27 (French Open 2025 and US Open 2025, men and women; added when the intake was repaired; they are not later in time)
- Pros: events that did not suggest the idea
- Cons: with 4 events the resampling test has only 16 sign patterns, so the smallest possible p-value is 0.125 and it can never reach 0.05; a real confirmation needs more events (later seasons or a live collector)

C. Keep it as a formal test
- Pros: simplest; already run, adjusted p 0.0002
- Cons: the choice of test followed the data, so the p-value is too optimistic

Answer: ___

## D28

**Which quote rule should both tests use as the main result?** Fresh means the price changed in the last 5 minutes.

A. Fresh two-sided quotes only (as written in the spec)
- Pros: closest to a price one could trade; matches the spec
- Cons: smaller samples (winner 340, opponent 62); results -$0.0106 and +$0.0135

B. Two-sided quotes of any age
- Pros: larger samples (winner 799, opponent 149); results -$0.0113 and +$0.0114
- Cons: old prices may not reflect the market; departs from the spec

C. Both, equal weight, no main
- Pros: shows how much the quote rule matters; both results agree in sign
- Cons: no single headline; a split of attention

Answer: ___

## D29

**Should the placebo that matches the time of day of real match closes become the main comparison for the next-round opponent test, or stay a logged variant?** Example: real closes are 72% in the afternoon and evening (12-24 UTC), but the fake close times fell 58% in the early morning (0-12 UTC), so the comparison is unfair.

A. Main comparison
- Pros: fixes a known flaw in the comparison
- Cons: changes the formal test after seeing the results

B. Logged variant only
- Pros: keeps the test as first registered
- Cons: the registered placebo is flawed

Answer: ___

## D30

Context (arithmetic before any test): a round trip at a price of 10 cents costs about 2 cents of spread plus two rounded-up taker fees of 1 cent each, about 4 cents. The delayed part of the outright response is 0.093 per dollar of match move (semifinal 0.225), so a match move of about 43 cents (semifinal 18 cents) in one minute is needed to break even. Fills must be checked against outright trade records, since 88% of outright candles have zero volume.

**For the trading check (buy the outright at the ask after a match-market move, sell at the bid later, minus the verified fee), what order size and fee?**

A. 1 contract, taker fee
- Pros: fills are plausible at the quoted price
- Cons: the fee rounded up to a cent dominates at low prices

B. 100 contracts, taker fee
- Pros: fee rounding matters less
- Cons: no depth data to show that 100 contracts would fill

C. Maker fee (resting order)
- Pros: lowest fee
- Cons: fills cannot be seen in candle data

Answer: ___

## D31

**Should a stronger control be added before saying match prices move the outright price "with a delay"?** Example: the outright price rises 14 cents per dollar of match move within 10 minutes, but a move 1-3 minutes late cannot be told apart from news the outright simply priced a minute later. Possible controls: lead terms of the match change (should be zero), response scaled by each player's pre-match benchmark, the title price of a player in another part of the draw, trade timestamps to the second. The coder is already adding the lead-term check.

The researcher's control: use only minutes where the outright quote changed, and measure the match move twice (the player's own match price, and the opponent's separate match market as 1 minus its price) as two independent readings. If the delayed share stays near 17% it is a real delay; if it falls toward 0 it is noise. Plus a rerun on trade prices.

A. Build the controls first (including the researcher's control)
- Pros: can identify a real delay
- Cons: more work and time before the trading check

B. State the limit ("the 1-minute title price lags") and run the trading check now
- Pros: faster
- Cons: the delay claim stays unidentified

C. Both in parallel
- Pros: no waiting
- Cons: the trading check may need rerunning

Answer: ___

</details>

<details>
<summary>Batch 12 (2026-11-29): price move study for players other than the winner - answered</summary>

## D25

**How should the expected price move be sized for players other than the winner?** Example: Player A upsets the favourite; the next-round opponent's title price should rise. By how much?

A. Direction only, no model
- Pros: no model, no extra code
- Cons: no size to compare the actual move against

B. Elo match probabilities (the model already in the spec)
- Pros: gives a size for every group (next-round opponent, same quarter, same half, other half)
- Cons: result depends on the model; more code

C. Kalshi next-round match market
- Pros: market-based, no model
- Cons: often listed only after the match ends, so missing at the reference time

Answer: I'm confused at what you're asking here. If you take a look at the price_path_examples, we can see jumps when certain players get eliminated. Let's not focus on expected price move right now, but just make observations on where the prices go, their peaks/troughs, and that sort of thing. Also, I'd like to have another big part of the project be around how match markets impact the outright markets and whether that can be exploitable.

## D26

**Should the next-round opponent's move become a second formal test (next to the winner's gap at +60 minutes)?**

A. Yes
- Pros: direct answer to your question
- Cons: two tests, so a multiple-testing correction applies

B. No, descriptive only (figures and tables)
- Pros: one formal test
- Cons: no p-value for the other players

Answer: Yes, A.

</details>

<details>
<summary>Batch 11 (2026-11-29): matches with no walkover mark, Wikipedia contact address - answered</summary>

## D23

**For the 2 matches where no walkover mark was found on Wikipedia (Wang v Svitolina, Cincinnati 2026 women; Haddad Maia v Cristian, Rome 2026), what should be done?** Example: the match settled at a middle value, one player left, but the draw page never shows when.

A. Use the fallback: remove the player when the next-round Kalshi match market naming their opponent opens
- Pros: data on disk; public at the time
- Cons: the market may be late or missing; lag of hours

B. Inspect the two pages and widen the search window
- Pros: may find the mark
- Cons: more work for 2 matches; a wider window raises the chance of picking a wrong revision

C. Leave the two unresolved, nobody removed
- Pros: no new rule
- Cons: the player who left stays in the field

Answer: Walkover on Svitolina, Wang went through. Haddad Maia was cancelled before it started.

## D24

**Should a contact address be put in the Wikipedia request header?** Wikimedia asks automated clients for contact details and may block those without. Today a generic client name is sent; nothing was blocked.

A. Keep generic
- Pros: no personal detail shared
- Cons: possible block later

B. Add a project-only contact (a throwaway address or the repository page)
- Pros: follows Wikimedia's etiquette page
- Cons: someone must create it

C. Add your own email
- Pros: follows Wikimedia's etiquette page
- Cons: personal detail goes to an outside service

Answer: A

</details>

<details>
<summary>Batch 10 (2026-11-29): Qatar and Dubai 2025, what counts as quoted - answered</summary>

## D21

**What should happen to Qatar 2025 (women: Kalshi listed no matches) and Dubai 2025 (women: only the 2 semifinals listed of 55)?** Example: with no match markets there are no elimination times, so the eligibility table cannot say who is still in.

A. Exclude both from anything needing match data; still use them for outright-only checks
- Pros: no empty or near-empty results; outright data still used
- Cons: two checks use more events than the match-based ones; event sets differ between analyses

B. Keep both with their match data as is (zero or tiny coverage, flagged)
- Pros: one event set everywhere; no choice to defend
- Cons: rows with no elimination times add noise and zeros to match-based counts

C. Drop both events from the study entirely
- Pros: one clean event set; 31 events remain
- Cons: loses two clusters and their outright data; harder to reverse later

Answer: Try harder to find out why there's an issue here. Search the internet to see, or if you need me to check, give me the steps on how to check.

## D22

**What counts as a "quoted" player in the eligibility table?** Now any price snapshot counts, including a $0 bid (an empty bid is stored as $0). In the Australian Open 2026 men, 52% of listed-and-still-in minutes are one-sided. Violation flags are unaffected (buy-Yes already needs a real ask), but eligible-minute counts and "players still in and quoted" are inflated.

A. Keep as is; report both definitions
- Pros: no rerun of the main counts; shows the size of the difference
- Cons: the main counts stay inflated by one-sided books

B. Quoted = bid above $0 and ask below $1.00 (two-sided) as the main definition; one-sided as a second count
- Pros: counts only players one could trade against on both sides; consistent with the fresh-and-older two-count approach
- Cons: rerun; eligible minutes fall sharply in early rounds

C. Quoted = fresh two-sided only (changed within 5 minutes)
- Pros: strictest; closest to a tradable price
- Cons: smallest counts; overlaps with the existing fresh count and the 5-minute limit is a chosen number

Answer: Why don't we do both B and C and see how they differ?

</details>

<details>
<summary>Batch 9 (2026-11-29): US Open 2025 linking, scheduled start time - answered</summary>

## D19

**How should the US Open 2025 match markets be linked, now that the missing tournament name is just a change in Kalshi's rules wording?** Example: every tennis match market that closed 28 July to 2 September 2025 says "originally scheduled for <date>" instead of naming the tournament; these are not reschedules. Kalshi's public "milestones" record (free, no login) gives tournament, round and scheduled start for these matches.

A. Use tournament name and round from Kalshi's milestone record
- Pros: exact and from Kalshi; men's 127 of 127 and women's about 126 of 127 matches; round labels come free
- Cons: new download of about 600 requests; new data source

B. Link by date window plus both players in the US Open draw
- Pros: data already on disk
- Cons: about 20 name spellings to fix; an inferred link, not a stated one

C. Leave unlinked
- Pros: no work
- Cons: 2 of 33 events lack match times

Answer: Do A as long as it's not exceedingly data intensive. If it is too data intensive, just do C.

## D20

**Which scheduled start time should the field lock use?** Official order-of-play sites block automated reading (atptour.com returns 403, US Open robots.txt disallows all, Wimbledon disallows schedule files), so the free source is Kalshi's own milestone start time. Example: a match scheduled for 11:00 that begins at 11:25 after a rain delay.

Measured against a reference (market close minus the match length from Sackmann data, 1,420 matches): the scheduled start is typically 17 minutes early, 13% within 10 minutes, 81% within 30, and the worst 10% are over 295 minutes off. The price-change point from Kalshi minute data is typically 8 minutes off, 59% within 10, 73% within 30, worst 10% over 106 minutes. Simpler quote-gap or volume versions are off by 1 to 13 hours.

A. Kalshi milestone scheduled start
- Pros: covers 2,749 of 2,750 matches; known before the match, never after first ball
- Cons: typically 17 minutes early; off by more than 5 hours for 10% of matches (rain, follow-on matches); locks a player before first ball, so a late withdrawal can still happen after the lock

B. Price-change point from Kalshi minute data
- Pros: typically 8 minutes off; 59% within 10; data on disk
- Cons: one in four more than 30 minutes off; uses data up to the close; one more method to explain

C. Scheduled start as the main lock, price-change point as a sensitivity check
- Pros: shows how much the lock time matters
- Cons: two sets of counts; both downloads and code needed

Answer: Let's do A.

</details>

<details>
<summary>Batch 8 (2026-11-29): when a first match counts as started - answered</summary>

## D18

**When should a player's first match count as "started" for the field lock?** Your earlier rule says a player counts in the field only once their first match has started. The data we have only gives the time Kalshi closes the match market. Example: a match starts at 11:00 and ends at 13:00; Kalshi closes it at about 13:00, so today the player is locked in at 13:00, not 11:00.

Facts: Kalshi closes a match market when the match ends, not at first ball. 91% of match markets are priced near $0 or $1 at close. 53% of match volume trades in the last hour before close. Settlement comes about 2 minutes after close.

A. Keep the close time
- Pros: no new data or code; no future information used
- Cons: lock is later than the rule you chose by about one match length; fewer buy-Yes eligible minutes in early rounds; does not match what the rule says

B. Estimate the start from Kalshi data, for example the first minute of the volume surge before close
- Pros: data already on disk; one rule for all events
- Cons: noisy (rain delays, pre-match trading); new code and a threshold to choose, so tuning risk

C. Use scheduled or actual start times from a free source such as order-of-play pages or Wikipedia
- Pros: closest to first ball
- Cons: about 2,750 matches to collect; coverage and time zones uncertain; sourcing work

Answer: Do C, with B as the alternative.

</details>

<details>
<summary>Batch 7 (2026-11-29): quote age in the sum check - answered</summary>

## D17

**Should the "all players' Yes prices add up to about 100%" check also use only fresh quotes?** Today it uses each player's last quote however old (can be days old), while the episode counts use only quotes at most 5 minutes old. Example: a player's last quote from three days ago still counts toward today's sum.

A. Keep as is (any age)
- Pros: no rerun; most time points covered
- Cons: two outputs use different quote rules; stale quotes can move sums

B. Apply the 5-minute rule, with a 1 to 10 minute sensitivity like the episodes
- Pros: same rule as the episodes
- Cons: rerun; fewer time points, and the sell side is already checked at only about 2% of them

C. Report both: any age as the main number, 5-minute as a second column
- Pros: shows how much stale quotes matter
- Cons: wider table; two numbers per gap limit

Answer: I think I already answered this before in D15, but I'll answer again. Let's do C, and like I said, make a sensititivity table so I can see how quote age impacts the sums.

</details>

<details>
<summary>Batch 6 (2026-11-29): who left a middle-value match - answered</summary>

## D16

**For the 16 matches settled at a middle value, should a signal that was public at the time remove the player who really left?** Example: Inglis v Osaka at the 2026 Australian Open women's settled at a middle value, then Inglis played Swiatek. Under your D14 answer nobody is removed, so the player who left stays in the "still in" list until their own markets close.

What was checked: the Kalshi API has no comments or chat endpoint (0 hits in the OpenAPI spec). Live-only sources (Kalshi chat, news feeds, X which is paid, live-score sites) cannot timestamp the 2025-26 events already on disk; they only help a live collector, which you chose not to run (D5). The Sackmann walkover/retirement flags have no timestamps, so they can verify a removal afterwards but not time it.

A. Remove the player when Kalshi opens the next-round match market naming their opponent, at its open time
- Pros: on disk; no look-ahead; Sackmann walkover flags can check it
- Cons: fails when the next market is late or missing (pairs missing in 9 events); lag of hours

B. Remove the player at the Wikipedia draw-page edit that first marks the match as walkover or retired
- Pros: free timestamped edit history; independent of Kalshi
- Cons: new download and parsing; edit timing unverified; Wikipedia's request etiquette asks for contact details, so a generic client name would be used; CC BY-SA credit needed

C. Remove the player when their own outright market closes or settles No
- Pros: on disk; public Kalshi timestamp; outright rules say a withdrawal resolves No
- Cons: only players with an outright market; close timing relative to the withdrawal is unmeasured

Answer: Let's do B with A as an alternative for players w/o an outright market for now, but I feel like there must be a way to who retires on a given match. Think on it more, quant reseacher.

</details>

<details>
<summary>Batch 5 (2026-11-29): quality-check rules, old quotes, middle-value settlements, August 2025 linking - answered</summary>

Context: the data quality checks on the outright markets (B7) were first run with pass/fail cut-offs the coder chose after seeing the results. That is a look-ahead risk, so the rules below are to be fixed now, before the next run. Debugger findings: most of the failures come from empty order books (best bid 0, best ask 1.00, midpoint 0.50) and from players who are already out (bid 0, wide ask), not from wrong data. One real bug (stale quotes counted after a player was eliminated) is already fixed.

## D11

**How should the "all players' Yes prices add up to about 100%" quality check treat quotes where the bid and ask are far apart?** Example: a player with bid 0 and ask 0.99 has a midpoint of 0.50, which says nothing about their chance. Ten such players add 5.0 to the sum.

Facts after the bug fix: using every quote, the median sum is about 1.0 to 1.2 in most events but the maximum is far above 1.25 in all 33 events (mostly the first minutes after a listing opens, before any quotes exist). Using only quotes with a bid-ask gap under 0.10, the median sum is 0.76 to 1.24, and 25 of 33 events have a median between 0.9 and 1.1.

A. Use only quotes with a bid-ask gap under 0.10; pass if the sum is within 1 plus half the total gap (the best asks must add to at least 1, the best bids to at most 1)
- Pros: pass limit comes from arithmetic, not from the results; removes empty-book quotes.
- Cons: the 0.10 gap is still a chosen number; minutes with few tight quotes are skipped, and the skipped share must be reported.

B. Use all quotes and the same arithmetic limit (1 plus half the total gap), no gap cut
- Pros: no chosen number at all.
- Cons: empty-book quotes make the limit so loose it can barely fail.

C. Report only: show the sum distribution per event with no pass or fail
- Pros: no cut-off to choose; no look-ahead.
- Cons: no pass or fail list of events to exclude.

Answer: Let's do A, but sensitivity test across various values of the gap, from 0.01 to 0.15 at each 0.01 interval. Make a sensitivity table with clear metrics on how many markets are available at that gap, and what the sum turns out to be. Place this in the data visualization folder.

## D12

**How should the "players who lost should trade near zero" check pick the price to test?** Today it uses the last candle of the market. 1,289 of 2,161 settled-No markets fail, but 1,175 of those fail only because the last candle is an empty book after settlement (bid 0, ask at least 0.99). Of the 1,289 failures, 1,162 have an earlier two-sided quote; only 112 of those are above 0.02 and 9 above 0.05.

A. Use the last quote with a bid-ask gap under 0.10; pass if its midpoint is at most 0.02 (one price tick plus a gap)
- Pros: measures the price just before settlement, not the empty book; rule set before the rerun.
- Cons: markets with no tight quote at all are unscored; the check still does not test the spec's timing rule (near zero within a set time of elimination), which needs match data from B5.

B. Keep the last candle rule
- Pros: no change.
- Cons: fails by construction after settlement, so it measures nothing.

C. Wait for match settlement times (B5) and test the price at a fixed time before elimination
- Pros: matches the spec's intent.
- Cons: not runnable until the match download is done; needs a chosen time window.

Answer: Frankly, I don't think this is that important, markets tend to resolve very quickly once a player loses. If this is necessary for other aspects, ask this question again, but I don't think it's really worth exploring. Just do A.

## D14

**When a match market settles at a middle value instead of yes or no, who is out of the tournament?** Example: a walkover or withdrawal settles at 87 cents / 13 cents, which does not say who advanced. The current rule treats the lower value as the loser. In 16 matches that player then appears in a later match (Inglis at the 2026 Australian Open women's settled low against Osaka, then played Swiatek), so a live player is wrongly removed from the "still in" list.

Effect on the buy-Yes episodes: 89 now, about 38 if no one is eliminated by these matches (8 events fall from 51 episodes to 0). Buy-No counts do not change.

A. Nobody is eliminated by a middle-value settlement
- Pros: uses only what was known at the time; no look-ahead; simple.
- Cons: the player who really left stays in the "still in" list until their own markets close, so the buy-Yes test needs one more player to be listed and quoted.

B. The loser is whoever has no later match market in that tournament, eliminated at the settlement time
- Pros: matches who actually left; fewer wrong "still in" players.
- Cons: uses information from after the settlement time (look-ahead); fails when a player has no later market for another reason (a missing first-round pair).

Answer: Do not treat the lower value as the loser; option A (nobody eliminated) applies. Option B uses future data. Follow-up on external signals is D16.

## D15

**How should old quotes count in the eligibility episodes?** Candle rows exist only for minutes with a quote change, so a minute without a row currently reuses the last known bid and ask until the market closes. 93% of quoted player-minutes are reused this way. The median reused quote is 90 minutes old; the 99th percentile is 8.5 days. Of the 2,096 episodes, 1,346 use at least one quote older than 5 minutes (1,300 buy-No, 46 buy-Yes), 379 use one older than 60 minutes, and 366 use only fresh quotes. Whether the data really means "unchanged" cannot be verified from the files.

A. Report both: episodes with every quote fresh (a row in the last 5 minutes) as the main count, and episodes using any older quote as a second count
- Pros: shows how much depends on the assumption; no single result hides it.
- Cons: the 5-minute limit is a chosen number; the main count drops to 366 episodes.

B. Keep the current rule (reuse the last quote until close) as the only count
- Pros: one count, as built; larger numbers.
- Cons: counts violations that may be stale quotes nobody could trade on; most of the count rests on an assumption.

C. Count a quote only on the minute it appears (no reuse)
- Pros: no assumption about quiet minutes.
- Cons: most minutes have no quote, so almost no episodes can form; undercounts anything tradable.

Answer: Do A but sensitivity test across 1-10 minutes, and output a table in data visualizations so I can see how these values chance.

## D13

**Should the August 2025 rescheduled match markets be linked to their tournament by date and draw players?** Example: many Kalshi match markets from 24 August to 2 September 2025 say only "originally scheduled for <date>" and never name the tournament, so the name-based link finds almost none. US Open 2025 therefore shows 4% of its matches on both tours (11 of 252 ATP and 12 of 240 WTA markets carry the name).

Estimate: about 120 matches per tour in that window, out of 127 possible, so about 94% would be recoverable. This is an estimate from the date window, not a verified link. The same date window also holds about 560 ATP and 630 WTA markets with no tournament name that could belong to other events.

A. Link them: date window plus both players in that tournament's draw
- Pros: restores US Open 2025 (2 of the 33 events) to near-full match coverage; uses the draws already on disk.
- Cons: a new linking rule; a wrong link would put another tournament's match in the event; needs a check that no market matches two events.

B. Do not link; treat US Open 2025 as having no usable match data
- Pros: no new rule; no mislink risk.
- Cons: loses 2 of 33 events for anything needing match times (first-ball locks, elimination times), so the event set shrinks and 2 events cannot be used in the field-known test.

C. Link only the matches where the market text or date window gives exactly one possible tournament, and list the rest as unlinked
- Pros: avoids ambiguous links.
- Cons: keeps part of the loss; two rules to explain.

Answer: Don't do any of these yet, first use the internet to see why this might've happened, and use that knowledge to inform your decision.

</details>

<details>
<summary>Batch 4 (2026-11-28): field known, buy-No before full listing - answered</summary>

Closed by your answers: D7 = C (mirror found, see note), D9 = your fee formula (unverified against official docs).
D7 note: the Sackmann repos are 404, but the mirror github.com/Aneeshers/tennis-sackmann-archive (CC BY-NC-SA 4.0, last push 2026-06-25) has WTA players, 2025 and 2026 matches to Roland Garros 2026. WTA results after early June 2026 have no free Sackmann-format source.

## D8 (revised)

**When is the field 'known'?** Your earlier answer: try C (manual release time), each event in its own local time zone, official sources where possible, plus an element of B for withdrawals; brainstorm something better.

Facts: first-round match markets open within hours of the real release (Wimbledon 2026: about 1.5 hours). Release time only binds where listed outrights cover the whole draw: 6 of 33 events. In the other 27, eligibility starts only after unlisted players are eliminated. The real risk is an unlisted replacement (lucky loser or alternate) entering; a slot can change hands only until its occupant's first match starts.

A. Kalshi named-slot time (no external lookup)
- Field known when every slot's occupant has a Kalshi match market open; slots that changed hands (lucky loser, alternate and qualifier markers on Wikipedia) flagged and reported apart.
- Pros: on disk; observable at the time, no look-ahead in timing.
- Cons: lags the real release by hours; bye slots need a proxy; 6 events (no match markets) need a fallback.

B. Manual release time (your C), only for the 6 events where it can bind, each in the event's local time zone, official source, plus slot locks as in A
- Eligibility starts at the later of release time and the time every player still in is listed. Free cross-check: Wikipedia revision history.
- Pros: closest to the true time; 6 lookups, not 33.
- Cons: time-zone and source-quality risk; still needs A's slot data for withdrawals.

C. Slot lock at first ball (your B generalised)
- A player is in the field only once their first match has started (Kalshi close time of that match, a conservative proxy). Eligibility starts when every live slot is locked.
- Pros: no lucky-loser risk by construction; no release time needed; on disk except the 6 fallback events.
- Cons: drops the pre-play window and part of the first two rounds in draws with byes; close-time proxy delays eligibility by about one match.

Answer: Let's do C here and B on the 6 events (where we have a smaller in-depth section that studies these 6 events), it seems the most proper and least likely to have major errors. This is a smaller problem in the total project spec, and likely to not yield much. We can come back to this at some point, but to keep the project progressing, let's do C overall though.

## D10

**Should the "buy No on every player" test be run before every remaining player has an outright market?**

Plain terms. An outright event has one Yes market per player; exactly one player wins. Two tests use all players:
- Buy Yes on every player: profitable if the Yes prices add up to less than 100% (after fees). This only works if every remaining player is listed. If one is missing, the missing player may be the winner and the Yes bets all lose.
- Buy No on every player: profitable if the No prices cost less than they must pay back, which is n minus 1 for n listed players. If an unlisted player wins, all n No bets pay, so the payoff is at least n minus 1 anyway. This test therefore stays riskless even when some players are unlisted.

Your earlier answer on events where not every player is listed (D6, option A) says to run the all-player tests only from the round where every remaining player is listed. The analysis plan currently applies that to both tests.

The other tests are not affected: the two comparing an outright price with a match price or with the other player in the same match, and the top-half versus bottom-half test (its Yes side needs full listing; its No side does not).

A. Keep your earlier answer for both all-player tests
- Pros: one eligibility rule; matches what you answered.
- Cons: throws away early-round minutes where the buy-No test is valid.

B. Apply your earlier answer only to the buy-Yes tests (all players and halves); run the buy-No tests whenever the listed markets are quoted
- Pros: more eligible minutes and more violation episodes; the logic holds without full listing.
- Cons: two eligibility definitions; changes a decision you made.

Answer: Let's actually go back on the d6 decision. Instead, for the buy Yes, test this strategy at every round interval to see how it fares, and this will then validate whether my d6 decision made sense or not. For the buy No, let's do the B suggestion on when the markets are quoted.

</details>

<details>
<summary>Batch 3 (2026-11-27): field known, fee - answered</summary>

## D8

**From when is the field 'known', so the D6=A check (every remaining player listed)
can start?**

Example: the 2026 French Open outrights opened 2026-02-06 but the draw came out in
late May.

A. Earliest Kalshi main-draw first-round match-market open
- Pros: on disk for both tours; cannot be before the release; no lookups.
- Cons: hours to a day after the real release.
- Cons: no match markets before 2025-06-18, so 2025 French Open, Qatar and Dubai
need a fallback.

B. First ball of the main draw (earliest first-round match start)
- Pros: certainly after the release; simplest.
- Cons: drops the whole pre-play window; start times must be extracted.

C. Manual release time per event from official sites or news saved to data/manual/
- Pros: closest to the truth; keeps the pre-play window.
- Cons: 33 lookups; some unavailable; time-zone error risk; source unverified.

Answer: Try to do C, and partition each event with it's own time zone relative to where it is, sourcing should come from official sites if possible. Also with tennis, withdrawls are important, so consider maybe add in an element of B? Try to come up with a better solution though, this seems like a problem that will matter so be thoughtful, and spend time brainstorming. I'm open to hearing another decision on this. 

## D9

**Which fee is used for net-of-cost results if the official Kalshi fee page stays
blocked?**

A. Spec 3.3 formula, labelled unverified
- Pros: net results possible now.
- Cons: breaks the 'verify external details' rule; coefficients could be wrong.

B. Gross results only until verified
- Pros: no unverified input.
- Cons: net test and P9 blocked indefinitely.

C. Fee grid (0, spec formula, 2x spec) as sensitivity
- Pros: shows dependence on fees; no single unverified number.
- Cons: three result sets (more tests); a range, not one answer.

Answer: Fees are as such: for ATP and WTA markets, taker fees are 0.07 to 1.75, and maker fees are 0.02 to 0.44. The formula is round up
(1×0.07×𝐶×𝑃×(1−𝑃)) for takers, and (1×0.0175×𝐶×𝑃×(1−𝑃)).

</details>

<details>
<summary>Batch 2 (2026-11-27): WTA ids and history - answered</summary>

## D7

**Where do WTA player ids and WTA match history come from?**

The Sackmann WTA data repository returns 404 on GitHub. So 387 WTA names in the draws
have no id, and there is no free WTA match-result history on disk for the Elo ratings
(spec 6.5). ATP is fine (370 names, 0 unmatched).

A. Use the Wikipedia article title as the WTA key; results from Wikipedia draws plus
Kalshi settlement
- Pros: no new source; draws already carry it.
- Cons: no history for Elo, so WTA gets a flat or Kalshi-implied prior.
- Cons: not a Sackmann id.

B. Drop WTA from scope (ATP only)
- Pros: ids and Elo history exist for ATP.
- Cons: halves clusters (17 of 33); reverses D3.

C. Look for another free WTA archive (mirror or fork of the Sackmann data)
- Pros: could restore ids and history.
- Cons: unverified existence, licence and currency; costs a search.

Answer: C, Sackmann data

</details>

<details>
<summary>Batch 1 (2026-11-27): agenda, scope, collector, unlisted players - answered</summary>

P0/P1 review is summarised below. Items not listed here are handled without asking:
lint fixes, minimal pytest, fee page retry, in-window recompute, settlement doc.

## P0/P1 findings

- P0 acceptance not met: 0 tests, 8 ruff errors.
- P1 partly met: 103 outright events, 21 usable vs min 10; collector not running;
  fee formula unverified; no settlement doc.
- Usability counts whole market life, not the tournament window.
- Threshold picked after results (4 tried: 91/44/21/14).
- Outrights lack an "Other" market.
- Effective N is about 21 clusters.

## D1

**Which agenda governs the next phases?**

A. PROJECT_SPEC H1-H6 (draw structure)
- Pros: P1 discovery/coverage already built for it.
- Cons: ~21 clusters; needs P2-P5 (draws, Elo, bracket engine, strength fit) first.
- Cons: not in research_questions.md.

B. research_questions Q1/Q2 (calibration)
- Pros: matches the written questions.
- Pros: ATP match data on disk (10,140 markets with candles and trades).
- Pros: thousands of matches as observations.
- Cons: Q1 overlaps the earlier finding that ATP is calibrated.
- Cons: Q2 needs WTA/ITF candles not yet downloaded.

C. Both, Q1/Q2 first
- Pros: reuses match data; spec work continues later.
- Cons: two pipelines; splits time/tokens; more multiple-testing correction.

Answer: A, PROJECT_SPEC. Going forward, ignore research_questions.md.

## D2

**Usability definition for go/no-go (applies to spec work).**

A. Keep 8x24 screen (21 events)
- Pros: already computed; no new code.
- Cons: threshold chosen after seeing results; counts pre-tournament months.

B. Strict 16x24 screen (14 events)
- Pros: conservative; no new code.
- Cons: fewer clusters, lower power; same bias as A.

C. Drop the screen, include all 103 events, liquidity as covariate/visual check
- Pros: no post-hoc threshold; most clusters.
- Cons: thin events add noise; liquidity must be handled later.

Answer: Drop the screen (option 2 from chat): include all outright events; liquidity
is checked later by data visualization, not a gate.

## D3

**Scope (applies to spec work).**

A. ATP+WTA, Slams and 1000s (~21 events)
- Pros: most clusters.
- Cons: mixes best-of-5/best-of-3 (needs kappa_5); two Elo systems.
- Cons: WTA match candles not downloaded.

B. Slams only, both tours (14 events)
- Pros: largest draws, highest liquidity; uniform format within tour.
- Cons: 14 clusters; very low power for wild cluster bootstrap.

C. ATP only (12 events)
- Pros: ATP match candles exist; one Elo system.
- Cons: 12 clusters; still mixes best-of-5/best-of-3.

Answer: A, ATP+WTA

## D4

**When to run the power simulation (spec 10.4), given ~21 clusters.**

A. Now, synthetic data, before P2
- Pros: shows minimum detectable effect before heavy ingestion.
- Pros: can trigger descriptive-only route early.
- Cons: needs a minimal bracket engine early (pulls P4 forward).
- Cons: spreads must come from hourly data.

B. At P7 as the spec says
- Pros: real 1-minute spreads and fitted model.
- Cons: P2-P6 cost spent before power is known.

C. Skip; declare the study descriptive
- Pros: no simulation code.
- Cons: no inferential claims for H2-H4; weaker write-up.

Answer: B, at P7.

## D5

**Live collector (2027 season starts late December).**

A. Run on local machine
- Pros: free; already written and tested.
- Cons: gaps when machine sleeps/offline; some disk use.

B. Free cloud tier
- Pros: continuous uptime.
- Cons: setup work; free-tier limits/terms need checking.
- Cons: credentials/hosting surface.

C. Do not run it
- Pros: no cost or maintenance.
- Cons: no depth data; H1 executable size and H6 capacity unmeasurable.
- Cons: P1 acceptance item stays unmet.

Answer: C, do not run it.

## D6

**How to treat outright events where not every player is listed.**

An outright event is one market per player, e.g. 'Will X win the 2026 French Open?'.
Exactly one player wins, so if every player is listed the Yes prices should sum to
about 100%. But some events do not list every player (e.g. KXFOMEN-26 has 68 markets,
there is no 'Any other player' market). Then the listed prices can sum to, say, 97%,
and the missing 3% may be unlisted players. A sum below 100% is then not a free-money
gap. Question: how should the project treat events where not every player is listed?

A. Test sum-to-100% rules only from the round where every remaining player is listed
- Pros: valid arbitrage logic.
- Cons: drops early rounds, where shocks are most frequent.

B. Rescale prices over listed players plus a modelled share for unlisted
- Pros: keeps early rounds.
- Cons: rules become model-dependent, not model-free.

C. Skip the sum rules, use raw prices, keep only the pairwise rules (a player's win
price cannot exceed their price of reaching an earlier round)
- Pros: no assumption about unlisted players.
- Cons: fewer rules tested; sum-based mispricing is not tested.

Answer: A

</details>
