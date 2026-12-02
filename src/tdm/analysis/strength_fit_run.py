"""Registered comparison of the strength fit against Elo alone (NOTES.md "Quant researcher (2026-12-01)", plan step 5). Run once.
- Primary: D = (fit - target)^2 - (Elo - target)^2 on the logit scale, target = first fresh mid after listing; lambda by leave-one-event-out; event-clustered wild bootstrap.
- Kill rule: p >= 0.05 or mean D >= 0 stops everything; the second comparison (per-player prior vs single lambda) runs only if the primary passes.
- Secondary rows have no verdict: frozen pre-start target, mean absolute error, Brier / log loss vs outcomes, ATP / WTA, chosen lambda per fold, error over the lambda grid.
- Run 3 (post-hoc, exploratory, `--frozen`): same machinery with the frozen pre-start price as the target; only targets that have one are scored.
Run: PYTHONPATH=src python3 -m tdm.analysis.strength_fit_run [--frozen]   (reads data/processed/strength_fit_table.csv, writes reports/strength_fit.md, or strength_fit_run3.md with --frozen)
"""
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from tdm.model import strength as st

TABLE, REPORT, REPORT_FROZEN = Path('data/processed/strength_fit_table.csv'), Path('reports/strength_fit.md'), Path('reports/strength_fit_run3.md')
ALPHA = 0.05


# Args: table (DataFrame) fit-time table (long, roles target / input / player); per_player (bool) prior weight rule.
# Returns: (DataFrame, ndarray): one row per target (target_id, event, tour, y, y_ref, p_elo) and the fitted winner logit, rows x len(LAMBDA_GRID).
# Modifies: nothing.
# Goal: every target's prediction at every lambda of the registered grid, each from its own group's inputs.
def grid_predictions(table, per_player):
    targets = table[table.role == 'target'].reset_index(drop=True)
    groups = {key: g for key, g in table.groupby('target_id', sort=False)}
    fitted = np.array([[st.predict_target(groups[tid], lam, per_player) for lam in st.LAMBDA_GRID] for tid in targets.target_id])
    return targets[['target_id', 'event', 'tour', 'y', 'y_ref', 'p_elo']], fitted


# Args: targets (DataFrame) from grid_predictions; fitted (ndarray) rows x grid.
# Returns: (DataFrame, ndarray): only the rows with a frozen pre-start price, with y replaced by it (first-mid target kept in column y_first).
# Modifies: nothing (copies).
# Goal: switch the target of the comparison to the frozen pre-start price.
def frozen_target(targets, fitted):
    keep = targets.y_ref.notna().to_numpy()
    return targets[keep].assign(y_first=targets.y[keep], y=targets.y_ref[keep]).reset_index(drop=True), fitted[keep]


# Args: values (array) D per match; clusters (array) event per match.
# Returns: str, "mean [low, high], p" of the registered test (one-sided, mean below 0).
# Modifies: nothing.
# Goal: one table cell for a comparison.
def cell(values, clusters):
    r = st.wild_cluster_test(values, clusters)
    return f"{r['mean']:+.4f} [{r['low']:+.4f}, {r['high']:+.4f}], p={r['p']:.4f}"


# Args: targets (DataFrame) from grid_predictions; fitted (ndarray) rows x grid.
# Returns: dict with sq (per-row squared error vs target at the fold's lambda), chosen (event -> grid index),
#         curve (mean squared error per grid value), elo_logit, pred (fitted logit at the fold's lambda).
# Modifies: nothing.
# Goal: the leave-one-event-out fit errors against the first-fresh-mid target.
def fold_scores(targets, fitted):
    sq_grid = (fitted - targets.y.to_numpy()[:, None]) ** 2
    chosen, sq = st.loeo_errors(sq_grid, targets.event.to_numpy())
    pred = np.array([fitted[i, chosen[e]] for i, e in enumerate(targets.event)])
    return dict(sq=sq, chosen=chosen, curve=sq_grid.mean(axis=0), pred=pred)


# Args: none.
# Returns: str, git HEAD hash plus a note if the tree is dirty.
# Modifies: nothing.
# Goal: record which code produced the numbers.
def commit_hash():
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(['git', 'status', '--porcelain'], capture_output=True, text=True).stdout.strip()
    return head + (' (uncommitted changes present)' if dirty else '')


# Args: frozen (bool) use the frozen pre-start price as the target (run 3) instead of the first fresh mid (run 1).
# Returns: None.
# Modifies: REPORT (run 1) or REPORT_FROZEN (run 3).
# Goal: run the primary once, apply the kill rule, run the second comparison and the secondary rows as registered, write the report.
def main(frozen=False):
    table = pd.read_csv(TABLE)
    targets, fitted = grid_predictions(table, True)
    n_all = len(targets)
    if frozen:
        targets, fitted = frozen_target(targets, fitted)
    ev = targets.event.to_numpy()
    fit = fold_scores(targets, fitted)
    elo_logit = st.clipped_logit(targets.p_elo)
    elo_sq = (elo_logit - targets.y.to_numpy()) ** 2
    d_primary = fit['sq'] - elo_sq
    primary = st.wild_cluster_test(d_primary, ev)
    passed = primary['p'] < ALPHA and primary['mean'] < 0
    title = ('# Run 3 (post-hoc, exploratory): strength fit vs Elo alone, target = frozen pre-start price' if frozen else '# Strength fit vs Elo alone (registered primary comparison, run once)')
    what = (f'Target = frozen pre-start price; {n_all - len(targets)} of {n_all} targets have none and are dropped.' if frozen
            else f'Target = first fresh mid after listing; {int((targets.y == 0).sum())} targets have a target logit of exactly 0 (mid 0.50).')
    lines = [title, '', f'Commit: {commit_hash()}',
             f'Targets: {len(targets)} (ATP {int((targets.tour == "ATP").sum())}, WTA {int((targets.tour == "WTA").sum())}), events: {targets.event.nunique()}. {what}', '',
             '## Primary (D = fit squared logit error - Elo squared logit error; negative = fit better)', '',
             f"Mean D {primary['mean']:+.4f}, 95% percentile-t interval [{primary['low']:+.4f}, {primary['high']:+.4f}], one-sided p = {primary['p']:.4f}, "
             f"t = {primary['t']:.3f}, se {primary['se']:.4f}. Mean squared error: fit {fit['sq'].mean():.4f}, Elo {elo_sq.mean():.4f}.", '',
             f"**Kill rule: {'passed (p < 0.05 and mean D < 0)' if passed else 'TRIGGERED (p >= 0.05 or mean D >= 0): stop, fix the strength model before any further analysis'}.**", '']
    if passed:
        all_targets, fitted_single = grid_predictions(table, False)
        if frozen:
            _, fitted_single = frozen_target(all_targets, fitted_single)
        single = fold_scores(targets, fitted_single)
        lines += ['## Second comparison (per-player prior weight minus single lambda, squared logit error vs target)', '', cell(fit['sq'] - single['sq'], ev), '']
    # secondary rows, no verdict: same fold lambdas as the primary
    ref = targets.y_ref.notna().to_numpy()
    p_fit = 1 / (1 + np.exp(-fit['pred']))
    clip = lambda p: np.clip(p, *st.CLIP)
    scores = {'Brier': lambda p: (1 - p) ** 2, 'log loss': lambda p: -np.log(clip(p))}      # the winner is the outcome, so the score of p is that of an outcome of 1
    lines += ['## Secondary (no verdict; lambda per fold as in the primary)', '', '| row | fit - Elo, mean [95% interval], one-sided p |', '|---|---|']
    if frozen:
        lines.append(f"| absolute error vs frozen pre-start target | {cell(np.abs(fit['pred'] - targets.y) - np.abs(elo_logit - targets.y), ev)} |")
    else:
        lines.append(f"| squared error vs frozen pre-start target (n={ref.sum()}) | {cell(((fit['pred'] - targets.y_ref) ** 2 - (elo_logit - targets.y_ref) ** 2)[ref], ev[ref])} |")
        lines.append(f"| absolute error vs first-fresh-mid target | {cell(np.abs(fit['pred'] - targets.y) - np.abs(elo_logit - targets.y), ev)} |")
    for name, score in scores.items():
        lines.append(f"| {name} vs outcomes | {cell(score(p_fit) - score(targets.p_elo.to_numpy()), ev)} |")
    if frozen:                                              # level scores of fit, Elo and the frozen price itself on the same matches
        p_market = 1 / (1 + np.exp(-targets.y.to_numpy()))
        lines += ['', '| mean score vs outcomes (same matches) | fit | Elo | frozen market price |', '|---|---|---|---|']
        lines += [f"| {name} | {score(p_fit).mean():.4f} | {score(targets.p_elo.to_numpy()).mean():.4f} | {score(p_market).mean():.4f} |" for name, score in scores.items()]
        lines += ['', '| row | fit - Elo, mean [95% interval], one-sided p |', '|---|---|']
    for tour in ('ATP', 'WTA'):
        m = (targets.tour == tour).to_numpy()
        lines.append(f"| squared error vs target, {tour} (n={m.sum()}, events {len(set(ev[m]))}) | {cell(d_primary[m], ev[m])} |")
    lines += ['', f'## Squared logit error against the {"frozen pre-start" if frozen else "first-fresh-mid"} target over the lambda grid (per-player prior, all targets, no held-out choice)', '',
              '| lambda | ' + ' | '.join(f'{lam:.3g}' for lam in st.LAMBDA_GRID) + ' |', '|---|' + '---|' * len(st.LAMBDA_GRID),
              '| mean squared error | ' + ' | '.join(f'{v:.4f}' for v in fit['curve']) + ' |', '', f'Elo alone: {elo_sq.mean():.4f}.', '',
              '## Lambda chosen per held-out event', '', '| event | lambda |', '|---|---|']
    lines += [f'| {e} | {st.LAMBDA_GRID[i]:.3g} |' for e, i in fit['chosen'].items()]
    (REPORT_FROZEN if frozen else REPORT).write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    import sys
    main(frozen='--frozen' in sys.argv)
