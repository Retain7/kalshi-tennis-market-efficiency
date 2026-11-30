"""ELT transform: data/raw -> data/clean. Raw is only read. Run: python3 src/clean.py (~3 min)
Sections: names -> Kalshi markets/candles -> TML (+Sackmann minutes) -> Kalshi<->TML link -> write files."""
import datetime as dt
import glob
import gzip
import json
import os
import re
import unicodedata
from pathlib import Path

import pandas as pd

RAW, OUT = 'data/raw/', 'data/clean/'
# Chosen spellings (variant -> canonical). Add new name fixes here.
ALIAS = {'Aleksandr Shevchenko': 'Alexander Shevchenko', 'Jay Dylan Hara Friend': 'Jay Friend', 'Cezar (2001) Cretu': 'Cezar Cretu',
         'Cezar Cretu (b. 2001)': 'Cezar Cretu', 'Diego Dedura-Palomero': 'Diego Dedura', 'Alexandr Binda': 'Alexander Binda',
         'Bryce Nakashima Nakashima': 'Bryce Nakashima', 'Nikita Bilozertsev': 'Nikita Belozertsev', 'Aditya Vishal Balsekar': 'Aditya Balsekar',
         'Kenta Miyoshi (b. 2004)': 'Kenta Miyoshi'}
# Kalshi players with no exact TML name, matched by opponent + date and checked online. Add new manual links here.
MANUAL_LINK = {'Martin Damm Jr': 'D0DT', 'Marcelo Tomas Barrios Vera': 'BS86', 'Kenta Miyoshi': 'M0RX', 'Jeffrey John Wolf': 'W09G', 'Luis Carlos Alvarez Valdes': 'A0IY'}


def norm(s):
    """Matching key: strip accents, lowercase, hyphens/punctuation/double spaces -> single spaces."""
    s = unicodedata.normalize('NFKD', str(s)).encode('ascii', 'ignore').decode().lower().replace('-', ' ')
    return ' '.join(re.sub(r'[^a-z ]', ' ', s).split())


ALN = {norm(k): v for k, v in ALIAS.items()}
# Apply ALIAS (matched on the normalized key) and collapse double spaces.
canon = lambda s: ALN.get(norm(s), ' '.join(str(s).split()))  # noqa: E731
# Event ticker date: KXATPMATCH-26AUG25VANKOV -> 2026-08-25.
event_date = lambda ev: dt.datetime.strptime(re.search(r'-(\d\d[A-Z]{3}\d\d)', ev).group(1), '%y%b%d')  # noqa: E731


def markets():
    """One row per Kalshi contract (ATP + Challenger)."""
    rows = {}
    for s in ('ATP', 'ATPCHALLENGER'):
        for f in ('historical', 'live'):  # a ticker in both files differs only in open_interest; the later (live) copy wins -> dedupes
            for m in json.loads(Path(f'{RAW}kalshi/markets_KX{s}MATCH_{f}.json').read_text()):
                rows[m['ticker']] = dict(  # keeps only needed columns: drops expiration_value (copy of result) and subtitle (empty)
                    ticker=m['ticker'], event=m['event_ticker'], series=s, uuid=m.get('custom_strike', {}).get('tennis_competitor'),
                    name=canon(m['yes_sub_title']),  # unify spellings (Set 3)
                    open_time=m['open_time'], close_time=m['close_time'],
                    occurrence_datetime=m.get('occurrence_datetime') or None,  # '' -> NaN; left unfilled (52% blank)
                    result=m['result'],
                    settlement=float(m['settlement_value_dollars']) if m.get('settlement_value_dollars') not in (None, '') else None,
                    qualifying='Qualification' in m['rules_primary'],  # draw type exists only in the rules text
                    doubles='&' in m['yes_sub_title'])  # doubles pairs leaked into the singles series
    d = pd.DataFrame(rows.values())
    d['cancelled'] = d.settlement.gt(0) & d.settlement.lt(1)  # fractional settlement = match never played, not a win/loss
    d['date'] = d.event.map(event_date)
    return d


def candle_rows(t):
    """Flatten one candle file. Two raw layouts: old (open/close, volume) and new (*_dollars, volume_fp); take whichever exists."""
    pick = lambda c, k, s: c[k].get(s) if c[k].get(s) is not None else c[k].get(s + '_dollars')  # noqa: E731
    return [(t, c['end_period_ts'], pick(c, 'yes_bid', 'close'), pick(c, 'yes_ask', 'close'), pick(c, 'price', 'close'),
             c.get('volume', c.get('volume_fp')), c.get('open_interest', c.get('open_interest_fp')))
            for c in json.load(gzip.open(f'{RAW}kalshi/candles/{t}.json.gz'))]


def kalshi():
    """Clean markets + candles. Writes kalshi_markets.csv and kalshi_candles.csv.gz."""
    m = markets()
    empty = set()
    for t in m.ticker[m.series.eq('ATP')]:  # only ATP has saved trade files
        if not json.loads(gzip.decompress(Path(f'{RAW}kalshi/trades/{t}.json.gz').read_bytes())):
            empty.add(t)  # market with zero trades: no information, removed
    cs = []
    for t in m.ticker[m.series.eq('ATP') & ~m.ticker.isin(empty)]:
        r = candle_rows(t)
        if not r:
            empty.add(t)  # empty candle file: removed
            continue
        c = pd.DataFrame(r, columns=['ticker', 'ts', 'bid', 'ask', 'price', 'volume', 'open_interest']).astype({'ts': int})
        c[['bid', 'ask', 'price', 'volume', 'open_interest']] = c[['bid', 'ask', 'price', 'volume', 'open_interest']].astype(float)
        c = c.drop_duplicates('ts').sort_values('ts')  # duplicate timestamps at chunk boundaries
        v = c.index[c.volume > 0]
        if len(v) == 0:
            empty.add(t)
            continue
        cs.append(c.loc[v.min():v.max()])  # trim empty head/tail: keep first..last candle with trading; blank last-trade price in between stays NaN
    m = m[~m.ticker.isin(empty)]
    m.to_csv(OUT + 'kalshi_markets.csv', index=False)
    pd.concat(cs).to_csv(OUT + 'kalshi_candles.csv.gz', index=False)
    print('markets', len(m), 'removed', len(empty), 'candles', sum(map(len, cs)))
    return m


def tml():
    """All TML matches (main + qualifying), cleaned. Seed/entry NaN ignored (blank = unseeded)."""
    fs = sorted(glob.glob(RAW + 'tml/*.csv')) + sorted(glob.glob(RAW + 'tml/quali/*.csv'))
    t = pd.concat([pd.read_csv(f, dtype={'tourney_date': str}).assign(draw='quali' if 'quali' in f else 'main') for f in fs], ignore_index=True)
    t = t.drop_duplicates(['tourney_id', 'match_num', 'winner_id', 'loser_id'], keep='last')  # 2 matches sit in both main and quali files
    stats = [c for c in t.columns if re.match(r'[wl]_', c)] + ['minutes']
    t.loc[t.score.isna() | t.score.astype(str).str.contains('W/O'), stats] = float('nan')  # walkover/no score: no stats or minutes (already so in raw)
    t['tourney_date'] = pd.to_datetime(t.tourney_date, format='%Y%m%d')
    return t


def fill_minutes(t):
    """Fill blank `minutes` from Sackmann tour-level + qualifying/Challenger files (same winner, loser, date within 21 days; unique match only)."""
    s = pd.concat([pd.read_csv(f, dtype={'tourney_date': str}) for f in glob.glob(RAW + 'sackmann/atp_matches*.csv')]).dropna(subset=['minutes'])
    s['k'] = s.winner_name.map(norm) + '|' + s.loser_name.map(norm)
    s['d'] = pd.to_datetime(s.tourney_date, format='%Y%m%d')
    g = dict(list(s.groupby('k')))
    n = 0
    for i in t.index[t.minutes.isna() & ~t.score.astype(str).str.contains('W/O')]:  # W/O has no duration
        r = t.loc[i]
        c = g.get(norm(r.winner_name) + '|' + norm(r.loser_name))
        if c is None:
            continue
        c = c[(c.d - r.tourney_date).abs().dt.days <= 21]
        if len(c) > 1:  # rematch in the window: require same tournament name
            c = c[c.tourney_name == r.tourney_name]
        if len(c) == 1:
            t.loc[i, 'minutes'] = c.minutes.iloc[0]
            n += 1
    print('minutes filled from Sackmann', n)
    return t


def link(m, t):
    """Kalshi UUID -> TML ID: an event counts when both players' names hit one TML match within -7..+21 days; majority vote per UUID."""
    ids = pd.concat([t[['winner_id', 'winner_name']].set_axis(['id', 'n'], axis=1), t[['loser_id', 'loser_name']].set_axis(['id', 'n'], axis=1)])
    n2id = ids.assign(k=ids.n.map(norm)).groupby('k').id.agg(lambda x: sorted(set(x)))  # a name may belong to 2 IDs (Andre Ilagan)
    votes = {}
    for _, g in m[m.series.eq('ATP') & ~m.doubles].groupby('event'):
        if len(g) != 2:
            continue
        a, b = g.iloc[0], g.iloc[1]
        r = t[(a.date - t.tourney_date).dt.days.between(-7, 21)]
        for x in n2id.get(norm(a['name']), []):
            for y in n2id.get(norm(b['name']), []):
                if ((r.winner_id == x) & (r.loser_id == y) | (r.winner_id == y) & (r.loser_id == x)).any():
                    for u, i in ((a.uuid, x), (b.uuid, y)):
                        votes.setdefault(u, {}).setdefault(i, 0)
                        votes[u][i] += 1
    rows = [dict(uuid=u, tml_id=max(v, key=v.get), events=max(v.values()), conflict=len(v) > 1) for u, v in votes.items()]
    uuid_of = m.drop_duplicates('uuid').set_index('name').uuid
    rows += [dict(uuid=uuid_of[n], tml_id=i, events=0, conflict=False) for n, i in MANUAL_LINK.items()]  # manual links (no event vote)
    return pd.DataFrame(rows).drop_duplicates('uuid'), ids  # a vote link and a manual link for one UUID would duplicate its markets in every merge


def main():
    os.makedirs(OUT, exist_ok=True)
    m = kalshi()
    t = fill_minutes(tml())
    L, ids = link(m, t)
    # One name per TML ID: the Kalshi spelling if linked, else the most frequent TML spelling (after ALIAS).
    kn = m.drop_duplicates('uuid').set_index('uuid').name
    cn = {r.tml_id: kn[r.uuid] for r in L.itertuples()}
    for i, n in ids.assign(n=ids.n.map(canon)).groupby('id').n.agg(lambda x: x.value_counts().index[0]).items():
        cn.setdefault(i, n)
    for p in ('winner', 'loser'):
        t[p + '_name'] = t[p + '_id'].map(cn)
    L['name'] = L.tml_id.map(cn)
    L.to_csv(OUT + 'kalshi_tml_link.csv', index=False)
    m[m.series.eq('ATP') & ~m.doubles & ~m.uuid.isin(L.uuid)][['uuid', 'name']].drop_duplicates().to_csv(OUT + 'kalshi_unlinked.csv', index=False)
    # Blank surface: 2023 Davis Cup play-off ties, surface of the host venue (Wikipedia, 2023 Davis Cup World Group I/II play-offs).
    # `indoor` is not reviewed (would need a per-venue lookup).
    DC = {'BRA vs CHN': 'Clay', 'ISR vs LAT': 'Hard', 'PAK vs LTU': 'Hard', 'PER vs IRL': 'Clay', 'ROU vs THA': 'Hard',
          'TUR vs SLO': 'Hard', 'UKR vs LBN': 'Hard', 'BAR vs POC': 'Hard', 'BOL vs GEO': 'Hard', 'EGY vs PAR': 'Clay',
          'ESA vs JOR': 'Hard', 'EST vs JAM': 'Hard', 'INA vs VIE': 'Hard', 'RSA vs LUX': 'Hard', 'TUN vs CYP': 'Hard'}
    t['surface'] = t.surface.fillna(t.tourney_name.str.extract(r'PO: (.+)$', expand=False).map(DC))
    t.to_csv(OUT + 'tml_matches.csv', index=False)
    t[t.minutes.notna()].to_csv(OUT + 'tml_matches_with_minutes.csv', index=False)  # every row has a duration
    print('linked', len(L), 'tml rows', len(t), 'with minutes', int(t.minutes.notna().sum()))


if __name__ == '__main__':
    main()
