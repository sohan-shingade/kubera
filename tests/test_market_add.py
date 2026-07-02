"""P3-KMD — `kub market add DOGE-PERP` (flow #6, KUBERA_V2_DESIGN.md §10c).

RED-first per CLAUDE.md bug loop. Covers:
  - candles+funding backfilled via datax (hl_api mocked — NO live network calls)
  - data_catalog rows registered (candles dataset + funding dataset)
  - listings (PIT) row registered for the market
  - idempotent re-add: second invocation does not duplicate catalog/listings rows
  - researcher_v2.md's generated HL-data-inventory block is refreshed
  - bad symbol (missing -PERP) and zero-row backfill both refuse cleanly

All writes go to temp DBs (market_data + ledger) and a temp prompt file.
firm/ledger.db and firm/market_data.db and prompts/researcher_v2.md are
NEVER opened read-write here.
"""
from __future__ import annotations

import importlib
import json
import sqlite3
from unittest.mock import patch

import pytest

from orchestrator import cli
from datax import hl_api, store as datax_store


def _mk_candle(t_open: int, close: float = 100.0) -> dict:
    return {
        "T": t_open + 3_600_000, "t": t_open,
        "o": str(close), "h": str(close + 1), "l": str(close - 1), "c": str(close),
        "v": "500.0", "n": 42, "i": "1h", "s": "DOGE",
    }


def _mk_funding(time_ms: int, rate: float = 0.0001) -> dict:
    return {"coin": "DOGE", "time": time_ms, "fundingRate": str(rate), "premium": "0.0002"}


def _fake_candle_snapshot(coin, interval, start_ms, end_ms, n_hours=5):
    # Floor to the hour so two CLI invocations within the same wall-clock
    # hour (as in test_idempotent_readd_no_duplicates) produce identical
    # t_open values and genuinely exercise the upsert path, rather than
    # drifting by the real milliseconds elapsed between calls.
    hour = 3_600_000
    start_hour = (start_ms // hour) * hour
    return [
        {
            "coin": coin, "interval": interval, "t_open": start_hour + i * hour,
            "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
            "volume": 50.0, "trade_count": 10,
        }
        for i in range(n_hours)
    ]


def _fake_funding_history(coin, start_ms, end_ms, n_hours=5):
    hour = 3_600_000
    start_hour = (start_ms // hour) * hour
    return [
        {"coin": coin, "time": start_hour + i * hour, "funding_rate": 0.0001, "premium": 0.0002}
        for i in range(n_hours)
    ]


@pytest.fixture
def ledger_path(tmp_path, monkeypatch):
    ledger_mod = importlib.import_module("orchestrator.ledger")
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    monkeypatch.setattr(cli, "LEDGER_PATH", db_path, raising=False)
    ledger_mod.init_ledger(path=db_path, seed_rules=True)
    return db_path


@pytest.fixture
def market_db_path(tmp_path):
    return tmp_path / "market_data.db"


@pytest.fixture
def prompt_path(tmp_path):
    p = tmp_path / "researcher_v2.md"
    p.write_text("# Researcher — Flint desk (v2)\n\nSome static content.\n")
    return p


@pytest.fixture(autouse=True)
def _patch_hl_api(monkeypatch):
    monkeypatch.setattr(hl_api, "candle_snapshot", _fake_candle_snapshot)
    monkeypatch.setattr(hl_api, "funding_history", _fake_funding_history)


@pytest.fixture(autouse=True)
def _patch_prompt_path(monkeypatch, prompt_path):
    gen_mod = importlib.import_module("scripts.gen_data_inventory")
    monkeypatch.setattr(gen_mod, "PROMPT_PATH", prompt_path)


def _run(argv):
    args = cli.build_parser().parse_args(argv)
    args.func(args)


def _conn(path):
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    return c


class TestMarketAdd:
    def test_registers_catalog_and_listings(self, ledger_path, market_db_path, capsys):
        _run(["market", "add", "DOGE-PERP", "--db", str(market_db_path)])

        md = _conn(market_db_path)
        assert md.execute("SELECT COUNT(*) FROM candles WHERE coin='DOGE'").fetchone()[0] == 5
        assert md.execute("SELECT COUNT(*) FROM funding WHERE coin='DOGE'").fetchone()[0] == 5
        md.close()

        led = _conn(ledger_path)
        catalog_rows = led.execute(
            "SELECT dataset_id, row_count FROM data_catalog ORDER BY dataset_id"
        ).fetchall()
        assert len(catalog_rows) == 2
        ids = {r["dataset_id"] for r in catalog_rows}
        assert "hl_candles_doge_1h" in ids
        assert "hl_funding_doge" in ids
        for r in catalog_rows:
            assert r["row_count"] == 5

        listing = led.execute(
            "SELECT market, venue, delisted_at FROM listings WHERE market='DOGE-PERP'"
        ).fetchone()
        assert listing is not None
        assert listing["venue"] == "hyperliquid"
        assert listing["delisted_at"] is None

        events = led.execute(
            "SELECT type FROM events_log WHERE target='DOGE-PERP'"
        ).fetchall()
        assert any(e["type"] == "market_added" for e in events)
        led.close()

        out = capsys.readouterr().out
        assert "OK" in out

    def test_idempotent_readd_no_duplicates(self, ledger_path, market_db_path):
        _run(["market", "add", "DOGE-PERP", "--db", str(market_db_path)])
        _run(["market", "add", "DOGE-PERP", "--db", str(market_db_path)])

        led = _conn(ledger_path)
        n_catalog = led.execute("SELECT COUNT(*) FROM data_catalog").fetchone()[0]
        n_listings = led.execute("SELECT COUNT(*) FROM listings WHERE market='DOGE-PERP'").fetchone()[0]
        led.close()
        assert n_catalog == 2
        assert n_listings == 1

        md = _conn(market_db_path)
        n_candles = md.execute("SELECT COUNT(*) FROM candles WHERE coin='DOGE'").fetchone()[0]
        md.close()
        assert n_candles == 5  # backfill upsert, not duplicated

    def test_regenerates_prompt_inventory_block(self, ledger_path, market_db_path, prompt_path):
        _run(["market", "add", "DOGE-PERP", "--db", str(market_db_path)])

        text = prompt_path.read_text()
        assert "BEGIN GENERATED" in text
        assert "DOGE-PERP" in text
        assert "Some static content." in text  # original content preserved

    def test_rejects_symbol_without_perp_suffix(self, ledger_path, market_db_path):
        with pytest.raises(SystemExit) as exc:
            _run(["market", "add", "DOGE", "--db", str(market_db_path)])
        assert exc.value.code != 0

    def test_zero_candle_rows_aborts_without_catalog_write(
            self, ledger_path, market_db_path, monkeypatch):
        monkeypatch.setattr(hl_api, "candle_snapshot",
                            lambda *a, **k: [])
        with pytest.raises(SystemExit) as exc:
            _run(["market", "add", "ZZZ-PERP", "--db", str(market_db_path)])
        assert exc.value.code != 0

        led = _conn(ledger_path)
        tables = {r[0] for r in led.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        if "data_catalog" in tables:
            n = led.execute("SELECT COUNT(*) FROM data_catalog").fetchone()[0]
            assert n == 0
        led.close()
