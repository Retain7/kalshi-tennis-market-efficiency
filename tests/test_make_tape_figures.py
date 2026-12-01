"""Tests for the data-prep function of data_visualization/make_tape_figures.py."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'data_visualization'))
from make_tape_figures import prep_cells  # noqa: E402


def synthetic():
    base = dict(regime='pre-match', stage='train', tour='ATP', stratum='all', variant='main', events=5, net=1.0)
    rows = [dict(base, band='1-9', side='taker'), dict(base, band='10-19', side='taker'),
            dict(base, band='1-9', side='maker'), dict(base, band='10-19', side='maker'),
            dict(base, band='1-9', side='taker', tour='WTA'), dict(base, band='1-9', side='taker', variant='other')]
    return pd.DataFrame(rows)


def test_taker_filters_and_orders():
    out = prep_cells(synthetic(), 'taker')
    assert list(out.label) == ['1-9', '10-19'] and list(out.order) == [0, 1]


def test_maker_labels_mirrored_and_sorted_ascending():
    out = prep_cells(synthetic(), 'maker')
    assert list(out.label) == ['81-90', '91-99'] and list(out.order) == [0, 1]


def test_carried_flag_set_for_cell_with_carried_p_in_any_stage():
    cells = synthetic()
    cells['holm_p_carried'] = float('nan')
    cells.loc[(cells.side == 'taker') & (cells.band == '10-19'), 'holm_p_carried'] = 0.2
    out = prep_cells(cells, 'taker')
    assert list(out.carried) == [False, True]
