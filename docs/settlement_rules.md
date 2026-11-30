# Settlement rules (spec 3.4)

Sources: `rules_primary` / `rules_secondary` in saved market JSON (`data/raw/kalshi_tdm/markets_*`, `match_lists`, `data/raw/kalshi/markets_KXATPMATCH_*`), one distinct text per template with player, tournament and year masked; and https://docs.kalshi.com/getting_started/market_settlement.md (fetched 2026-11-27). The Kalshi contract-terms PDF/rulebook was not retrieved; the docs page says nothing on cancellation, void or disputes.

General (docs): "Settlement occurs when a market's outcome is determined"; Yes holders get $1 per contract on a Yes outcome; payouts round to whole cents; "Settlement fees are zero for simple yes/no determinations."

## Outright markets (KXATP, KXWTA, single-tournament series; ~2,170 markets with this text, closes 2026-03 to 2027-10)
- Primary: "If <P> wins the <Y> <T> professional tennis tournament, then the market resolves to Yes."
- Pre-tournament withdrawal, forfeit, walkover (any removal): "If the participant forfeits, withdraws from consideration, or takes any official action that removes them from being able to win the <Y> <T> professional tennis tournament, the market will resolve No for that participant."
- Retirement mid-tournament: covered only by the line above (a player who retires cannot win, so No); no separate text.
- Lucky loser / late entrant: no text. Only listed players have markets; a player not listed has no contract (see D6, no "Other" market).
- Wording differences: curly quotes around No (“No”) in KXAOMEN, KXAOWOMEN, KXFOMEN, KXFOWOMEN, KXIWMEN, KXIWWOMEN (2026-01-29 to 2026-06-07; 222 markets); 3 KXAOWOMEN-26 markets omit "Women's" in the tournament name. 2025 single-tournament series (KXFOMENSINGLES-25, KXFOWOMENSINGLES-25 and similar; 1,345 markets across 19 series incl. some non-outright props, 2025-02 to 2026-09) have an empty `rules_secondary`; their primary reads "If <P> wins the French Open Women's/Men's Singles Championship, then the market resolves to Yes." so the withdrawal rule is not stated there.

## Match markets (KXATPMATCH, KXWTAMATCH)
- Primary: "If <P> wins the <A> vs <B> professional tennis match in the <Y> <T> <Round> after a ball has been played, then the market resolves to Yes."
- Walkover, injury before the match, forfeiture, other cancellation (before the match starts), 9,450 ATP and 9,904 WTA markets: "If the match does not occur (signaled by a ball being played) due to a player injury, walkover, forfeiture, or any other cancellation (all before the match starts), the market will resolve to a fair price in accordance with the rules." The "fair price" is not defined in the saved text.
- Earlier text, 98 ATP and 84 WTA markets (2025-06-18 to 2025-06-24 closes): "If the match is cancelled or not played (due to a player walking over, for example), the market will resolve to 50/50 for both players."
- Retirement after the first ball: no text. "After a ball has been played" makes the match count as started; the saved rules do not say whether a retirement settles to the opponent or to a fair price. Unresolved from the saved text.
- Postponement: "If this match is postponed or delayed, the market will remain open and close after the rescheduled match has finished (within two weeks)."
- Round-advancement format (KXWTAMATCH, 2025-06-22 to 2025-08-01, about 800 markets): primary "If <P> advances past the <round> in the <Y> <T> professional tennis tournament..."; secondary: "If this match is postponed or delayed, the market will remain open and close after the rescheduled game/series has finished (within two years)." (some with the 50/50 sentence above); "wins the final" variants (16 markets). These are the contract type of 2025-06/07 and differ from the 2026 per-match text.

## Differences across series or dates
- Walkover: 50/50 (2025-06) vs "fair price" (later).
- Postponement window: two years (round-advancement text) vs two weeks (per-match text).
- Withdrawal text present for 2026 outrights; absent for 2025 single-tournament outrights.
- Curly vs straight quotes (cosmetic).
