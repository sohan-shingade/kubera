"""P0.7 — trace/span hierarchy (KUBERA_V2_DESIGN.md §8 OBSERVABILITY).

Tests-first (CLAUDE.md bug loop). Invariants this restores:

  - start_trace/start_span persist rows with a parent-child chain recorded.
  - end_span records status, cost_usd, tokens_in/out, ended_at.
  - the span() context-manager records status='error' on an exception AND
    RE-RAISES it (design rule §8: spans never swallow).
  - migration 7 creates the spans table + index on trace_id.

All tests run on temp DBs. The production firm/ledger.db is never touched.
"""
from __future__ import annotations

import importlib
import sqlite3

import pytest


@pytest.fixture
def ledger_mod():
    return importlib.import_module("orchestrator.ledger")


@pytest.fixture
def spans_mod():
    return importlib.import_module("orchestrator.spans")


@pytest.fixture
def migrations_mod():
    return importlib.import_module("orchestrator.migrations")


@pytest.fixture
def fresh_db(tmp_path, monkeypatch, ledger_mod):
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    return db_path


# ---------------------------------------------------------------------------
# Migration 7: spans table
# ---------------------------------------------------------------------------

def test_migration_7_is_registered(migrations_mod):
    versions = [m[0] for m in migrations_mod.MIGRATIONS]
    assert 7 in versions, "migration 7 (spans table) not registered"
    assert versions == sorted(versions), "MIGRATIONS must stay version-ordered"


def test_fresh_db_has_spans_table(fresh_db):
    con = sqlite3.connect(fresh_db)
    got = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='spans'"
    ).fetchone()
    con.close()
    assert got, "init_ledger did not create spans table"


def test_spans_table_columns(fresh_db):
    con = sqlite3.connect(fresh_db)
    cols = {r[1] for r in con.execute("PRAGMA table_info(spans)")}
    con.close()
    expected = {
        "span_id", "trace_id", "parent_span_id", "operation", "started_at",
        "ended_at", "status", "cost_usd", "tokens_in", "tokens_out",
        "session_id", "metadata_json",
    }
    assert expected <= cols, f"spans missing columns; has {cols}"


def test_spans_trace_id_index_exists(fresh_db):
    con = sqlite3.connect(fresh_db)
    idx = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='index' AND tbl_name='spans' "
        "AND sql LIKE '%trace_id%'"
    ).fetchone()
    con.close()
    assert idx, "expected an index on spans(trace_id)"


# ---------------------------------------------------------------------------
# start_trace / start_span / end_span
# ---------------------------------------------------------------------------

def test_start_trace_returns_id_and_persists_root_span(fresh_db, spans_mod):
    trace_id = spans_mod.start_trace("research_cycle", metadata={"mode": "mock"})
    assert isinstance(trace_id, str) and trace_id
    con = sqlite3.connect(fresh_db)
    rows = con.execute(
        "SELECT trace_id, parent_span_id, operation FROM spans WHERE trace_id=?",
        (trace_id,),
    ).fetchall()
    con.close()
    assert len(rows) == 1, "start_trace should open a single root span"
    assert rows[0][0] == trace_id
    assert rows[0][1] is None, "root span has no parent"


def test_parent_child_chain_recorded(fresh_db, spans_mod):
    trace_id = spans_mod.start_trace("research_cycle")
    parent = spans_mod.start_span(trace_id, "researcher")
    child = spans_mod.start_span(trace_id, "tool_call", parent_span_id=parent)

    con = sqlite3.connect(fresh_db)
    con.row_factory = sqlite3.Row
    prow = con.execute("SELECT * FROM spans WHERE span_id=?", (parent,)).fetchone()
    crow = con.execute("SELECT * FROM spans WHERE span_id=?", (child,)).fetchone()
    con.close()
    assert prow["trace_id"] == trace_id
    assert crow["parent_span_id"] == parent, "child must point at its parent"
    assert crow["trace_id"] == trace_id, "child shares the trace"


def test_end_span_records_cost_tokens_and_status(fresh_db, spans_mod):
    trace_id = spans_mod.start_trace("research_cycle")
    span_id = spans_mod.start_span(trace_id, "researcher")
    spans_mod.end_span(span_id, status="ok", cost_usd=1.23,
                       tokens_in=1000, tokens_out=500)

    con = sqlite3.connect(fresh_db)
    con.row_factory = sqlite3.Row
    row = con.execute("SELECT * FROM spans WHERE span_id=?", (span_id,)).fetchone()
    con.close()
    assert row["status"] == "ok"
    assert row["cost_usd"] == pytest.approx(1.23)
    assert row["tokens_in"] == 1000
    assert row["tokens_out"] == 500
    assert row["ended_at"], "end_span must stamp ended_at"


def test_span_contextmanager_ok_path(fresh_db, spans_mod):
    trace_id = spans_mod.start_trace("research_cycle")
    with spans_mod.span(trace_id, "qsd") as sid:
        assert isinstance(sid, str)
    con = sqlite3.connect(fresh_db)
    status = con.execute(
        "SELECT status FROM spans WHERE span_id=?", (sid,)
    ).fetchone()[0]
    con.close()
    assert status == "ok", "clean exit should record status='ok'"


def test_span_contextmanager_records_error_and_reraises(fresh_db, spans_mod):
    """Design rule §8: spans NEVER swallow. An exception inside the context
    must be recorded as status='error' AND propagate to the caller."""
    trace_id = spans_mod.start_trace("research_cycle")
    captured_sid = {}

    class Boom(RuntimeError):
        pass

    with pytest.raises(Boom):
        with spans_mod.span(trace_id, "tech") as sid:
            captured_sid["sid"] = sid
            raise Boom("explode")

    con = sqlite3.connect(fresh_db)
    con.row_factory = sqlite3.Row
    row = con.execute(
        "SELECT * FROM spans WHERE span_id=?", (captured_sid["sid"],)
    ).fetchone()
    con.close()
    assert row["status"] == "error", "exception must record status='error'"
    assert row["ended_at"], "errored span must still be closed (ended_at set)"
