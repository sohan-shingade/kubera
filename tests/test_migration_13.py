"""Migration 13 (data_requests) — RED-first tests per CLAUDE.md bug loop.

Covers the schema half of PHASE3_EXIT.md exit box E14 (P3-DAG-1):
  (a) fresh ledger has data_requests with the design's column set
      (KUBERA_V2_DESIGN.md §1 lines 700-742)
  (b) a pre-13 ledger migrates forward idempotently (run twice == no-op)
  (c) data_requests.request_id is the primary key
  (d) data_requests.status is CHECK-constrained to the design enum
      ('pending','building','qa','available','failed'), matching the
      orders.state precedent from migration 12
  (e) prior-phase tables (orders, paper_equity) NOT clobbered
  (f) canonical SCHEMA in ledger.py mirrors the new table

No hardcoded max-version literals: tests assert the table/version by name and
relative position, never that 13 is the current maximum (later migrations may
land after this one).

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
    """Fresh DB built via init_ledger (includes migration 13)."""
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    return db_path


@pytest.fixture
def pre13_db(tmp_path, ledger_mod):
    """DB with data_requests dropped and schema_version capped below 13,
    simulating an existing production DB that has migrations 1-12 only."""
    db_path = tmp_path / "pre13.db"
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    con = sqlite3.connect(db_path)
    try:
        con.execute("DROP TABLE IF EXISTS data_requests")
        con.execute("DELETE FROM schema_version WHERE version >= 13")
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


DESIGN_COLUMNS = {
    "request_id", "requested_by", "status",
    "dataset_name", "description", "required_columns",
    "frequency", "market", "min_start_date", "ideal_start_date",
    "source_hint", "source_docs_url", "alternative_sources",
    "priority", "blocked_strategies",
    "script_path", "duckdb_table", "quality_score",
    "created_at", "fulfilled_at", "failure_reason",
}


# ---------------------------------------------------------------------------
# (a) fresh ledger has data_requests with the design column set
# ---------------------------------------------------------------------------

class TestFreshLedger:
    def test_data_requests_table_exists(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            assert _table_exists(con, "data_requests")
        finally:
            con.close()

    def test_data_requests_has_design_columns(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            assert DESIGN_COLUMNS <= _cols(con, "data_requests")
        finally:
            con.close()

    def test_request_id_is_primary_key(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            pk = [r[1] for r in con.execute("PRAGMA table_info(data_requests)")
                  if r[5] == 1]
            assert pk == ["request_id"]
        finally:
            con.close()


# ---------------------------------------------------------------------------
# (b) forward migration + idempotency
# ---------------------------------------------------------------------------

class TestForwardMigration:
    def test_pre13_db_gains_data_requests(self, pre13_db, migrations_mod):
        con = sqlite3.connect(pre13_db)
        try:
            assert not _table_exists(con, "data_requests")
            migrations_mod.run_migrations(con)
            con.commit()
            assert _table_exists(con, "data_requests")
        finally:
            con.close()

    def test_migration_is_idempotent(self, pre13_db, migrations_mod):
        con = sqlite3.connect(pre13_db)
        try:
            migrations_mod.run_migrations(con)
            con.commit()
            con.execute(
                "INSERT INTO data_requests (request_id, dataset_name, "
                "description, required_columns, frequency, market, "
                "min_start_date, status) VALUES ('req_x', 'ds', 'd', '[]', "
                "'1h', 'SOL-PERP', '2024-01-01', 'pending')"
            )
            con.commit()
            migrations_mod.run_migrations(con)  # second run: no-op
            con.commit()
            rows = con.execute("SELECT COUNT(*) FROM data_requests").fetchone()
            assert rows[0] == 1  # data survived, not recreated
        finally:
            con.close()

    def test_registered_in_migrations_list(self, migrations_mod):
        by_version = {v: (d, f) for v, d, f in migrations_mod.MIGRATIONS}
        assert 13 in by_version
        desc = by_version[13][0]
        assert "data_requests" in desc


# ---------------------------------------------------------------------------
# (d) status CHECK constraint
# ---------------------------------------------------------------------------

class TestStatusEnum:
    @pytest.mark.parametrize("status", [
        "pending", "building", "qa", "available", "failed",
    ])
    def test_valid_statuses_accepted(self, fresh_db, status):
        con = sqlite3.connect(fresh_db)
        try:
            con.execute(
                "INSERT INTO data_requests (request_id, dataset_name, "
                "description, required_columns, frequency, market, "
                "min_start_date, status) VALUES (?, 'ds', 'd', '[]', '1h', "
                "'SOL-PERP', '2024-01-01', ?)",
                (f"req_{status}", status),
            )
            con.commit()
        finally:
            con.close()

    def test_invalid_status_rejected(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            with pytest.raises(sqlite3.IntegrityError):
                con.execute(
                    "INSERT INTO data_requests (request_id, dataset_name, "
                    "description, required_columns, frequency, market, "
                    "min_start_date, status) VALUES ('req_bad', 'ds', 'd', "
                    "'[]', '1h', 'SOL-PERP', '2024-01-01', 'in_progress')"
                )
        finally:
            con.close()


# ---------------------------------------------------------------------------
# (e) prior tables untouched, (f) SCHEMA mirror
# ---------------------------------------------------------------------------

class TestNoClobber:
    def test_prior_phase_tables_survive(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            for table in ("orders", "reconciliation_log", "paper_equity"):
                assert _table_exists(con, table), table
        finally:
            con.close()

    def test_canonical_schema_mirrors_table(self, ledger_mod):
        assert "data_requests" in ledger_mod.SCHEMA
