"""Elo vs Kalshi price comparison, as registered in NOTES.md ("Elo vs Kalshi price pre-registration"; plan step 4). Nothing is fitted on Kalshi data except the descriptive logit row.
- Input: data/processed/elo_vs_price_matches.csv from elo_match_table.py (one row per match, winner-oriented probabilities).
- Brier and log loss difference D = Elo minus price per match (negative = Elo better); event bootstrap, 2000 draws, seed 42; verdict label as registered.
- Descriptive rows (no verdict): ATP, WTA, retirements excluded, logit fit win ~ logit(price) + logit(Elo).
- Trading rule: one contract per match, buy the side whose Elo probability minus fresh ask exceeds the taker fee 0.07 x ask x (1 - ask); hold to settlement; Holm at 5% with the Brier test.
Writes reports/elo_vs_price.md. Run once: PYTHONPATH=src python3 -m tdm.analysis.elo_vs_price
Exploratory (post-hoc, not registered): add --lag0 to read the lag-0 table and write reports/elo_vs_price_lag0.md; the registered report is untouched.
"""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from tdm.analysis.calibration import logistic_beta, lower_priced_row

TABLE, REPORT = Path('data/processed/elo_vs_price_matches.csv'), Path('reports/elo_vs_price.md')
REPS, SEED = 2000, 42
CLIP = (0.01, 0.99)                       # probabilities clipped for log loss and for the logit fit
MATERIAL = {'brier': 0.005, 'log_loss': 0.012}   # smallest gap that matters
TAKER_RATE, ALPHA = 0.07, 0.05


# Args: values (array-like) one number per row; clusters (array-like) event label per row; reps (int) draws; seed (int).
# Returns: (float, array): mean of the non-NaN values, and the mean of each of `reps` bootstrap draws (events resampled with replacement; mean = sum over drawn events / rows of drawn events).
#          (NaN, empty array) if no value is left. Same seed and same events give the same draws.
# Modifies: nothing.
# Goal: the event bootstrap shared by every row of the report (the same method as elo.cluster_bootstrap_mean, but it keeps the draws so p-values can be read).
def boot_means(values, clusters, reps=REPS, seed=SEED):
    frame = pd.DataFrame({'v': np.asarray(values, dtype=float), 'c': np.asarray(clusters)}).dropna(subset=['v'])
    if frame.empty:
        return np.nan, np.array([])
    per = frame.groupby('c')['v'].agg(['sum', 'count'])
    draws = np.random.default_rng(seed).integers(0, len(per), (reps, len(per)))
    return float(frame['v'].mean()), per['sum'].to_numpy()[draws].sum(axis=1) / per['count'].to_numpy()[draws].sum(axis=1)


# Args: table (DataFrame) match table with p_elo_winner and price_winner.
# Returns: DataFrame (index as table), columns brier and log_loss: D = score(Elo) - score(price) in winner orientation (equal to the two-sided score); log loss uses probabilities clipped to CLIP.
# Modifies: nothing.
# Goal: the per-match differences the registered tests use.
def score_differences(table):
    elo_p, price_p = (table[c].clip(*CLIP) for c in ('p_elo_winner', 'price_winner'))
    return pd.DataFrame({'brier': (1 - table.p_elo_winner) ** 2 - (1 - table.price_winner) ** 2, 'log_loss': -np.log(elo_p) + np.log(price_p)})


# Args: summary (dict) metric -> (mean, low, high) 95% interval of D.
# Returns: str, 'Elo beats price' if the upper bound is below 0 on both metrics; else 'Elo adds nothing' if the lower bound is above minus the smallest gap that matters on both; else 'inconclusive'.
# Modifies: nothing.
# Goal: the registered verdict wording.
def verdict_label(summary):
    if all(summary[m][2] < 0 for m in MATERIAL):
        return 'Elo beats price'
    if all(summary[m][1] > -MATERIAL[m] for m in MATERIAL):
        return 'Elo adds nothing'
    return 'inconclusive'


# Args: table (DataFrame) match table with the fresh asks.
# Returns: DataFrame, one row per match where a side was bought: event, side ('winner' or 'loser'), ask, fee, profit (dollars per contract, settlement - ask - fee).
# Modifies: nothing.
# Goal: the registered trading rule: net edge = Elo probability - ask - 0.07 x ask x (1 - ask) must be above 0 (no tuned threshold); the larger edge is bought if both sides qualify;
#       a side without a fresh ask cannot be bought; fee unrounded; hold to settlement.
def trades(table):
    asks = {'winner': table.ask_winner, 'loser': table.ask_loser}
    prob = {'winner': table.p_elo_winner, 'loser': 1 - table.p_elo_winner}
    fee = {s: TAKER_RATE * a * (1 - a) for s, a in asks.items()}
    edge = pd.DataFrame({s: prob[s] - asks[s] - fee[s] for s in asks})   # NaN where the ask is missing: never bought
    edge = edge.fillna(-np.inf)
    best = edge.idxmax(axis=1).where(edge.max(axis=1) > 0)
    rows = []
    for i, side in best.dropna().items():
        won = 1.0 if side == 'winner' else 0.0                              # the table is winner-oriented: the winner's contract pays 1, the loser's 0
        rows.append((table.at[i, 'event'], side, asks[side][i], fee[side][i], won - asks[side][i] - fee[side][i]))
    return pd.DataFrame(rows, columns=['event', 'side', 'ask', 'fee', 'profit'])


# Args: p_values (dict) name -> one-sided p-value (NaN counts as 1).
# Returns: dict name -> Holm-adjusted p-value (step-down, monotone, capped at 1).
# Modifies: nothing.
# Goal: the registered multiplicity correction (Brier test and trading rule together).
def holm(p_values):
    names = sorted(p_values, key=lambda n: 1.0 if p_values[n] != p_values[n] else p_values[n])
    adjusted, running = {}, 0.0
    for rank, name in enumerate(names):
        p = 1.0 if p_values[name] != p_values[name] else p_values[name]
        running = max(running, min(1.0, (len(names) - rank) * p))
        adjusted[name] = running
    return adjusted


# Args: draws (array) bootstrap means; side ('below' or 'above') the direction of the alternative: mean below 0, or above 0.
# Returns: float, one-sided bootstrap p-value (1 + draws on the wrong side of 0 or at 0) / (len + 1); NaN for no draws.
# Modifies: nothing.
# Goal: p-values from the same event bootstrap as the intervals (equals "0 is outside the one-sided percentile interval").
def boot_p(draws, side):
    if len(draws) == 0:
        return np.nan
    wrong = (draws >= 0) if side == 'below' else (draws <= 0)
    return float((1 + wrong.sum()) / (len(draws) + 1))


# Args: table (DataFrame) match table with event, price_winner, p_elo_winner, winner orientation.
# Returns: dict n, events, price_coef, elo_coef, elo_low, elo_high (95% event-bootstrap interval of the Elo coefficient), valid_draws; NaN fields if fewer than 3 matches or one outcome only.
# Modifies: nothing.
# Goal: descriptive logit fit win ~ 1 + logit(price) + logit(Elo) on the lower-priced player of each match (as in the calibration study); the Elo coefficient says how much Elo adds
#       once the price is known (0 = nothing, price coefficient near 1).
def logit_fit(table):
    out = dict(n=len(table), events=table.event.nunique(), price_coef=np.nan, elo_coef=np.nan, elo_low=np.nan, elo_high=np.nan, valid_draws=0)
    pairs = [lower_priced_row(p, 'a', 'b') for p in table.price_winner.round(6)]
    price, won = np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs])
    elo_p = np.where(won == 1, table.p_elo_winner, 1 - table.p_elo_winner)   # Elo probability of the same (lower-priced) player; at an exact tie 'a' < 'b' picks the winner
    if len(table) < 3 or len(set(won)) < 2:
        return out
    logit = lambda p: np.log(np.clip(p, *CLIP) / (1 - np.clip(p, *CLIP)))  # noqa: E731
    X, codes = np.column_stack([np.ones(len(price)), logit(price), logit(elo_p)]), pd.factorize(table.event)[0]
    n_events = codes.max() + 1
    beta = logistic_beta(X, won, np.ones(len(won)))
    idx = np.random.default_rng(SEED).integers(0, n_events, (REPS, n_events))
    draws = []
    for row in idx:
        weight = np.bincount(row, minlength=n_events).astype(float)[codes]
        if len(set(won[weight > 0])) > 1:
            draws.append(logistic_beta(X, won, weight)[2])
    low, high = np.percentile(draws, [2.5, 97.5])
    out.update(price_coef=beta[1], elo_coef=beta[2], elo_low=low, elo_high=high, valid_draws=len(draws))
    return out


# Args: table (DataFrame) match table (a subset of rows).
# Returns: dict metric -> (mean D, 95% low, 95% high), plus 'draws' -> dict metric -> bootstrap means.
# Modifies: nothing.
# Goal: score differences with event bootstrap intervals for one sample.
def summarize(table):
    diff, summary, draws = score_differences(table), {}, {}
    for metric in MATERIAL:
        mean, boot = boot_means(diff[metric], table.event)
        low, high = np.percentile(boot, [2.5, 97.5]) if len(boot) else (np.nan, np.nan)
        summary[metric], draws[metric] = (mean, low, high), boot
    return summary, draws


# Args: none.
# Returns: str, the current git commit hash, with ' (uncommitted changes present)' if the working tree is dirty.
# Modifies: nothing.
# Goal: record which code produced the numbers.
def commit_hash():
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(['git', 'status', '--porcelain'], capture_output=True, text=True).stdout.strip()
    return head + (' (uncommitted changes present)' if dirty else '')


# Args: lag0 (bool) exploratory switch: read the lag-0 match table and write the lag-0 report (same code, same seed).
# Returns: None.
# Modifies: REPORT (or reports/elo_vs_price_lag0.md if lag0).
# Goal: run the registered comparison once and write the table, the verdicts and the commit hash.
def main(lag0=False):
    table_path, report_path = (p.with_name(p.stem + '_lag0' + p.suffix) if lag0 else p for p in (TABLE, REPORT))
    table = pd.read_csv(table_path)
    summary, draws = summarize(table)
    label = verdict_label(summary)
    traded = trades(table)
    mean_profit, profit_draws = boot_means(traded.profit, traded.event)
    p_brier, p_trade = boot_p(draws['brier'], 'below'), boot_p(profit_draws, 'above')
    adjusted = holm({'brier test': p_brier, 'trading rule': p_trade})
    cents = lambda x: f'{100 * x:.2f}'  # noqa: E731
    lo_p, hi_p = np.percentile(profit_draws, [2.5, 97.5]) if len(profit_draws) else (np.nan, np.nan)

    lines = [('# Elo vs Kalshi price: EXPLORATORY lag-0 rerun (post-hoc, not pre-registered)' if lag0 else '# Elo vs Kalshi price (registered comparison, run once)'), '',
             f'Code commit: {commit_hash()}. Input `{table_path}`: {len(table)} matches, {table.event.nunique()} events. Event bootstrap {REPS} draws, seed {SEED}. '
             f'D = Elo minus price (negative = Elo better).', '',
             '## Headline (all matches)', '',
             '| metric | Elo | price | D mean | 95% interval | smallest gap that matters |', '|---|---|---|---|---|---|']
    elo_brier, price_brier = ((1 - table[c]) ** 2 for c in ('p_elo_winner', 'price_winner'))
    elo_ll, price_ll = (-np.log(table[c].clip(*CLIP)) for c in ('p_elo_winner', 'price_winner'))
    levels = {'brier': (elo_brier.mean(), price_brier.mean()), 'log_loss': (elo_ll.mean(), price_ll.mean())}
    for metric, (mean, low, high) in summary.items():
        lines.append(f'| {metric} | {levels[metric][0]:.4f} | {levels[metric][1]:.4f} | {mean:.4f} | [{low:.4f}, {high:.4f}] | {MATERIAL[metric]} |')
    lines += ['', f'**Verdict label: {label}.** ("Elo beats price" = upper bound below 0 on both metrics; '
              f'"Elo adds nothing" = lower bound above minus the smallest gap on both; else inconclusive.)', '',
              '## Trading rule (taker, fresh ask, fee 0.07 x ask x (1 - ask) unrounded, hold to settlement, no threshold)', '',
              f'Trades {len(traded)} of {len(table)} matches (winner side {int((traded.side == "winner").sum())}, '
              f'loser side {int((traded.side == "loser").sum())}), events with a trade {traded.event.nunique()}. '
              f'Mean net profit per trade {cents(mean_profit)} cents, 95% interval [{cents(lo_p)}, {cents(hi_p)}]; '
              f'mean fee {cents(traded.fee.mean()) if len(traded) else "n/a"} cents, mean ask {cents(traded.ask.mean()) if len(traded) else "n/a"} cents.', '',
              '## Holm at 5% (Brier test and trading rule; one-sided bootstrap p-values)', '',
              '| test | raw p | Holm-adjusted p | rejected at 5% |', '|---|---|---|---|']
    raw = {'brier test': p_brier, 'trading rule': p_trade}
    for name in raw:
        lines.append(f'| {name} ("Elo beats price" on Brier: D below 0; "edge": mean net profit above 0) | {raw[name]:.4f} | {adjusted[name]:.4f} | {"yes" if adjusted[name] < ALPHA else "no"} |')
    lines += ['', '## Descriptive rows (no verdict)', '', '| sample | n | events | Brier D [95%] | log loss D [95%] |', '|---|---|---|---|---|']
    for name, part in (('ATP', table[table.tour == 'ATP']), ('WTA', table[table.tour == 'WTA']), ('retirements excluded', table[~table.retirement])):
        s, _ = summarize(part)
        lines.append(f'| {name} | {len(part)} | {part.event.nunique()} | ' + ' | '.join(f'{s[m][0]:.4f} [{s[m][1]:.4f}, {s[m][2]:.4f}]' for m in MATERIAL) + ' |')
    fit = logit_fit(table)
    lines += ['', f'Logit fit, win ~ 1 + logit(price) + logit(Elo) on the lower-priced player of each match ({fit["n"]} matches, {fit["events"]} events, {fit["valid_draws"]} valid draws): '
              f'price coefficient {fit["price_coef"]:.3f}; Elo coefficient {fit["elo_coef"]:.3f}, 95% event-bootstrap interval [{fit["elo_low"]:.3f}, {fit["elo_high"]:.3f}].']
    report_path.write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main('--lag0' in sys.argv)
