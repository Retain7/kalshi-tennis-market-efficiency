"""Crossed books: buy both players when their asks sum to under $1, or sell both when their bids sum to over $1.

Usage: python -m src.crossed -> data/clean/crossed_books.csv (printed too)
Either pair pays exactly $1 at settlement, so the profit is certain if both fills happen: gross = 1 - (ask_a + ask_b) (or
bid_a + bid_b - 1), minus a taker fee on each leg (`fee()` on 100 contracts, no fee at settlement). Quotes are the
one-minute candle quotes of the two markets (not simultaneous, no depth), so this only SCREENS for the idea.
"""
from pathlib import Path

import pandas as pd

from src.analysis import fee_per_contract
from src.kalshi import load_trades

CLEAN = Path("data/clean")


def filled_in_minute(tape, t, price, buying):
    """Did a real taker trade hit this quote in the minute ending at t? Inputs: one market's tape (kalshi.load_trades), the minute end,
    the quoted price, and whether we would be buying Yes (a taker buying at or below our ask) or selling it (a taker selling at or above our bid)."""
    d = tape[(tape.t > t - pd.Timedelta(minutes=1)) & (tape.t <= t)]
    return ((d.taker_yes & (d.yes <= price)).any() if buying else (~d.taker_yes & (d.yes >= price)).any())


def executable(c, name, ok):
    """Of the profitable minutes, the share where real trades hit BOTH legs at the quoted price or better in that minute (a spot check that the quotes were live).

    buy_both needs a taker buying Yes at or below the ask in each market; sell_both needs a taker selling at or above the bid.
    Inputs: the quote table c, the direction, the profitable-minute mask. Output: (share, minutes checked).
    """
    m = pd.read_csv(CLEAN / "phase1_matches.csv").set_index("event_ticker")
    buying, hits, n = name == "buy_both", 0, 0
    for ev, g in c[ok].groupby("event_ticker", sort=True):
        tape_a, tape_b = load_trades(m.at[ev, "ticker_a"]), load_trades(m.at[ev, "ticker_b"])
        for r in g.itertuples():
            pa, pb = (r.ask_a, r.ask_b) if buying else (r.bid_a, r.bid_b)
            hits += filled_in_minute(tape_a, r.t, pa, buying) and filled_in_minute(tape_b, r.t, pb, buying)
            n += 1
    return hits / n, n


def screen():
    """Per direction (buy_both, sell_both): minutes where the pair is profitable after fees, how many matches, how often it lasts 2+ and 5+ minutes in a row, net cents.

    Dead quotes are dropped first: a market needs a bid above 0, an ask below 1 and bid < ask. Output: DataFrame of two rows.
    """
    c = pd.read_csv(CLEAN / "match_series.csv.gz", parse_dates=["t"], usecols=["event_ticker", "t", "bid_a", "ask_a", "bid_b", "ask_b"]).dropna()
    c = c[c.event_ticker.isin(pd.read_csv(CLEAN / "phase1_matches.csv").event_ticker)]  # the main-analysis matches (no retirements or walkovers)
    c = c.sort_values(["event_ticker", "t"], kind="mergesort").reset_index(drop=True)
    c = c[(c.bid_a > 0) & (c.bid_b > 0) & (c.ask_a < 1) & (c.ask_b < 1) & (c.bid_a < c.ask_a) & (c.bid_b < c.ask_b)].reset_index(drop=True)
    out = []
    for name, a, b, gross in (("buy_both", c.ask_a, c.ask_b, 1 - (c.ask_a + c.ask_b)), ("sell_both", c.bid_a, c.bid_b, c.bid_a + c.bid_b - 1)):
        net = gross - fee_per_contract(a) - fee_per_contract(b)  # dollars per pair, after a taker fee on each leg
        ok = (net > 0).values
        gap = (c.t.diff() != pd.Timedelta(minutes=1)) | (c.event_ticker != c.event_ticker.shift())
        run = pd.Series(ok).groupby((gap | ~pd.Series(ok)).cumsum()).cumsum() * ok  # length of the run of profitable minutes ending here
        net = net[ok] * 100
        out.append({"direction": name, "minutes": len(c), "profitable_minutes": int(ok.sum()), "matches": c.event_ticker[ok].nunique(), "in_a_run_of_2plus": int((run >= 2).sum()),
                    "in_a_run_of_5plus": int((run >= 5).sum()), "median_net_cents": net.median(), "mean_net_cents": net.mean(), "p90_net_cents": net.quantile(.9)})
        out[-1]["share_with_trades_on_both_legs"], out[-1]["minutes_checked"] = executable(c, name, ok)
    return pd.DataFrame(out)


if __name__ == "__main__":
    t = screen()
    t.to_csv(CLEAN / "crossed_books.csv", index=False)
    print(t.round(2).T.to_string())
