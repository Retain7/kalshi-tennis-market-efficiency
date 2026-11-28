"""Clean data -> charts. Run: python3 src/viz.py  (reads data/clean, writes calibration/ and data_visualization/)"""
import os
import random

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use('Agg')
import matplotlib.pyplot as plt

C = 'data/clean/'
m = pd.read_csv(C + 'kalshi_markets.csv')
m = m[m.series.eq('ATP') & ~m.doubles & ~m.cancelled]  # ATP singles that were actually played
c = pd.read_csv(C + 'kalshi_candles.csv.gz')
c['mid'] = (c.bid + c.ask) / 2  # bid/ask midpoint = implied probability


def calibration_histograms():
    """Start price per contract = midpoint at the last candle at or before occurrence_datetime (the only start time Kalshi has).
    Contracts without occurrence_datetime, or with no candle before it, are skipped. Bucket widths 5 and 10 points."""
    s = m.dropna(subset=['occurrence_datetime']).assign(o=lambda d: (pd.to_datetime(d.occurrence_datetime, utc=True) - pd.Timestamp(0, tz='UTC')).dt.total_seconds())  # unix seconds
    s = s.merge(c[['ticker', 'ts', 'mid']], on='ticker')
    p = s[s.ts <= s.o].sort_values('ts').groupby('ticker').mid.last().to_numpy()
    for k in (5, 10):
        edges = np.arange(0, 100 + k, k)
        plt.figure(figsize=(8, 4))
        plt.bar(edges[:-1] + k / 2, np.histogram(p * 100, edges)[0], width=k * .9)
        plt.xlabel('Implied probability at scheduled start (%)')
        plt.ylabel('Contracts')
        plt.title(f'{k}-point buckets, n={len(p)}')
        plt.savefig(f'calibration/data_visualization/calibration_graph_{k}_interval.png', dpi=120, bbox_inches='tight')
    print('calibration n', len(p))


def one_match(seed=7):
    """One random match (both players have candles). Plots player 1's bid/ask band and midpoint over time.
    Output path = <first 3 letters of player 1>/<first 3 of player 2>_match_price.png under data_visualization/."""
    have = m[m.ticker.isin(c.ticker)]
    ev = [g for _, g in have.groupby('event') if len(g) == 2]
    random.seed(seed)  # change the seed to get another match
    a, b = random.choice(ev).itertuples()
    d = c[c.ticker == a.ticker].dropna(subset=['bid', 'ask'])
    t = pd.to_datetime(d.ts, unit='s')
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.fill_between(t, d.bid, d.ask, alpha=.4)
    ax.plot(t, d.mid, lw=1)
    ax.set_ylim(0, 1)
    ax.set_ylabel(f'P({a.name} wins)')
    ax.set_title(f'{a.name} v {b.name}, result: {a.result}')
    fig.autofmt_xdate()
    p = f'data_visualization/{a.name[:3].lower()}/{b.name[:3].lower()}_match_price.png'
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fig.savefig(p, dpi=120, bbox_inches='tight')
    print(p, a.event)


if __name__ == '__main__':
    calibration_histograms()
    one_match()
