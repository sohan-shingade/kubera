"""Migration 14 (catalog adoption + reconciliation strategy_id) — RED-first
tests per CLAUDE.md bug loop. Board #22.

Two parts:
  (a) ADOPT data_catalog + listings into the numbered migration flow. They
      were previously created lazily by datax/catalog.py::ensure_schema
      (commit 521ce85) — invisible to the schema_version ledger and absent
      from fresh init_ledger() databases until `kub market add` happened to
      run. Migration 14 carries the EXACT schemas from datax/catalog.py
      (CREATE TABLE IF NOT EXISTS — existing DBs with lazily-created tables
      are unaffected, their rows survive).
  (b) ADD reconciliation_log.strategy_id (nullable TEXT, _table_columns
      guard). Migration 12's table has market but no strategy_id, so
      same-market positions across sub-accounts were indistinguishable in
      the audit log. execution/reconciler.py (#24) already keys episodes on
      (strategy_id, market) at runtime the moment this column exists — its
      INSERT is NOT touched here.
      Migration 14 also formalizes #24's episode-lifecycle columns
      (resolution, paged_delta_usd) by calling
      execution.reconciler.ensure_episode_schema — previously they only
      existed on DBs that had run a reconciliation pass.

No hardcoded max-version literals: tests assert the version by name and
membership, never that 14 is the current maximum (later migrations may land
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
    """Fresh DB built via init_ledger (includes migration 14)."""
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    return db_path


# Migration-12 shape of reconciliation_log — no strategy_id, no episode
# columns. Used to rebuild the pre-14 state.
_M012_RECONCILIATION_LOG = """
CREATE TABLE reconciliation_log (
    recon_id      TEXT PRIMARY KEY,
    ts            TEXT NOT NULL,
    market        TEXT,
    ledger_size   REAL,
    exchange_size REAL,
    delta_usd     REAL,
    action        TEXT CHECK(action IN ('none', 'halted_strategy', 'paged')),
    resolved_at   TEXT
)
"""


@pytest.fixture
def pre14_db(tmp_path, ledger_mod):
    """DB simulating an existing production ledger that has migrations 1-13
    only: no data_catalog / listings, and reconciliation_log in its
    migration-12 shape (no strategy_id / resolution / paged_delta_usd)."""
    db_path = tmp_path / "pre14.db"
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    con = sqlite3.connect(db_path)
    try:
        con.execute("DROP TABLE IF EXISTS data_catalog")
        con.execute("DROP TABLE IF EXISTS listings")
        con.execute("DROP TABLE IF EXISTS reconciliation_log")
        con.execute(_M012_RECONCILIATION_LOG)
        con.execute("DELETE FROM schema_version WHERE version >= 14")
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


# Exact column sets from datax/catalog.py::ensure_schema.
CATALOG_COLUMNS = {
    "dataset_id", "name", "description", "source", "asset_class",
    "frequency", "start_date", "end_date", "update_schedule",
    "duckdb_table", "schema", "row_count", "quality_score",
    "quality_notes", "pit_verified", "last_qa_at", "status",
}
LISTINGS_COLUMNS = {"market", "venue", "listed_at", "delisted_at"}


# ---------------------------------------------------------------------------
# (a) fresh ledger has data_catalog + listings, from the numbered flow
# ---------------------------------------------------------------------------

class TestFreshLedgerCatalog:
    def test_data_catalog_table_exists(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            assert _table_exists(con, "data_catalog")
        finally:
            con.close()

    def test_listings_table_exists(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            assert _table_exists(con, "listings")
        finally:
            con.close()

    def test_data_catalog_has_exact_catalog_columns(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            assert _cols(con, "data_catalog") == CATALOG_COLUMNS
        finally:
            con.close()

    def test_listings_has_exact_catalog_columns(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            assert _cols(con, "listings") == LISTINGS_COLUMNS
        finally:
            con.close()

    def test_dataset_id_is_primary_key(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            pk = [r[1] for r in con.execute("PRAGMA table_info(data_catalog)")
                  if r[5] >= 1]
            assert pk == ["dataset_id"]
        finally:
            con.close()

    def test_listings_composite_primary_key(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            pk = [r[1] for r in
                  sorted(con.execute("PRAGMA table_info(listings)"),
                         key=lambda r: r[5])
                  if r[5] >= 1]
            assert pk == ["market", "venue", "listed_at"]
        finally:
            con.close()

    def test_datax_catalog_helpers_work_on_migrated_table(self, fresh_db):
        """datax.catalog register_dataset/register_listing must work
        unchanged against the migration-created tables (identical schema,
        upsert-by-dataset_id and PK-conflict-ignore still behave)."""
        from datax import catalog
        con = sqlite3.connect(fresh_db)
        try:
            catalog.ensure_schema(con)  # lazy path must still no-op cleanly
            catalog.register_dataset(
                con, dataset_id="ds1", name="n", description="d",
                source="hl", asset_class="crypto_perps", frequency="1h",
                start_date="2024-01-01", end_date="2026-01-01",
                update_schedule="daily", duckdb_table="candles",
                schema="{}", row_count=10,
            )
            catalog.register_dataset(  # upsert, not duplicate
                con, dataset_id="ds1", name="n2", description="d",
                source="hl", asset_class="crypto_perps", frequency="1h",
                start_date="2024-01-01", end_date="2026-01-01",
                update_schedule="daily", duckdb_table="candles",
                schema="{}", row_count=11,
            )
            catalog.register_listing(
                con, market="SOL-PERP", venue="hyperliquid",
                listed_at="2023-01-01")
            catalog.register_listing(  # PK conflict → no-op
                con, market="SOL-PERP", venue="hyperliquid",
                listed_at="2023-01-01")
            con.commit()
            assert con.execute(
                "SELECT COUNT(*), MAX(name) FROM data_catalog"
            ).fetchone() == (1, "n2")
            assert con.execute(
                "SELECT COUNT(*) FROM listings").fetchone() == (1,)
        finally:
            con.close()


# ---------------------------------------------------------------------------
# (b) reconciliation_log.strategy_id + episode columns
# ---------------------------------------------------------------------------

class TestReconciliationStrategyId:
    def test_fresh_ledger_has_strategy_id(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            assert "strategy_id" in _cols(con, "reconciliation_log")
        finally:
            con.close()

    def test_fresh_ledger_has_episode_columns(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            cols = _cols(con, "reconciliation_log")
            assert "resolution" in cols
            assert "paged_delta_usd" in cols
        finally:
            con.close()

    def test_strategy_id_is_nullable(self, fresh_db):
        """Pre-14 rows have no strategy_id; the column must accept NULL."""
        con = sqlite3.connect(fresh_db)
        try:
            con.execute(
                "INSERT INTO reconciliation_log (recon_id, ts, market, action)"
                " VALUES ('r1', '2026-07-02T00:00:00+00:00', 'SOL-PERP', 'none')"
            )
            con.commit()
            row = con.execute(
                "SELECT strategy_id FROM reconciliation_log WHERE recon_id='r1'"
            ).fetchone()
            assert row == (None,)
        finally:
            con.close()


# ---------------------------------------------------------------------------
# Forward migration + idempotency
# ---------------------------------------------------------------------------

class TestForwardMigration:
    def test_pre14_db_gains_catalog_and_strategy_id(self, pre14_db, migrations_mod):
        con = sqlite3.connect(pre14_db)
        try:
            assert not _table_exists(con, "data_catalog")
            assert not _table_exists(con, "listings")
            assert "strategy_id" not in _cols(con, "reconciliation_log")
            migrations_mod.run_migrations(con)
            con.commit()
            assert _table_exists(con, "data_catalog")
            assert _table_exists(con, "listings")
            cols = _cols(con, "reconciliation_log")
            assert "strategy_id" in cols
            assert "resolution" in cols
            assert "paged_delta_usd" in cols
        finally:
            con.close()

    def test_existing_lazily_created_catalog_data_survives(self, pre14_db, migrations_mod):
        """DBs where datax.catalog.ensure_schema already created the tables
        (and wrote rows) must be unaffected — CREATE IF NOT EXISTS no-ops."""
        from datax import catalog
        con = sqlite3.connect(pre14_db)
        try:
            catalog.ensure_schema(con)
            catalog.register_dataset(
                con, dataset_id="pre_existing", name="n", description="d",
                source="hl", asset_class="crypto_perps", frequency="1h",
                start_date="2024-01-01", end_date="2026-01-01",
                update_schedule="daily", duckdb_table="candles",
                schema="{}", row_count=5,
            )
            catalog.register_listing(
                con, market="ETH-PERP", venue="hyperliquid",
                listed_at="2022-06-01")
            con.commit()
            migrations_mod.run_migrations(con)
            con.commit()
            assert con.execute(
                "SELECT dataset_id FROM data_catalog").fetchall() == [("pre_existing",)]
            assert con.execute(
                "SELECT market FROM listings").fetchall() == [("ETH-PERP",)]
        finally:
            con.close()

    def test_migration_is_idempotent(self, pre14_db, migrations_mod):
        con = sqlite3.connect(pre14_db)
        try:
            migrations_mod.run_migrations(con)
            con.commit()
            con.execute(
                "INSERT INTO reconciliation_log (recon_id, ts, market, "
                "action, strategy_id) VALUES ('r1', '2026-07-02T00:00:00+00:00', "
                "'SOL-PERP', 'none', 'strat_x')"
            )
            con.commit()
            migrations_mod.run_migrations(con)  # second run: no-op
            con.commit()
            assert con.execute(
                "SELECT COUNT(*) FROM reconciliation_log").fetchone() == (1,)
            assert "strategy_id" in _cols(con, "reconciliation_log")
        finally:
            con.close()

    def test_registered_in_migrations_list(self, migrations_mod):
        by_version = {v: (d, f) for v, d, f in migrations_mod.MIGRATIONS}
        assert 14 in by_version
        desc = by_version[14][0]
        assert "data_catalog" in desc
        assert "strategy_id" in desc


# ---------------------------------------------------------------------------
# Prior tables untouched + SCHEMA mirror
# ---------------------------------------------------------------------------

class TestNoClobber:
    def test_prior_phase_tables_survive(self, fresh_db):
        con = sqlite3.connect(fresh_db)
        try:
            for table in ("orders", "reconciliation_log", "data_requests",
                          "paper_equity"):
                assert _table_exists(con, table), table
        finally:
            con.close()

    def test_canonical_schema_mirrors_tables(self, ledger_mod):
        assert "data_catalog" in ledger_mod.SCHEMA
        assert "listings" in ledger_mod.SCHEMA
        assert "strategy_id" in ledger_mod.SCHEMA  # reconciliation_log mirror
