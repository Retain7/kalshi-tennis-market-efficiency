"""Processed Kalshi tables (spec 6.8) built from the raw files in data/raw/kalshi_tdm/. Reads raw only; writes data/processed/kalshi/.
- Tables: kalshi_markets, kalshi_candles, kalshi_trades; one gzip CSV per table and market type: <table>_<market_type>.csv.gz.
  Match markets are written as <table>_match.csv.gz with the same writers, so outright files are never rewritten; read_table() joins the parts.
- Match candle files can hold exact duplicate rows at request-chunk boundaries: duplicates on (ticker, end_period_ts) are dropped at load (first kept), raw is untouched,
  and every drop is logged in reports/b6_match_duplicates.csv.
- Units: prices are integer centicents (dollars * 10,000, so 0.0100 -> 100); counts (volume, open_interest, trade count) are integer hundredths of a contract.
- Nulls in kalshi_markets_match (2025-11-29, 6,520 rows): rules_secondary is empty for the 502 markets of the French Open 2025 (KXFOMEN, KXFOWOMEN) and Dubai 2025 (KXWTADDF) lists, which carry
  only rules_primary (left empty, rules_primary is read instead); player_id is empty for a name that matches no draw or Kalshi name of its event and has no manual override
  (data/manual/player_overrides.csv; 1 market, Serena Williams, Wimbledon 2026, not in the Sackmann player files), such a match is dropped from eligibility.
- Raw schema variants are unified: volume / volume_fp, open_interest / open_interest_fp, price field 'close' / 'close_dollars'. Missing values stay empty (null), never filled.
Run from the project root: PYTHONPATH=src python3 -m tdm.io.kalshi_tables [match]   (no argument: outright)
"""
import csv
import gzip
import json
import sys
from pathlib import Path

import pandas as pd

from tdm.analysis import b_events as be
from tdm.entities.players import load_overrides
from tdm.io import kalshi_ingest as ki
from tdm.io import kalshi_match as km_match
from tdm.io import kalshi_minute as km

OUT = Path('data/processed/kalshi')
LEVELS = ('open', 'high', 'low', 'close')
CANDLE_COLS = (['ticker', 'end_ts'] + [f'{side}_{lv[0]}' for side in ('yes_bid', 'yes_ask', 'price') for lv in LEVELS] + ['volume', 'open_interest'])
TRADE_COLS = ['trade_id', 'ticker', 'ts', 'created_time', 'price', 'count', 'taker_side', 'is_block_trade']
MARKET_COLS = ['ticker', 'event_ticker', 'series_ticker', 'market_type', 'tourney_id', 'match_id', 'player_id', 'player_name', 'open_ts', 'close_ts', 'settle_ts',
               'settle_value', 'result', 'status', 'volume', 'open_interest', 'rules_primary', 'rules_secondary']


# Args: dollars (str | float | None) dollar amount as Kalshi sends it, e.g. '0.0100'; scale (int) units per dollar or per contract.
# Returns: int | None, round(dollars * scale); None when the input is None or ''.
# Modifies: nothing.
# Goal: convert dollar strings and fixed-point counts to integers without float drift.
def to_int(dollars, scale):
    if dollars is None or dollars == '':
        return None
    return round(float(dollars) * scale)


# Args: block (dict) one price block ({'open','high','low','close'} or the same with a '_dollars' suffix, or empty); level (str) 'open'/'high'/'low'/'close'.
# Returns: int | None, centicents, None if the level is absent or null.
# Modifies: nothing.
# Goal: read one price level from either raw schema.
def level_cents(block, level):
    value = block.get(level, block.get(f'{level}_dollars'))
    return to_int(value, 10_000)


# Args: candle (dict) one raw 1-minute candlestick; ticker (str).
# Returns: dict keyed by CANDLE_COLS; prices in centicents, volume and open_interest in hundredths of a contract, nulls as None.
# Modifies: nothing.
# Goal: flatten one candle and unify the volume / volume_fp and open_interest / open_interest_fp variants.
def candle_row(candle, ticker):
    row = {'ticker': ticker, 'end_ts': candle['end_period_ts']}
    for side in ('yes_bid', 'yes_ask', 'price'):
        for level in LEVELS:
            row[f'{side}_{level[0]}'] = level_cents(candle.get(side) or {}, level)
    row['volume'] = to_int(candle.get('volume', candle.get('volume_fp')), 100)
    row['open_interest'] = to_int(candle.get('open_interest', candle.get('open_interest_fp')), 100)
    return row


# Args: trade (dict) one raw trade.
# Returns: dict keyed by TRADE_COLS; ts is unix seconds (int), created_time the exact raw string, price the Yes price in centicents, count in hundredths.
# Modifies: nothing.
# Goal: flatten one trade.
def trade_row(trade):
    return {'trade_id': trade['trade_id'], 'ticker': trade['ticker'], 'ts': ki.ts(trade['created_time']), 'created_time': trade['created_time'],
            'price': to_int(trade['yes_price_dollars'], 10_000), 'count': to_int(trade['count_fp'], 100), 'taker_side': trade['taker_side'],
            'is_block_trade': trade['is_block_trade']}


# Args: market (dict) raw market (with '_series'); market_type (str) 'outright' or 'match'; tourney_id (str); match_id (str | None); player_id (int | None).
# Returns: dict keyed by MARKET_COLS; times as unix seconds (None if absent), settle_value in centicents, volume / open_interest in hundredths.
# Modifies: nothing.
# Goal: one kalshi_markets row; the caller supplies the links (tournament, match, player) it resolved.
def market_row(market, market_type, tourney_id, match_id, player_id):
    return {'ticker': market['ticker'], 'event_ticker': market['event_ticker'], 'series_ticker': market['_series'], 'market_type': market_type,
            'tourney_id': tourney_id, 'match_id': match_id, 'player_id': player_id, 'player_name': market.get('yes_sub_title'),
            'open_ts': ki.ts(market['open_time']), 'close_ts': ki.ts(market['close_time']),
            'settle_ts': ki.ts(market['settlement_ts']) if market.get('settlement_ts') else None,
            'settle_value': to_int(market.get('settlement_value_dollars'), 10_000), 'result': market.get('result'), 'status': market.get('status'),
            'volume': to_int(market.get('volume_fp'), 100), 'open_interest': to_int(market.get('open_interest_fp'), 100),
            'rules_primary': market.get('rules_primary'), 'rules_secondary': market.get('rules_secondary')}


# Args: path (Path) output .csv.gz; columns (list[str]); rows (iterable[dict]) keyed by columns.
# Returns: int, number of rows written.
# Modifies: writes path (created or overwritten, gzip CSV; None is written as an empty field).
# Goal: write one table part.
def write_rows(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with gzip.open(path, 'wt', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
            n += 1
    return n


# Args: tickers (list[str]); raw_dir (Path) folder with <ticker>.json.gz lists; convert (callable) raw item, ticker -> dict;
#       paths (dict[str, Path] | None) explicit file per ticker, overriding raw_dir; key (callable | None) raw item -> hashable, duplicates of a key within a
#       ticker are dropped (first kept); dropped (list | None) receives (ticker, identical) per dropped item, identical = same content as the kept one.
# Returns: generator of dict rows, in raw order (raw order is kept so timestamp checks can see problems).
# Modifies: dropped (appends tuples) when given.
# Goal: stream the converted rows of many raw files without holding them all in memory.
def raw_rows(tickers, raw_dir, convert, paths=None, key=None, dropped=None):
    for ticker in tickers:
        path = paths[ticker] if paths else raw_dir / f'{ticker}.json.gz'
        kept = {}
        for item in json.loads(gzip.decompress(Path(path).read_bytes())):
            if key:
                first = kept.setdefault(key(item), item)
                if first is not item:
                    if dropped is not None:
                        dropped.append((ticker, first == item))
                    continue
            yield convert(item, ticker)


# Args: tickers (list[str]); market_type (str); out_dir (Path); candle_paths, trade_paths (dict[str, Path] | None) explicit raw files per ticker (default: kalshi_minute folders);
#       dropped (list | None) receives the duplicate candles dropped (see raw_rows).
# Returns: dict[str, int], rows written per table ('kalshi_candles', 'kalshi_trades').
# Modifies: writes out_dir/kalshi_candles_<market_type>.csv.gz and kalshi_trades_<market_type>.csv.gz; appends to dropped.
# Goal: the same call serves outright and match markets (other market_type, other file). Candles are deduplicated on end_period_ts; trades are written as raw.
def write_minute_tables(tickers, market_type, out_dir=OUT, candle_paths=None, trade_paths=None, dropped=None):
    dropped = [] if dropped is None else dropped
    candles = raw_rows(tickers, km.CANDLES, candle_row, candle_paths, key=lambda c: c['end_period_ts'], dropped=dropped)
    trades = raw_rows(tickers, km.TRADES, lambda t, _: trade_row(t), trade_paths)
    return {'kalshi_candles': write_rows(out_dir / f'kalshi_candles_{market_type}.csv.gz', CANDLE_COLS, candles),
            'kalshi_trades': write_rows(out_dir / f'kalshi_trades_{market_type}.csv.gz', TRADE_COLS, trades)}


# Args: table (str) 'kalshi_markets', 'kalshi_candles' or 'kalshi_trades'; out_dir (Path).
# Returns: generator of dict rows (all strings, '' for null) from every <table>_*.csv.gz part present.
# Modifies: nothing.
# Goal: read a table as the union of its market-type parts.
def read_table(table, out_dir=OUT):
    for part in sorted(out_dir.glob(f'{table}_*.csv.gz')):
        with gzip.open(part, 'rt', newline='') as f:
            yield from csv.DictReader(f)


# Args: none (reads reports/in_scope_events.csv, data/processed/player_map.csv, the raw market lists).
# Returns: tuple (list[dict], list[dict]) raw in-scope outright markets and their kalshi_markets rows.
# Modifies: nothing.
# Goal: link each outright market to its tournament (by event) and player (name map from entity resolution; an ambiguous or unmatched name gets an empty player_id).
def outright_markets_and_rows():
    markets = km.in_scope_markets()
    with open('reports/in_scope_events.csv') as f:
        tourney_of = {r['event']: r['tourney_id'] for r in csv.DictReader(f)}
    ids = {}
    with open('data/processed/player_map.csv') as f:
        for r in csv.DictReader(f):
            if r['source'] == 'kalshi':
                ids.setdefault((r['event'], r['name']), set()).add(r['player_id'])
    rows = []
    for m in markets:
        found = ids.get((m['event_ticker'], m.get('yes_sub_title')), set()) - {''}
        player_id = int(float(found.pop())) if len(found) == 1 else None
        rows.append(market_row(m, 'outright', tourney_of[m['event_ticker']], None, player_id))
    return markets, rows


# Args: table (DataFrame) reports/b5_match_markets.csv.
# Returns: tuple (list[dict] kalshi_markets rows, dict[str, Path] candle files by ticker, dict[str, Path] trade files by ticker).
# Modifies: nothing (reads data/raw market lists, reports/in_scope_events.csv, data/processed/player_map.csv).
# Goal: link each match market to its tournament (via the outright event), its match (the match event ticker) and its player (draw or Kalshi name of that
# event, same_player spelling tolerance; ambiguous or unknown name gets an empty player_id).
def match_markets_and_rows(table):
    lists = km_match.match_market_lists()
    with open('reports/in_scope_events.csv') as f:
        tourney_of = {r['event']: r['tourney_id'] for r in csv.DictReader(f)}
    ids = {}
    with open('data/processed/player_map.csv') as f:
        for r in csv.DictReader(f):
            if r['player_id']:
                ids.setdefault(r['event'], {}).setdefault(r['name'], set()).add(r['player_id'])
    overrides = load_overrides()
    rows = []
    for t in table.itertuples():
        found = {i for name, s in ids.get(t.outright, {}).items() if be.same_player(t.player, name) for i in s}
        player_id = int(float(found.pop())) if len(found) == 1 else overrides.get((t.tour, t.player))  # a manual-override spelling resolves when the name match is empty or ambiguous
        rows.append(market_row(lists[t.ticker], 'match', tourney_of[t.outright], t.match_event, player_id))
    return rows, dict(zip(table.ticker, table.candle_file)), dict(zip(table.ticker, table.trade_file))


# Args: none (reads reports/b5_match_markets.csv and the raw files it names).
# Returns: dict[str, int], rows written per match table.
# Modifies: writes kalshi_{markets,candles,trades}_match.csv.gz and reports/b6_match_duplicates.csv (ticker, identical, rows_dropped).
# Goal: match part.
def build_match():
    table = pd.read_csv('reports/b5_match_markets.csv', keep_default_na=False)
    rows, candle_paths, trade_paths = match_markets_and_rows(table)
    dropped = []
    counts = {'kalshi_markets': write_rows(OUT / 'kalshi_markets_match.csv.gz', MARKET_COLS, rows)}
    counts |= write_minute_tables(list(table.ticker), 'match', OUT, candle_paths, trade_paths, dropped)
    log = pd.DataFrame(dropped, columns=['ticker', 'identical']).value_counts().rename('rows_dropped').reset_index()
    log.to_csv('reports/b6_match_duplicates.csv', index=False)
    return counts | {'candles_dropped': len(dropped), 'tickers_with_drops': log.ticker.nunique(), 'dropped_not_identical': sum(not i for _, i in dropped)}


if __name__ == '__main__':
    if sys.argv[1:] == ['match']:
        print(build_match(), file=sys.stderr)
    else:
        markets, rows = outright_markets_and_rows()
        counts = {'kalshi_markets': write_rows(OUT / 'kalshi_markets_outright.csv.gz', MARKET_COLS, rows)}
        counts |= write_minute_tables([m['ticker'] for m in markets], 'outright')
        print(counts, file=sys.stderr)
