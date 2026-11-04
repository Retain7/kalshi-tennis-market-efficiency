"""Load TennisMyLife (TML) ATP results and match Kalshi markets to real matches.

Usage: python -m src.matches   -> writes data/clean/events.csv and data/clean/name_matches.csv
Ratings built from these results live in ratings.py; the serve-statistics history used by the Markov model is built in analysis.py.
"""
import unicodedata
from pathlib import Path

import pandas as pd
from rapidfuzz import fuzz, process

from src.kalshi import load_markets

TML = Path("data/raw/tml")
CLEAN = Path("data/clean")
# TML's 2026 main-draw rows carry a per-match date, but it is only approximate: Kalshi's date
# minus TML's ranged from -4 to +1 days (checked on 2,000 matches). Every other file (older years,
# all qualifying) has one date per tournament: roughly the start, with matches up to 14 days later
# (Slams) and qualifying up to a week earlier. Kalshi's date minus the TML date must fall inside
# the range for the row's date type ("coarse" = one date per tournament).
DAY_RANGE = {False: (-4, 1), True: (-7, 21)}
FUZZY_MIN = 90  # on rapidfuzz token_set_ratio, which treats a name that is a word-subset of another as equal


def norm(name):
    """Normalize a player name: strip accents, lowercase, hyphens/dots to spaces.

    Input: a name string. Output: normalized string, e.g. "Félix Auger-Aliassime" ->
    "felix auger aliassime". Used so Kalshi and TML spellings compare equal.
    """
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return " ".join(s.lower().replace("-", " ").replace(".", " ").replace("'", "").split())


def load_results():
    """Load the saved TML ATP results (2021 onward): main tour plus qualifying.

    Output: DataFrame, one row per match, with `draw` ("main" or "quali"), parsed `date`
    (the match day for per-match-dated rows), `coarse` (True if the file gives only one date per tournament) and normalized `w_norm`/`l_norm` names. Sorted by
    (date, tourney_id, match_num) so row order is stable. Challenger and Futures are not loaded.
    """
    parts = []
    for f, draw in [(f, "main") for f in sorted(TML.glob("20*.csv"))] + [
            (f, "quali") for f in sorted((TML / "quali").glob("*.csv"))]:
        parts.append(pd.read_csv(f, dtype={"tourney_date": str, "tourney_level": str}).assign(draw=draw))
    d = pd.concat(parts, ignore_index=True)
    d["date"] = pd.to_datetime(d.tourney_date, format="%Y%m%d")
    d["coarse"] = d.groupby(["draw", "tourney_id"]).date.transform("nunique") == 1
    d["w_norm"], d["l_norm"] = d.winner_name.map(norm), d.loser_name.map(norm)
    return d.sort_values(["date", "tourney_id", "match_num"], kind="mergesort").reset_index(drop=True)


def build_events():
    """Turn Kalshi markets into one row per match (event) and match each to a TML result.

    Output: (events, names). `events` has one row per Kalshi event with both players, the
    two tickers (`ticker_a` sorts first; `a_won` says whether A's market paid Yes), date,
    settlement type, retirement/walkover flags and the matched TML row, including its date `tml_date` (or blanks). `names`
    is the name-matching table. Matching: exact normalized-name pair within the date range
    for the row's date type; if that fails, each Kalshi name is fuzzy-matched to the closest TML
    name (>= FUZZY_MIN) and the pair retried.
    """
    m = pd.DataFrame(load_markets()).sort_values("ticker", kind="mergesort")
    m["date"] = pd.to_datetime(m.event_ticker.str.extract(r"-(\d\d[A-Z]{3}\d\d)")[0], format="%y%b%d")
    g = m.groupby("event_ticker", sort=True)
    ev = g.agg(date=("date", "first"), n_markets=("ticker", "size"), ticker_a=("ticker", "first"),
               ticker_b=("ticker", "last"), volume=("volume_fp", lambda v: v.astype(float).sum()),
               settle=("settlement_value_dollars", lambda v: tuple(sorted(v.astype(float)))),
               players=("yes_sub_title", tuple), rules=("rules_primary", "first")).reset_index()
    # Kalshi's rule text names the round. "Qualification ..." = qualifying; any other round = main
    # draw; older texts that name only the tournament leave the draw type unknown (None).
    ev["kalshi_draw"] = ev.rules.map(lambda r: "quali" if "Qualif" in str(r) else
                                     None if "professional tennis tournament" in str(r) or not r else "main")
    ev["fair_price_settle"] = ev.settle.map(lambda s: any(0 < x < 1 for x in s))
    yes = m[m.result == "yes"].drop_duplicates("event_ticker").set_index("event_ticker")
    ev["kalshi_winner"] = ev.event_ticker.map(yes.yes_sub_title)
    ev["a_won"] = (ev.event_ticker.map(yes.ticker) == ev.ticker_a).where(ev.kalshi_winner.notna())
    s = load_results()
    tml_names = sorted(set(s.w_norm) | set(s.l_norm))
    lookup = {}
    for i, r in s.iterrows():
        lookup.setdefault(frozenset((r.w_norm, r.l_norm)), []).append(i)
    names, rows = [], []
    for _, e in ev.iterrows():
        idx, n = -1, [norm(p) for p in e.players]
        for method in ("exact", "fuzzy"):
            if method == "fuzzy":  # only reached when the exact pair was not found
                n = [process.extractOne(x, tml_names, scorer=fuzz.token_set_ratio, score_cutoff=FUZZY_MIN) for x in n]
                if None in n:
                    break
                n = [x[0] for x in n]
            cand = [i for i in lookup.get(frozenset(n), [])
                    if DAY_RANGE[s.coarse[i]][0] <= (e.date - s.date[i]).days <= DAY_RANGE[s.coarse[i]][1]]
            if cand:
                # The same pair can meet several times in the window (e.g. Rublev-Tien in Washington
                # then Cincinnati). Prefer the draw type Kalshi states, then the closest date.
                # (pd.notna, not truthiness: a missing draw type is NaN, and NaN is truthy)
                idx = min(cand, key=lambda i: (s.draw[i] != e.kalshi_draw if pd.notna(e.kalshi_draw) else s.draw[i] == "quali",
                                               abs((e.date - s.date[i]).days)))
                names += [(p, n_, method) for p, n_ in zip(e.players, n)]
                break
        rows.append(idx)
    ev["matched"] = pd.Series(rows) >= 0
    keep = ["tourney_id", "tourney_name", "surface", "tourney_level", "round", "best_of", "score", "minutes", "winner_name",
            "loser_name", "draw"]
    s["tml_date"] = s.date
    ev = ev.join(s[keep + ["tml_date"]].reindex(rows).set_index(ev.index))  # index -1 gives blank rows
    # A retirement counts when TML's score string says so; Kalshi pays the quitter No.
    # Walkovers and fair-price settlements are flagged separately.
    sc = ev.score.fillna("")
    ev["retirement"] = sc.str.contains("RET|DEF", case=False)
    ev["walkover"] = sc.str.contains("W/O")
    # Sanity check on the match itself: the player whose market paid Yes must be TML's winner.
    ev["winner_mismatch"] = ev.matched & ev.kalshi_winner.notna() & pd.Series(
        [fuzz.token_set_ratio(norm(str(a)), norm(str(b))) < FUZZY_MIN for a, b in zip(ev.kalshi_winner, ev.winner_name)],
        index=ev.index)
    ev["players"] = ev.players.map(" | ".join)
    ev = ev.drop(columns="rules")
    ev["settle"] = ev.settle.map(lambda t: "/".join(f"{x:.2f}" for x in t))
    return ev, pd.DataFrame(names, columns=["kalshi_name", "tml_name", "method"]).drop_duplicates()


if __name__ == "__main__":
    CLEAN.mkdir(parents=True, exist_ok=True)
    events, names = build_events()
    events.to_csv(CLEAN / "events.csv", index=False)
    names.sort_values(["method", "kalshi_name"], kind="mergesort").to_csv(CLEAN / "name_matches.csv", index=False)
    print(len(events), "events;", int(events.matched.sum()), "matched")
