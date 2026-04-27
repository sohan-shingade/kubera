"""Bug-loop regression: init_ledger() must produce a schema the dashboard can read.

Incident: on 2026-04-24, smoke_test.py wiped the ledger, init_ledger() ran
the canonical SCHEMA_SQL which did NOT include `events_log` or
`strategies.live_capital_usd`. The dashboard's /log and /kiosk routes 500'd
because they queried tables/columns that only got created by ad-hoc
migrations in scripts/recover_from_flint.py.

Invariant being restored: after `init_ledger(path)`, the dashboard's
required tables/columns exist canonically. No migration script needed.
"""
from __future__ import annotations

import importlib
import sqlite3

import pytest


@pytest.fixture
def fresh_ledger(tmp_path, monkeypatch):
    db_path = tmp_path / "ledger.db"
    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    return db_path


def _table_exists(con, name: str) -> bool:
    return bool(
        con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (name,),
        ).fetchone()
    )


def _column_exists(con, table: str, column: str) -> bool:
    cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
    return column in cols


def test_canonical_schema_has_events_log(fresh_ledger):
    """The dashboard's /log route reads from events_log."""
    con = sqlite3.connect(fresh_ledger)
    assert _table_exists(con, "events_log"), \
        "init_ledger() did not create events_log — /log route will 500"


def test_canonical_schema_strategies_has_live_capital_usd(fresh_ledger):
    """The dashboard's /kiosk route reads strategies.live_capital_usd."""
    con = sqlite3.connect(fresh_ledger)
    assert _column_exists(con, "strategies", "live_capital_usd"), \
        "init_ledger() did not create strategies.live_capital_usd — /kiosk route will 500"


def test_canonical_schema_signals_has_payload(fresh_ledger):
    """Drawers need signals.payload to render hypothesis text."""
    con = sqlite3.connect(fresh_ledger)
    assert _column_exists(con, "signals", "payload"), \
        "init_ledger() did not create signals.payload — drawers will lose hypothesis text"


def test_canonical_schema_signals_has_direct_code(fresh_ledger):
    """Drawers need signals.direct_code to render strategy source."""
    con = sqlite3.connect(fresh_ledger)
    assert _column_exists(con, "signals", "direct_code"), \
        "init_ledger() did not create signals.direct_code — drawers will lose strategy source"
