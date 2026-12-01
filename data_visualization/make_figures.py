"""Figures for the data checks. One function per figure, reading files already on disk; PNGs are written next to this script.
Run from the project root: python3 data_visualization/make_figures.py
"""
import json
import sys
import warnings
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml
from tdm.fees import trade_fee
from matplotlib.colors import LinearSegmentedColormap, LogNorm

OUT = Path('data_visualization')
BLUE, ORANGE = '#257de0', '#f47230'  # categorical slots 1 and 2 (dataviz default palette)
INK, INK2, GRID_COLOR = '#191919', '#666666', '#e6e6e6'
BLUES = LinearSegmentedColormap.from_list('blues', ['#cce3fd', '#84b9f3', '#257de0', '#1757ac', '#0e3d7e'])
NO_FINAL, FINAL_STARTED = 0, 1  # special round codes of b_eligibility
ROUND_ORDER = [256, 128, 64, 32, 16, 8, 4, 2, 0, 1]
ROUND_LABEL = {256: 'Before first match', 128: 'First round (128)', 64: 'Round of 64', 32: 'Round of 32', 16: 'Round of 16', 8: 'Quarterfinal', 4: 'Semifinal',
               2: 'Final', 0: 'Final or later, no final market', 1: 'Final started (final market exists)'}

plt.rcParams.update({'font.size': 10, 'axes.edgecolor': GRID_COLOR, 'axes.labelcolor': INK2, 'xtick.color': INK2, 'ytick.color': INK2, 'axes.titlecolor': INK,
                     'axes.spines.top': False, 'axes.spines.right': False, 'axes.grid': True, 'grid.color': GRID_COLOR, 'grid.linewidth': 0.8, 'axes.axisbelow': True})


# Args: fig (Figure); title (str); subtitle (str); name (str) file name.
# Returns: None. Modifies: writes OUT / name.
# Goal: shared title block and save.
def save(fig, title, subtitle, name):
    fig.suptitle(title, x=0.01, ha='left', fontsize=13, color=INK, y=0.995)
    fig.text(0.01, 0.935, subtitle, ha='left', fontsize=9, color=INK2)
    (OUT / name).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / name, dpi=150, bbox_inches='tight', facecolor='white')
    plt.close(fig)


# Goal: sum-of-prices check against the bid-ask gap limit (reads sum_check_by_gap.csv).
def sum_check_vs_gap():
    d = pd.read_csv(OUT / 'sum_check/sum_check_by_gap.csv')
    fig, ax = plt.subplots(1, 3, figsize=(14, 4.2))
    ax[0].plot(d.gap, d.time_points_with_tight_quote / 1000, color=BLUE, lw=2, marker='o', ms=4)
    ax[0].set(title='Hourly time points with at least one tight quote', xlabel='Gap limit (dollars)', ylabel='Time points (thousands)')
    ax[1].plot(d.gap, 100 * (1 - d.share_time_points_skipped), color=BLUE, lw=2, marker='o', ms=4)
    ax[1].set(title='Share of time points where every remaining\nplayer is tight-quoted (ask side checked)', xlabel='Gap limit (dollars)', ylabel='Percent of all hourly time points')
    ax[2].fill_between(d.gap, d.sum_mid_p10, d.sum_mid_p90, color=BLUE, alpha=0.2, lw=0, label='10th to 90th percentile')
    ax[2].plot(d.gap, d.sum_mid_median, color=BLUE, lw=2, marker='o', ms=4, label='Median')
    ax[2].axhline(1, color=INK2, lw=1, ls='--')
    ax[2].text(0.15, 1.005, '$1.00', color=INK2, ha='right', va='bottom', fontsize=9)
    ax[2].set(title='Sum of midpoints of tight-quoted players', xlabel='Gap limit (dollars)', ylabel='Sum of midpoints (dollars)')
    ax[2].legend(frameon=False, loc='lower right')
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    save(fig, 'Sum-of-prices check: how many quotes pass each bid-ask gap limit, and what they add up to',
         '33 outright events, hourly grid. A quote is tight when ask minus bid is below the limit. The sum covers only tight-quoted players, so at small limits it leaves players out.',
         'sum_check/sum_check_vs_gap.png')


# Goal: episode counts against the freshness limit, buy-No and buy-Yes, any-age count as reference (reads freshness_by_minutes.csv).
def episodes_vs_freshness():
    d = pd.read_csv(OUT / 'eligibility/freshness_by_minutes.csv').groupby('limit_minutes').sum(numeric_only=True)
    n_events = pd.read_csv('reports/b8_events.csv').status.eq('ok').sum()
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.2))
    for a, kind, color, name in [(ax[0], 'no', BLUE, 'Buy-No on every player'), (ax[1], 'yes', ORANGE, 'Buy-Yes on every player')]:
        a.plot(d.index, d[f'{kind}_episodes'], color=color, lw=2, marker='o', ms=5)
        ref = d[f'{kind}_episodes_any_age'].iloc[0]
        a.axhline(ref, color=INK2, lw=1, ls='--')
        a.text(10, ref, f'Any quote age: {ref:,}', color=INK2, ha='right', va='bottom', fontsize=9)
        for x in (1, 5, 10):
            a.annotate(f'{d.loc[x, f"{kind}_episodes"]:,}', (x, d.loc[x, f'{kind}_episodes']), textcoords='offset points', xytext=(0, 7), ha='center', fontsize=9, color=INK)
        a.set(title=name, xlabel='Freshness limit: oldest quote allowed (minutes)', ylabel='Episodes', xticks=range(1, 11), ylim=(0, ref * 1.12))
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    save(fig, 'Price-sum violation episodes counted when every quote used is at most N minutes old',
         f'{n_events} events with elimination times, all rounds including after the last match. Dashed line: episodes counted with quotes of any age.',
         'eligibility/episodes_vs_freshness.png')


# Goal: episodes by round, fresh (5 min) vs any age, buy-No and buy-Yes (reads reports/b8_by_round.csv).
def episodes_by_round():
    raw = pd.read_csv('reports/b8_by_round.csv')
    last = raw[raw.round_size.isin([NO_FINAL, FINAL_STARTED])].groupby('event').round_size.max()  # label at the end of each event
    d = raw.groupby('round_size').sum(numeric_only=True).reindex(ROUND_ORDER, fill_value=0)
    y = np.arange(len(ROUND_ORDER))
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.6), sharey=True)
    for a, kind, name in [(ax[0], 'no', 'Buy-No on every player'), (ax[1], 'yes', 'Buy-Yes on every player')]:
        a.barh(y - 0.2, d[f'{kind}_episodes'], 0.38, color=BLUE, label='Any quote age')
        a.barh(y + 0.2, d[f'{kind}_episodes_fresh'], 0.38, color=ORANGE, label='All quotes at most 5 min old')
        for yi, v1, v2 in zip(y, d[f'{kind}_episodes'], d[f'{kind}_episodes_fresh']):
            a.text(v1, yi - 0.2, f' {v1:,}', va='center', fontsize=8, color=INK)
            a.text(v2, yi + 0.2, f' {v2:,}', va='center', fontsize=8, color=INK)
        a.set(title=name, xlabel='Episodes')
        a.grid(axis='y', visible=False)
        a.set_xlim(0, d[f'{kind}_episodes'].max() * 1.15 + 1)
    ax[0].set_yticks(y, [ROUND_LABEL[r] for r in ROUND_ORDER])
    ax[0].invert_yaxis()
    ax[0].legend(frameon=False, loc='lower right')
    fig.tight_layout(rect=(0, 0, 1, 0.88))
    save(fig, 'Price-sum violation episodes by round of the tournament',
         'Round = round in progress at the episode start; a round is past once more than half of its matches have started. '
         f'{(last == NO_FINAL).sum()} of {len(last)} events with a final-or-later label have no final market.',
         'eligibility/episodes_by_round.png')


# Goal: eligible minutes by event and round, buy-No and buy-Yes heatmaps (reads reports/b8_by_round.csv).
def eligible_minutes_heatmap():
    d = pd.read_csv('reports/b8_by_round.csv')
    n_events = d.event.nunique()
    events = d.groupby('event').no_eligible_minutes.sum().sort_index().index
    fig, ax = plt.subplots(1, 2, figsize=(15, 10), sharey=True)
    for a, kind, name in [(ax[0], 'no', 'Buy-No eligible'), (ax[1], 'yes', 'Buy-Yes eligible')]:
        m = d.pivot_table(index='event', columns='round_size', values=f'{kind}_eligible_minutes', aggfunc='sum').reindex(index=events, columns=ROUND_ORDER) / 60
        shown = m.where(m > 0)
        im = a.imshow(shown.to_numpy(), aspect='auto', cmap=BLUES, norm=LogNorm(vmin=0.1, vmax=np.nanmax(d[['no_eligible_minutes', 'yes_eligible_minutes']].to_numpy()) / 60))
        for (i, j), v in np.ndenumerate(m.to_numpy()):
            label = '' if np.isnan(v) else ('0' if v == 0 else f'{v:.0f}' if v >= 1 else '<1')
            a.text(j, i, label, ha='center', va='center', fontsize=7, color='white' if v >= 100 else INK)
        a.set_xticks(range(len(ROUND_ORDER)), [ROUND_LABEL[r] for r in ROUND_ORDER], rotation=40, ha='right')
        a.set_title(name, loc='left')
        a.grid(False)
    ax[0].set_yticks(range(len(events)), events)
    fig.colorbar(im, ax=ax, shrink=0.5, label='Eligible hours (log scale)')
    save(fig, 'Hours each event spent eligible for the price-sum rules, by round',
         f'Cell = eligible hours (any quote age). Blank = round not present; 0 = present but never eligible. {n_events} events with elimination times.',
         'eligibility/eligible_minutes_heatmap.png')


# Goal: sum-of-prices check against the quote-age limit at gap 0.10, any age as the last point (reads sum_check_by_quote_age.csv).
def sum_check_vs_quote_age():
    d = pd.read_csv(OUT / 'sum_check/sum_check_by_quote_age.csv', dtype={'max_quote_age_min': str})
    d = pd.concat([d[d.max_quote_age_min != 'any'], d[d.max_quote_age_min == 'any']])  # minutes 1-10 first, any age last
    x = np.arange(len(d))
    m = slice(0, len(d) - 1)  # minute limits; the any-age point is drawn apart, not joined by a line
    checked = 100 * (1 - d.share_time_points_skipped)
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.8))
    for xs, g in [(x[m], d.iloc[m]), (x[-1:], d.iloc[-1:])]:
        ax[0].fill_between(xs, g.sum_mid_p10, g.sum_mid_p90, color=BLUE, alpha=0.2, lw=0)
        ax[0].plot(xs, g.sum_mid_median, color=BLUE, lw=2, marker='o', ms=5)
    ax[0].vlines(x[-1], d.sum_mid_p10.iloc[-1], d.sum_mid_p90.iloc[-1], color=BLUE, alpha=0.35, lw=8)
    ax[0].axhline(1, color=INK2, lw=1, ls='--')
    ax[0].text(0, 1.01, '$1.00', color=INK2, ha='left', va='bottom', fontsize=9)
    ax[0].text(4.5, 0.03, 'Shaded: 10th to 90th percentile of time points. Line: median.', color=INK2, ha='center', fontsize=8.5)
    for i in (0, 4, len(x) - 1):
        ax[0].annotate(f'{d.sum_mid_median.iloc[i]:.2f}', (x[i], d.sum_mid_median.iloc[i]), textcoords='offset points', xytext=(-12 if i == len(x) - 1 else 0, -14), ha='center', fontsize=9, color=INK)
    ax[0].set(title='Sum of midpoints of players with a tight, recent enough quote', ylabel='Sum of midpoints (dollars)', ylim=(0, 1.25))
    ax[1].plot(x[m], checked.iloc[m], color=BLUE, lw=2, marker='o', ms=5)
    ax[1].plot(x[-1:], checked.iloc[-1:], color=BLUE, marker='o', ms=5)
    for i in (0, 4, len(x) - 1):
        ax[1].annotate(f'{checked.iloc[i]:.2f}%', (x[i], checked.iloc[i]), textcoords='offset points', xytext=(0, 8), ha='center', fontsize=9, color=INK)
    ax[1].set(title='Share of time points where every remaining player\nhas a tight, recent enough quote (sell-side check possible)', ylabel='Percent of all hourly time points',
              ylim=(0, checked.max() * 1.2))
    for a in ax:
        a.set_xticks(x, d.max_quote_age_min.replace('any', 'Any age'))
        a.set_xlabel('Oldest quote allowed (minutes)')
    fig.tight_layout(rect=(0, 0, 1, 0.86))
    save(fig, 'Sum-of-prices check: what the prices add up to when only recent quotes are used',
         '33 outright events, hourly grid, bid-ask gap under \\$0.10. Players without a recent enough quote are left out of the sum, so a lower sum means fewer players counted, not cheaper prices.',
         'sum_check/sum_check_vs_quote_age.png')


KALSHI = Path('data/processed/kalshi')
FULL_EVENT, PARTIAL_EVENT = 'KXWMENSINGLES-25', 'KXAOMEN-26'  # example events: every draw player listed vs 23 of 128 listed


# Args: kind (str) 'outright' or 'match'.
# Returns: DataFrame, one row per candle inside its market's open <= t < close window: ticker, tourney_id, end_ts, bid, ask (dollars, NaN = empty side), volume (contracts),
#          minutes (how long the row is the latest quote: until the next row or the close).
# Goal: candles weighted by the minutes they stand, the same carry-forward rule as the eligibility table.
def candle_minutes(kind):
    m = pd.read_csv(KALSHI / f'kalshi_markets_{kind}.csv.gz', usecols=['ticker', 'tourney_id', 'match_id', 'open_ts', 'close_ts'])
    c = pd.read_csv(KALSHI / f'kalshi_candles_{kind}.csv.gz', usecols=['ticker', 'end_ts', 'yes_bid_c', 'yes_ask_c', 'volume']).drop_duplicates(['ticker', 'end_ts'])
    c = c.merge(m, on='ticker').sort_values(['ticker', 'end_ts'])
    c = c[(c.end_ts >= c.open_ts) & (c.end_ts < c.close_ts)]
    nxt = c.groupby('ticker').end_ts.shift(-1).fillna(c.close_ts)
    return c.assign(minutes=np.ceil((nxt - c.end_ts) / 60).clip(lower=1), bid=(c.yes_bid_c / 1e4).where(c.yes_bid_c > 0), ask=(c.yes_ask_c / 1e4).where(c.yes_ask_c < 10000),
                    volume=c.volume / 100)


# Args: values (array); weights (array). Returns: (x, y) sorted values and weighted cumulative share. Goal: weighted empirical CDF.
def wcdf(values, weights):
    order = np.argsort(values)
    return np.asarray(values)[order], np.cumsum(np.asarray(weights)[order]) / np.sum(weights)


# Goal: (1) per event: outright players listed against draw size, and share of draw matches with a match market (reads reports/b8_events.csv, in_scope_events.csv).
def coverage_per_event():
    d = pd.read_csv('reports/b8_events.csv').merge(pd.read_csv('reports/in_scope_events.csv')[['event', 'tour', 'year']], on='event')
    d = d.assign(label=d.event + ' (' + d.tour + ')').sort_values(['tour', 'year', 'event'], ascending=[False, False, True])
    y = np.arange(len(d))
    fig, ax = plt.subplots(1, 2, figsize=(13, 9.5), sharey=True)
    ax[0].barh(y, d.draw_players, 0.7, color=GRID_COLOR, label='Players in the draw')
    ax[0].barh(y, d.players_with_outright, 0.7, color=BLUE, label='Players with an outright market')
    for yi, n, k in zip(y, d.draw_players, d.players_with_outright):
        ax[0].text(n + 1, yi, f'{k}/{n}', va='center', fontsize=8, color=INK)
    ax[0].set(title='Outright players listed vs draw size', xlabel='Players', xlim=(0, 150))
    ax[0].legend(frameon=False, loc='upper center', bbox_to_anchor=(0.5, -0.06), ncol=2)
    share = 100 * d.main_matches / (d.draw_players - 1)
    ax[1].barh(y, share, 0.7, color=BLUE)
    for yi, s, k in zip(y, share, d.main_matches):
        ax[1].text(s + 1, yi, f'{s:.0f}% ({k})', va='center', fontsize=8, color=INK)
    ax[1].axvline(50, color=INK2, lw=1, ls='--')
    ax[1].text(51, -0.9, 'Below 50%: no elimination times', fontsize=8, color=INK2)
    ax[1].set(title='Draw matches with a match market', xlabel='Percent of draw matches (players minus 1)', xlim=(0, 125))
    ax[0].set_yticks(y, d.label)
    ax[0].invert_yaxis()
    for a in ax:
        a.grid(axis='y', visible=False)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    save(fig, 'What Kalshi listed for each of the 33 events', 'Left: how many draw players had a market on winning the title. Right: main-draw matches with a two-player match market. '
         'Above 100% means more linked markets than draw matches.', 'market_description/coverage_per_event.png')


# Goal: (2) players listed vs players still in over time, one fully listed and one partly listed event (reads eligibility_minute.csv.gz).
def listed_vs_remaining():
    e = pd.read_csv('data/processed/eligibility/eligibility_minute.csv.gz', usecols=['event', 't', 'n_remaining', 'n_listed', 'n_remaining_listed'])
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.4), sharey=True)
    for a, ev, name in [(ax[0], FULL_EVENT, 'Wimbledon 2025 men: all 128 players listed'), (ax[1], PARTIAL_EVENT, 'Australian Open 2026 men: 23 of 128 listed')]:
        g = e[e.event == ev].iloc[::30]
        t = pd.to_datetime(g.t, unit='s')
        a.plot(t, g.n_listed, color=ORANGE, lw=2, label='Players with an open market (any book)')
        a.plot(t, g.n_remaining_listed, color=BLUE, lw=2, label='Players still in, with an open market')
        a.plot(t, g.n_remaining, color=INK, lw=1.5, ls='--', label='Players still in')
        a.set(title=name, ylabel='Players', yscale='log', yticks=[1, 2, 4, 8, 16, 32, 64, 128], yticklabels=[1, 2, 4, 8, 16, 32, 64, 128])
        a.tick_params(axis='x', rotation=30)
    ax[0].legend(frameon=False, loc='lower left')
    fig.tight_layout(rect=(0, 0, 1, 0.88))
    save(fig, 'Players with an open outright market vs players still in the tournament', 'Open market = inside its open-close window with at least one candle so far '
         '(last candle carried forward); includes books with no bid. '
         'Still in = not yet eliminated by a settled match market. Log scale; sampled every 30 minutes.', 'market_description/listed_vs_remaining.png')


# Goal: (3) age of the quote in use, outright vs match, weighted by minutes (reads candles).
def quote_age(out, mat):
    fig, ax = plt.subplots(figsize=(8, 4.4))
    x = np.unique(np.round(np.logspace(0, 4.5, 200)))
    for d, color, name in [(out, BLUE, 'Outright markets'), (mat, ORANGE, 'Match markets')]:
        g, total = d.minutes.to_numpy(), d.minutes.sum()
        share = [100 * np.minimum(g, a).sum() / total for a in x]  # a row standing g minutes gives quotes aged 0..g-1; min(g, a) of them are under a minutes old
        ax.plot(x, share, color=color, lw=2, label=f'{name}: {share[0]:.0f}% of minutes have a new candle')
    for m, s in [(5, '5 min'), (60, '1 hour'), (1440, '1 day')]:
        ax.axvline(m, color=INK2, lw=1, ls=':')
        ax.text(m * 1.08, 2, s, fontsize=8, color=INK2)
    ax.set(xscale='log', xlabel='Quote age: minutes since the last candle (log scale)', ylabel='Percent of open market-minutes with age below this', ylim=(0, 100))
    ax.legend(frameon=False, loc='lower right')
    fig.tight_layout(rect=(0, 0, 1, 0.86))
    save(fig, 'How old the quote in use is', 'Every minute a market is open counts once. A minute without a new 1-minute candle reuses the last one; its age is the time since that candle.',
         'market_description/quote_age_cdf.png')


# Goal: (4) bid-ask gap, outright vs match, weighted by minutes; one-sided minutes excluded and reported (reads candles).
def spread_cdf(out, mat):
    fig, ax = plt.subplots(figsize=(8, 4.4))
    for d, color, name in [(out, BLUE, 'Outright markets'), (mat, ORANGE, 'Match markets')]:
        both = d.bid.notna() & d.ask.notna()
        x, y = wcdf((d.ask - d.bid)[both].round(2).to_numpy(), d.minutes[both].to_numpy())
        med = x[np.searchsorted(y, 0.5)]
        ax.step(x, 100 * y, color=color, lw=2, where='post',
                label=f'{name}: median ${med:.2f}; {100 * (1 - d.minutes[both].sum() / d.minutes.sum()):.0f}% of minutes one-sided, not shown')
    ax.axvline(0.10, color=INK2, lw=1, ls='--')
    ax.text(0.105, 20, 'Tight-quote limit \\$0.10', fontsize=8, color=INK2)
    ax.set(xscale='log', xlabel='Ask minus bid (dollars, log scale)', ylabel='Percent of two-sided market-minutes', ylim=(0, 100), xlim=(0.01, 1))
    ax.legend(frameon=False, loc='center right', fontsize=8.5)
    fig.tight_layout(rect=(0, 0, 1, 0.86))
    save(fig, 'Bid-ask gap: outright vs match markets', 'Each open minute with both a bid and an ask counts once (last candle carried forward). Price step is $0.01.',
         'market_description/spread_cdf.png')


# Goal: (5) match overround: sum of the two players' asks and sum of bids per minute, both sides real (reads candles).
def match_overround(mat):
    sums = {'ask': [], 'bid': []}
    for _, m in mat.groupby('match_id'):
        if m.ticker.nunique() != 2:
            continue
        grid = np.arange(m.end_ts.min(), m.close_ts.min(), 60)
        legs = [g.set_index('end_ts')[['bid', 'ask']].reindex(grid).ffill() for _, g in m.groupby('ticker')]  # carry forward on the minute grid
        for side in sums:
            s = (legs[0][side] + legs[1][side]).dropna()
            sums[side].append(s.to_numpy())
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.2))
    for a, side, name in [(ax[0], 'ask', 'Sum of the two Yes asks (cost to buy both players)'), (ax[1], 'bid', 'Sum of the two Yes bids (proceeds from selling both)')]:
        s = np.round(np.concatenate(sums[side]), 2)
        v, n = np.unique(s, return_counts=True)
        keep = (v >= 0.9) & (v <= 1.3)
        a.bar(v[keep], 100 * n[keep] / n.sum(), 0.008, color=BLUE)
        a.axvline(1, color=INK2, lw=1, ls='--')
        wrong = (s < 1).mean() if side == 'ask' else (s > 1).mean()
        a.text(0.98, 0.95, f'Median ${np.median(s):.2f}\n{"Below" if side == "ask" else "Above"} $1.00: {100 * wrong:.2f}% of minutes\n'
               f'Outside $0.90-1.30: {100 * (1 - n[keep].sum() / n.sum()):.1f}%', transform=a.transAxes, ha='right', va='top', fontsize=9, color=INK)
        a.set(title=name, xlabel='Dollars', ylabel='Percent of match-minutes')
    fig.tight_layout(rect=(0, 0, 1, 0.88))
    save(fig, 'Match markets: what both sides of one match add up to', f'{sum(len(x) > 0 for x in sums["ask"]):,} matches, every minute from the first candle to the close where both '
         'players have that side quoted. A fair, fee-free book sums to $1.00.', 'market_description/match_overround.png')


# Goal: (6) outright price paths of the 8 highest-priced players of one event, with the moment each was eliminated (reads candles, markets, draw).
def price_paths(out):
    from tdm.analysis.b_eligibility import match_facts  # reuse the elimination rule of the eligibility table
    tid = '2025-ATP-' + FULL_EVENT
    mk = pd.read_csv(KALSHI / 'kalshi_markets_outright.csv.gz', usecols=['ticker', 'player_id', 'player_name'])
    mm = pd.read_csv(KALSHI / 'kalshi_markets_match.csv.gz', usecols=['ticker', 'tourney_id', 'match_id', 'player_id', 'close_ts', 'settle_ts', 'settle_value', 'rules_primary'])
    draw = {s['player_id'] for s in json.loads(Path(f'data/processed/draws/{tid}.json').read_text())['slots'] if s['player_id']}
    elim = match_facts(mm[mm.tourney_id == tid], draw)[1].set_index('player_id').elim_ts
    d = out[out.tourney_id == tid].merge(mk, on='ticker')
    d = d.assign(mid=(d.bid + d.ask) / 2).dropna(subset=['mid'])
    d = d[d.end_ts >= d.end_ts.max() - 21 * 86400]  # the last three weeks: draw release to final
    top = d.groupby('ticker').mid.median().nlargest(8).index
    fig, ax = plt.subplots(figsize=(12, 5))
    colors = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647']
    for color, tick in zip(colors, top):
        g = d[d.ticker == tick]
        t = pd.to_datetime(g.end_ts, unit='s')
        ax.step(t, g.mid, color=color, lw=1.5, where='post', label=g.player_name.iloc[0])
        e = elim.get(int(g.player_id.iloc[0]), np.nan)
        if not np.isnan(e):
            ax.plot(pd.to_datetime(e, unit='s'), 0, 'x', color=color, ms=9, mew=2.5)
    ax.set(ylabel='Midpoint of bid and ask (dollars)', ylim=(-0.03, 1.02))
    ax.legend(frameon=False, ncol=4, loc='upper left', fontsize=9)
    fig.tight_layout(rect=(0, 0, 1, 0.88))
    save(fig, 'Wimbledon 2025 men: title-winner prices of the 8 highest-priced players', 'Last three weeks of trading. Midpoint at each candle with both a bid and an ask. '
         'X on the axis = settlement time of the match market the player lost.', 'market_description/price_paths_example.png')


# Goal: (7) traded contracts per event, outright vs match markets (reads market volume).
def volume_per_event():
    ev = pd.read_csv('reports/in_scope_events.csv')
    vol = pd.concat([pd.read_csv(KALSHI / f'kalshi_markets_{k}.csv.gz', usecols=['tourney_id', 'volume']).assign(kind=k) for k in ('outright', 'match')])
    v = vol.groupby(['tourney_id', 'kind']).volume.sum().unstack().reindex(ev.tourney_id).fillna(0) / 100
    v.index = ev.event + ' (' + ev.tour + ')'
    v = v.sort_values('outright')
    y = np.arange(len(v))
    fig, ax = plt.subplots(figsize=(10, 9.5))
    ax.barh(y - 0.2, v.outright.clip(lower=1), 0.38, color=BLUE, label='Outright (title winner) markets')
    ax.barh(y + 0.2, v.match.clip(lower=1), 0.38, color=ORANGE, label='Match markets')
    ax.set_yticks(y, v.index)
    ax.set(xscale='log', xlabel='Contracts traded (log scale)')
    ax.grid(axis='y', visible=False)
    ax.legend(frameon=False, loc='lower right')
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    save(fig, 'Contracts traded per event: outright vs match markets', f'Lifetime volume summed over the event\'s markets. Total outright {v.outright.sum() / 1e6:.1f}M, '
         f'match {v.match.sum() / 1e9:.1f} billion contracts. Zero shown as 1.', 'market_description/volume_per_event.png')


# Goal: (8) when match-market trading happens relative to the close, and close-to-settlement lag (reads match candles and markets).
def match_close_timing(mat):
    h = (mat.close_ts - mat.end_ts) / 3600
    last = mat.groupby('ticker').tail(1)
    decided = ((last.bid >= 0.9) | (last.ask <= 0.1)).mean()  # last quote before close already near $1 or $0
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.2))
    x, y = wcdf(h.to_numpy(), mat.volume.to_numpy())
    ax[0].plot(x, 100 * y, color=BLUE, lw=2)
    for hh in (1, 3):
        ax[0].annotate(f'{100 * y[np.searchsorted(x, hh)]:.0f}% in last {hh} h', (hh, 100 * y[np.searchsorted(x, hh)]), textcoords='offset points', xytext=(8, -4), fontsize=9, color=INK)
    ax[0].set(title='Share of match volume traded within N hours of the close', xlabel='Hours before the market close', ylabel='Percent of contracts', xlim=(0, 24), ylim=(0, 100))
    m = pd.read_csv(KALSHI / 'kalshi_markets_match.csv.gz', usecols=['close_ts', 'settle_ts'])
    x, y = wcdf(((m.settle_ts - m.close_ts) / 60).to_numpy(), np.ones(len(m)))
    ax[1].step(x, 100 * y, color=BLUE, lw=2, where='post')
    ax[1].set(title='Minutes from close to settlement', xscale='log', xlabel='Minutes (log scale)', ylabel='Percent of match markets', ylim=(0, 100))
    fig.tight_layout(rect=(0, 0, 1, 0.88))
    save(fig, 'Match markets: trading runs up to the close, and settlement follows within minutes', f'{m.shape[0]:,} match markets. Left: contracts traded by time before the market\'s close. '
         'Right: settlement minus close. '
         f'{100 * decided:.0f}% of markets have a last pre-close bid of at least \\$0.90 or ask of at most \\$0.10.', 'market_description/match_close_timing.png')


ELIM_OFFSETS = [-180, -120, -90, -60, -30, -15, -5, 5, 15, 30, 60, 90, 120]  # minutes from the match close; fixed before looking at outcomes
ELIM_REF = -180  # reference time: title and match prices taken together here (before or early in most matches)
STAGES = ['Earlier rounds', 'Round of 16', 'Quarterfinal', 'Semifinal']


# Args: c (DataFrame) candles with ticker, end_ts, yes_bid_c, yes_ask_c. Returns: dict ticker -> (end_ts, bid, ask) arrays in dollars, sorted by end_ts. Goal: fast lookup of the last candle.
def book(c):
    return {t: (g.end_ts.to_numpy(), g.yes_bid_c.to_numpy() / 1e4, g.yes_ask_c.to_numpy() / 1e4) for t, g in c.sort_values('end_ts').groupby('ticker')}


# Args: b (tuple or None) one ticker from book; t (int) seconds; close (int) market close seconds.
# Returns: (mid, spread, age in minutes); NaN if no candle yet, a side is empty, or t is at or after the close. Goal: the last candle at or before t, carried forward until the close.
def quote(b, t, close):
    if b is None or t >= close or (i := np.searchsorted(b[0], t, side='right') - 1) < 0:
        return np.nan, np.nan, np.nan
    two = b[1][i] > 0 and b[2][i] < 1
    return ((b[1][i] + b[2][i]) / 2 if two else np.nan), (b[2][i] - b[1][i] if two else np.nan), (t - b[0][i]) / 60


# Args: b, close as in quote; times (ndarray of seconds). Returns: (mid, age, spread) float arrays like quote, one entry per time. Goal: quote for many times at once.
def quote_array(b, times, close):
    mid, age, spread = np.full(len(times), np.nan), np.full(len(times), np.nan), np.full(len(times), np.nan)
    if b is None:
        return mid, age, spread
    i = np.searchsorted(b[0], times, side='right') - 1
    ok = (i >= 0) & (times < close)
    j = i[ok]
    two = (b[1][j] > 0) & (b[2][j] < 1)
    mid[ok], age[ok] = np.where(two, (b[1][j] + b[2][j]) / 2, np.nan), (times[ok] - b[0][j]) / 60
    spread[ok] = np.where(two, b[2][j] - b[1][j], np.nan)
    return mid, age, spread


# Returns: (outright books, match books, outright markets, match markets, events) read from disk; markets keep rows with a player id; events = status ok joined with tourney_id.
# Goal: the loaders shared by the elimination study and the other-players study.
def load_elimination_inputs():
    cols = ['ticker', 'end_ts', 'yes_bid_c', 'yes_ask_c']
    ob = book(pd.read_csv(KALSHI / 'kalshi_candles_outright.csv.gz', usecols=cols).drop_duplicates(['ticker', 'end_ts']))
    mb = book(pd.read_csv(KALSHI / 'kalshi_candles_match.csv.gz', usecols=cols).drop_duplicates(['ticker', 'end_ts']))
    mo = pd.read_csv(KALSHI / 'kalshi_markets_outright.csv.gz', usecols=['ticker', 'tourney_id', 'player_id', 'close_ts']).dropna(subset=['player_id'])
    mm = pd.read_csv(KALSHI / 'kalshi_markets_match.csv.gz', usecols=['ticker', 'tourney_id', 'match_id', 'player_id', 'player_name', 'close_ts', 'settle_value']).dropna(subset=['player_id'])
    ev = pd.read_csv('reports/b8_events.csv').query("status == 'ok'").merge(pd.read_csv('reports/in_scope_events.csv')[['event', 'tourney_id']], on='event')
    return ob, mb, mo, mm, ev


# Args: tid (str) tourney id; mo, mm (DataFrame) outright and match markets from load_elimination_inputs; left_at_close (dict or None) config match_overrides.left_at_close
#       (match_id -> name of the player who left that match; the other player is the winner even though the market settled in the middle).
# Returns: (size, pos, out, wins): draw size; dict player id -> slot index; outright markets of the event indexed by player id; wins = one row per clean-settled (exactly {0, 10000}) two-player
#          main-draw match: match_id, winner, loser (player ids), winner_ticker, loser_ticker, close_ts (winner's market close), block (smallest draw block holding both = the round).
def event_wins(tid, mo, mm, left_at_close=None):
    left_at_close = left_at_close or {}
    slots = json.loads(Path(f'data/processed/draws/{tid}.json').read_text())['slots']
    size, pos = len(slots), {s['player_id']: s['slot'] - 1 for s in slots if s['player_id']}
    out = mo[mo.tourney_id == tid].assign(pid=lambda d: d.player_id.astype(int)).drop_duplicates('pid').set_index('pid')
    m = mm[(mm.tourney_id == tid) & mm.player_id.astype(int).isin(pos)].assign(pid=lambda d: d.player_id.astype(int))
    m = m[(m.groupby('match_id').ticker.transform('size') == 2) & (m.groupby('match_id').settle_value.transform(lambda v: set(v) == {0, 10000}) | m.match_id.isin(left_at_close))]
    rows = []
    for match_id, g in m.groupby('match_id'):
        leaver = left_at_close.get(match_id)
        if leaver in set(g.player_name):  # override: the named player left, the other advanced
            w, lo = g[g.player_name != leaver].iloc[0], g[g.player_name == leaver].iloc[0]
        elif set(g.settle_value) == {0, 10000}:
            w, lo = g[g.settle_value == 10000].iloc[0], g[g.settle_value == 0].iloc[0]
        else:
            continue  # override named a player who is not in the match, and the settlement is not clean
        block = 2  # smallest draw block holding both players = the round
        while pos[w.pid] // block != pos[lo.pid] // block:
            block *= 2
        rows.append({'match_id': match_id, 'winner': w.pid, 'loser': lo.pid, 'winner_ticker': w.ticker, 'loser_ticker': lo.ticker, 'close_ts': int(w.close_ts), 'block': block})
    return size, pos, out, pd.DataFrame(rows, columns=['match_id', 'winner', 'loser', 'winner_ticker', 'loser_ticker', 'close_ts', 'block'])


# Args: mb (dict) match books; w (row with winner_ticker, loser_ticker); t0 (int) match close seconds; k (int) minutes from the close.
# Returns: (average, winner_side, loser_side): the winner's match price at t0 + k min as the mean of the winner's midpoint and 1 - the loser's midpoint, and each side alone (NaN if
#          that side is not two-sided; average NaN only if both are). Goal: the match-price reads used for the implied value and its noise control.
def match_mid(mb, w, t0, k):
    pw, pl = quote(mb.get(w.winner_ticker), t0 + 60 * k, t0)[0], quote(mb.get(w.loser_ticker), t0 + 60 * k, t0)[0]
    return (np.nanmean([pw, 1 - pl]) if (pw == pw or pl == pl) else np.nan), pw, 1 - pl


# Returns: DataFrame, one row per clean-settled main-draw match whose winner has an outright market, in events with elimination times: event, match_id, winner (player id), stage (from draw
#          positions), t0 (match close), out_ref / match_ref (winner's title and match midpoints at ELIM_REF; match uses both players' books), age_ref (title quote age, min), implied
#          (out_ref / match_ref), 
#          match_w / match_l (each side alone at ELIM_REF), 
#          match_150 / match_210 (match price at -150 / -210 min), mid_{k} and age_{k} for k in ELIM_OFFSETS, spread_5, spread_60. Writes OUT / 'elimination/elimination_moves.csv'.
# Goal: the winner's title price around the end of the match it won, against the price the two markets imply: P(title) = P(win match) * P(title | won), so after the win the
#       title price should be title / match, both taken at the same earlier time. Midpoints need both sides; a quote is the last candle at or before t, until the market close.
def elimination_moves():
    ob, mb, mo, mm, ev = load_elimination_inputs()
    rows = []
    for event, tid in zip(ev.event, ev.tourney_id):
        size, pos, out, wins = event_wins(tid, mo, mm, CONFIG['match_overrides']['left_at_close'])
        for w in wins.itertuples():
            if w.winner not in out.index or w.block == size:
                continue  # no title market for the winner; or the final: no title market left afterwards
            t0, o = w.close_ts, out.loc[w.winner]
            bo = ob.get(o.ticker)
            r = {'event': event, 'match_id': w.match_id, 'winner': w.winner,
                 'stage': {size // 2: 'Semifinal', size // 4: 'Quarterfinal', size // 8: 'Round of 16'}.get(w.block, 'Earlier rounds'), 't0': t0}
            r['out_ref'], _, r['age_ref'] = quote(bo, t0 + 60 * ELIM_REF, o.close_ts)
            r['match_ref'], r['match_w'], r['match_l'] = match_mid(mb, w, t0, ELIM_REF)
            r['match_150'], r['match_210'] = match_mid(mb, w, t0, -150)[0], match_mid(mb, w, t0, -210)[0]  # two more reads of the same price, 30 min either side
            r['implied'] = r['out_ref'] / r['match_ref']
            for k in ELIM_OFFSETS:
                r[f'mid_{k}'], spread, r[f'age_{k}'] = quote(bo, t0 + 60 * k, o.close_ts)
                if k in (5, 60):
                    r[f'spread_{k}'] = spread
            rows.append(r)
    d = pd.DataFrame(rows)
    d.to_csv(OUT / 'elimination/elimination_moves.csv', index=False)
    return d


# Args: d (DataFrame) from elimination_moves. Returns: DataFrame of usable rows (title and match price at the reference, title price 5 min before and after the close)
#       with implied_move, move_{k} (mid_k - out_ref) and excess_{k} (mid_k - implied). Rows with implied above CFG implied_max (1 = title price above match price, impossible
#       for a true probability; noise in the two midpoints) are dropped.
def elimination_usable(d):
    d = d.dropna(subset=['implied', 'out_ref', 'mid_-5', 'mid_5'])
    d = d[d.implied <= CFG['implied_max']].copy()
    d['implied_move'] = d.implied - d.out_ref
    for k in ELIM_OFFSETS:
        d[f'move_{k}'], d[f'excess_{k}'] = d[f'mid_{k}'] - d.out_ref, d[f'mid_{k}'] - d.implied
    return d


# Goal: (9) median path of the winner's title price, as a share of the move the two markets imply, around the close of the match it won; one line per round.
def elimination_path(d):
    d = elimination_usable(d)
    d = d[d.implied_move >= 0.02]  # a share of a tiny implied move is noise
    fig, ax = plt.subplots(figsize=(10, 4.8))
    x = [ELIM_REF] + ELIM_OFFSETS[1:]
    for color, st in zip([BLUE, ORANGE, '#00b894', '#f2a600'], STAGES):
        g = d[d.stage == st]
        share = np.column_stack([np.zeros(len(g))] + [(g[f'move_{k}'] / g.implied_move).to_numpy() for k in ELIM_OFFSETS[1:]])
        med = np.nanmedian(share, 0)
        ax.plot(x, med, color=color, lw=2, marker='o', ms=4)
        if st in ('Earlier rounds', 'Semifinal'):
            ax.fill_between(x, np.nanpercentile(share, 25, 0), np.nanpercentile(share, 75, 0), color=color, alpha=0.12, lw=0)
        ax.annotate(f'{st} ({len(g)} matches, {g.event.nunique()} events)', (x[-1], med[-1]), xytext=(6, {'Semifinal': 7, 'Quarterfinal': -6}.get(st, 0)), textcoords='offset points',
                    va='center', fontsize=8.5, color=INK)
    ax.axhline(1, color=INK2, lw=1, ls='--')
    ax.text(ELIM_REF + 2, 1.03, 'Full move: title price ÷ match price, both 3 h before the close', fontsize=8, color=INK2)
    ax.axvline(0, color=INK2, lw=1, ls=':')
    ax.text(2, -0.15, 'Match market closes (match over)', fontsize=8, color=INK2)
    ax.set(xlabel='Minutes from the match-market close', ylabel='Share of the implied move done', xlim=(ELIM_REF - 5, 230), ylim=(-0.2, 1.3))
    fig.tight_layout(rect=(0, 0, 1, 0.88))
    save(fig, 'Winners\' title prices reach most, not all, of the move the match price implies, and do not snap back',
         f'Exploratory. Median per round; bands = middle half (earlier rounds, semifinals). {d.event.nunique()} events, {len(d)} wins; '
         'winners with a two-sided title quote 5 min before and after the close and an implied move of at least $0.02.',
         'elimination/elimination_path.png')


# Goal: (10) actual vs implied move of the winner's title price, one hour after the close, split by whether the title quote was fresh; and the distribution of the gap.
def elimination_gap(d):
    d = elimination_usable(d).dropna(subset=['move_60'])
    fresh = (d.age_ref <= 5) & (d['age_-5'] <= 5) & (d.age_5 <= 5)
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.8))
    for mask, color, name in [(~fresh, ORANGE, 'A title quote older than 5 min at a reference time'), (fresh, BLUE, 'All title quotes under 5 min old')]:
        g = d[mask]
        ratio = (g.implied_move * g.move_60).sum() / (g.implied_move ** 2).sum()
        ax[0].scatter(g.implied_move, g.move_60, s=14, color=color, alpha=0.55, edgecolor='white', lw=0.4, label=f'{name}: {len(g)}, slope {ratio:.2f}')
    ax[0].plot([0, 0.45], [0, 0.45], color=INK2, lw=1, ls='--')
    ax[0].text(0.3, 0.33, 'Actual = implied', fontsize=8, color=INK2, rotation=33)
    ax[0].set(title='Title-price change: actual (to 1 h after) vs implied', xlabel='Implied change (dollars)', ylabel='Actual change (dollars)', xlim=(-0.01, 0.45), ylim=(-0.12, 0.5))
    ax[0].legend(frameon=False, loc='upper left', fontsize=8.5)
    for col, color, name in [('excess_5', BLUE, '5 min after'), ('excess_120', ORANGE, '2 h after')]:
        c = (100 * d[col]).clip(-10, 10).round()
        v, n = np.unique(c, return_counts=True)
        ax[1].bar(v + (-0.2 if col == 'excess_5' else 0.2), 100 * n / n.sum(), 0.38, color=color, label=f'{name}: median {100 * d[col].median():+.1f} cents')
    ax[1].axvline(0, color=INK2, lw=1, ls='--')
    ax[1].set(title='Title price minus implied value', xlabel='Cents (clipped at ±10)', ylabel='Percent of matches')
    ax[1].legend(frameon=False, loc='upper left')
    fig.tight_layout(rect=(0, 0, 1, 0.88))
    save(fig, 'After a win, the winner\'s title price ends slightly below what the match price implied, and the gap stays',
         f'Exploratory. {len(d)} match wins in {d.event.nunique()} events. Implied value = title price ÷ match price, both 3 h before the match-market close. '
         'Midpoints of the title market; a gap of 1-2 cents is inside a typical bid-ask gap.',
         'elimination/elimination_gap.png')


# ----- Other players around each match close (PROJECT_SPEC.md H.1 item 10) and the second formal test. Constants live in config/default.yaml (other_players).
CONFIG = yaml.safe_load(Path('config/default.yaml').read_text())
CFG = CONFIG['other_players']
TM = 'time-matched placebo'  # kind label of placebo times drawn with the real close-hour distribution; plain 'placebo' = uniform in time (first variant)
PLACEBOS = ['placebo', TM]
GRID = np.r_[np.arange(-30, 31), np.arange(35, 121, 5)]  # minutes from the close: every minute -30..+30, then every 5 min to +120
ALL_OFFSETS = np.r_[ELIM_REF, GRID]  # column 0 = the reference time (3 h before the close), columns 1.. = GRID
I60 = int(np.flatnonzero(GRID == CFG['test_offset_min'])[0])
GROUPS = ['winner', 'next-round opponent', 'same quarter', 'same half', 'other half']
SAMPLES = {'all two-sided': False, 'fresh two-sided': True}  # name -> fresh_only
GROUP_COLORS = dict(zip(GROUPS, [INK, BLUE, ORANGE, '#00b894', '#f2a600']))


# Args: pos (dict player id -> slot index); size (int) draw size; winner, opponent (int; opponent may be None); player (int).
# Returns: str, one of GROUPS: the player's place in the draw relative to the winner (checked in this order: winner, next-round opponent, same quarter, same half, other half).
def assign_group(pos, size, winner, opponent, player):
    quarter, half = size // 4, size // 2
    if player == winner:
        return 'winner'
    if player == opponent:
        return 'next-round opponent'
    if pos[player] // quarter == pos[winner] // quarter:
        return 'same quarter'
    return 'same half' if pos[player] // half == pos[winner] // half else 'other half'


# Args: wins (DataFrame) from event_wins; win (row of wins); pos (dict); known_by (int) latest close time (seconds) at which the opponent must already be decided.
# Returns: int player id or None: the winner of the other block of the same size next to the winner's block, i.e. who the winner meets next, if that match closed by known_by.
# Goal: next-round opponent without look-ahead (an opponent decided later is not used).
def next_opponent(wins, win, pos, known_by):
    sibling = (pos[win.winner] // win.block) ^ 1
    other = wins[(wins.block == win.block) & (wins.winner.map(lambda p: pos[p] // win.block) == sibling) & (wins.close_ts <= known_by)]
    return int(other.winner.iloc[0]) if len(other) else None


# Args: closes (array of seconds) every match close of the event; n (int) how many times; rng (np.random.Generator); min_gap_s (int); match_hour (bool).
# Returns: np.ndarray of n integer seconds between the first and last close, each at least min_gap_s from every close. Raises ValueError if none can be found (event too short).
# Goal: fake match-close times. match_hour False: uniform in time. True: the UTC hour of day of each fake time is the hour of a randomly chosen real close of the event (day uniform),
#       so fake times follow the real close-hour distribution (real closes cluster in the afternoon and evening, uniform times often fall at night).
def placebo_times(closes, n, rng, min_gap_s, match_hour=False):
    closes, kept = np.sort(np.asarray(closes)), np.empty(0, dtype=np.int64)
    for _ in range(200):
        size = max(4 * n, 100)
        if match_hour:
            t = (rng.integers(closes[0] // 86400, closes[-1] // 86400 + 1, size=size) * 86400 + rng.choice(closes % 86400 // 3600, size=size) * 3600 + rng.integers(0, 3600, size=size))
        else:
            t = rng.integers(closes[0], closes[-1] + 1, size=size)
        i = np.searchsorted(closes, t)
        gap = np.minimum(np.abs(t - closes[np.clip(i, 0, len(closes) - 1)]), np.abs(t - closes[np.clip(i - 1, 0, len(closes) - 1)]))
        kept = np.concatenate([kept, t[(gap >= min_gap_s) & (t >= closes[0]) & (t <= closes[-1])]])
        if len(kept) >= n:
            return kept[:n]
    raise ValueError('no placebo time at least min_gap_s from every close')


# Args: known_by_mode (str) 'reference' or 'close': when the next-round opponent must be decided (see config opponent_known_by); left_at_close (dict or None) overrides the config
#       match_overrides.left_at_close ({} = no override, used to count what the override changes).
# Returns: (meta, mid, age): meta = one row per (close, kind, draw, player): event, close_id, match_id, kind ('real' or 'placebo'), draw, base_t, player, group, plus mid and age arrays (rows x 80,
#          column 0 = reference, then GRID): title midpoint (NaN = no candle yet, a side empty, or market closed) and quote age in minutes. Real rows use the match close; placebo rows use
#          CFG placebo_draws fake times per close for each kind in PLACEBOS (uniform times, then time-matched), same players and groups. Players = in the draw, with an outright
#          market, not yet eliminated at the close, loser excluded; spread = bid-ask gap in dollars, same shape as mid. Returns (meta, mid, age, spread).
# Goal: the grid behind every other-players table, figure and the second test.
def other_players_grid(known_by_mode=None, left_at_close=None):
    known_by_mode = known_by_mode or CFG['opponent_known_by']
    left_at_close = CONFIG['match_overrides']['left_at_close'] if left_at_close is None else left_at_close
    ob, mb, mo, mm, ev = load_elimination_inputs()
    rng, rng_hour, draws = np.random.default_rng(CFG['placebo_seed']), np.random.default_rng(CFG['placebo_seed']), CFG['placebo_draws']  # separate streams: uniform draws unchanged
    metas, mids, ages, spreads = [], [], [], []
    for event, tid in zip(ev.event, ev.tourney_id):
        size, pos, out, wins = event_wins(tid, mo, mm, left_at_close)
        wins = wins[wins.block < size]  # the final leaves no title market
        use = wins[wins.winner.isin(out.index)]
        if use.empty:
            continue
        eliminated, ticker, market_close = dict(zip(wins.loser, wins.close_ts)), out.ticker.to_dict(), out.close_ts.to_dict()
        closes = mm[mm.tourney_id == tid].close_ts.unique()
        fake = {'placebo': placebo_times(closes, len(use) * draws, rng, 60 * CFG['placebo_min_gap_min']),
                TM: placebo_times(closes, len(use) * draws, rng_hour, 60 * CFG['placebo_min_gap_min'], match_hour=True)}
        recs = []
        for n, w in enumerate(use.itertuples()):
            known_by = w.close_ts + 60 * ELIM_REF if known_by_mode == 'reference' else w.close_ts
            opponent = next_opponent(wins, w, pos, known_by)
            players = [p for p in pos if p in out.index and eliminated.get(p, np.inf) > w.close_ts]
            group = {p: assign_group(pos, size, w.winner, opponent, p) for p in players}
            for kind, draw, t in [('real', 0, w.close_ts)] + [(k, j, int(fake[k][n * draws + j])) for k in PLACEBOS for j in range(draws)]:
                recs += [(event, f'{event}:{w.match_id}', w.match_id, kind, draw, t, p, group[p], ticker[p]) for p in players]
        meta = pd.DataFrame(recs, columns=['event', 'close_id', 'match_id', 'kind', 'draw', 'base_t', 'player', 'group', 'ticker'])
        times = meta.base_t.to_numpy()[:, None] + 60 * ALL_OFFSETS[None, :]
        mid, age, spread = (np.full(times.shape, np.nan, np.float32) for _ in range(3))
        for tick, idx in meta.groupby('ticker').indices.items():
            m, a, sp = quote_array(ob.get(tick), times[idx].ravel(), market_close[meta.player.iloc[idx[0]]])
            mid[idx], age[idx], spread[idx] = m.reshape(len(idx), -1), a.reshape(len(idx), -1), sp.reshape(len(idx), -1)
        metas.append(meta.drop(columns='ticker')), mids.append(mid), ages.append(age), spreads.append(spread)
    return pd.concat(metas, ignore_index=True), np.vstack(mids), np.vstack(ages), np.vstack(spreads)


# Args: mid, age (arrays rows x 80) from other_players_grid; fresh_only (bool).
# Returns: array rows x 79: title change from the reference to each GRID point; NaN unless both points have a two-sided quote (and, if fresh_only, both at most fresh_max_age_min old).
def changes(mid, age, fresh_only):
    ok = ~np.isnan(mid)
    if fresh_only:
        ok &= age <= CFG['fresh_max_age_min']
    shown = np.where(ok, mid, np.nan)
    return shown[:, 1:] - shown[:, :1]


# Args: ch (array rows x 79) from changes. Returns: DataFrame (rows): rise, rise_min, fall, fall_min = the largest increase (>= 0) and decrease (<= 0) of the change within GRID
#       and the GRID minute where it occurs (NaN when 0 or the row has no valid point).
def extremes(ch):
    blank = np.isnan(ch).all(1)
    hi, lo = np.where(np.isnan(ch), -np.inf, ch), np.where(np.isnan(ch), np.inf, ch)
    rise, fall = np.where(blank, np.nan, np.maximum(hi.max(1), 0)), np.where(blank, np.nan, np.minimum(lo.min(1), 0))
    return pd.DataFrame({'rise': rise, 'rise_min': np.where(rise > 0, GRID[hi.argmax(1)], np.nan), 'fall': fall, 'fall_min': np.where(fall < 0, GRID[lo.argmin(1)], np.nan)})


# Args: ch (rows x 79) from changes; ok (bool rows x 79) point has a usable quote; upd (bool rows x 79) quote updated in that minute; events (array of str, per row).
# Returns: DataFrame, one row per GRID offset: n (valid changes), events, median, q25, q75 and mean of the change, mean_ci_lo / mean_ci_hi (95% interval of the mean, standard error
#          clustered by event; NaN with fewer than 2 events), share_moved (valid changes of at least CFG moved_threshold in absolute value), share_updated (updated among usable quotes).
def group_stats(ch, ok, upd, events):
    valid = ~np.isnan(ch)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        med, (q25, q75), mean = np.nanmedian(ch, 0), np.nanpercentile(ch, [25, 75], 0), np.nanmean(ch, 0)
    usable, n = ok.sum(0), valid.sum(0)
    event_count = np.array([len(set(events[valid[:, j]])) for j in range(len(GRID))])
    event_sums = pd.DataFrame(np.where(valid, ch - mean, 0.0)).groupby(events).sum().to_numpy()  # per event: sum of deviations from the mean
    half = 1.96 * np.sqrt((event_sums ** 2).sum(0)) / np.maximum(n, 1)
    half = np.where(event_count >= 2, half, np.nan)
    moved = (valid & (np.abs(np.where(valid, ch, 0.0)) >= CFG['moved_threshold'] - 1e-6)).sum(0)  # 1e-6: float32 steps of $0.005
    return pd.DataFrame({'offset': GRID, 'n': n, 'events': event_count, 'median': med, 'q25': q25, 'q75': q75, 'mean': mean, 'mean_ci_lo': mean - half, 'mean_ci_hi': mean + half,
                         'share_moved': np.where(n > 0, moved / np.maximum(n, 1), np.nan),
                         'share_updated': np.where(usable > 0, (ok & upd).sum(0) / np.maximum(usable, 1), np.nan)})


# Args: meta, mid, age from other_players_grid.
# Returns: DataFrame, one row per group, sample, kind and offset: group_stats of the real rows, and for each kind in PLACEBOS the median across placebo draws of each statistic, with
#          median_lo / median_hi, mean_lo / mean_hi and share_updated_lo / share_updated_hi = lowest and highest draw. Writes OUT / 'other_players/other_players_paths.csv'.
# Goal: the numbers behind the path and update-share figures; the uniform placebo rows keep kind 'placebo', the new ones are labelled 'time-matched placebo'.
def other_players_paths(meta, mid, age):
    rows = []
    for sample, fresh in SAMPLES.items():
        ch = changes(mid, age, fresh)
        ok = ~np.isnan(mid[:, 1:]) & ((age[:, 1:] <= CFG['fresh_max_age_min']) if fresh else True)
        upd = age[:, 1:] < 1
        for group in GROUPS:
            sel = (meta.group == group).to_numpy()
            real = group_stats(*[x[sel & (meta.kind == 'real').to_numpy()] for x in (ch, ok, upd, meta.event.to_numpy())])
            rows.append(real.assign(group=group, sample=sample, kind='real'))
            for kind in PLACEBOS:
                by_draw = [group_stats(*[x[sel & ((meta.kind == kind) & (meta.draw == j)).to_numpy()] for x in (ch, ok, upd, meta.event.to_numpy())]) for j in range(CFG['placebo_draws'])]
                stack = np.stack([d.drop(columns='offset').to_numpy() for d in by_draw])
                plc = pd.DataFrame(np.nanmedian(stack, 0), columns=real.columns[1:]).assign(offset=GRID, group=group, sample=sample, kind=kind)
                for col in ['median', 'mean', 'share_updated']:
                    j = list(real.columns[1:]).index(col)
                    plc[f'{col}_lo'], plc[f'{col}_hi'] = np.nanmin(stack[:, :, j], 0), np.nanmax(stack[:, :, j], 0)
                rows.append(plc)
    paths = pd.concat(rows, ignore_index=True)
    paths.to_csv(OUT / 'other_players/other_players_paths.csv', index=False)
    return paths


# Args: meta, mid, age from other_players_grid.
# Returns: DataFrame, one row per sample, group and kind: rows (player-closes), two_sided_at_reference (usable quote at the reference time), kept (also usable at +test_offset_min),
#          dropped = difference, dropout_share = dropped / two_sided_at_reference. Writes OUT / 'other_players/other_players_dropout.csv'.
# Goal: players who leave the test sample because they have no (fresh) two-sided title quote at +60 (e.g. the book went one-sided).
def other_players_dropout(meta, mid, age):
    tables = []
    for sample, fresh in SAMPLES.items():
        base = ~np.isnan(mid[:, 0]) & ((age[:, 0] <= CFG['fresh_max_age_min']) if fresh else True)
        kept = ~np.isnan(changes(mid, age, fresh)[:, I60])
        t = pd.DataFrame({'group': meta.group, 'kind': meta.kind, 'base': base, 'kept': kept}).groupby(['group', 'kind']).agg(
            rows=('base', 'size'), two_sided_at_reference=('base', 'sum'), kept=('kept', 'sum')).reset_index()
        tables.append(t.assign(sample=sample, dropped=t.two_sided_at_reference - t.kept, dropout_share=lambda d: 1 - d.kept / d.two_sided_at_reference.where(d.two_sided_at_reference > 0)))
    table = pd.concat(tables, ignore_index=True)
    table.to_csv(OUT / 'other_players/other_players_dropout.csv', index=False)
    return table


# Args: meta, mid, age from other_players_grid.
# Returns: DataFrame, one row per group, sample and kind: rows with a valid change, share with a rise (fall), median and 90th percentile of the largest rise (fall) in dollars, median minute of it.
#          Writes OUT / 'other_players/other_players_extremes.csv' (table) and
#          OUT / 'other_players/other_players_rows.csv.gz' (one row per close, kind, draw and player: change at +60, rise, fall and minutes, both samples).
def other_players_extremes(meta, mid, age):
    rows, per_row = [], meta.copy()
    for sample, fresh in SAMPLES.items():
        ch = changes(mid, age, fresh)
        ex = extremes(ch)
        per_row = pd.concat([per_row, ex.add_suffix(f'_{sample.split()[0]}').assign(**{f'change_{CFG["test_offset_min"]}_{sample.split()[0]}': ch[:, I60]})], axis=1)
        for (group, kind), g in ex.groupby([meta.group, meta.kind]):
            g = g.dropna(subset=['rise'])
            rows.append({'group': group, 'sample': sample, 'kind': kind, 'rows': len(g), 'share_rise': (g.rise > 0).mean(), 'rise_median': g.rise.median(), 'rise_p90': g.rise.quantile(.9),
                         'rise_minute_median': g.rise_min.median(), 'share_fall': (g.fall < 0).mean(), 'fall_median': g.fall.median(), 'fall_p10': g.fall.quantile(.1),
                         'fall_minute_median': g.fall_min.median()})
    table = pd.DataFrame(rows)
    table.to_csv(OUT / 'other_players/other_players_extremes.csv', index=False)
    per_row.round(4).to_csv(OUT / 'other_players/other_players_rows.csv.gz', index=False)
    return table


# Args: paths (DataFrame) from other_players_paths; value (str) 'median', 'mean' or 'share_updated'; band (tuple or None) real band columns; max_offset (int); ylabel, title, subtitle,
#       name (str); placebo (str) kind in PLACEBOS to draw.
# Modifies: writes OUT / name. Goal: one panel per group (columns) and sample (rows): real line (and band: middle half for the median, 95% event-clustered interval for the mean),
#       placebo band, counts of rows and events at +60 (or +30); for the mean also the share of players who moved by at least $0.01 at +60.
def group_panels(paths, value, band, max_offset, ylabel, title, subtitle, name, placebo='placebo'):
    fig, axes = plt.subplots(2, len(GROUPS), figsize=(16, 6.2), sharex=True, sharey=(value == 'share_updated'))
    for r, sample in enumerate(SAMPLES):
        for c, group in enumerate(GROUPS):
            ax, d = axes[r, c], paths[(paths.group == group) & (paths['sample'] == sample) & (paths.offset <= max_offset)]
            real, plc = d[d.kind == 'real'], d[d.kind == placebo]
            if value in ('median', 'mean'):  # placebo band (median over draws) and line; the range over draws is too thin to see
                lo, hi, what = ('q25', 'q75', 'middle half') if value == 'median' else ('mean_ci_lo', 'mean_ci_hi', '95% interval')
                ax.fill_between(plc.offset, plc[lo], plc[hi], color=INK2, alpha=0.3, lw=0, label=f'Placebo times: {what}')
                ax.plot(plc.offset, plc[value], color=INK2, lw=1.2, ls='--', label=f'Placebo times: {value}')
            else:
                ax.fill_between(plc.offset, plc[f'{value}_lo'], plc[f'{value}_hi'], color=INK2, alpha=0.3, lw=0, label='Placebo times: range over draws')
            if band:
                ax.fill_between(real.offset, real[band[0]], real[band[1]], color=BLUE, alpha=0.15, lw=0, label=f'Real closes: {"middle half" if value == "median" else "95% interval"}')
            ax.plot(real.offset, real[value], color=BLUE, lw=2, label=f'Real closes: {value}' if value != 'share_updated' else 'Real closes')
            ax.axvline(0, color=INK2, lw=1, ls=':')
            at = real[real.offset == min(CFG['test_offset_min'], max_offset)].iloc[0]
            moved = f', {100 * at.share_moved:.0f}% moved $0.01+' if value == 'mean' else ''
            ax.text(0.97, 0.93, f'n = {int(at.n):,}, {int(at.events)} events{moved}', transform=ax.transAxes, ha='right', fontsize=8, color=INK2)
            if r == 0:
                ax.set_title(group, fontsize=10)
            if c == 0:
                ax.set_ylabel(f'{sample}\n{ylabel}', fontsize=8.5)
            if r == 1:
                ax.set_xlabel('Minutes from close', fontsize=8.5)
    fig.tight_layout(rect=(0, 0, 1, 0.88))
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc='upper right', ncol=4, frameon=False, fontsize=8, bbox_to_anchor=(1, 0.92))
    save(fig, title, subtitle, name)


# Args: meta, mid, age from other_players_grid; moves (DataFrame) from elimination_moves (for the stage).
# Modifies: writes OUT / 'other_players/other_players_close.png'.
# Goal: all remaining players' title midpoints around one close (the close with most players quoted two-sided at the reference and +60 min
#       in the Wimbledon 2025 men's event), real times left, one placebo time (same players) right.
def one_close_figure(meta, mid, age):
    real = meta[(meta.event == FULL_EVENT) & (meta.kind == 'real')]
    usable = pd.Series(~np.isnan(mid[real.index, 0]) & ~np.isnan(mid[real.index, 1 + I60]), index=real.index)
    score = usable.groupby(real.close_id).sum() + 1000 * (usable & (real.group == 'winner')).groupby(real.close_id).sum()  # winner quoted first, then most players quoted
    close_id = score.idxmax()
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.2), sharey=True)
    for ax, (kind, name) in zip(axes, [('real', 'Real match close'), ('placebo', 'Placebo time (same players, same event)')]):
        rows = meta[(meta.close_id == close_id) & (meta.kind == kind) & (meta.draw == 0)]
        for group in GROUPS[::-1]:
            for k, i in enumerate(rows.index[rows.group == group]):
                ax.step(ALL_OFFSETS, mid[i], where='post', color=GROUP_COLORS[group], lw=2.2 if group == 'winner' else 0.9, alpha=1 if group == 'winner' else 0.6,
                        label=f'{group} ({(rows.group == group).sum()})' if k == 0 else None)
        ax.axvline(0, color=INK2, lw=1, ls=':')
        ax.set(title=name, xlabel='Minutes from the time (-180 = reference)', xlim=(-185, 125))
    axes[0].set_ylabel('Title-market midpoint (dollars)')
    axes[0].legend(frameon=False, fontsize=8, loc='upper left')
    fig.tight_layout(rect=(0, 0, 1, 0.88))
    save(fig, 'Title prices of every remaining player around one match close and around a placebo time',
         f'Legend = players per group. {FULL_EVENT}, match {close_id.split(":")[1]}. Last candle carried forward; gaps = no two-sided quote. '
         'The 3 h before the close is drawn as one point at -180, then -30 to +120.', 'other_players/other_players_close.png')


# Args: values (array) one number per cluster member; clusters (array of labels); reps (int); rng; two_sided (bool).
# Returns: (statistic, p): statistic = mean of values; p from a wild cluster bootstrap with the null imposed: each cluster's values are multiplied by a random +1 or -1 and the mean is retaken;
#          p = share of resampled means at least as large (as large in absolute value if two_sided), counting the observed one.
def wild_cluster_p(values, clusters, reps, rng, two_sided):
    values, codes = np.asarray(values, float), pd.factorize(np.asarray(clusters))[0]
    stat = values.mean()
    signs = rng.choice([-1.0, 1.0], size=(reps, codes.max() + 1))
    star = (signs[:, codes] * values).mean(1)
    hits = (np.abs(star) >= abs(stat)) if two_sided else (star >= stat)
    return stat, (1 + hits.sum()) / (reps + 1)


# Args: p_values (dict name -> raw p). Returns: dict name -> Holm-adjusted p (step-down, capped at 1, monotone). Goal: familywise correction for the two formal tests.
def holm(p_values):
    ordered, adjusted, running = sorted(p_values, key=p_values.get), {}, 0.0
    for rank, name in enumerate(ordered):
        running = max(running, min(1.0, (len(ordered) - rank) * p_values[name]))
        adjusted[name] = running
    return adjusted


WINNER_STATUS = 'formal test (idea came after seeing 27 of 31 events; p-value optimistic)'
OPPONENT_STATUS = 'formal test, time-matched placebo as main (changed after seeing results); uniform placebo = logged variant'
WINNER_EDGE = 'versus implied value (title / match price), not versus settlement; implied value minus ask'
OPPONENT_EDGE = 'edge if the eventual winner were known at the reference (optimistic bound); real closes signed move minus half the gaps'


# Args: meta, mid, age, spread from other_players_grid; moves (DataFrame) from elimination_moves; variant (str) label; fresh (bool); known_by_mode (str); placebo (str) kind in PLACEBOS;
#       on_fresh_closes (bool) any-age values, but only on the closes the fresh rule keeps (winner: wins with fresh quotes; opponent: real closes with a fresh change).
# Returns: DataFrame of 2 rows (winner gap at +60 two-sided; next-round opponent signed move at +60 vs placebo, one-sided): variant, test, n, events, statistic (dollars), p_raw,
#          p_holm, fresh, opponent_known_by, status, cost_view_edge_at_ask,
#          cost_view_edge_net_fee (dollars per contract) and cost_view_definition (what the edge means for that row; p-values are for `statistic` only).
# Goal: the two formal tests, Holm-corrected together. Winner gap = title midpoint at +60 minus title/match price at the reference (mean over wins, event clusters).
#       Opponent statistic = (title change reference -> +60) x (+1 if the winner's match price at the reference is below upset_cutoff, else -1), per close, minus the mean of the same
#       statistic over that close's placebo times (same opponent); mean over closes, event clusters.
#       Cost view, winner: buy Yes at the ask at +60 (midpoint + half the bid-ask gap, gap at +60 else at +5): edge = implied - ask; net = minus the taker fee on 1 contract at the ask.
#       Cost view, opponent: enter at the reference ask and exit at the +60 bid, direction as the sign: edge = the real closes' signed move (no placebo subtraction) minus half the gaps at both times;
#       net = minus the taker fee at both midpoints (fee symmetric in price, 1 contract each, rounded up to the cent).
def second_test(meta, mid, age, spread, moves, variant, fresh, known_by_mode, placebo='placebo', on_fresh_closes=False):
    rng, reps = np.random.default_rng(CFG['bootstrap_seed']), CFG['bootstrap_reps']
    u = elimination_usable(moves).dropna(subset=['move_60'])
    if fresh or on_fresh_closes:
        u = u[(u.age_ref <= CFG['fresh_max_age_min']) & (u['age_-5'] <= CFG['fresh_max_age_min']) & (u.age_5 <= CFG['fresh_max_age_min']) & (u.age_60 <= CFG['fresh_max_age_min'])]
    win_stat, win_p = wild_cluster_p(u.excess_60, u.event, reps, rng, two_sided=True)
    ask = (u.mid_60 + u.spread_60.fillna(u.spread_5).fillna(0) / 2).clip(upper=1)  # no gap at all (never both missing in practice) = midpoint
    win_fee = ask.map(lambda price: trade_fee(1, price))
    ch = changes(mid, age, fresh)[:, I60]
    fresh_ch = changes(mid, age, True)[:, I60]
    cols = {'change': ch, 'half_ref': spread[:, 0] / 2, 'half_60': spread[:, 1 + I60] / 2,
            'fee': [trade_fee(1, a) + trade_fee(1, b) if a == a and b == b else np.nan for a, b in zip(mid[:, 0], mid[:, 1 + I60])]}
    opp = meta.assign(**cols)[meta.group == 'next-round opponent'].merge(moves[['event', 'match_id', 'match_ref']], on=['event', 'match_id']).dropna(subset=['match_ref', 'change'])
    opp = opp.assign(signed=opp.change * np.where(opp.match_ref < CFG['upset_cutoff'], 1, -1))
    if on_fresh_closes:  # keep real closes whose fresh change exists; the placebo side keeps its any-age rule
        fresh_ids = set(meta.close_id[(meta.kind == 'real') & (meta.group == 'next-round opponent') & ~np.isnan(fresh_ch)])
        opp = opp[(opp.kind != 'real') | opp.close_id.isin(fresh_ids)]
    real, fake = opp[opp.kind == 'real'].set_index('close_id'), opp[opp.kind == placebo].groupby('close_id').signed.mean()
    diff = (real.signed - fake).dropna()
    spread_cost = (real.half_ref + real.half_60).reindex(diff.index)  # NaN if a gap is missing: the cost view then uses the closes that have it
    opp_stat, opp_p = wild_cluster_p(diff, diff.index.str.split(':').str[0], reps, rng, two_sided=False)
    p_holm = holm({'winner': win_p, 'opponent': opp_p})
    edge_ask = (real.signed.reindex(diff.index) - spread_cost).mean()  # real closes only: a trader does not earn the placebo drift
    return pd.DataFrame([{'variant': variant, 'test': 'winner gap at +60 (two-sided)', 'n': len(u), 'events': u.event.nunique(), 'statistic': win_stat, 'p_raw': win_p, 'p_holm': p_holm['winner'],
                          'fresh': fresh, 'opponent_known_by': known_by_mode, 'status': WINNER_STATUS, 'cost_view_edge_at_ask': (u.implied - ask).mean(), 'cost_view_definition': WINNER_EDGE,
                          'cost_view_edge_net_fee': (u.implied - ask - win_fee).mean()},
                         {'variant': variant, 'test': 'next-round opponent signed move at +60 vs placebo (one-sided)', 'n': len(diff), 'events': diff.index.str.split(':').str[0].nunique(),
                          'statistic': opp_stat, 'p_raw': opp_p, 'p_holm': p_holm['opponent'], 'fresh': fresh, 'opponent_known_by': known_by_mode, 'status': OPPONENT_STATUS,
                          'cost_view_edge_at_ask': edge_ask, 'cost_view_definition': OPPONENT_EDGE, 'cost_view_edge_net_fee': edge_ask - real.fee.reindex(diff.index).mean()}])


# Args: moves (DataFrame) from elimination_moves.
# Returns: DataFrame, one row per group: the four round groups in STAGES, then title price at the reference below 0.02, 0.02-0.15 and 0.15 or more: n, events, statistic (mean winner
#          gap at +60, dollars), p_raw (wild cluster bootstrap, two-sided), status 'exploratory', p_holm NaN (outside the Holm family). Goal: the winner test split.
def winner_splits(moves):
    rng, reps = np.random.default_rng(CFG['bootstrap_seed']), CFG['bootstrap_reps']
    u = elimination_usable(moves).dropna(subset=['move_60'])
    groups = [(f'round: {st}', u.stage == st) for st in STAGES] + [('title price below 0.02', u.out_ref < .02), ('title price 0.02 to 0.15', (u.out_ref >= .02) & (u.out_ref < .15)),
                                                                   ('title price 0.15 or more', u.out_ref >= .15)]
    rows = []
    for label, mask in groups:
        g = u[mask]
        stat, p = wild_cluster_p(g.excess_60, g.event, reps, rng, two_sided=True) if len(g) else (np.nan, np.nan)
        rows.append({'variant': f'winner gap split, {label} (exploratory)', 'test': 'winner gap at +60 (two-sided)', 'n': len(g), 'events': g.event.nunique(), 'statistic': stat,
                     'p_raw': p, 'p_holm': np.nan, 'fresh': False, 'opponent_known_by': np.nan, 'status': 'exploratory'})
    return pd.DataFrame(rows)


# Args: moves (DataFrame) from elimination_moves.
# Returns: DataFrame, one row per variant: n, mean_gap (mean of title midpoint at +60 minus title price / match price, dollars), slope_on_inverse_match (slope of the gap on 1 / match
#          price), noise_sd (simulation row only), and mean gap by match-price bin (columns gap_*). Writes OUT / 'other_players/winner_noise_control.csv'.
# Goal: check whether the winner gap is a noisy-denominator artefact. Variants: the match price read at -180 (as in the test), at -150, at -210, the average of the last two, the winner's
#       own midpoint alone, 1 - the loser's midpoint alone, and a simulation. Simulation: true price = the average of the -150 and -210 reads; read = true + normal noise with sd =
#       sd(read -150 minus read -210) / sqrt 2 (an upper bound: real drift counts as noise); gap = title x (1 / true - 1 / read), what an efficient market gives, 200 draws per row.
def winner_noise_control(moves):
    u = elimination_usable(moves).dropna(subset=['move_60'])
    edges = [0, .3, .5, .7, .85, 1.01]
    avg = (u.match_150 + u.match_210) / 2

    def summary(variant, price, gap, **extra):
        keep = price.notna() & gap.notna() & (price > 0)
        price, gap = price[keep], gap[keep]
        bins = np.digitize(price, edges) - 1
        row = {'variant': variant, 'n': len(gap), 'mean_gap': gap.mean(), 'slope_on_inverse_match': np.polyfit(1 / price, gap, 1)[0] if len(gap) > 2 else np.nan, **extra}
        return {**row, **{f'gap_{edges[i]}_to_{edges[i + 1]}': (gap[bins == i].mean() if (bins == i).any() else np.nan) for i in range(len(edges) - 1)}}

    reads = [('one read at -180 (as in the test)', u.match_ref), ('one read at -150', u.match_150), ('one read at -210', u.match_210), ('average of reads at -150 and -210', avg),
             ('winner midpoint alone, -180', u.match_w), ('1 - loser midpoint alone, -180', u.match_l)]
    rows = [summary(name, price, u.mid_60 - u.out_ref / price) for name, price in reads]
    noise_sd = ((u.match_150 - u.match_210).std() / np.sqrt(2))
    rng, ok = np.random.default_rng(CFG['bootstrap_seed']), avg.notna() & u.out_ref.notna()
    true, title = np.tile(avg[ok].clip(.02, .98).to_numpy(), 200), np.tile(u.out_ref[ok].to_numpy(), 200)
    read = pd.Series((true + rng.normal(0, noise_sd, len(true))).clip(.02, .98))
    rows.append(summary('simulation: efficient market, true price + noise', read, pd.Series(title * (1 / true - 1 / read)), noise_sd=noise_sd))
    table = pd.DataFrame(rows)
    table.to_csv(OUT / 'other_players/winner_noise_control.csv', index=False)
    return table


# Args: inputs (tuple) from load_elimination_inputs; starts (Series) match_id -> scheduled start seconds; cap_s (float) longest live window; exclude_s (float) seconds before the close left out.
# Returns: DataFrame, one row per round group: matches; minutes (match-minutes with a one-minute move defined for either player); for each threshold c in CFG big_move_cents:
#          moves_{c}_unfiltered (either player's two-sided midpoint moved at least c in one minute) and moves_{c}_filtered (same, but only counting a player whose quotes at the minute
#          before and the minute of the move are both two-sided with a gap of at most CFG big_move_max_spread), with shares of minutes (filtered share uses minutes_filtered, the
#          minutes where a filtered move is defined); player_minutes, share_two_sided and share_fresh (two-sided and under CFG fresh_max_age_min old) of player-minutes in the window.
#          Writes OUT / 'other_players/big_match_moves.csv'.
# Goal: how often a large one-minute match-price move happens while a match is live, outside the last `exclude_s` before the close. Live window = [scheduled start, close - exclude_s),
#       only matches whose start is known and at most cap_s before the close (the lag-regression rule); two-player clean-settled main-draw matches. The filter removes moves caused by a
#       quote jumping from a wide gap (e.g. bid 0.09 / ask 0.99), which are quote artefacts.
def big_match_moves(inputs, starts, cap_s, exclude_s):
    _, mb, mo, mm, ev = inputs
    thresholds, tallies = CFG['big_move_cents'], {}
    names = ['matches', 'minutes', 'minutes_filtered', 'player_minutes', 'two_sided', 'fresh'] + [f'{kind}_{c}' for c in thresholds for kind in ('un', 'fi')]
    for tid in ev.tourney_id:
        size, _, _, wins = event_wins(tid, mo, mm, CONFIG['match_overrides']['left_at_close'])
        for w in wins.itertuples():
            start = starts.get(w.match_id, np.nan)
            if not (start == start and 0 < w.close_ts - start <= cap_s):
                continue
            minutes = np.arange(int(start), int(w.close_ts - exclude_s), 60)
            mid, age, gap = (np.vstack(x) for x in zip(*[quote_array(mb.get(t), minutes, w.close_ts) for t in (w.winner_ticker, w.loser_ticker)]))
            step_raw, step_fil = np.full(max(len(minutes) - 1, 0), np.nan), np.full(max(len(minutes) - 1, 0), np.nan)
            if len(minutes) > 1:
                good = ~np.isnan(mid) & (gap <= CFG['big_move_max_spread'] + 1e-9)  # two-sided and a tight gap (NaN gap compares False)
                move = np.abs(np.diff(mid, axis=1))
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore')  # a minute with neither player quoted gives an all-NaN column
                    step_raw, step_fil = np.nanmax(move, axis=0), np.nanmax(np.where(good[:, 1:] & good[:, :-1], move, np.nan), axis=0)  # larger move of the two players
            stage = {size: 'Final', size // 2: 'Semifinal', size // 4: 'Quarterfinal', size // 8: 'Round of 16'}.get(w.block, 'Earlier rounds')
            t = tallies.setdefault(stage, dict.fromkeys(names, 0))
            t['matches'] += 1
            t['minutes'] += int((~np.isnan(step_raw)).sum())
            t['minutes_filtered'] += int((~np.isnan(step_fil)).sum())
            t['player_minutes'] += mid.size
            t['two_sided'] += int((~np.isnan(mid)).sum())
            t['fresh'] += int((~np.isnan(mid) & (age <= CFG['fresh_max_age_min'])).sum())
            for c in thresholds:
                t[f'un_{c}'] += int((step_raw[~np.isnan(step_raw)] >= c - 1e-6).sum())
                t[f'fi_{c}'] += int((step_fil[~np.isnan(step_fil)] >= c - 1e-6).sum())
    rows = []
    for stage, t in tallies.items():
        row = {'stage': stage, 'matches': t['matches'], 'minutes': t['minutes'], 'minutes_filtered': t['minutes_filtered'], 'player_minutes': t['player_minutes'],
               'share_two_sided': t['two_sided'] / t['player_minutes'] if t['player_minutes'] else np.nan, 'share_fresh': t['fresh'] / t['player_minutes'] if t['player_minutes'] else np.nan}
        for c in thresholds:
            row |= {f'moves_{c}_unfiltered': t[f'un_{c}'], f'moves_{c}_filtered': t[f'fi_{c}'], f'share_{c}_unfiltered': t[f'un_{c}'] / t['minutes'] if t['minutes'] else np.nan,
                    f'share_{c}_filtered': t[f'fi_{c}'] / t['minutes_filtered'] if t['minutes_filtered'] else np.nan}
        rows.append(row)
    table = pd.DataFrame(rows)
    table.to_csv(OUT / 'other_players/big_match_moves.csv', index=False)
    return table


# Args: values (array) one number per row (NaN rows are skipped); events (array of labels, same length).
# Returns: dict n, events, mean, ci_lo, ci_hi: 95% interval with standard errors clustered by event (NaN with fewer than 2 events or no values).
def clustered_mean(values, events):
    values, events = np.asarray(values, float), np.asarray(events)
    keep = ~np.isnan(values)
    values, events = values[keep], events[keep]
    if len(values) == 0:
        return {'n': 0, 'events': 0, 'mean': np.nan, 'ci_lo': np.nan, 'ci_hi': np.nan}
    mean, sums = values.mean(), pd.Series(values - values.mean()).groupby(events).sum()
    half = 1.96 * np.sqrt((sums ** 2).sum()) / len(values) if len(sums) >= 2 else np.nan
    return {'n': len(values), 'events': len(sums), 'mean': mean, 'ci_lo': mean - half, 'ci_hi': mean + half}


# Args: meta, mid, age from other_players_grid.
# Returns: DataFrame, one row per sample, group and kind (real and each placebo kind, draws pooled): n, events, mean, ci_lo, ci_hi of the title change from -5 to +5 minutes around the
#          close (both quotes two-sided; fresh sample: both also under fresh_max_age_min old), and share_moved. Writes OUT / 'other_players/other_players_jump.csv'.
# Goal: the short-window price move around the close, free of the 3-hour drift.
def other_players_jump(meta, mid, age):
    lo, hi = 1 + int(np.flatnonzero(GRID == -5)[0]), 1 + int(np.flatnonzero(GRID == 5)[0])
    rows = []
    for sample, fresh in SAMPLES.items():
        ok = ~np.isnan(mid) & ((age <= CFG['fresh_max_age_min']) if fresh else True)
        jump = np.where(ok[:, lo] & ok[:, hi], mid[:, hi] - mid[:, lo], np.nan)
        for (group, kind), g in meta.groupby(['group', 'kind']):
            v = jump[g.index]
            rows.append({'sample': sample, 'group': group, 'kind': kind, **clustered_mean(v, g.event.to_numpy()),
                         'share_moved': np.nanmean(np.abs(v[~np.isnan(v)]) >= CFG['moved_threshold'] - 1e-6) if (~np.isnan(v)).any() else np.nan})
    table = pd.DataFrame(rows)
    table.to_csv(OUT / 'other_players/other_players_jump.csv', index=False)
    return table


# Args: table (DataFrame) from other_players_jump. Modifies: writes OUT / 'other_players/other_players_jump.png'.
# Goal: mean title change from -5 to +5 min per group, real closes against time-matched placebo, 95% event-clustered intervals (all two-sided sample).
def jump_figure(table):
    d = table[table['sample'] == 'all two-sided']
    fig, ax = plt.subplots(figsize=(10, 4.5))
    for k, (kind, color, name) in enumerate([('real', BLUE, 'Real closes'), (TM, INK2, 'Time-matched placebo')]):
        g = d[d.kind == kind].set_index('group').reindex(GROUPS)
        ax.errorbar(np.arange(len(GROUPS)) + (k - 0.5) * 0.2, 100 * g['mean'], yerr=100 * np.array([g['mean'] - g.ci_lo, g.ci_hi - g['mean']]), fmt='o', color=color, capsize=3, label=name)
    ax.axhline(0, color=INK2, lw=1)
    ax.set_xticks(range(len(GROUPS)), [f'{g}\nn = {int(d[(d.kind == "real") & (d.group == g)].n.iloc[0]):,}' for g in GROUPS], fontsize=8.5)
    ax.set(ylabel='Mean title-price change, -5 to +5 min (cents)')
    ax.legend(frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.88))
    save(fig, 'Mean title-price change in the 10 minutes around a match close, by group',
         'Bars = 95% interval, standard errors clustered by event.\nn = real player-closes with a two-sided quote at -5 and +5.',
         'other_players/other_players_jump.png')


# Args: meta, mid, age from other_players_grid; moves (DataFrame) from elimination_moves.
# Returns: DataFrame, one row per sample (SAMPLES) and measure (real closes, time-matched placebo, real minus placebo): status 'exploratory', n, events, mean, ci_lo, ci_hi (dollars,
#          standard errors clustered by event). Writes OUT / 'other_players/opponent_late_move.csv'.
# Goal: descriptive look at the next-round opponent's title move after the first 5 minutes: change from +5 to +60 min after the close, signed like the registered test (+1 if the winner's
#       match price at the reference is below upset_cutoff, else -1), against the same change at time-matched fake closes (mean per close, same opponent). Both quotes two-sided
#       (fresh sample: also under fresh_max_age_min old). Not a test: no p-value; the registered test is unchanged.
def opponent_late_move(meta, mid, age, moves):
    lo, hi = 1 + int(np.flatnonzero(GRID == 5)[0]), 1 + I60
    rows = []
    for sample, fresh in SAMPLES.items():
        ok = ~np.isnan(mid) & ((age <= CFG['fresh_max_age_min']) if fresh else True)
        change = np.where(ok[:, lo] & ok[:, hi], mid[:, hi] - mid[:, lo], np.nan)
        opp = meta.assign(change=change)[meta.group == 'next-round opponent'].merge(moves[['event', 'match_id', 'match_ref']], on=['event', 'match_id']).dropna(subset=['match_ref', 'change'])
        opp = opp.assign(signed=opp.change * np.where(opp.match_ref < CFG['upset_cutoff'], 1, -1))
        real, fake = opp[opp.kind == 'real'].set_index('close_id').signed, opp[opp.kind == TM].groupby('close_id').signed.mean()
        diff = (real - fake).dropna()
        for measure, values in (('real closes', real), ('time-matched placebo (mean per close)', fake), ('real minus placebo', diff)):
            rows.append({'sample': sample, 'measure': measure, 'status': 'exploratory', **clustered_mean(values.to_numpy(), values.index.str.split(':').str[0])})
    table = pd.DataFrame(rows)
    table.to_csv(OUT / 'other_players/opponent_late_move.csv', index=False)
    return table


# Args: meta, mid, age from other_players_grid; moves (DataFrame) from elimination_moves.
# Returns: DataFrame, one row per sample (SAMPLES) and window (reference to +60, +5 to +60): closes_with_move = real next-round-opponent closes (match price known) with a usable move,
#          n_all / events_all / mean_all = closes with a time-matched placebo mean (real minus placebo, dollars, signed like the registered test), their events and mean;
#          n_shared / events_shared / mean_shared / ci_lo / ci_hi = the same on the closes that have a placebo in both windows (ci event-clustered). Writes opponent_same_closes.csv.
# Goal: put the registered window (reference to +60) and the exploratory window (+5 to +60) on the same closes and show where each count drops. Fresh = both ends under fresh_max_age_min old
#       (the +5 to +60 window never looks at the reference quote, so it keeps closes whose reference quote is stale). Descriptive.
def opponent_same_closes(meta, mid, age, moves):
    windows = {'reference to +60': 0, '+5 to +60': 1 + int(np.flatnonzero(GRID == 5)[0])}
    rows = []
    for sample, fresh in SAMPLES.items():
        ok = ~np.isnan(mid) & ((age <= CFG['fresh_max_age_min']) if fresh else True)
        signed = {}
        for window, start in windows.items():
            change = np.where(ok[:, start] & ok[:, 1 + I60], mid[:, 1 + I60] - mid[:, start], np.nan)
            opp = meta.assign(change=change)[meta.group == 'next-round opponent'].merge(moves[['event', 'match_id', 'match_ref']], on=['event', 'match_id']).dropna(subset=['match_ref'])
            opp = opp.assign(signed=opp.change * np.where(opp.match_ref < CFG['upset_cutoff'], 1, -1)).dropna(subset=['change'])
            real, fake = opp[opp.kind == 'real'].set_index('close_id').signed, opp[opp.kind == TM].groupby('close_id').signed.mean()
            signed[window] = (real, (real - fake).dropna())
        same = signed['reference to +60'][1].index.intersection(signed['+5 to +60'][1].index)
        for window, (real, diff) in signed.items():
            on_same, all_stats = diff.loc[same], clustered_mean(diff.to_numpy(), diff.index.str.split(':').str[0])
            shared = clustered_mean(on_same.to_numpy(), on_same.index.str.split(':').str[0])
            rows.append({'sample': sample, 'window': window, 'closes_with_move': len(real),
                         'n_all': all_stats['n'], 'events_all': all_stats['events'], 'mean_all': all_stats['mean'],
                         'n_shared': shared['n'], 'events_shared': shared['events'], 'mean_shared': shared['mean'], 'ci_lo': shared['ci_lo'], 'ci_hi': shared['ci_hi']})
    table = pd.DataFrame(rows)
    table.to_csv(OUT / 'other_players/opponent_same_closes.csv', index=False)
    return table


# Args: moves (DataFrame) from elimination_moves.
# Returns: DataFrame, usable winner rows (elimination_usable) plus loser_ref / loser_age_ref (loser's title midpoint and quote age at ELIM_REF; NaN if no outright market or quote).
def winner_joined(moves):
    ob, mb, mo, mm, ev = load_elimination_inputs()
    refs = []
    for tid in ev.tourney_id:
        _, _, out, wins = event_wins(tid, mo, mm, CONFIG['match_overrides']['left_at_close'])
        for w in wins.itertuples():
            if w.loser in out.index:
                lose = out.loc[w.loser]
                mid, _, age = quote(ob.get(lose.ticker), w.close_ts + 60 * ELIM_REF, lose.close_ts)
                refs.append({'match_id': w.match_id, 'loser_ref': mid, 'loser_age_ref': age})
    usable = elimination_usable(moves)
    return usable.merge(pd.DataFrame(refs, columns=['match_id', 'loser_ref', 'loser_age_ref']), on='match_id', how='left')


# Args: moves (DataFrame) from elimination_moves.
# Returns: DataFrame, one row per sample (SAMPLES; fresh = title quotes at the reference, -5, +5, +60 and the loser's at the reference all under fresh_max_age_min old): wins (usable
#          winner rows), no_loser_price (dropped: loser has no outright market or no two-sided quote at the reference), n, events, then for the pair gap (title at +60 minus winner's
#          plus loser's title price at the reference) and the implied gap (title at +60 minus title / match price, on the same rows): mean, ci_lo, ci_hi (event-clustered), median.
#          Writes OUT / 'other_players/winner_pair_check.csv'.
# Goal: winner check with no match-price denominator: after a win the winner's title price should hold the title chance of both players of that match. Descriptive.
def winner_pair_check(moves):
    joined = winner_joined(moves).dropna(subset=['move_60'])
    rows = []
    for sample, fresh in SAMPLES.items():
        d = joined
        if fresh:
            d = d[(d.age_ref <= CFG['fresh_max_age_min']) & (d['age_-5'] <= CFG['fresh_max_age_min']) & (d.age_5 <= CFG['fresh_max_age_min']) & (d.age_60 <= CFG['fresh_max_age_min'])
                  & (d.loser_age_ref <= CFG['fresh_max_age_min'])]
        kept = d.dropna(subset=['loser_ref'])
        pair, implied = kept.mid_60 - (kept.out_ref + kept.loser_ref), kept.excess_60
        row = {'sample': sample, 'wins': len(d), 'no_loser_price': len(d) - len(kept), 'n': len(kept), 'events': kept.event.nunique()}
        for name, v in (('pair_gap', pair), ('implied_gap', implied)):
            c = clustered_mean(v.to_numpy(), kept.event.to_numpy())
            row |= {f'{name}_mean': c['mean'], f'{name}_ci_lo': c['ci_lo'], f'{name}_ci_hi': c['ci_hi'], f'{name}_median': v.median()}
        rows.append(row)
    table = pd.DataFrame(rows)
    table.to_csv(OUT / 'other_players/winner_pair_check.csv', index=False)
    return table


# Args: moves (DataFrame) from elimination_moves; times (list of int) minutes after the close.
# Returns: DataFrame, one row per sample (SAMPLES) and time: n, events (same rows at every time: loser priced and title quote at all times; fresh = also all those quotes, the reference
#          and the loser's under fresh_max_age_min old), then pair_gap and implied_gap (title at that time minus winner's plus loser's title price / minus implied price): mean, ci_lo,
#          ci_hi (event-clustered), median. Writes OUT / 'other_players/winner_pair_times.csv'.
# Goal: how the winner pair gap evolves after the close, on one fixed set of rows. Descriptive, exploratory.
def winner_pair_times(moves, times=(5, 15, 60, 120)):
    joined = winner_joined(moves).dropna(subset=['loser_ref'] + [f'mid_{k}' for k in times])
    rows = []
    for sample, fresh in SAMPLES.items():
        d = joined
        if fresh:
            d = d[(d.age_ref <= CFG['fresh_max_age_min']) & (d.loser_age_ref <= CFG['fresh_max_age_min'])
                  & np.logical_and.reduce([d[f'age_{k}'] <= CFG['fresh_max_age_min'] for k in times])]
        for k in times:
            row = {'sample': sample, 'minutes_after': k, 'n': len(d), 'events': d.event.nunique()}
            for name, v in (('pair_gap', d[f'mid_{k}'] - (d.out_ref + d.loser_ref)), ('implied_gap', d[f'excess_{k}'])):
                c = clustered_mean(v.to_numpy(), d.event.to_numpy())
                row |= {f'{name}_mean': c['mean'], f'{name}_ci_lo': c['ci_lo'], f'{name}_ci_hi': c['ci_hi'], f'{name}_median': v.median()}
            rows.append(row)
    table = pd.DataFrame(rows)
    table.to_csv(OUT / 'other_players/winner_pair_times.csv', index=False)
    return table


# Args: moves (DataFrame) from elimination_moves.
# Modifies: writes the other-players tables, figures and OUT / 'other_players/second_test_results.csv' (one row per test and variant, every variant run, plus a `config` column holding the constants
#           used as JSON), OUT / 'other_players/override_effect.csv' (what the left_at_close override changes).
def other_players(moves):
    meta, mid, age, spread = other_players_grid()
    paths = other_players_paths(meta, mid, age)
    other_players_extremes(meta, mid, age)
    other_players_dropout(meta, mid, age)
    jump_figure(other_players_jump(meta, mid, age))
    sub = (f'Median per group; grey = middle half and median at placebo times, {CFG["placebo_draws"]} draws pooled (same players, '
           f'fake closes uniform in time, at least {CFG["placebo_min_gap_min"]} min from any real close). '
           'Reference = 3 h before the close. n = player-closes with a usable change at +60 min.')
    group_panels(paths, 'median', ('q25', 'q75'), 120, 'Title-price change (dollars)', 'Title prices of the other players around a match close (uniform placebo times)', sub,
                 'other_players/other_players_path.png')
    group_panels(paths, 'share_updated', None, 30, 'Share of quotes updated that minute', 'Share of title quotes with a new candle, by minute from the close (uniform placebo times)',
                 'Among two-sided (second row: also under 5 min old) quotes at that minute; grey = range over placebo draws. n = quotes at +30 min.', 'other_players/other_players_updated.png')
    sub_tm = (f'Mean per group, blue and grey bands = 95% interval (standard errors clustered by event). Grey = time-matched placebo: {CFG["placebo_draws"]} draws pooled, same players, '
              f'fake closes with the UTC hour of a real close of the event, at least {CFG["placebo_min_gap_min"]} min from any real close. Reference = 3 h before the close. '
              'n = player-closes with a usable change at +60 min; % moved = share with a change of at least $0.01.')
    group_panels(paths, 'mean', ('mean_ci_lo', 'mean_ci_hi'), 120, 'Mean title-price change (dollars)', 'Mean title-price change of the other players around a match close (time-matched placebo)',
                 sub_tm, 'other_players/other_players_path_time_matched.png', placebo=TM)
    group_panels(paths, 'share_updated', None, 30, 'Share of quotes updated that minute', 'Share of title quotes with a new candle, by minute from the close (time-matched placebo)',
                 'Among two-sided (second row: also under 5 min old) quotes at that minute; grey = range over time-matched placebo draws. n = quotes at +30 min.',
                 'other_players/other_players_updated_time_matched.png', placebo=TM)
    one_close_figure(meta, mid, age)
    opponent_late_move(meta, mid, age, moves)
    opponent_same_closes(meta, mid, age, moves)
    winner_pair_check(moves)
    winner_pair_times(moves)
    # Placebo: time-matched = main, uniform = logged variant. Quote rule: fresh two-sided = main weight, any-age two-sided = secondary, plus any-age on the closes fresh keeps.
    kinds = [('', TM), (', uniform placebo (logged variant)', 'placebo')]
    results = []
    for suffix, placebo in kinds:
        results += [second_test(meta, mid, age, spread, moves, 'main: fresh two-sided, opponent known by reference' + suffix, True, CFG['opponent_known_by'], placebo),
                    second_test(meta, mid, age, spread, moves, 'secondary: any-age two-sided' + suffix, False, CFG['opponent_known_by'], placebo),
                    second_test(meta, mid, age, spread, moves, 'any-age two-sided, closes fresh keeps' + suffix, False, CFG['opponent_known_by'], placebo, on_fresh_closes=True)]
    results.append(winner_splits(moves))
    meta2, mid2, age2, spread2 = other_players_grid('close')
    results += [second_test(meta2, mid2, age2, spread2, moves, 'variant: any-age two-sided, opponent known by close' + suffix, False, 'close', placebo) for suffix, placebo in kinds]
    alone = [r[r.test.str.startswith('next-round')].assign(variant=lambda d: d.variant + ', opponent alone (no Holm partner)', p_holm=lambda d: d.p_raw) for r in results[:2]]
    results += alone  # the opponent test as the only test (time-matched placebo, fresh and any age): Holm adjustment = raw p
    winner_noise_control(moves)
    ms = pd.read_csv(KALSHI / 'kalshi_milestones.csv.gz', usecols=['event_ticker', 'start_date']).dropna().drop_duplicates('event_ticker')
    starts = (pd.to_datetime(ms.start_date, utc=True) - pd.Timestamp('1970', tz='UTC')).dt.total_seconds().set_axis(ms.event_ticker)  # match_id equals the milestone's event ticker
    big_match_moves(load_elimination_inputs(), starts, 3600 * CONFIG['lag_regression']['live_max_hours'], 60 * CFG['big_move_exclude_min'])
    out = pd.concat(results, ignore_index=True).assign(config=json.dumps({'other_players': CFG, 'match_overrides': CONFIG['match_overrides']}))
    out.to_csv(OUT / 'other_players/second_test_results.csv', index=False)
    meta0 = other_players_grid(left_at_close={})[0]  # same grid with no override
    real, real0 = meta[meta.kind == 'real'], meta0[meta0.kind == 'real']
    pd.DataFrame([{'player_closes_with_override': len(real), 'player_closes_without': len(real0), 'closes_with': real.close_id.nunique(), 'closes_without': real0.close_id.nunique()}]
                 ).to_csv(OUT / 'other_players/override_effect.csv', index=False)


# Args: bins (DataFrame) reports/calibration_bins.csv rows.
# Returns: (DataFrame, DataFrame) main clean-split rows (all tours and rounds, 0.02 x 3 of 10) for 15 min before and 30 min after the detected start.
# Modifies: nothing. Goal: pick the same-matches before/after rows for the reliability diagram.
def calibration_before_after_rows(bins):
    main = bins[(bins['tour'] == 'all') & (bins['round'] == 'all') & bins['sample'].str.contains('0.02 x 3 of 10')]
    return (main[main['sample'].str.endswith('15 min before')].sort_values('mean_price'),
            main[main['sample'].str.endswith('30 min after')].sort_values('mean_price'))


# Args: bins_path (Path) calibration_bins.csv.
# Returns: None. Modifies: writes OUT / 'calibration/reliability_before_after.png'.
# Goal: reliability diagram: bin mean price (x) vs win rate (y), same matches 15 min before and 30 min after the detected start, 95% event-bootstrap intervals, n per bin, 45-degree line.
def calibration_reliability(bins_path=Path('reports/calibration_bins.csv')):
    before, after = calibration_before_after_rows(pd.read_csv(bins_path))
    fig, ax = plt.subplots(figsize=(7, 6))
    ax.plot([0, 0.5], [0, 0.5], color=INK2, lw=1, ls='--', label='Perfect calibration (45-degree line)')
    for rows, color, label, dodge in [(before, BLUE, '15 min before start', -0.004), (after, ORANGE, '30 min after start', 0.004)]:
        x, y = rows['mean_price'].to_numpy() + dodge, rows['win_rate'].to_numpy()
        ax.errorbar(x, y, yerr=[y - rows['win_ci_lo'], rows['win_ci_hi'] - y], fmt='o', color=color, ms=7, lw=2, capsize=3, mec='white', label=label)
        edge = rows['win_ci_hi'] if dodge < 0 else rows['win_ci_lo']  # before: count above its interval; after: below
        for xi, yi, n in zip(x, edge, rows['n']):
            ax.annotate(f'n={n}', (xi, yi), textcoords='offset points', xytext=(0, 5 if dodge < 0 else -12), ha='center', fontsize=8, color=INK2)
    ax.set_xlim(0, 0.5), ax.set_ylim(0, 0.6)
    ax.set_xlabel('Price of the lower-priced player (bin mean)'), ax.set_ylabel('Share who won')
    ax.legend(frameon=False, loc='lower right')
    save(fig, 'Match price vs win rate, before and after the detected start',
         'Same matches at both times (fresh quotes); bars = 95% intervals, bootstrap by event; counts per bin on the plot', 'calibration/reliability_before_after.png')


# Args: table (DataFrame) lag_regression.csv rows (all variants).
# Returns: dict {'primary': DataFrame, 'sim': DataFrame}: primary live/placebo rows, and the no-delay simulation rows (kind sim, group All rounds, every variant).
# Modifies: nothing. Goal: split the lag-regression table into what the figure draws.
def lag_regression_parts(table):
    return {'primary': table[(table['variant'] == 'primary') & table['kind'].isin(['real', 'placebo'])], 'sim': table[(table['kind'] == 'sim') & ~table['variant'].str.contains('held-out')]}  # held-out-event simulations are in the csv only  # noqa: E501


# Args: csv_path (Path) lag_regression.csv.
# Returns: None. Modifies: writes OUT / 'lag_regression/lag_regression.png' (replaces the one written by lag_regression.py).
# Goal: the lag-regression figure (cumulative title response by lag, live match vs placebo, per round group) plus, on the All rounds panel, the no-delay simulation band: what the live
#       curve would be if the title price answered the match price with no delay (band = min-max over simulation draws; numbers are read from the csv).
def lag_regression_with_sim(csv_path=Path('data_visualization/lag_regression/lag_regression.csv')):
    parts = lag_regression_parts(pd.read_csv(csv_path))
    prim, sim = parts['primary'], parts['sim']
    groups = list(dict.fromkeys(prim['group']))  # csv order: All rounds first
    fig, axes = plt.subplots(1, len(groups), figsize=(17, 4.3), sharey=True, squeeze=False)
    axes = axes[0]
    for ax, group in zip(axes, groups):
        for kind, color, label in (('placebo', '#9a9a9a', 'Placebo (no match in progress)'), ('real', BLUE, 'Live match')):
            d = prim[(prim['group'] == group) & (prim['kind'] == kind)]
            ax.fill_between(d['lag'], d['cum_lo'], d['cum_hi'], color=color, alpha=0.2, lw=0)
            ax.plot(d['lag'], d['cum_at_lag'], color=color, lw=2, label=label)
        if group == 'All rounds':  # simulated no-delay response: band, mean line, one style per variant
            for variant, d in sim.groupby('variant', sort=True):  # (sensitivity rows are in the csv and manifest only)  orange = fresh title quote every minute (floor), purple = real title quote times (stale-aware); solid = noise + tick  # noqa: E501
                if 'sensitivity' in variant:
                    continue
                d, color = d.sort_values('lag'), ('#7b3fb0' if variant.startswith('stale') else ORANGE)
                ax.fill_between(d['lag'], d['cum_lo'], d['cum_hi'], color=color, alpha=0.3, lw=0)
                ax.plot(d['lag'], d['cum_at_lag'], color=color, lw=1.5, ls='-' if 'noise + tick' in variant else ':', label=variant.replace('no-delay simulation', 'No-delay simulation').replace('stale-quote No', 'Stale-quote no'))  # noqa: E501
        r = prim[(prim['group'] == group) & (prim['kind'] == 'real')].iloc[0]
        ax.axhline(0, color=INK2, lw=0.8)
        ax.set_title(f'{group}: {int(r["n_rows"]):,} minutes, {int(r["n_events"])} events\nlag 0: {r["lag0_effect"]:.3f}; cumulative at lag 10: {r["cum_at_lag10"]:.3f}\n'
                     f'delayed (lags 1-10): {r["delayed"]:.3f} [{r["delayed_lo"]:.3f}, {r["delayed_hi"]:.3f}]\ndelayed share: {100 * r["delayed_share"]:.0f}%'
                     f' [{100 * r["delayed_share_lo"]:.0f}, {100 * r["delayed_share_hi"]:.0f}]', fontsize=8.5)
        ax.set(xlabel='Lag (minutes)', xticks=range(0, int(prim['lag'].max()) + 1, 2))
    axes[0].set_ylabel('Cumulative response of title price\nto a $1 match-price change')
    fig.tight_layout(rect=(0, 0, 1, 0.80))
    fig.legend(*axes[0].get_legend_handles_labels(), frameon=False, fontsize=8.5, loc='upper center', bbox_to_anchor=(0.5, 0.0), ncol=3)  # below the panels: 6 entries would cover the first panel's curves and tick labels  # noqa: E501
    fig.suptitle('Cumulative response of the title price to the match price, by lag', x=0.01, ha='left', fontsize=13, color=INK, y=0.995)
    fig.text(0.01, 0.945, ('Title-price change per minute on own match-price change at lags 0-10 min, quotes two-sided and under 5 min old; live matches vs same hours with no match; '
                           'bands = 95% intervals clustered by event.\nBrackets = 95% wild cluster bootstrap by event. Orange / purple (All rounds panel) = no-delay simulation with a fresh title quote every minute / with the real title quote times: the curve if the title '  # noqa: E501
                           'price reacted at once, with only price noise and the $0.01 tick; band = range over simulation draws.'), ha='left', va='top', fontsize=9, color=INK2)
    (OUT / 'lag_regression').mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / 'lag_regression/lag_regression.png', dpi=150, bbox_inches='tight', facecolor='white')
    plt.close(fig)


if __name__ == '__main__':
    sys.path.insert(0, 'src')  # for the elimination rule reused in price_paths
    sum_check_vs_gap()
    sum_check_vs_quote_age()
    episodes_vs_freshness()
    episodes_by_round()
    eligible_minutes_heatmap()
    coverage_per_event()
    listed_vs_remaining()
    out, mat = candle_minutes('outright'), candle_minutes('match')
    quote_age(out, mat)
    spread_cdf(out, mat)
    match_overround(mat)
    price_paths(out)
    volume_per_event()
    match_close_timing(mat)
    moves = elimination_moves()
    elimination_path(moves)
    elimination_gap(moves)
    other_players(moves)
    calibration_reliability()
    lag_regression_with_sim()  # after lag_regression.py: replaces its png with the version that has the no-delay band
