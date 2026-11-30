"""Trade tape (ATP) to one table: data/clean/kalshi_trades.csv.gz.

Run from the project root: python3 src/clean_trades.py
Columns: ticker, t (UTC, as saved), yes_price (dollars), count (contracts), taker_yes (taker outcome side is yes), block (block trade).
Sorted by (ticker, t, trade_id). trade_id is dropped (no duplicates in the audit; asserted here). Raw files are never edited.
"""
import csv
import glob
import gzip
import json
from pathlib import Path

rows = 0
seen_bad = 0
with gzip.open('data/clean/kalshi_trades.csv.gz', 'wt', newline='') as out:
    w = csv.writer(out)
    w.writerow(['ticker', 't', 'yes_price', 'count', 'taker_yes', 'block'])
    for f in sorted(glob.glob('data/raw/kalshi/trades/KXATPMATCH-*.json.gz')):
        d = json.loads(gzip.decompress(Path(f).read_bytes()))
        assert len({r['trade_id'] for r in d}) == len(d), f  # no duplicate trade ids
        d.sort(key=lambda r: (r['created_time'], r['trade_id']))
        for r in d:
            side = r.get('taker_outcome_side') or r['taker_side']  # taker_side is deprecated
            w.writerow([r['ticker'], r['created_time'], r['yes_price_dollars'], r['count_fp'], int(side == 'yes'), int(r['is_block_trade'])])
        rows += len(d)
print('rows', rows)
