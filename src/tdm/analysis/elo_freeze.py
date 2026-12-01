"""Freezes the Elo settings and runs the validation gate (NOTES.md "Elo vs Kalshi price pre-registration"). No Kalshi price is read here.
- Tunes k_scale and surface_blend_alpha, and fits the ranking slope and best-of-5 factor, on results dated before 2025 only; writes them to config/default.yaml.
- Gate per tour on 2025-26 results: Elo Brier minus seed-only-baseline Brier per match; tournament bootstrap (2000 draws, seed 42); pass if the 97.5% bound is below 0.
- Writes reports/elo_gate.md. Run: PYTHONPATH=src python3 -m tdm.analysis.elo_freeze
"""
import re
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from tdm.entities import elo
from tdm.io.elo_results import md

RESULTS, CONFIG, REPORT = Path('data/clean/elo_results.csv'), Path('config/default.yaml'), Path('reports/elo_gate.md')
LAST_TRAIN, TEST_START, SCORE_FROM = '2024-12-31', '2025-01-01', '2017-01-01'  # 2015-16 is burn-in for the ratings
K_SCALES, ALPHAS = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0], [0.0, 0.25, 0.5, 0.75, 1.0]
LAG_SETTINGS = {'lag_days': 7, 'long_event_lag_days': 14, 'long_event_draw_size': 96}  # 96+ draws (Slams, big 1000s) run about two weeks


# Args: updates (dict) config key -> value for the elo section.
# Returns: None.
# Modifies: CONFIG file (replaces existing `  key: value` lines in the elo section, appends new keys after the last elo line).
# Goal: write frozen values while keeping the file's comments.
def write_config(updates):
    lines = CONFIG.read_text().split('\n')
    start = lines.index('elo:')
    end = start + 1
    while end < len(lines) and lines[end].startswith('  '):
        end += 1
    for key, value in updates.items():
        for i in range(start + 1, end):
            if re.match(rf'  {key}:', lines[i]):
                comment = re.search(r'\s+#.*$', lines[i])
                lines[i] = f'  {key}: {value}' + (comment.group(0) if comment else '')
                break
        else:
            lines.insert(end, f'  {key}: {value}')
            end += 1
    CONFIG.write_text('\n'.join(lines))


# Args: none.
# Returns: None.
# Modifies: CONFIG, REPORT.
# Goal: freeze, then run the gate.
def main():
    df = pd.read_csv(RESULTS, parse_dates=['date'], low_memory=False)
    base = yaml.safe_load(CONFIG.read_text())['elo']
    base.update(LAG_SETTINGS)
    train = df[df['date'] <= LAST_TRAIN]
    slope = elo.fit_rank_slope(train, LAST_TRAIN)
    rank_map = elo.make_rank_map(slope, base['rank_anchor'], base['start_rating'])
    grid = elo.tune_elo(train, LAST_TRAIN, SCORE_FROM, base, rank_map, K_SCALES, ALPHAS)
    best = grid.sort_values('brier').iloc[0]
    frozen = {**base, 'k_scale': float(best['k_scale']), 'surface_blend_alpha': float(best['surface_blend_alpha'])}
    train_preds, _ = elo.run_elo(train, frozen, rank_map)
    frozen['bo5_factor'] = elo.fit_bo5_factor(train_preds, LAST_TRAIN)
    frozen['rank_slope'] = slope
    write_config({k: frozen[k] for k in ['k_scale', 'surface_blend_alpha', 'rank_slope', 'bo5_factor', *LAG_SETTINGS]})

    preds, _ = elo.run_elo(df, frozen, rank_map)
    lines = ['# Elo freeze and validation gate', '',
             f'Input `{RESULTS}` ({len(df):,} rows). Tuned on results dated {train.date.min():%Y-%m-%d} to {LAST_TRAIN} ({len(train):,} rows, both tours pooled); '
             f'scored from {SCORE_FROM} (earlier = burn-in). No Kalshi data used.', '',
             '## Frozen values', '', *[f'- {k}: {frozen[k]}' for k in ['k_scale', 'surface_blend_alpha', 'rank_slope', 'bo5_factor', *LAG_SETTINGS]], '',
             '## Tuning grid (train Brier, lower is better)', '', md(pd.pivot_table(grid, index='k_scale', columns='surface_blend_alpha', values='brier').round(5)), '',
             '## Gate: 2025-26 results, Elo Brier minus seed-only baseline Brier (negative = Elo better)', '']
    key = ['tour', 'tourney_id', 'round_order', 'winner_id', 'loser_id']
    for tour in ['ATP', 'WTA']:
        tour_df = df[(df['tour'] == tour) & ~df['walkover'].fillna(False).astype(bool)].copy()
        tour_train, tour_test = tour_df[tour_df['date'] <= LAST_TRAIN], tour_df[tour_df['date'] >= TEST_START].copy()
        tour_test['p_seed'] = elo.seed_baseline(tour_train, tour_test, LAST_TRAIN)
        joined = tour_test.merge(preds[key + ['p_winner']], on=key, how='left')
        n_dup = int(joined.duplicated(key).sum())
        joined = joined.drop_duplicates(key, keep=False)                  # a repeated key cannot be matched to its prediction
        scored = joined.dropna(subset=['p_winner', 'p_seed'])
        diff = (1 - scored['p_winner']) ** 2 - (1 - scored['p_seed']) ** 2
        mean, low, high = elo.cluster_bootstrap_mean(diff, scored['tourney_id'])
        lines += [f'- {tour}: test rows {len(tour_test)}, scored {len(scored)} ({scored.tourney_id.nunique()} tournaments, {scored.date.min():%Y-%m-%d} to {scored.date.max():%Y-%m-%d}); '
                  f'dropped: no Elo prediction or no seed baseline {len(joined) - len(scored)}, repeated key {n_dup} copies. '
                  f'Brier Elo {np.mean((1 - scored.p_winner) ** 2):.4f}, seed {np.mean((1 - scored.p_seed) ** 2):.4f}; difference {mean:.4f}, 95% interval [{low:.4f}, {high:.4f}]; '
                  f'GATE {"PASS" if high < 0 else "FAIL"}']
    REPORT.write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
