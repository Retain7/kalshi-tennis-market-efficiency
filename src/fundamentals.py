"""Exploration: patterns in the cleaned data (docs/fundamentals.md explains each chart and table).

Usage: python -m src.fundamentals [imbalance|tiebreaks|cycles|startprice|luck|all]
Writes data/clean/fund_*.csv and figures/fund_*.png. Everything is descriptive or a date-split check (fit on the first
half of the dates, score on the second); nothing here is a trading rule.
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from src.analysis import COLORS, boot_means, fee, interval
from src.flow import movement_table
from src.players import player_matches

CLEAN, FIG = Path("data/clean"), Path("figures")


def matches():
    """The Phase 1 matches table with parsed dates. Output: DataFrame (one row per match)."""
    return pd.read_csv(CLEAN / "phase1_matches.csv", parse_dates=["start", "end"])


def minute_mid():
    """Per match, the combined mid, bid and ask on a one-minute grid (forward-filled). Output: dict event_ticker -> DataFrame."""
    q = pd.read_csv(CLEAN / "match_series.csv.gz", parse_dates=["t"], usecols=["event_ticker", "t", "bid", "ask", "mid"])
    return {k: g.drop_duplicates("t", keep="last").set_index("t")[["bid", "ask", "mid"]] for k, g in q.groupby("event_ticker", sort=True)}


# ---------------------------------------------------------------- 1. volume imbalance
def imbalance():
    """Which matches have lopsided order flow, and does the flow predict price moves there?

    Builds the 5-minute movement table (flow.py). Chart fund_imbalance.png: (left) per-match typical imbalance (mean |imbalance|
    over 5-minute bins in play) against the match's contracts traded, coloured by tournament level; (right) the move
    that follows pressure, by how lopsided the bin was. Table fund_imbalance.csv: next-5/15-minute move in the direction
    of the pressure (cents) by |imbalance| bucket x bin-volume tercile, with match-clustered 95% CIs. Then a gradient-boosting
    model predicts the next 5-minute move from imbalance, volume, past move, price level and time, fitted on the first half of
    the dates and scored (R-squared) on the second half, against a model with the past move only.
    """
    m = matches().dropna(subset=["pre_mid30"])
    flow = pd.read_csv(CLEAN / "flow_5min.csv.gz", parse_dates=["t"])
    mv = movement_table(m, flow).merge(m[["event_ticker", "tourney_level", "surface", "best_of"]], on="event_ticker")
    play = mv[mv.phase == "play"].copy()
    per = play.assign(a=play.imb.abs()).groupby("event_ticker").agg(mean_abs_imb=("a", "mean"), bins=("a", "size"), contracts=("vol", "sum")).join(m.set_index("event_ticker").tourney_level)
    fig, ax = plt.subplots(1, 2, figsize=(13, 5))
    for lvl, c in zip(["G", "M", "500", "250"], COLORS):
        d = per[per.tourney_level == lvl]
        ax[0].scatter(d.contracts, d.mean_abs_imb, s=6, color=c, alpha=0.5, label={"G": "Slam", "M": "Masters", "500": "500", "250": "250"}[lvl])
    ax[0].set_xscale("log"); ax[0].set_xlabel("contracts traded in play (log scale)"); ax[0].set_ylabel("typical |imbalance| (0 = balanced, 1 = one-sided)")
    ax[0].set_title("Which matches have one-sided flow?"); ax[0].legend(frameon=False, fontsize=8); ax[0].spines[["top", "right"]].set_visible(False)
    play["sgn_fwd5"], play["sgn_fwd15"] = np.sign(play.imb) * play.fwd5, np.sign(play.imb) * play.fwd15
    play["imb_bucket"] = pd.cut(play.imb.abs(), [0, .33, .66, 1.0], labels=["balanced (<0.33)", "tilted (0.33-0.66)", "one-sided (>0.66)"], include_lowest=True)
    play["vol_tercile"] = pd.qcut(play.vol, 3, labels=["small bins", "medium bins", "large bins"])
    rows = []
    for (b, v), d in play.groupby(["imb_bucket", "vol_tercile"], observed=True):
        for h in ("fwd5", "fwd15"):
            pt, dr = boot_means(d, {"m": np.ones(len(d), bool)}, boot=300, seed=1, col="sgn_" + h)  # moves are already in cents
            rows.append({"imbalance": str(b), "bin_volume": str(v), "horizon": h, "bins": len(d), "matches": d.event_ticker.nunique(),
                         "cents": pt["m"], "lo": dr["m"].quantile(.025), "hi": dr["m"].quantile(.975)})
    res = pd.DataFrame(rows)
    res.to_csv(CLEAN / "fund_imbalance.csv", index=False)
    piv = res[res.horizon == "fwd5"].pivot(index="imbalance", columns="bin_volume", values="cents")
    ax[1].imshow(piv.values, cmap="RdBu", vmin=-0.3, vmax=0.3, aspect="auto")
    ax[1].set_xticks(range(piv.shape[1]), piv.columns, fontsize=8); ax[1].set_yticks(range(piv.shape[0]), piv.index, fontsize=8)
    for i in range(piv.shape[0]):
        for j in range(piv.shape[1]):
            ax[1].text(j, i, f"{piv.values[i, j]:+.2f}", ha="center", va="center", fontsize=9)
    ax[1].set_title("Next-5-minute move in the direction of the flow (cents)")
    fig.tight_layout(); fig.savefig(FIG / "fund_imbalance.png", dpi=120); plt.close(fig)
    # model check on the second half of the dates
    cut = play.start.median()
    feats = ["imb", "vol", "p0", "past5"]
    play["mins"] = (play.t - play.start).dt.total_seconds() / 60
    tr, te = play[play.start < cut], play[play.start >= cut]
    out = []
    for name, cols in [("past move only", ["past5"]), ("past move + flow + volume + price + time", feats + ["mins"])]:
        g = HistGradientBoostingRegressor(max_depth=3, max_iter=150, learning_rate=0.05, random_state=0).fit(tr[cols], tr.fwd5)
        pred = g.predict(te[cols])
        out.append({"model": name, "r2_second_half": 1 - ((te.fwd5 - pred) ** 2).sum() / ((te.fwd5 - te.fwd5.mean()) ** 2).sum(), "n_test": len(te)})
    return res, pd.DataFrame(out), per



# ---------------------------------------------------------------- 2. tiebreaks
TB_WEIGHT = 2.5  # a tiebreak takes about as long as 2.5 games; used to place set ends in time from the final score


def sets_from_score(score):
    """Parse a TML score from the winner's side into a list of (winner games, loser games, was_tiebreak). Empty list if unparseable."""
    out = []
    for tok in str(score).split():
        mm = pd.Series([tok]).str.fullmatch(r"(\d+)-(\d+)(\(\d+\))?").iloc[0]
        if not mm:
            return []
        a, b = tok.split("(")[0].split("-")
        out.append((int(a), int(b), "(" in tok))
    return out


def tiebreaks():
    """Price paths around the end of each set, tiebreak sets against ordinary sets.

    There are no timestamps for sets, so each set's end is placed in time by spreading the match's known playing minutes
    over the games in the final score (a tiebreak counts as TB_WEIGHT games): good to a few minutes, so jumps are blurred.
    For every set except the last, the combined mid (oriented to the player who WON the set) is read from 25 minutes
    before to 15 minutes after the estimated end. Chart fund_tiebreaks.png shows the average path (relative to 25
    minutes before) for tiebreak sets and other sets, with 95% CIs from resampling matches. Table fund_tiebreaks.csv:
    the lead-up move (-25 to -3 min), the move around the end (-3 to +3), and the drift after (+3 to +10, and +7 to +15 which is
    further from the timing error) in cents,
    plus the average absolute 1-minute move in the lead-up. Orientation by set winner uses the result, so the lead-up
    numbers describe sets that turned out to be won, not something known live; the drift after the end is the
    overreaction question.
    """
    m, mid = matches(), minute_mid()
    offs = np.arange(-25, 16)
    rows = []
    for r in m.itertuples():
        sets = sets_from_score(r.score)
        if len(sets) < 2 or r.event_ticker not in mid or r.minutes != r.minutes:
            continue
        w = np.array([a + b - (1 if tb else 0) + (TB_WEIGHT if tb else 0) for a, b, tb in sets])
        ends = pd.DatetimeIndex(r.start + (r.end - r.start) * (np.cumsum(w) / w.sum()))
        s_ = mid[r.event_ticker].mid
        s_ = s_[~s_.index.duplicated(keep="last")]
        for k, ((a, b, tb), te) in enumerate(zip(sets, ends)):
            if k == len(sets) - 1:
                continue
            grid = pd.DatetimeIndex([te.round("min") + pd.Timedelta(minutes=int(o)) for o in offs])
            p = s_.reindex(s_.index.union(grid)).ffill().reindex(grid).values
            winner_is_a = (a > b) == bool(r.a_won)  # set winner is the match winner when the winner's games are higher
            p = p if winner_is_a else 1 - p
            if np.isnan(p).any() or not (0.03 < p[0] < 0.97):
                continue
            rows.append({"event_ticker": r.event_ticker, "tb": tb, "set_no": k + 1, **{f"o{o}": v * 100 for o, v in zip(offs, p)}})
    d = pd.DataFrame(rows)
    col = lambda o: d[f"o{o}"]
    d["lead"], d["around"], d["after"], d["after_late"] = col(-3) - col(-25), col(3) - col(-3), col(10) - col(3), col(15) - col(7)
    d["lead_abs"] = np.mean([(col(o + 1) - col(o)).abs() for o in range(-25, -3)], axis=0)
    out = []
    for tb, g in d.groupby("tb"):
        for c in ("lead", "around", "after", "after_late", "lead_abs"):
            pt, dr = boot_means(g, {"m": np.ones(len(g), bool)}, boot=500, seed=2, col=c)
            out.append({"set_type": "tiebreak set" if tb else "other set", "measure": c, "sets": len(g), "matches": g.event_ticker.nunique(), "cents": pt["m"], "lo": dr["m"].quantile(.025), "hi": dr["m"].quantile(.975)})
    res = pd.DataFrame(out)
    res.to_csv(CLEAN / "fund_tiebreaks.csv", index=False)
    fig, ax = plt.subplots(figsize=(8, 5))
    for (tb, g), c in zip(d.groupby("tb"), [COLORS[1], COLORS[0]][::-1] if False else [COLORS[0], COLORS[1]]):
        paths = g[[f"o{o}" for o in offs]].sub(g["o-25"], axis=0)
        codes = pd.factorize(g.event_ticker)[0]
        k = codes.max() + 1
        sums, cnt = np.zeros((k, len(offs))), np.bincount(codes, minlength=k)
        np.add.at(sums, codes, paths.values)
        rng = np.random.default_rng(0)
        bs = np.array([sums[i].sum(0) / cnt[i].sum() for i in (rng.integers(0, k, k) for _ in range(300))])
        ax.plot(offs, paths.mean(), color=c, lw=2, label=f"{'tiebreak sets' if tb else 'other sets'} (n={len(g)})")
        ax.fill_between(offs, np.quantile(bs, .025, axis=0), np.quantile(bs, .975, axis=0), color=c, alpha=0.2)
    ax.axvline(0, color="#888", lw=1); ax.set_xlabel("minutes from the estimated end of the set"); ax.set_ylabel("price of the set winner, cents, relative to 25 min before")
    ax.set_title("Price around the end of a set (blurred: set ends are placed from the score)", fontsize=10); ax.legend(frameon=False); ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(FIG / "fund_tiebreaks.png", dpi=120); plt.close(fig)
    return res


# ---------------------------------------------------------------- 3. cycles
def cycles():
    """Is there a repeating (sinusoidal) pattern in the price, and could a buy-low-sell-high rule use it?

    (a) Average power spectrum of the one-minute price changes over the first 60 minutes of play, across matches,
    scaled so pure noise = 1 (chart fund_cycles.png, left; a repeating pattern would be a peak above the band).
    (b) Average autocorrelation of one-minute changes at lags 1-20 minutes (right). (c) Mean reversion: regress
    the next 5-minute change on how far the price is from its trailing 10-minute average. (d) A buy-low-sell-high
    rule: when the mid is at least X cents below (above) its trailing 10-minute mean, buy (sell) at the next minute's
    real ask (bid) and reverse 5 minutes later; taker fee on both legs; skipped if the book is wider than 3 cents;
    5-minute cooldown per match. Tables: fund_cycles.csv (c and d).
    """
    m, mid = matches(), minute_mid()
    spec, acf, regs, trades = [], [], [], []
    cut = m.start.median()
    for r in m.itertuples():
        q = mid.get(r.event_ticker)
        if q is None:
            continue
        g = q.reindex(pd.date_range(r.start - pd.Timedelta(minutes=10), r.end, freq="min")).ffill()
        p = g.mid.values * 100
        i0 = 10
        if len(p) < i0 + 65 or np.isnan(p).any():
            continue
        d = np.diff(p[i0:i0 + 61])  # first 60 minutes of play
        if d.std() > 0 and (p[i0:i0 + 61] > 3).all() and (p[i0:i0 + 61] < 97).all():
            f = np.abs(np.fft.rfft(d - d.mean())) ** 2 / (len(d) * d.var())
            spec.append(f[1:])
            dd = d - d.mean()
            acf.append([np.dot(dd[:-k], dd[k:]) / np.dot(dd, dd) for k in range(1, 21)])
        trail = pd.Series(p).rolling(11).mean().values  # trailing mean including now
        ok = np.arange(len(p)) >= i0 + 10
        t = np.flatnonzero(ok[:-6] & (p[:-6] > 3) & (p[:-6] < 97))
        if len(t):
            regs.append(pd.DataFrame({"event_ticker": r.event_ticker, "x": (p[t] - trail[t]), "y": p[t + 5] - p[t], "start": r.start}))
        # trades at the next minute's real quotes
        bid, ask = g.bid.values, g.ask.values
        x = p - trail
        for X in (2, 3, 5):
            nxt = -99
            for tt in np.flatnonzero(ok[:-7] & (np.abs(x[:-7]) >= X) & (p[:-7] > 3) & (p[:-7] < 97)):
                if tt < nxt or not (0 <= ask[tt + 1] - bid[tt + 1] <= 0.03):
                    continue
                if x[tt] <= -X:  # price low: buy A now, sell later
                    cost, got = ask[tt + 1], bid[tt + 6]
                else:            # price high: buy B now (sell A), close later
                    cost, got = 1 - bid[tt + 1], 1 - ask[tt + 6]
                if np.isnan(cost) or np.isnan(got):
                    continue
                trades.append({"event_ticker": r.event_ticker, "X": X, "half": "first" if r.start < cut else "second", "gross": (got - cost) * 100,
                               "fee": (fee(100, cost) + fee(100, got)) / 100 * 100})
                nxt = tt + 5
    S = np.array(spec); A = np.array(acf)
    rng = np.random.default_rng(0)
    bs = np.array([S[rng.integers(0, len(S), len(S))].mean(0) for _ in range(300)])
    periods = 60 / np.arange(1, S.shape[1] + 1)
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.5))
    ax[0].plot(periods, S.mean(0), color=COLORS[0]); ax[0].fill_between(periods, np.quantile(bs, .025, axis=0), np.quantile(bs, .975, axis=0), color=COLORS[0], alpha=0.25)
    ax[0].axhline(1, color="#888", lw=1); ax[0].set_xscale("log"); ax[0].set_xticks([2, 3, 5, 10, 20, 60], ["2", "3", "5", "10", "20", "60"]); ax[0].minorticks_off(); ax[0].set_xlabel("period, minutes (log scale)"); ax[0].set_ylabel("average power (noise = 1)")
    ax[0].set_title(f"Is the price cyclical? ({len(S)} matches, first 60 min of play)", fontsize=10)
    ba = np.array([A[rng.integers(0, len(A), len(A))].mean(0) for _ in range(300)])
    ax[1].bar(range(1, 21), A.mean(0), color=COLORS[0]); ax[1].errorbar(range(1, 21), A.mean(0), yerr=[A.mean(0) - np.quantile(ba, .025, axis=0), np.quantile(ba, .975, axis=0) - A.mean(0)], fmt="none", color="#444", lw=1)
    ax[1].axhline(0, color="#888", lw=1); ax[1].axhline(-1 / 60, color="#eb6834", lw=1, ls="--"); ax[1].set_xlabel("lag, minutes (dashed: -1/60, the bias that demeaning 60 points creates)"); ax[1].set_ylabel("correlation of 1-minute price changes"); ax[1].set_title("Does a move predict the next moves?", fontsize=10)
    for a in ax:
        a.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(FIG / "fund_cycles.png", dpi=120); plt.close(fig)
    R = pd.concat(regs, ignore_index=True)
    out = []
    for name, d in [("all dates", R), ("first half", R[R.start < cut]), ("second half", R[R.start >= cut])]:
        codes = pd.factorize(d.event_ticker)[0]; k = codes.max() + 1
        X = np.c_[np.ones(len(d)), d.x.values]
        xtx = np.zeros((k, 2, 2)); xty = np.zeros((k, 2))
        np.add.at(xtx, codes, X[:, :, None] * X[:, None, :]); np.add.at(xty, codes, X * d.y.values[:, None])
        sol = lambda w: np.linalg.solve((xtx * w[:, None, None]).sum(0), (xty * w[:, None]).sum(0))[1]
        b = sol(np.ones(k)); bs2 = np.array([sol(np.bincount(rng.integers(0, k, k), minlength=k).astype(float)) for _ in range(300)])
        out.append({"test": "mean reversion slope: next 5-min move per cent away from the 10-min mean", "dates": name, "n": len(d), "value": b, "lo": np.quantile(bs2, .025), "hi": np.quantile(bs2, .975)})
    T = pd.DataFrame(trades)
    T["net"] = T.gross - T.fee
    for (X, half), g in T.groupby(["X", "half"]):
        for c in ("gross", "net"):
            pt, dr = boot_means(g.assign(resid=g[c] / 100), {"m": np.ones(len(g), bool)}, boot=300, seed=3)
            out.append({"test": f"buy-low-sell-high, threshold {X} cents: {c} cents per contract (trades={len(g)})", "dates": half, "n": len(g), "value": pt["m"] * 100, "lo": dr["m"].quantile(.025) * 100, "hi": dr["m"].quantile(.975) * 100})
    res = pd.DataFrame(out)
    res.to_csv(CLEAN / "fund_cycles.csv", index=False)
    return res, S.mean(0), periods



# ---------------------------------------------------------------- 4. start price over time
def startprice():
    """Does beating (or missing) the opening odds run in streaks, or drift over the months?

    Gap = result minus the player's opening price (30 minutes before play): a player priced 70% who wins has gap +30
    points, one who loses has -70, and over many matches the average is 0 if the odds are right. Charts:
    fund_startprice_example.png (the player with most matches: one dot per match, plus the 15-match average, which is
    what start_price_over_time.png shows for every top player), fund_startprice_months.png (average gap of favorites
    by month, with 95% CI) and fund_startprice_streaks.png (average gap of the NEXT match against the average gap over
    the player's previous 5 matches, in deciles). Table fund_startprice.csv: the streak slope and a boosted-tree model
    of the next gap (R-squared on the second half of the dates). Both players of a match appear (mirror images), so
    intervals resample matches.
    """
    rows = player_matches()
    rows["x1"] = rows.groupby("player").resid.shift(1)
    g = rows.groupby("player").resid
    rows["x5"] = g.transform(lambda r: r.shift(1).rolling(5, min_periods=3).mean())
    rows["x10"] = g.transform(lambda r: r.shift(1).rolling(10, min_periods=5).mean())
    rows["n_prior"] = rows.groupby("player").cumcount()
    ex = rows[rows.player == rows.player.value_counts().index[0]].reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(10, 4.5))
    ax.scatter(ex.index + 1, ex.resid * 100, s=10, color=np.where(ex.y == 1, COLORS[2], COLORS[1]), alpha=0.6)
    ax.plot(ex.index + 1, ex.resid.rolling(15).mean() * 100, color=COLORS[0], lw=2, label="average of the last 15 matches")
    ax.axhline(0, color="#888", lw=1); ax.set_xlabel("match number (oldest left)"); ax.set_ylabel("result minus opening price, points")
    ax.set_title(f"{ex.player.iloc[0]}: green = won, orange = lost; height = how much the result beat the odds", fontsize=10); ax.legend(frameon=False)
    ax.spines[["top", "right"]].set_visible(False); fig.tight_layout(); fig.savefig(FIG / "fund_startprice_example.png", dpi=120); plt.close(fig)
    fav = rows[rows.q >= 0.5].assign(month=lambda d: d.date.dt.to_period("M").astype(str))
    out, ms = [], []
    for mth, d in fav.groupby("month"):
        pt, dr = boot_means(d, {"m": np.ones(len(d), bool)}, boot=300, seed=4)
        ms.append((mth, len(d), pt["m"] * 100, dr["m"].quantile(.025) * 100, dr["m"].quantile(.975) * 100))
    ms = pd.DataFrame(ms, columns=["month", "favorites", "gap", "lo", "hi"])
    fig, ax = plt.subplots(figsize=(10, 4.5)); xs = np.arange(len(ms))
    ax.errorbar(xs, ms.gap, yerr=[ms.gap - ms.lo, ms.hi - ms.gap], fmt="o", color=COLORS[0], lw=1)
    ax.axhline(0, color="#888", lw=1); ax.set_xticks(xs, ms.month, rotation=60, fontsize=8); ax.set_ylabel("favorites: win rate minus price, points")
    ax.set_title("Are the opening odds drifting? Average gap of favorites by month, 95% CI", fontsize=10); ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(FIG / "fund_startprice_months.png", dpi=120); plt.close(fig)
    ms.to_csv(CLEAN / "fund_startprice_months.csv", index=False)
    d = rows.dropna(subset=["x5"]).copy()
    d["decile"] = pd.qcut(d.x5, 10, duplicates="drop")
    bins = []
    for b, gg in d.groupby("decile", observed=True):
        pt, dr = boot_means(gg, {"m": np.ones(len(gg), bool)}, boot=300, seed=5)
        bins.append((gg.x5.mean() * 100, pt["m"] * 100, dr["m"].quantile(.025) * 100, dr["m"].quantile(.975) * 100))
    bins = np.array(bins)
    fig, ax = plt.subplots(figsize=(6.5, 5))
    ax.errorbar(bins[:, 0], bins[:, 1], yerr=[bins[:, 1] - bins[:, 2], bins[:, 3] - bins[:, 1]], fmt="o", color=COLORS[0], lw=1)
    ax.axhline(0, color="#888", lw=1); ax.axvline(0, color="#888", lw=1); ax.set_xlabel("average gap over the previous 5 matches, points"); ax.set_ylabel("gap in the next match, points")
    ax.set_title("Does a streak of beating the odds continue? (deciles)", fontsize=10); ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(FIG / "fund_startprice_streaks.png", dpi=120); plt.close(fig)
    # slope with clustered CI, and the model on the second half of the dates
    codes = pd.factorize(d.event_ticker)[0]; k = codes.max() + 1
    X = np.c_[np.ones(len(d)), d.x5.values]
    xtx = np.zeros((k, 2, 2)); xty = np.zeros((k, 2))
    np.add.at(xtx, codes, X[:, :, None] * X[:, None, :]); np.add.at(xty, codes, X * d.resid.values[:, None])
    sol = lambda w: np.linalg.solve((xtx * w[:, None, None]).sum(0), (xty * w[:, None]).sum(0))[1]
    rng = np.random.default_rng(0)
    b = sol(np.ones(k)); bs = np.array([sol(np.bincount(rng.integers(0, k, k), minlength=k).astype(float)) for _ in range(300)])
    dd = rows.dropna(subset=["x1", "x5", "x10"]); cut = dd.date.median()
    cols = ["x1", "x5", "x10", "q", "n_prior"]
    tr, te = dd[dd.date < cut], dd[dd.date >= cut]
    gb = HistGradientBoostingRegressor(max_depth=3, max_iter=100, learning_rate=0.05, random_state=0).fit(tr[cols], tr.resid)
    r2 = lambda pred: 1 - ((te.resid - pred) ** 2).sum() / ((te.resid - te.resid.mean()) ** 2).sum()
    lin = np.polyfit(tr.x5, tr.resid, 1)
    res = pd.DataFrame([{"test": "slope of next gap on previous-5 gap", "value": b, "lo": np.quantile(bs, .025), "hi": np.quantile(bs, .975), "n": len(d)},
                        {"test": "R-squared of next gap, trees, second half", "value": r2(gb.predict(te[cols])), "lo": np.nan, "hi": np.nan, "n": len(te)},
                        {"test": "R-squared of next gap, straight line on previous-5 gap, second half", "value": r2(np.polyval(lin, te.x5)), "lo": np.nan, "hi": np.nan, "n": len(te)}])
    res.to_csv(CLEAN / "fund_startprice.csv", index=False)
    return res, ms


# ---------------------------------------------------------------- 5. luck, with more data and a model
def luck():
    """Is the luck effect stronger with more data, and can all the features together beat the market?

    (a) More data: the same luck/form tests on ALL tour-level TML matches from 2023 on (about 12,000 with 20+ prior
    matches), with the Elo win probability as the baseline instead of the market price (there are no market prices
    before 2025-06). Player A is the alphabetically first name, so A carries no information about who won. This asks
    whether luck predicts results beyond a ratings model. It is set beside the market result from hypotheses_winner.csv:
    the gap between the two is how much of the effect the market has already absorbed. (b) On the Kalshi matches,
    a logistic model and a boosted-tree model with all features plus the market price are fitted on the first half of
    the dates and compared with the market alone by Brier score on the second half. Writes fund_luck.csv.
    """
    from src.ratings import compare, load_tml, logit_fit, sweep
    s = load_tml()
    big = s[s.start >= "2023-01-01"].reset_index(drop=True)
    a_first = big.w < big.l
    t = pd.DataFrame({"event_ticker": big.index.astype(str), "tid": big.tid, "round_order": big.order, "surface": big.surface,
                      "a": np.where(a_first, big.w, big.l), "b": np.where(a_first, big.l, big.w)})
    feat, _ = sweep(s, t, 0.25)
    feat = feat.merge(pd.DataFrame({"event_ticker": big.index.astype(str), "y": a_first.astype(float).values, "start": big.start}), on="event_ticker")
    feat["q"], feat["surface_edge"] = feat.p_elo, feat.da - feat.db
    feat = feat[(feat.na >= 20) & (feat.nb >= 20)]
    names = ["form", "results", "perf", "bp_luck", "tb_luck", "work", "surface_edge"]
    market = pd.read_csv(CLEAN / "hypotheses_winner.csv").set_index("feature")
    rows = []
    for f in names:
        c = compare(feat, f)
        rows.append({"feature": f, "matches_big": c["matches"], "coef_big": c["coef_per_sd"], "lo_big": c["coef_lo"], "hi_big": c["coef_hi"],
                     "coef_market": market.loc[f, "coef_per_sd"], "lo_market": market.loc[f, "coef_lo"], "hi_market": market.loc[f, "coef_hi"]})
    tab = pd.DataFrame(rows)
    d = pd.read_csv(CLEAN / "ratings_features.csv", parse_dates=["start"]).sort_values("start", kind="mergesort").dropna(subset=names)
    lq = np.log(np.clip(d.q, .02, .98) / (1 - np.clip(d.q, .02, .98))).values
    Xf = np.c_[lq, (d[names] / d[names].std()).values]
    y, cut = d.y.values.astype(float), len(d) // 2
    b0, _ = logit_fit(lq[:cut, None], y[:cut]); b1, _ = logit_fit(Xf[:cut], y[:cut])
    brier = lambda p: ((p - y[cut:]) ** 2).mean()
    sig = lambda z: 1 / (1 + np.exp(-z))
    from sklearn.ensemble import HistGradientBoostingClassifier
    gbc = HistGradientBoostingClassifier(max_depth=3, max_iter=100, learning_rate=0.03, random_state=0).fit(np.c_[lq, d[names].values][:cut], y[:cut])
    ml = pd.DataFrame([{"model": "market price only", "brier_second_half": brier(sig(b0[0] * lq[cut:])), "matches_test": len(y) - cut},
                       {"model": "market + all seven features (logistic)", "brier_second_half": brier(sig(Xf[cut:] @ b1)), "matches_test": len(y) - cut},
                       {"model": "market + all seven features (boosted trees)", "brier_second_half": brier(gbc.predict_proba(np.c_[lq, d[names].values][cut:])[:, 1]), "matches_test": len(y) - cut}])
    tab.to_csv(CLEAN / "fund_luck.csv", index=False); ml.to_csv(CLEAN / "fund_luck_model.csv", index=False)
    return tab, ml


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what in ("imbalance", "all"):
        r, ml, per = imbalance()
        print(r.round(3).to_string()); print(ml.round(4).to_string()); print(per.groupby("tourney_level").mean_abs_imb.describe().round(2))
    if what in ("tiebreaks", "all"):
        print(tiebreaks().round(2).to_string())
    if what in ("startprice", "all"):
        r, ms = startprice(); print(r.round(4).to_string()); print(ms.round(2).to_string())
    if what in ("luck", "all"):
        t, ml = luck(); print(t.round(3).to_string()); print(ml.round(5).to_string())
    if what in ("cycles", "all"):
        res, sp, per_ = cycles(); print(res.round(3).to_string()); print("spectrum range", sp.min().round(2), sp.max().round(2), "peak period", per_[sp.argmax()].round(1))
