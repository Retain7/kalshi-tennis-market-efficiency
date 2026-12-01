"""Figures for the tape study (reports/tape_study_cells.csv), written to data_visualization/tape_study/.
- Fig 1/2: taker / maker net cents per contract by price band, pre-match vs in-play, train vs test.
- Fig 3: taker and maker fee curves vs the observed gross-edge interval per band (test stage).
- Test = the pre-registered verdict set (ATP 2026); train = ATP 2025. Carried cell-sides (from train, checked on test) have outlined bars.
Run from the project root: python3 data_visualization/make_tape_figures.py
"""
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import Patch

CELLS = Path('reports/tape_study_cells.csv')
OUT = Path('data_visualization/tape_study')
STAGE_COLOR = {'train': '#257de0', 'test': '#f47230'}  # dataviz default palette slots 1 and 2
INK2, GRID = '#666666', '#e6e6e6'
REGIMES = ('pre-match', 'in-play')
CAP = 15  # axis cap in cents; intervals beyond it are cut and marked with an arrow and their end value
LEGEND_NOTE = {'train': 'train (ATP 2025)', 'test': 'test (ATP 2026, verdict set)'}


# Args: cells (DataFrame): rows of tape_study_cells.csv; side (str): 'taker' or 'maker'.
# Returns: DataFrame with the main/all/ATP rows of that side plus columns `carried` (bool, cell-side carried to test), `label` (price band the side pays, cents) and `order` (0.. left to right).
# Modifies: nothing (works on a copy).
# Goal: select the plotted cells and label maker bands by the price the maker pays (100 - taker band), sorted ascending by that price.
def prep_cells(cells, side):
    keep = cells[(cells.variant == 'main') & (cells.stratum == 'all') & (cells.tour == 'ATP') & (cells.side == side)].copy()
    low = keep.band.str.split('-').str[0].astype(int)
    high = keep.band.str.split('-').str[1].astype(int)
    if side == 'maker':  # maker pays 100 - taker price: band 1-9 becomes 91-99
        keep['label'] = (100 - high).astype(str) + '-' + (100 - low).astype(str)
        keep['start'] = 100 - high
    else:
        keep['label'], keep['start'] = keep.band, low
    if 'holm_p_carried' in keep:  # a cell-side is carried when it has a carried p-value in any stage
        keep['carried'] = keep.groupby(['regime', 'band'])['holm_p_carried'].transform(lambda col: col.notna().any())
    else:
        keep['carried'] = False
    keep['order'] = keep.start.rank(method='dense').astype(int) - 1
    return keep.sort_values(['regime', 'stage', 'order']).reset_index(drop=True)


# Args: ax (Axes), x (array), low, high (arrays): interval ends in cents.
# Returns: nothing.
# Modifies: ax (y-limits capped at +-CAP, arrows with the true end value where an interval is cut).
# Goal: keep the axis readable when a few extreme-price intervals reach about +-27 cents.
def mark_clipped(ax, x, low, high):
    ymin, ymax = ax.get_ylim()
    ax.set_ylim(max(ymin, -CAP), min(ymax, CAP))
    ymin, ymax = ax.get_ylim()
    for xi, hi in zip(x, high):
        if hi > ymax:
            ax.annotate(f'{hi:.0f}', (xi, ymax), ha='center', va='top', fontsize=6, color='black', xytext=(0, -1), textcoords='offset points')
            ax.plot(xi, ymax, marker='^', color='black', ms=4, clip_on=False)
    for xi, lo in zip(x, low):
        if lo < ymin:
            ax.annotate(f'{lo:.0f}', (xi, ymin), ha='center', va='bottom', fontsize=6, color='black', xytext=(0, 8), textcoords='offset points')
            ax.plot(xi, ymin, marker='v', color='black', ms=4, clip_on=False)


# Args: ax (Axes), frame (DataFrame from prep_cells); lo_col, hi_col, value_col (str): column names.
# Returns: nothing.
# Modifies: ax (draws bars, intervals, event counts).
# Goal: bars of value_col with lo/hi intervals per band, train and test side by side, events printed at the foot of each bar.
def draw_bars(ax, frame, value_col, lo_col, hi_col):
    stages = [s for s in ('train', 'test') if s in set(frame.stage)]
    width = 0.8 / len(stages)
    for k, stage in enumerate(stages):
        part = frame[frame.stage == stage]
        x = part.order.to_numpy() + (k - (len(stages) - 1) / 2) * width
        val = part[value_col].to_numpy()
        edge = np.where(part.carried, 'black', 'none')
        for xi, vi, ei in zip(x, val, edge):
            ax.bar(xi, vi, width * 0.9, color=STAGE_COLOR[stage], edgecolor=ei, linewidth=1.8)
        ax.errorbar(x, val, yerr=[val - part[lo_col].to_numpy(), part[hi_col].to_numpy() - val],
                    fmt='none', ecolor=INK2, elinewidth=1, capsize=2)
        for xi, n in zip(x, part.events):
            ax.text(xi, 1.01, f'n={int(n)}', rotation=90, fontsize=6, ha='center', va='bottom', color=INK2,
                    transform=ax.get_xaxis_transform())
        mark_clipped(ax, x, part[lo_col].to_numpy(), part[hi_col].to_numpy())
    labels = frame.drop_duplicates('order').sort_values('order').label
    ax.set_xticks(range(len(labels)), labels, rotation=45, fontsize=7)
    ax.axhline(0, color=INK2, lw=0.8)
    ax.grid(axis='y', color=GRID, lw=0.6)
    ax.set_axisbelow(True)


# Args: cells (DataFrame), side (str), title (str), xlabel (str), name (str): file stem.
# Returns: nothing.
# Modifies: writes OUT/name.png.
# Goal: net-cents figure for one side, one panel per regime.
def net_figure(cells, side, title, xlabel, name):
    frame = prep_cells(cells, side)
    fig, axes = plt.subplots(1, 2, figsize=(13, 5), sharey=False)
    for ax, regime in zip(axes, REGIMES):
        draw_bars(ax, frame[frame.regime == regime], 'net', 'net_lo', 'net_hi')
        ax.set_title(regime, pad=30)
        ax.set_xlabel(xlabel)
    axes[0].set_ylabel('net cents per contract (after fee)')
    handles = [Patch(color=STAGE_COLOR[s], label=LEGEND_NOTE[s]) for s in ('train', 'test') if s in set(frame.stage)]
    handles.append(Patch(facecolor='white', edgecolor='black', linewidth=1.8, label='carried cell-side (outlined)'))
    fig.legend(handles=handles, loc='lower center', ncol=3, frameon=False, fontsize=8)
    fig.suptitle(title + f'. Axis capped at +-{CAP} cents; arrows mark cut interval ends.', fontsize=10)
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.savefig(OUT / f'{name}.png', dpi=130)
    plt.close(fig)


# Args: cells (DataFrame).
# Returns: nothing.
# Modifies: writes OUT/fee_vs_edge.png.
# Goal: fee curves (taker 0.07 P (1-P), maker 0.0175 P (1-P), cents, unrounded) with the observed gross-edge interval per band, so the gap to clear costs is visible.
def fee_figure(cells):
    price = np.linspace(0, 100, 201)
    curves = {'taker': 7 * price * (100 - price) / 1e4 * 1.0, 'maker': 1.75 * price * (100 - price) / 1e4 * 1.0}
    fig, axes = plt.subplots(2, 2, figsize=(13, 8), sharex=True)
    for col, side in enumerate(('taker', 'maker')):
        frame = prep_cells(cells, side)
        stage = 'test' if 'test' in set(frame.stage) else 'train'
        frame = frame[frame.stage == stage]
        for row, regime in enumerate(REGIMES):
            ax = axes[row, col]
            part = frame[frame.regime == regime]
            # price the side pays at the band centre; maker gross is the mirror of taker gross (already in the file)
            mid = part.label.str.split('-').apply(lambda pair: (int(pair[0]) + int(pair[1])) / 2)
            ax.plot(price, curves[side], color='#191919', lw=1.5, label=f'{side} fee')
            ax.plot(price, -curves[side], color='#191919', lw=1.5, ls='--', label='minus fee (loss line)')
            ax.errorbar(mid, part.gross, yerr=[part.gross - part.gross_lo, part.gross_hi - part.gross],
                        fmt='o', color=STAGE_COLOR[stage], ecolor=STAGE_COLOR[stage], capsize=2, ms=4,
                        label=f'gross edge, {LEGEND_NOTE[stage]} (95% interval)')
            for xi, n in zip(mid, part.events):
                ax.text(xi, 1.01, f'n={int(n)}', rotation=90, fontsize=6, ha='center', va='bottom', color=INK2,
                        transform=ax.get_xaxis_transform())
            mark_clipped(ax, mid.to_numpy(), part.gross_lo.to_numpy(), part.gross_hi.to_numpy())
            ax.axhline(0, color=INK2, lw=0.8)
            ax.grid(color=GRID, lw=0.6)
            ax.set_title(f'{side} ({regime})', fontsize=10, pad=34)
            ax.set_ylabel('cents per contract')
            if row == 1:
                ax.set_xlabel(f'price the {side} pays (cents)')
    axes[0, 0].legend(frameon=False, fontsize=7, loc='lower left')
    fig.suptitle('Fee per contract vs observed gross edge per price band (cents per contract); axis capped at +-15, arrows mark cut ends', fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / 'fee_vs_edge.png', dpi=130)
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cells = pd.read_csv(CELLS)
    net_figure(cells, 'taker', 'Taker net cents per contract by taker-price band (95% event-bootstrap interval)',
               'price the taker pays (cents)', 'taker_net')
    net_figure(cells, 'maker', 'Maker net cents per contract by price the maker pays (fills that happened, mirror of taker prints)',
               'price the maker pays (cents)', 'maker_net')
    fee_figure(cells)


if __name__ == '__main__':
    main()
