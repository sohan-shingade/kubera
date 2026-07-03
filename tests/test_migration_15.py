"""Migration 15 (applied_fills — durable per-fill ledger) — RED-first tests
per CLAUDE.md bug loop. Board #28.

execution/risk_wiring.py::_apply_fill_to_orders applied fills ADDITIVELY;
execution/ws_listener.py's _seen_fill_tids replay-dedup is in-memory only
(lost on restart); execution/resolver.py's startup resolver writes
orders.filled_size ABSOLUTELY from a REST query. A restart mid-partial-fill
let the resolver's absolute write collide with a WS snapshot replay of an
already-applied tid, double-counting the fill. applied_fills(cloid, tid) is
the durable, cross-restart dedup key: orders.filled_size/avg_fill_px/
fees_paid are now DERIVED from this table (SUM / notional-weighted average)
so replaying a tid is a true no-op.

No hardcoded max-version literals: tests assert the version by name and
membership, never that 15 is the current maximum (later migrations may land
after this one).

All tests use temp DBs. firm/ledger.db is NEVER touched.
"""
from __future__ import annotations

import importlib
import sqlite3

import pytest


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def ledger_mod():
    return importlib.import_module("orchestrator.ledger")


@pytest.fixture
def migrations_mod():
    return importlib.import_module("orchestrator.migrations")


@pytest.fixture
def fresh_db(tmp_path, monkeypatch, ledger_mod):
    """Fresh DB built via init_ledger (includes migration 15)."""
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    return db_path


@pytest.fixture
def pre15_db(tmp_path, ledger_mod):
    """DB simulating an existing production ledger that has migrations 1-14
    only: no applied_fills table."""
    db_path = tmp_path / "pre15.db"
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    con = sqlite3.connect(db_path)
    try:
        con.execute("DROP TABLE IF EXISTS applied_fills")
        con.execute("DELETE FROM schema_version WHERE version >= 15")
        con.commit()
    finally:
        con.close()
    return db_path


def _cols(con: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in con.execute(f"PRAGMA table_info({table})")}


def _table_exists(con: sqlite3.Connection, name: str) -> bool:
    return bool(con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone())


APPLIED_FILLS_COLUMNS = {"cloid", "tid", "size", "px", "fee", "ts"}


# ---------------------------------------------------------------------------
# Fresh ledger has applied_fills, from the numbered flow
# ---------------------------------------------------------------------------

class TestFreshLedgerAppliedFills:
    def test_applied_fills_table_exists(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            assert _table_exists(con, "applied_fills")
        finally:
            con.close()

    def test_applied_fills_has_exact_columns(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            assert _cols(con, "applied_fills") == APPLIED_FILLS_COLUMNS
        finally:
            con.close()

    def test_primary_key_is_cloid_tid(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            pk = [r[1] for r in
                  sorted(con.execute("PRAGMA table_info(applied_fills)"),
                         key=lambda r: r[5])
                  if r[5] >= 1]
            assert pk == ["cloid", "tid"]
        finally:
            con.close()

    def test_duplicate_cloid_tid_is_ignored_not_error(self, fresh_db):
        """INSERT OR IGNORE semantics — the dedup key this migration exists
        for."""
        con = sqlite3.connect(fresh_db)
        try:
            con.execute(
                "INSERT INTO applied_fills (cloid, tid, size, px, fee, ts) "
                "VALUES ('c1', 't1', 1.0, 100.0, 0.1, '2026-07-02T00:00:00+00:00')"
            )
            con.execute(
                "INSERT OR IGNORE INTO applied_fills (cloid, tid, size, px, fee, ts) "
                "VALUES ('c1', 't1', 999.0, 999.0, 999.0, '2026-07-02T00:00:01+00:00')"
            )
            con.commit()
            rows = con.execute(
                "SELECT size FROM applied_fills WHERE cloid='c1' AND tid='t1'"
            ).fetchall()
            assert rows == [(1.0,)]
        finally:
            con.close()

    def test_null_tid_rows_are_distinct(self, fresh_db):
        """Fills with no tid (fill payloads that omit it) must each insert —
        SQLite treats NULL != NULL for uniqueness, so no accidental
        collision/dedup across tid-less fills."""
        con = sqlite3.connect(fresh_db)
        try:
            con.execute(
                "INSERT INTO applied_fills (cloid, tid, size, px, fee, ts) "
                "VALUES ('c1', NULL, 1.0, 100.0, 0.0, '2026-07-02T00:00:00+00:00')"
            )
            con.execute(
                "INSERT INTO applied_fills (cloid, tid, size, px, fee, ts) "
                "VALUES ('c1', NULL, 1.0, 101.0, 0.0, '2026-07-02T00:00:01+00:00')"
            )
            con.commit()
            assert con.execute(
                "SELECT COUNT(*) FROM applied_fills WHERE cloid='c1'"
            ).fetchone() == (2,)
        finally:
            con.close()


# ---------------------------------------------------------------------------
# Forward migration + idempotency
# ---------------------------------------------------------------------------

class TestForwardMigration:
    def test_pre15_db_gains_applied_fills(self, pre15_db, migrations_mod):
        con = sqlite3.connect(pre15_db)
        try:
            assert not _table_exists(con, "applied_fills")
            migrations_mod.run_migrations(con)
            con.commit()
            assert _table_exists(con, "applied_fills")
        finally:
            con.close()

    def test_migration_is_idempotent(self, pre15_db, migrations_mod):
        con = sqlite3.connect(pre15_db)
        try:
            migrations_mod.run_migrations(con)
            con.commit()
            con.execute(
                "INSERT INTO applied_fills (cloid, tid, size, px, fee, ts) "
                "VALUES ('c1', 't1', 1.0, 100.0, 0.0, '2026-07-02T00:00:00+00:00')"
            )
            con.commit()
            migrations_mod.run_migrations(con)  # second run: no-op
            con.commit()
            assert con.execute(
                "SELECT COUNT(*) FROM applied_fills"
            ).fetchone() == (1,)
        finally:
            con.close()

    def test_registered_in_migrations_list(self, migrations_mod):
        by_version = {v: (d, f) for v, d, f in migrations_mod.MIGRATIONS}
        assert 15 in by_version
        desc = by_version[15][0]
        assert "applied_fills" in desc


# ---------------------------------------------------------------------------
# Prior tables untouched + SCHEMA mirror
# ---------------------------------------------------------------------------

class TestNoClobber:
    def test_prior_phase_tables_survive(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            for table in ("orders", "reconciliation_log", "data_requests",
                          "data_catalog", "listings", "paper_equity"):
                assert _table_exists(con, table), table
        finally:
            con.close()

    def test_canonical_schema_mirrors_applied_fills(self, ledger_mod):
        assert "applied_fills" in ledger_mod.SCHEMA
