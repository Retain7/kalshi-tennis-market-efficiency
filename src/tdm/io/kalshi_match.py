"""1-minute candles and trades for the match markets linked to the in-scope events (main draw only, qualifying already removed).
- ATP match candles and trades already on disk (data/raw/kalshi/, 1-minute, saved earlier) are reused, never redownloaded.
- Missing markets (WTA, ATP after the earlier pull) are fetched with kalshi_minute (same chunking, routing, retries) into data/raw/kalshi_tdm/,
  one request per second, one worker (pacing set in run).
- Besides KXATPMATCH / KXWTAMATCH, three match lists saved once from the public API are read: KXFOMEN, KXFOWOMEN (French Open 2025, which the main match series
  does not cover; its 2026 outright markets in the same files are dropped) and KXWTADDF (Dubai 2025 semifinals).
- Candles are not a full minute grid: a row exists only for minutes with a quote change, trade prices can be null while bid/ask are filled, and
  gaps of 2-3 minutes occur. Files are saved as received; nothing here fills or drops minutes. The API also omits a few trades, so candle volume
  can exceed summed trade volume slightly. Volume fields are not used here (live lists say volume_fp, historical say volume).
- A file counts as saved only if it reads as a complete gzip; a corrupt one in the kalshi_tdm folders (crash mid-write) is deleted and refetched.
- Reports: reports/b5_match_markets.csv (per market: open, close, settlement time, result, files, gap reason), reports/b5_event_coverage.csv (per event).
Run per tour from the project root: PYTHONPATH=src python3 -m tdm.io.kalshi_match ATP   (then WTA)
"""
import csv
import gzip
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from tdm.analysis import a_coverage as ac
from tdm.analysis import b_events as be
from tdm.io import kalshi_client as k
from tdm.io import kalshi_ingest as ki
from tdm.io import kalshi_minute as km

OLD = Path('data/raw/kalshi')  # earlier ATP match pull: candles/<ticker>.json.gz and trades/<ticker>.json.gz
REPORTS = Path('reports')
SERIES = {'ATP': 'KXATPMATCH', 'WTA': 'KXWTAMATCH'}
EXTRA_SERIES = {'KXFOMEN': 'ATP', 'KXFOWOMEN': 'WTA', 'KXWTADDF': 'WTA'}  # historical-only lists in data/raw/kalshi/markets_<series>_historical.json
PACE_SECONDS = 1.0  # one request per second during downloads (set on the client in run)


# Args: root (Path) folder holding the saved market lists.
# Returns: dict[str, dict], every saved match market by ticker, with '_tier' ('hist'/'live'), '_series' and '_tour'; the historical copy wins a duplicate.
# Modifies: nothing.
# Goal: one lookup for tier, open, close and settlement times of every match market of both tours. Markets of the extra series whose rules say
# 'professional tennis tournament' are outright markets (2026 French Open winner) and are left out.
def match_market_lists(root=OLD):
    files = [('ATP', 'hist', root / 'markets_KXATPMATCH_historical.json'), ('ATP', 'live', root / 'markets_KXATPMATCH_live.json')]
    files += [('ATP', 'live', p) for p in sorted(root.glob('markets_KXATPMATCH_since_*.json'))]  # list extension (opened after the historical cutoff)
    out = {}
    for tour, tier, path in files:
        for m in json.loads(path.read_text()):
            out.setdefault(m['ticker'], {**m, '_tier': tier, '_series': SERIES[tour], '_tour': tour})
    for tier in ('hist', 'live'):
        for m in ki.load_pages(ki.RAW / 'match_lists' / f'KXWTAMATCH_{tier}.jsonl', 'markets'):
            out.setdefault(m['ticker'], {**m, '_tier': tier, '_series': SERIES['WTA'], '_tour': 'WTA'})
    for series, tour in EXTRA_SERIES.items():
        path = root / f'markets_{series}_historical.json'
        if path.exists():
            for m in json.loads(path.read_text()):
                if 'professional tennis tournament' not in (m.get('rules_primary') or ''):
                    out.setdefault(m['ticker'], {**m, '_tier': 'hist', '_series': series, '_tour': tour})
    return out


# Args: nothing.
# Returns: DataFrame, one row per main-draw match market of an in-scope event: ticker, event (outright), tour.
# Modifies: nothing.
# Goal: the match download list, from the same main-draw rule as the match-link step.
def target_tickers():
    events, link, mt = be.in_scope_events(), pd.read_csv(REPORTS / 'match_link.csv'), ac.match_table()
    parts = [main_part.assign(outright=e.event) for e in events.itertuples()
             for main_part in [be.main_draw_markets(e, link[link.event == e.event].iloc[0], mt)[0]]]
    return pd.concat(parts)[['ticker', 'outright', 'tour']].drop_duplicates('ticker').reset_index(drop=True)


# Args: path (Path) a saved .json.gz file.
# Returns: bool, True if the file exists and decompresses completely to valid JSON.
# Modifies: nothing.
# Goal: detect a half-written file left by a crash.
def intact(path):
    try:
        json.loads(gzip.decompress(path.read_bytes()))
        return True
    except (OSError, EOFError, ValueError):
        return False


# Args: ticker (str); kind (str) 'candles' or 'trades'.
# Returns: str, path of the intact saved file (earlier ATP pull or kalshi_minute folder), '' if none.
# Modifies: deletes a corrupt file in the kalshi_minute folder (never in the earlier raw ATP folder) so it is refetched.
# Goal: find a saved file without downloading.
def saved_file(ticker, kind):
    for folder in (OLD / kind, km.CANDLES if kind == 'candles' else km.TRADES):
        path = folder / f'{ticker}.json.gz'
        if path.exists():
            if intact(path):
                return str(path)
            if folder != OLD / kind:
                path.unlink()
    return ''


# Args: market (dict) from match_market_lists.
# Returns: list[tuple[str, str, str]], gap rows (ticker, kind, reason); empty if both files exist or were fetched.
# Modifies: writes missing candle and trade files through kalshi_minute.fetch_market.
# Goal: fetch only what is not saved. cutoff_ts=0 switches off the 'live market opened before the cutoff' skip: for those markets the live endpoints
# return the full window (checked 2026-11-29 on 2 Beijing 2026 markets: live trades are a superset of historical trades, candles start at open_time).
def fetch_missing(market):
    ticker = market['ticker']
    if saved_file(ticker, 'candles') and saved_file(ticker, 'trades'):
        return []
    return km.fetch_market(market, 0)


# Args: targets (DataFrame) from target_tickers; lists (dict) from match_market_lists; gaps (DataFrame) columns ticker, kind, reason.
# Returns: DataFrame, one row per target market with times, result, saved files and gap reason (market missing from the lists is a gap too).
# Modifies: nothing.
# Goal: per-market table that the eligibility step reads for match close and settlement times.
def market_table(targets, lists, gaps):
    rows = []
    for t in targets.itertuples():
        m = lists.get(t.ticker, {})
        why = '; '.join(f'{g.kind}: {g.reason}' for g in gaps[gaps.ticker == t.ticker].itertuples())
        rows.append(dict(ticker=t.ticker, outright=t.outright, tour=t.tour, match_event=m.get('event_ticker'), player=m.get('yes_sub_title'), result=m.get('result'),
                         status=m.get('status'), open_time=m.get('open_time'), close_time=m.get('close_time'), settlement_ts=m.get('settlement_ts'),
                         candle_file=saved_file(t.ticker, 'candles'), trade_file=saved_file(t.ticker, 'trades'),
                         gap_reason=why or ('' if m else 'not in saved market lists')))
    return pd.DataFrame(rows)


# Args: table (DataFrame) from market_table; main_link (DataFrame) reports/match_link_main.csv.
# Returns: DataFrame, per in-scope event: draw matches possible, matches with a Kalshi market, markets, and markets with candle / trade files and gaps.
# Modifies: nothing.
# Goal: spec 6.11 item 3 coverage (draw matches with a Kalshi market).
def event_coverage(table, main_link):
    g = table.groupby('outright').agg(markets=('ticker', 'count'), with_candles=('candle_file', lambda s: int((s != '').sum())),
                                      with_trades=('trade_file', lambda s: int((s != '').sum())), gaps=('gap_reason', lambda s: int((s != '').sum())))
    out = main_link.set_index('event')[['tour', 'level', 'year', 'max_draw_matches', 'main_events']].join(g).fillna({'markets': 0, 'with_candles': 0, 'with_trades': 0, 'gaps': 0})
    out['share_of_draw_matches_with_market'] = (out.main_events / out.max_draw_matches).round(3)
    return out.rename(columns={'main_events': 'matches_with_market'}).reset_index()


# Args: tour (str or None) 'ATP' or 'WTA' to download that tour's missing markets, None to only rebuild the reports.
# Returns: nothing.
# Modifies: writes candle/trade files (kalshi_minute folders), reports/b5_gaps_<tour>.csv, reports/b5_match_markets.csv, reports/b5_event_coverage.csv.
# Goal: match download for one tour per run; the reports always cover both tours from what is on disk.
def run(tour=None):
    targets, lists = target_tickers(), match_market_lists()
    if tour:
        todo = [lists[t] for t in targets[targets.tour == tour].ticker if t in lists]
        print(len(targets[targets.tour == tour]), tour, 'markets,', sum(not (saved_file(m['ticker'], 'candles') and saved_file(m['ticker'], 'trades')) for m in todo), 'to download', file=sys.stderr)
        k.PACE_S = PACE_SECONDS
        with ThreadPoolExecutor(1) as pool:
            gaps = [g for r in pool.map(fetch_missing, todo) for g in r]
        with (REPORTS / f'b5_gaps_{tour}.csv').open('w', newline='') as f:
            csv.writer(f).writerows([('ticker', 'kind', 'reason'), *gaps])
    gap_files = sorted(REPORTS.glob('b5_gaps_*.csv'))
    gaps = pd.concat([pd.read_csv(p) for p in gap_files]) if gap_files else pd.DataFrame(columns=['ticker', 'kind', 'reason'])
    table = market_table(targets, lists, gaps)
    table.to_csv(REPORTS / 'b5_match_markets.csv', index=False)
    event_coverage(table, pd.read_csv(REPORTS / 'match_link_main.csv')).to_csv(REPORTS / 'b5_event_coverage.csv', index=False)
    print(len(table), 'markets;', int((table.candle_file != '').sum()), 'with candles;', int((table.trade_file != '').sum()), 'with trades', file=sys.stderr)


if __name__ == '__main__':
    run(sys.argv[1] if len(sys.argv) > 1 else None)
