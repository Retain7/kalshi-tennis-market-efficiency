"""Phase 1 follow-ups: calibration per player (start vs end of match, and over time) and the "reversal" deep dive.

Usage: python -m src.players  -> writes data/clean/player_*.csv, data/clean/reversal_*.csv and figures/player_*.png
Everything reuses the jump events from src/events.py (decisions D21/D23) and the same bootstrap idea: resample whole matches.
"""
import glob
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from src.analysis import COLORS, PRIMARY, fee

CLEAN, FIG = Path("data/clean"), Path("figures")
TOP_RANK, MIN_MATCHES = 40, 15  # "top 40": median ATP rank over the Kalshi period; at least 15 matches in the dataset
EARLY, LATE = 1 / 3, 2 / 3  # share of the match's playing time: first third vs last third (D25)
ROLL = 15  # matches in the rolling window of the over-time chart
BOOT = 1000


def player_rows(size_cut=PRIMARY["size_cut"], window=PRIMARY["window"], delay=PRIMARY["delay"]):
    """One row per (jump, player in the match): the price and result from THAT player's point of view.

    Output columns: event_ticker, t, player, q (the player's price `delay` seconds after detection), y (1 if
    he won), resid = y - q, frac (share of the match's play time elapsed when the jump was detected), date.
    A jump is detected for whoever gained; the opponent's price is 1-q and his result 1-y, so every jump gives two
    rows with opposite residuals. Needs the same matches table as Phase 1 (names come from TML).
    """
    m = pd.read_csv(CLEAN / "phase1_matches.csv", parse_dates=["start", "end"])
    j = pd.read_csv(CLEAN / "jump_events.csv.gz")
    j = j[(j.size_cut == size_cut) & (j.window == window)].merge(
        m[["event_ticker", "a_won", "winner_name", "loser_name", "start", "end", "start_method"]], on="event_ticker")
    a = np.where(j.a_won, j.winner_name, j.loser_name)  # player A's name, from who won
    b = np.where(j.a_won, j.loser_name, j.winner_name)
    gain, other = np.where(j.up, a, b), np.where(j.up, b, a)
    q = j[f"q{delay}"]
    base = j[["event_ticker", "t"]].assign(frac=j.mins_in / ((j.end - j.start).dt.total_seconds() / 60))
    rows = pd.concat([base.assign(player=gain, q=q, y=j.y), base.assign(player=other, q=1 - q, y=1 - j.y)], ignore_index=True)
    rows["resid"] = rows.y - rows.q
    # Price-only test (no match result needed): how the player's price moves from 30 s to 180 s after detection.
    # If the price is a fair bet (a martingale) this averages 0; it is far less noisy than the win/lose test.
    dq = j.q180 - j.q30
    rows["dq"] = pd.concat([dq, -dq], ignore_index=True)
    rows["date"] = pd.to_datetime(rows.t).dt.floor("D")
    return rows.sort_values(["player", "t", "event_ticker"], kind="mergesort").reset_index(drop=True)


def ranks():
    """Median ATP rank of each player over matches since 2025-06 (TML 2025-26 files). Output: Series indexed by name."""
    t = pd.concat([pd.read_csv(f, usecols=["winner_name", "loser_name", "winner_rank", "loser_rank", "tourney_date"])
                   for f in sorted(glob.glob("data/raw/tml/202[56].csv"))])
    r = pd.concat([t[["winner_name", "winner_rank", "tourney_date"]].set_axis(["n", "rk", "d"], axis=1),
                   t[["loser_name", "loser_rank", "tourney_date"]].set_axis(["n", "rk", "d"], axis=1)])
    return r[r.d >= 20250601].groupby("n").rk.median()


def serve_profile():
    """Per-player serve style from TML 2025-26 matches: share of serve points won, aces and double faults per serve point."""
    t = pd.concat([pd.read_csv(f) for f in sorted(glob.glob("data/raw/tml/202[56].csv"))]).dropna(subset=["w_svpt", "l_svpt"])
    side = lambda w, who: t[[f"{who}_name", f"{w}_svpt", f"{w}_1stWon", f"{w}_2ndWon", f"{w}_ace", f"{w}_df"]].set_axis(["n", "sv", "w1", "w2", "ace", "df"], axis=1)
    x = pd.concat([side("w", "winner"), side("l", "loser")]).groupby("n").sum()
    return pd.DataFrame({"serve_won": (x.w1 + x.w2) / x.sv, "ace_rate": x.ace / x.sv, "df_rate": x.df / x.sv})


def boot_means(rows, parts, boot=BOOT, seed=0, col="resid"):
    """Mean residual for each named subset of rows, with match-clustered bootstrap draws.

    Inputs: rows (needs event_ticker and the column `col`, resid by default); parts = {name: boolean mask over rows}. Whole matches are resampled
    (one match has several correlated jumps and one result). Output: (point, draws) where point is a dict of
    means and draws a DataFrame (boot x parts) of resampled means; use draws.quantile for intervals and
    column arithmetic (e.g. late - early) for differences on the same resamples.
    """
    ids, codes = np.unique(rows.event_ticker.values, return_inverse=True)
    k, rng = len(ids), np.random.default_rng(seed)
    s = {n: np.bincount(codes, rows[col].values * mk, k) for n, mk in parts.items()}
    c = {n: np.bincount(codes, mk.astype(float), k) for n, mk in parts.items()}
    idx = rng.integers(0, k, (boot, k))
    with np.errstate(invalid="ignore", divide="ignore"):
        draws = pd.DataFrame({n: s[n][idx].sum(1) / c[n][idx].sum(1) for n in parts})
        point = {n: s[n].sum() / c[n].sum() for n in parts}
    return point, draws


def interval(point, draws):
    """Turn boot_means output into a table: mean and 95% CI per part, in cents."""
    return pd.DataFrame({"mean": pd.Series(point) * 100, "lo": draws.quantile(.025) * 100, "hi": draws.quantile(.975) * 100})


def heterogeneity(rows, players, perms=2000, seed=0, col="resid"):
    """Do players differ in calibration more than chance allows?

    Statistic: the sum over players of (mean residual / its clustered standard error)^2, and the spread (standard
    deviation) of player mean residuals. Null: no player effect. Each match's jumps are given a random sign flip
    (both players in the match flip together, since their residuals are exact opposites), which keeps the real
    jump counts and clustering. Output: dict with the observed statistics and permutation p-values.
    """
    r = rows[rows.player.isin(players)]
    pm = r.groupby(["event_ticker", "player"], sort=True)[col].agg(["sum", "size"]).reset_index()
    mi, pi = pd.factorize(pm.event_ticker)[0], pd.factorize(pm.player)[0]
    onehot = np.eye(pi.max() + 1)[pi]
    N = onehot.T @ pm["size"].values
    s, n = pm["sum"].values, pm["size"].values

    def stat(flip):
        S = flip * s
        mean = (S @ onehot) / N
        se = np.sqrt(((S - mean[pi] * n) ** 2) @ onehot) / N
        return np.array([np.nansum((mean / se) ** 2), np.std(mean)])
    obs = stat(np.ones(len(s)))
    rng = np.random.default_rng(seed)
    null = np.array([stat(rng.choice([-1.0, 1.0], mi.max() + 1)[mi]) for _ in range(perms)])
    return {"players": len(players), "chi2": obs[0], "chi2_null_median": np.median(null[:, 0]), "p_chi2": (null[:, 0] >= obs[0]).mean(),
            "sd_cents": obs[1] * 100, "sd_null_cents_median": np.median(null[:, 1]) * 100, "p_sd": (null[:, 1] >= obs[1]).mean()}


def player_table(rows, players, rk, prof, col="resid"):
    """Per-player calibration overall, in the first third and in the last third of the match.

    Output: DataFrame, one row per player, with matches, events, rank, and residual means in cents with 95% CIs
    for all / early / late and for late minus early (same bootstrap draws, so the difference interval is valid).
    """
    out = []
    for p in players:
        r = rows[rows.player == p]
        parts = {"all": r.frac.notna(), "early": r.frac < EARLY, "late": r.frac >= LATE}
        pt, dr = boot_means(r, parts, seed=1, col=col)
        dr["diff"], pt["diff"] = dr.late - dr.early, pt["late"] - pt["early"]
        t = interval(pt, dr)
        row = {"player": p, "rank": rk[p], "matches": r.event_ticker.nunique(), "events": len(r), "early_events": int(parts["early"].sum()),
               "late_events": int(parts["late"].sum())}
        for part in t.index:
            row.update({f"{part}": t.loc[part, "mean"], f"{part}_lo": t.loc[part, "lo"], f"{part}_hi": t.loc[part, "hi"]})
        out.append(row)
    out = pd.DataFrame(out).sort_values(["rank", "player"], kind="mergesort").reset_index(drop=True)
    out["events_per_match"] = out.events / out.matches
    return out.merge(prof, left_on="player", right_index=True, how="left")


def drift_table(rows, players, col="resid"):
    """Per player: residual per match in date order, rolling mean over ROLL matches, and a linear trend test.

    Output: (rolling, trend). rolling has player, match_no, date, roll (cents); trend has player, slope_per_10_matches
    (cents) and its t-statistic from OLS of the match residual on match number.
    """
    roll, trend = [], []
    for p in players:
        r = rows[rows.player == p].groupby("event_ticker").agg(date=("date", "first"), s=(col, "sum"), n=(col, "size")).sort_values(
            ["date"], kind="mergesort").reset_index()
        r["match_no"] = np.arange(1, len(r) + 1)
        r["roll"] = r.s.rolling(ROLL, min_periods=ROLL).sum() / r.n.rolling(ROLL, min_periods=ROLL).sum() * 100
        roll.append(r.assign(player=p)[["player", "match_no", "date", "roll"]])
        y = r.s / r.n * 100
        x = r.match_no - r.match_no.mean()
        b = (x * y).sum() / (x ** 2).sum()
        se = np.sqrt(((y - y.mean() - b * x) ** 2).sum() / (len(r) - 2) / (x ** 2).sum())
        trend.append({"player": p, "matches": len(r), "slope_per_10_matches": b * 10, "t": b / se})
    return pd.concat(roll, ignore_index=True), pd.DataFrame(trend)


KINDS = {"": ("resid", "win/lose calibration: average of (result - price)", "right = won more often than the price said"),
         "price_": ("dq", "price-path test: average price change from 30 s to 180 s after a jump", "right = price kept rising for him")}


def plot_players(tabs, rolls):
    """Figures per test kind (see KINDS): <kind>player_start_vs_end.png (dot plot) and <kind>player_over_time.png (small multiples)."""
    for kind, (col, title, hint) in KINDS.items():
        tab, roll = tabs[kind], rolls[kind]
        fig, ax = plt.subplots(figsize=(8, 11))
        y = np.arange(len(tab))[::-1]
        for off, c, lab, k in [(0.18, COLORS[0], "first third of match", "early"), (-0.18, COLORS[1], "last third of match", "late")]:
            ax.errorbar(tab[k], y + off, xerr=[tab[k] - tab[f"{k}_lo"], tab[f"{k}_hi"] - tab[k]], fmt="o", ms=4, lw=1, color=c, label=lab)
        ax.axvline(0, color="#888", lw=1)
        ax.set_yticks(y, [f"{p} ({int(r)})" for p, r in zip(tab.player, tab["rank"])], fontsize=8)
        ax.set_xlabel(f"cents  ({hint})")
        ax.set_title(f"{title}\nby player, first vs last third of play; 95% CI resampling whole matches", fontsize=9)
        ax.legend(loc="lower right", frameon=False, fontsize=8)
        ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout(); fig.savefig(FIG / f"{kind}player_start_vs_end.png", dpi=130); plt.close(fig)

        names = list(tab.player)
        fig, axes = plt.subplots(5, 8, figsize=(22, 12), sharey=True)
        lim = np.nanpercentile(np.abs(roll.roll), 100)
        for a, p in zip(axes.flat, names):
            r = roll[roll.player == p]
            a.axhline(0, color="#888", lw=0.8)
            a.plot(r.match_no, r.roll, color=COLORS[0], lw=1.4)
            a.set_title(f"{p} ({int(tab.set_index('player').loc[p, 'rank'])})", fontsize=8)
            a.set_ylim(-lim, lim); a.tick_params(labelsize=7); a.spines[["top", "right"]].set_visible(False)
        for a in list(axes.flat)[len(names):]:
            a.axis("off")
        fig.suptitle(f"{title}, cents, rolling over the last {ROLL} matches (x = match number, oldest left)", fontsize=11)
        fig.tight_layout(); fig.savefig(FIG / f"{kind}player_over_time.png", dpi=110); plt.close(fig)


def run_players():
    """Run the per-player study for both test kinds: tables, heterogeneity tests, style correlations, figures.

    Writes player_calibration.csv / price_player_calibration.csv (one row per top player), player_rolling.csv,
    player_heterogeneity.csv and player_style_corr.csv, plus the four figures.
    """
    rk, prof = ranks(), serve_profile()
    rows = player_rows()
    n = rows.groupby("player").event_ticker.nunique()
    top = sorted(p for p in n.index if n[p] >= MIN_MATCHES and rk.get(p, 999) <= TOP_RANK)
    allp = sorted(p for p in n.index if n[p] >= MIN_MATCHES)
    r5, het, corr, tabs, rolls = player_rows(size_cut=5), [], [], {}, {}
    for kind, (col, *_) in KINDS.items():
        tab = player_table(rows, top, rk, prof, col)
        roll, trend = drift_table(rows, top, col)
        tabs[kind], rolls[kind] = tab, roll.assign(kind=kind)
        tab.merge(trend[["player", "slope_per_10_matches", "t"]], on="player").to_csv(CLEAN / f"{kind}player_calibration.csv", index=False)
        for name, d, pl in [("top 40, 8c", rows, top), (f"all players with >= {MIN_MATCHES} matches, 8c", rows, allp), ("top 40, 5c", r5, top),
                            ("top 40, last third only", rows[rows.frac >= LATE], top), ("top 40, first third only", rows[rows.frac < EARLY], top)]:
            het.append({"test": col, "set": name, **heterogeneity(d, pl, col=col)})
        sig = int(((tab.all_lo > 0) | (tab.all_hi < 0)).sum())
        print(f"[{col}] {len(top)} players; individually 'significant' overall: {sig} (about {0.05 * len(top):.1f} expected by chance); trend |t|>2: {int((trend.t.abs() > 2).sum())}")
        print(f"   median player CI half-width (cents): {((tab.all_hi - tab.all_lo) / 2).median():.1f}")
        for v in ["serve_won", "ace_rate", "df_rate", "events_per_match", "rank"]:
            rho, pv = spearmanr(tab[v], tab["all"], nan_policy="omit")
            corr.append({"test": col, "variable": v, "rho": rho, "p": pv})
    pd.concat(rolls.values()).to_csv(CLEAN / "player_rolling.csv", index=False)
    pd.DataFrame(het).to_csv(CLEAN / "player_heterogeneity.csv", index=False)
    pd.DataFrame(corr).to_csv(CLEAN / "player_style_corr.csv", index=False)
    plot_players(tabs, {k: v for k, v in rolls.items()})
    print(pd.DataFrame(het).round(3).to_string()); print(pd.DataFrame(corr).round(3).to_string())


# ----- reversal deep dive -----

def reversal_events():
    """All jump events (every setting) with match features and a three-way label of what came before.

    prev = "reversal" (previous jump in the same match and setting was in the opposite direction within 12 minutes),
    "same" (previous jump same direction within 12 minutes) or "fresh" (no jump in the previous 12 minutes). Residual
    columns r<delay> = y - q<delay> (cents are applied later). Also adds minutes since the previous jump, date half
    (split at the median date: first half = "train", second = "test") and match volume tercile.
    """
    m = pd.read_csv(CLEAN / "phase1_matches.csv", parse_dates=["start"])[["event_ticker", "start", "surface", "best_of", "win_volume", "tourney_level"]]
    j = pd.read_csv(CLEAN / "jump_events.csv.gz", parse_dates=["t"]).merge(m, on="event_ticker")
    j = j.sort_values(["size_cut", "window", "event_ticker", "t"], kind="mergesort")
    g = j.groupby(["size_cut", "window", "event_ticker"], sort=False)
    j["gap_min"] = g.t.diff().dt.total_seconds() / 60
    j["prev"] = np.where(j.gap_min.isna() | (j.gap_min > 12), "fresh", np.where(j.up != g.up.shift(), "reversal", "same"))
    for d in (30, 60, 120, 180):
        j[f"r{d}"] = j.y - j[f"q{d}"]
    j["prev_class"] = np.where((j.prev == "reversal") & (j.gap_min >= 3), "reversal_3plus", j.prev)  # excludes quick wobbles within 3 minutes
    j["half"] = np.where(j.start < j.start.median(), "train (first half of dates)", "test (second half)")
    j["vol"] = pd.qcut(j.win_volume, 3, labels=["low volume", "mid volume", "high volume"])
    return j


def run_reversals():
    """Reversal deep dive. Writes reversal_sweep.csv, reversal_splits.csv, reversal_economics.csv and prints a summary.

    1. Sweep: residual of each prev-class at every (size, window, delay), with match-clustered CI.
    2. Splits at the primary setting for reversals: date half (train/test), time in match, gap since previous
       jump, jump size, price level, volume, surface, format.
    3. Economics: betting against the gainer after a reversal, with the taker fee formula and an assumed extra cost.
    """
    j = reversal_events()
    sweep = []
    for (s, w), d in j.groupby(["size_cut", "window"]):
        for delay in (30, 60, 120, 180):
            x = d.assign(resid=d[f"r{delay}"])
            pt, dr = boot_means(x, {c: ((x.prev == c) if c != "reversal_3plus" else (x.prev_class == c)).values for c in ("reversal", "reversal_3plus", "same", "fresh")}, boot=300, seed=2)
            t = interval(pt, dr).reset_index(names="prev").assign(size_cut=s, window=w, delay=delay)
            t["n"] = [int(((x.prev == c) if c != "reversal_3plus" else (x.prev_class == c)).sum()) for c in t.prev]
            sweep.append(t)
    sweep = pd.concat(sweep, ignore_index=True)
    sweep.to_csv(CLEAN / "reversal_sweep.csv", index=False)
    for c in ("reversal", "reversal_3plus"):
        rv = sweep[sweep.prev == c]
        print(c, "settings with CI below 0:", int((rv.hi < 0).sum()), "of", len(rv), "| above 0:", int((rv.lo > 0).sum()))
    print("same-direction settings with CI below 0:", int(((sweep.prev == 'same') & (sweep.hi < 0)).sum()), "| fresh below 0:", int(((sweep.prev == 'fresh') & (sweep.hi < 0)).sum()))

    p = j[(j.size_cut == PRIMARY["size_cut"]) & (j.window == PRIMARY["window"])].assign(resid=lambda d: d[f"r{PRIMARY['delay']}"])
    r = p[p.prev_class == "reversal_3plus"].copy()  # the break-back-like reversals; quick wobbles within 3 minutes show nothing
    splits = {"half": r.half, "time in match": pd.cut(r.mins_in, [0, 30, 60, 90, 1e4], labels=["0-30", "30-60", "60-90", "90+"]),
              "minutes since previous jump": pd.cut(r.gap_min, [0, 3, 6, 12], labels=["0-3", "3-6", "6-12"]),
              "peak size (cents)": pd.cut(r.peak_size, [0, 10, 14, 100], labels=["8-10", "10-14", "14+"]),
              "price before jump": pd.cut(r.q0, [0, .35, .5, .65, 1], labels=["<35", "35-50", "50-65", ">65"]),
              "volume": r.vol, "surface": r.surface, "format": "best-of-" + r.best_of.astype(int).astype(str)}
    out = []
    for name, lab in splits.items():
        for lv in pd.Series(lab).dropna().unique():
            x = r[(lab == lv).values]
            pt, dr = boot_means(x, {"m": np.ones(len(x), bool)}, seed=3)
            t = interval(pt, dr).iloc[0]
            out.append({"split": name, "level": str(lv), "n": len(x), "matches": x.event_ticker.nunique(), "resid": t["mean"], "lo": t.lo, "hi": t.hi,
                        "drift": ((x[f"q{PRIMARY['delay']}"] - x.q0).mean()) * 100})
    sp = pd.DataFrame(out)
    sp.to_csv(CLEAN / "reversal_splits.csv", index=False)
    print(sp.round(2).to_string())

    # Economics: the reversal gainer is over-priced by `resid`; bet against him by buying the other side at 1-q.
    # Profit per contract = q - y (so mean = -resid). Taker fee from fee() on a large order (no one-cent rounding
    # penalty); extra = assumed half-spread/slippage in cents.
    # Price-only version: buy the other side 30 s after detection and sell it 180 s later (profit q30 - q180), two fills.
    exit_ = r.q30 - r.q180
    pt, dr = boot_means(r.assign(resid=exit_), {"m": np.ones(len(r), bool)}, seed=4)
    ex = interval(pt, dr).iloc[0]
    q = r[f"q{PRIMARY['delay']}"]
    gross = -r.resid.mean() * 100
    taker = np.mean([fee(100, 1 - x) / 100 for x in q]) * 100
    maker = np.mean([fee(100, 1 - x, maker=True) / 100 for x in q]) * 100
    eco = pd.DataFrame([{"gross_cents": gross, "taker_fee_cents": taker, "maker_fee_cents": maker, "net_taker_cents_no_spread": gross - taker,
                         "net_taker_cents_half_cent_spread": gross - taker - 0.5, "net_maker_cents_if_filled": gross - maker, "events": len(r),
                         "fade_exit_gross_cents": ex["mean"], "fade_exit_lo": ex.lo, "fade_exit_hi": ex.hi,
                         "fade_exit_taker_fees_cents": np.mean([(fee(100, 1 - a) + fee(100, 1 - b)) / 100 for a, b in zip(r.q30, r.q180)]) * 100}])
    eco.to_csv(CLEAN / "reversal_economics.csv", index=False)
    print(eco.round(3).T.to_string())
    return sweep, sp


if __name__ == "__main__":
    run_players()
    run_reversals()


# ----- pre-match and late-match price vs win rate, per player (the plain calibration question) -----

LATE_AT = 2 / 3  # "late" price is read this share of the way through the playing time (uses the ex-post end, D23)


def match_price_rows():
    """One row per (match, player): his price at the START of play and LATE in the match, and whether he won.

    Start price = combined mid 30 minutes before the estimated start (known live). Late price = the 10-second tape
    price two-thirds of the way through play (ex-post timing). Output columns: event_ticker, player, date, q0 / q1
    (start / late price of the player), y, resid0 / resid1 (y - q), and for pooled use the same for both sides.
    """
    m = pd.read_csv(CLEAN / "phase1_matches.csv", parse_dates=["start", "end"]).dropna(subset=["pre_mid30"])
    tape = pd.read_csv(CLEAN / "tape_10s.csv.gz", parse_dates=["t"])
    ser = {k: g.set_index("t").p for k, g in tape.groupby("event_ticker", sort=True)}
    at = lambda r: (lambda x: x.iloc[-1] if len(x) else np.nan)(ser[r.event_ticker][:r.start + (r.end - r.start) * LATE_AT]) if r.event_ticker in ser else np.nan  # NaN if no trade yet
    m["late"] = [at(r) for r in m.itertuples()]
    a = np.where(m.a_won, m.winner_name, m.loser_name)
    b = np.where(m.a_won, m.loser_name, m.winner_name)
    base = m[["event_ticker"]].assign(date=m.start.dt.floor("D"))
    ya = m.a_won.astype(float)
    rows = pd.concat([base.assign(player=a, q0=m.pre_mid30, q1=m.late, y=ya), base.assign(player=b, q0=1 - m.pre_mid30, q1=1 - m.late, y=1 - ya)], ignore_index=True)
    rows["resid0"], rows["resid1"] = rows.y - rows.q0, rows.y - rows.q1
    return rows.dropna().sort_values(["player", "date", "event_ticker"], kind="mergesort").reset_index(drop=True)


def run_match_price():
    """Pooled and per-player calibration of the start price and the late price. Writes match_price_*.csv and two figures."""
    rk, rows = ranks(), match_price_rows()
    n = rows.groupby("player").size()
    top = sorted(p for p in n.index if n[p] >= MIN_MATCHES and rk.get(p, 999) <= TOP_RANK)
    # pooled: by price bucket, using each match once per side (a 60% player and his 40% opponent are mirror images, so use the favorite side only)
    fav = rows[rows.q0 >= 0.5].assign(bucket=lambda d: pd.cut(d.q0, [.5, .6, .7, .8, .9, 1.0]))
    pool = []
    for k, (q, tag) in enumerate([("q0", "start"), ("q1", "late")]):
        f = rows[rows[q] >= 0.5].assign(bucket=lambda d: pd.cut(d[q], [.5, .6, .7, .8, .9, 1.0]), resid=lambda d: d.y - d[q])
        for b, d in f.groupby("bucket", observed=True):
            pt, dr = boot_means(d, {"m": np.ones(len(d), bool)}, seed=5)
            t = interval(pt, dr).iloc[0]
            pool.append({"time": tag, "favorite_price": str(b), "matches": len(d), "avg_price": d[q].mean(), "win_rate": d.y.mean(), "gap_cents": t["mean"], "lo": t.lo, "hi": t.hi})
    pool = pd.DataFrame(pool); pool.to_csv(CLEAN / "match_price_buckets.csv", index=False)
    out = []
    for p in top:
        r = rows[rows.player == p]
        pt, dr = boot_means(r.assign(resid=r.resid0), {"m": np.ones(len(r), bool)}, seed=6)
        pt1, dr1 = boot_means(r.assign(resid=r.resid1), {"m": np.ones(len(r), bool)}, seed=6)
        a, b = interval(pt, dr).iloc[0], interval(pt1, dr1).iloc[0]
        out.append({"player": p, "rank": rk[p], "matches": len(r), "avg_start_price": r.q0.mean(), "win_rate": r.y.mean(), "start": a["mean"], "start_lo": a.lo, "start_hi": a.hi,
                    "late": b["mean"], "late_lo": b.lo, "late_hi": b.hi})
    tab = pd.DataFrame(out).sort_values(["rank", "player"], kind="mergesort").reset_index(drop=True)
    tab.to_csv(CLEAN / "match_price_players.csv", index=False)
    het = []
    for c in ("resid0", "resid1"):
        d = rows.assign(resid=rows[c])
        h = heterogeneity(d.assign(event_ticker=d.event_ticker), top, col="resid")
        het.append({"price": c, **h})
    pd.DataFrame(het).to_csv(CLEAN / "match_price_heterogeneity.csv", index=False)
    roll, trend = drift_table(rows.assign(resid=rows.resid0), top)
    roll.to_csv(CLEAN / "match_price_rolling.csv", index=False)
    # figures
    fig, ax = plt.subplots(figsize=(8, 11)); y = np.arange(len(tab))[::-1]
    for off, c, k, lab in [(0.18, COLORS[0], "start", "price at start of play"), (-0.18, COLORS[1], "late", "price two-thirds through")]:
        ax.errorbar(tab[k], y + off, xerr=[tab[k] - tab[f"{k}_lo"], tab[f"{k}_hi"] - tab[k]], fmt="o", ms=4, lw=1, color=c, label=lab)
    ax.axvline(0, color="#888", lw=1)
    ax.set_yticks(y, [f"{p} ({int(r)}, {m} matches)" for p, r, m in zip(tab.player, tab["rank"], tab.matches)], fontsize=8)
    ax.set_xlabel("win rate minus average price, cents  (right = he won more often than the price implied)")
    ax.set_title("Do the odds match how often each player wins?\\n95% CI resampling matches", fontsize=9)
    ax.legend(loc="lower right", frameon=False, fontsize=8); ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(FIG / "match_price_players.png", dpi=130); plt.close(fig)
    fig, axes = plt.subplots(5, 8, figsize=(22, 12), sharey=True)
    for a, p in zip(axes.flat, tab.player):
        r = roll[roll.player == p]
        a.axhline(0, color="#888", lw=0.8); a.plot(r.match_no, r.roll, color=COLORS[0], lw=1.4)
        a.set_title(f"{p} ({int(rk[p])})", fontsize=8); a.tick_params(labelsize=7); a.spines[["top", "right"]].set_visible(False)
    for a in list(axes.flat)[len(tab):]:
        a.axis("off")
    fig.suptitle(f"Start-of-match price: win rate minus price (cents), rolling over the last {ROLL} matches (x = match number, oldest left)", fontsize=11)
    fig.tight_layout(); fig.savefig(FIG / "match_price_over_time.png", dpi=110); plt.close(fig)
    print(pool.round(3).to_string()); print(pd.DataFrame(het).round(3).to_string())
    print("players CI excl 0: start", int(((tab.start_lo > 0) | (tab.start_hi < 0)).sum()), "late", int(((tab.late_lo > 0) | (tab.late_hi < 0)).sum()), "of", len(tab))
    print("median CI half width start", ((tab.start_hi - tab.start_lo) / 2).median().round(1), "trend |t|>2:", int((trend.t.abs() > 2).sum()))
    print(tab.sort_values("start")[["player", "matches", "avg_start_price", "win_rate", "start", "start_lo", "start_hi"]].round(2).iloc[[0, 1, 2, -3, -2, -1]].to_string())
    return tab


if __name__ == "__main__":
    run_match_price()
