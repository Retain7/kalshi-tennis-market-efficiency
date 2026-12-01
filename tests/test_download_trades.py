"""Tests for src/download_trades.py: event shuffle, skipping saved files, atomic write, raw trade list saved as-is. No network."""
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import download_trades as dt  # noqa: E402


def market(ticker, event, result="yes", open_time="2026-02-01T00:00:00Z"):
    return {"ticker": ticker, "event_ticker": event, "result": result, "open_time": open_time}


# Both markets of every event, in a fixed order, from a fake saved list (no files read).
def fake_markets(monkeypatch, markets):
    monkeypatch.setattr(dt, "read_markets", lambda series, source: markets if source == "historical" else [])


def test_plan_keeps_event_tickers_adjacent_and_is_deterministic(tmp_path, monkeypatch):
    markets = [market(f"E{i}-{side}", f"E{i}") for i in range(20) for side in "AB"]
    fake_markets(monkeypatch, markets)
    monkeypatch.setattr(dt, "RAW", tmp_path)
    first = [m["ticker"] for m in dt.plan("S", "2026-01-01", tmp_path / "out")]
    second = [m["ticker"] for m in dt.plan("S", "2026-01-01", tmp_path / "out")]
    assert first == second and len(first) == 40
    for i in range(0, 40, 2):  # pairs sit side by side
        assert first[i].split("-")[0] == first[i + 1].split("-")[0]
    assert first != sorted(first)  # actually shuffled


def test_plan_skips_existing_files_unsettled_and_old(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    (out / "E1-A.json.gz").write_bytes(b"x")  # already downloaded here
    (tmp_path / "trades").mkdir()
    (tmp_path / "trades" / "E1-B.json.gz").write_bytes(b"x")  # already downloaded in the older folder
    fake_markets(monkeypatch, [market("E1-A", "E1"), market("E1-B", "E1"), market("E2-A", "E2", result=""),
                               market("E3-A", "E3", open_time="2025-01-01T00:00:00Z"), market("E4-A", "E4"),
                               market("E4-A", "E4")])  # duplicate ticker counted once
    monkeypatch.setattr(dt, "RAW", tmp_path)
    assert [m["ticker"] for m in dt.plan("S", "2026-01-01", out)] == ["E4-A"]


def test_fetch_saves_trade_list_as_is_atomically(tmp_path, monkeypatch):
    pages = [{"trades": [{"id": 1}], "cursor": "c"}, {"trades": [{"id": 2, "extra": None}], "cursor": ""}]
    calls = []
    monkeypatch.setattr(dt, "get", lambda path, **kw: calls.append((path, kw)) or pages[len(calls) - 1])
    monkeypatch.setattr(dt, "ts", lambda s: 1000)
    renames = []
    real_rename = Path.rename
    monkeypatch.setattr(Path, "rename", lambda self, target: (renames.append((self.name, Path(target).name)), real_rename(self, target))[1])
    m = {"ticker": "T1", "open_time": "x", "close_time": "y", "source": "live"}
    dt.fetch(m, tmp_path)
    assert json.loads(gzip.decompress((tmp_path / "T1.json.gz").read_bytes())) == [{"id": 1}, {"id": 2, "extra": None}]
    assert renames == [("T1.json.tmp", "T1.json.gz")] and not (tmp_path / "T1.json.tmp").exists()  # tmp then rename
    assert calls[0][0] == "/markets/trades" and calls[1][1]["cursor"] == "c"  # paged until empty cursor
