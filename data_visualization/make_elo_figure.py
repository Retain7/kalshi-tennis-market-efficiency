"""Calibration of the Kalshi price (15 min before start) and the frozen Elo on the same 2,241 matches.
Each match enters twice (winner side, loser side). Output: data_visualization/elo_vs_price/calibration.png
Run from the project root: python3 data_visualization/make_elo_figure.py
"""
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

MATCHES = Path('data/processed/elo_vs_price_matches.csv')
OUT = Path('data_visualization/elo_vs_price')


# Args: p (Series): predicted win probability of the winner side. Returns: DataFrame (bin mean prediction, observed win rate) over 10 equal-width bins, both orientations.
def calibration(p):
    pred = np.concatenate([p, 1 - p])
    won = np.concatenate([np.ones(len(p)), np.zeros(len(p))])
    bins = np.minimum((pred * 10).astype(int), 9)
    return pd.DataFrame({'pred': pred, 'won': won, 'bin': bins}).groupby('bin').mean()


def main():
    df = pd.read_csv(MATCHES)
    OUT.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(5.5, 5.5))
    ax.plot([0, 1], [0, 1], color='#e6e6e6', lw=1)
    for col, label, color in (('price_winner', 'Kalshi price', '#257de0'), ('p_elo_winner', 'frozen Elo', '#f47230')):
        c = calibration(df[col])
        ax.plot(c.pred, c.won, 'o-', color=color, label=label)
    ax.set(xlabel='predicted win probability', ylabel='observed win rate', xlim=(0, 1), ylim=(0, 1),
           title=f'Calibration, {len(df)} matches, 24 events')
    ax.legend(frameon=False)
    fig.savefig(OUT / 'calibration.png', dpi=130, bbox_inches='tight')


if __name__ == '__main__':
    main()
