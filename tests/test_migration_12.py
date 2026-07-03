"""Migration 12 (Phase 3 execution tables) — RED-first tests per CLAUDE.md bug loop.

Covers PHASE3_EXIT.md exit box E1:
  (a) fresh ledger has orders + reconciliation_log with the design's column set
  (b) a v11 ledger migrates to v12 idempotently (run twice == no-op)
  (c) orders.cloid and reconciliation_log.recon_id are primary keys
  (d) orders.state / side / order_type and reconciliation_log.action are
      constrained to the design's enum values (CHECK, matching the
      capital_allocation.status precedent from migration 9)
  (e) paper_equity (migration 11) and capital_allocation (migration 9) NOT clobbered
  (f) canonical SCHEMA in ledger.py mirrors the new tables
  (g) RED proof: the Phase-3 tables are absent at schema_version 11

Design: KUBERA_V2_DESIGN.md §2b lines 1222-1267.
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
    """Fresh DB built via init_ledger (includes migration 12)."""
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    return db_path


@pytest.fixture
def v11_db(tmp_path, ledger_mod):
    """DB capped at schema_version=11 (pre-migration-12 state).

    init_ledger gives the full schema; we drop the migration-12 tables and
    cap schema_version at 11 to simulate an existing production DB that has
    migrations 1-11 but not 12.
    """
    db_path = tmp_path / "v11.db"
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    con = sqlite3.connect(db_path)
    try:
        for table in PHASE3_NEW_TABLES:
            con.execute(f"DROP TABLE IF EXISTS {table}")
        con.execute("DELETE FROM schema_version WHERE version >= 12")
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


PHASE3_NEW_TABLES = ["orders", "reconciliation_log"]


# Per-table required column sets, taken verbatim from KUBERA_V2_DESIGN.md §2b.
REQUIRED_COLS = {
    "orders": {
        "cloid", "strategy_id", "market", "side", "order_type", "size",
        "limit_px", "state", "exchange_oid", "filled_size", "avg_fill_px",
        "fees_paid", "created_at", "updated_at",
    },
    "reconciliation_log": {
        "recon_id", "ts", "market", "ledger_size", "exchange_size",
        "delta_usd", "action", "resolved_at",
    },
}


# ---------------------------------------------------------------------------
# (g) RED proof — the Phase-3 tables are absent before migration 12
# ---------------------------------------------------------------------------

def test_phase3_tables_absent_at_v11(v11_db):
    """A v11 DB has NONE of the Phase-3 tables (proves the test sees the gap)."""
    con = sqlite3.connect(v11_db)
    try:
        version = con.execute("SELECT max(version) FROM schema_version").fetchone()[0]
        assert version == 11, f"v11 fixture should cap at 11, got {version}"
        for table in PHASE3_NEW_TABLES:
            assert not _table_exists(con, table), (
                f"{table} should be absent at v11 (RED baseline)"
            )
    finally:
        con.close()


# ---------------------------------------------------------------------------
# (a) Fresh DB has every Phase-3 table with the design's columns
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("table", PHASE3_NEW_TABLES)
def test_fresh_db_has_phase3_table(fresh_db, table):
    con = sqlite3.connect(fresh_db)
    try:
        assert _table_exists(con, table), f"{table} missing from fresh DB"
    finally:
        con.close()


@pytest.mark.parametrize("table", sorted(REQUIRED_COLS))
def test_phase3_table_columns_match_design(fresh_db, table):
    con = sqlite3.connect(fresh_db)
    try:
        actual = _cols(con, table)
    finally:
        con.close()
    missing = REQUIRED_COLS[table] - actual
    assert not missing, (
        f"{table} missing columns: {sorted(missing)}\n"
        f"actual columns: {sorted(actual)}"
    )


# ---------------------------------------------------------------------------
# (c) Primary keys
# ---------------------------------------------------------------------------

def test_orders_cloid_is_pk(fresh_db):
    """orders.cloid is the primary key (duplicate cloid raises) — the
    idempotent client-order-id invariant §2b rule 1 depends on this."""
    con = sqlite3.connect(fresh_db)
    try:
        con.execute(
            "INSERT INTO orders (cloid, strategy_id, market, side, order_type, "
            "size, state, created_at, updated_at) "
            "VALUES ('c1', 's1', 'BTC-PERP', 'buy', 'limit', 1.0, 'intent', 't', 't')"
        )
        con.commit()
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO orders (cloid, strategy_id, market, side, order_type, "
                "size, state, created_at, updated_at) "
                "VALUES ('c1', 's2', 'ETH-PERP', 'sell', 'market', 2.0, 'intent', 't', 't')"
            )
            con.commit()
    finally:
        con.close()


def test_reconciliation_log_recon_id_is_pk(fresh_db):
    con = sqlite3.connect(fresh_db)
    try:
        con.execute(
            "INSERT INTO reconciliation_log (recon_id, ts) VALUES ('r1', 't')"
        )
        con.commit()
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO reconciliation_log (recon_id, ts) VALUES ('r1', 't2')"
            )
            con.commit()
    finally:
        con.close()


# ---------------------------------------------------------------------------
# (d) Enum CHECK constraints (matches capital_allocation.status precedent)
# ---------------------------------------------------------------------------

def _insert_order(con, **overrides):
    row = dict(
        cloid="c_check", strategy_id="s1", market="BTC-PERP", side="buy",
        order_type="limit", size=1.0, state="intent", created_at="t", updated_at="t",
    )
    row.update(overrides)
    cols = ", ".join(row)
    placeholders = ", ".join("?" for _ in row)
    con.execute(f"INSERT INTO orders ({cols}) VALUES ({placeholders})", list(row.values()))
    con.commit()


@pytest.mark.parametrize("state", [
    "intent", "sent", "acked", "partial", "filled", "cancelled", "unknown", "not_found",
])
def test_orders_state_accepts_all_design_values(fresh_db, state):
    con = sqlite3.connect(fresh_db)
    try:
        _insert_order(con, cloid=f"c_{state}", state=state)
    finally:
        con.close()


def test_orders_state_rejects_invalid_value(fresh_db):
    con = sqlite3.connect(fresh_db)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            _insert_order(con, state="bogus_state")
    finally:
        con.close()


def test_orders_side_rejects_invalid_value(fresh_db):
    con = sqlite3.connect(fresh_db)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            _insert_order(con, side="both")
    finally:
        con.close()


def test_orders_order_type_rejects_invalid_value(fresh_db):
    con = sqlite3.connect(fresh_db)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            _insert_order(con, order_type="stop_loss")
    finally:
        con.close()


def test_reconciliation_log_action_rejects_invalid_value(fresh_db):
    con = sqlite3.connect(fresh_db)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO reconciliation_log (recon_id, ts, action) "
                "VALUES ('r_bad', 't', 'bogus_action')"
            )
            con.commit()
    finally:
        con.close()


@pytest.mark.parametrize("action", ["none", "halted_strategy", "paged"])
def test_reconciliation_log_action_accepts_all_design_values(fresh_db, action):
    con = sqlite3.connect(fresh_db)
    try:
        con.execute(
            "INSERT INTO reconciliation_log (recon_id, ts, action) VALUES (?, 't', ?)",
            (f"r_{action}", action),
        )
        con.commit()
    finally:
        con.close()


def test_reconciliation_log_action_allows_null(fresh_db):
    """action is nullable per design (not NOT NULL) — CHECK must not reject NULL."""
    con = sqlite3.connect(fresh_db)
    try:
        con.execute("INSERT INTO reconciliation_log (recon_id, ts) VALUES ('r_null', 't')")
        con.commit()
    finally:
        con.close()


# ---------------------------------------------------------------------------
# (e) capital_allocation + paper_equity NOT clobbered
# ---------------------------------------------------------------------------

def test_capital_allocation_not_clobbered(fresh_db):
    con = sqlite3.connect(fresh_db)
    try:
        cols = _cols(con, "capital_allocation")
    finally:
        con.close()
    for c in ("allocated_usd", "min_capital_usd", "updated_at", "status"):
        assert c in cols, f"capital_allocation lost column {c} — migration 9 clobbered"


def test_paper_equity_not_clobbered(fresh_db):
    con = sqlite3.connect(fresh_db)
    try:
        cols = _cols(con, "paper_equity")
    finally:
        con.close()
    for c in ("strategy_id", "t", "equity", "pnl", "funding"):
        assert c in cols, f"paper_equity lost column {c} — migration 11 clobbered"


# ---------------------------------------------------------------------------
# (b) v11 -> v12 migration is idempotent
# ---------------------------------------------------------------------------

def test_v11_db_migrates_to_v12(v11_db, migrations_mod, ledger_mod):
    con = ledger_mod._connect(v11_db)
    try:
        applied = migrations_mod.run_migrations(con)
        version = con.execute("SELECT max(version) FROM schema_version").fetchone()[0]
    finally:
        con.close()
    assert 12 in applied, f"migration 12 not applied — applied={applied}"
    expected_max = max(m[0] for m in migrations_mod.MIGRATIONS)
    assert version == expected_max, (
        f"schema_version max is {version}, expected {expected_max}")


def test_v11_db_migrated_has_all_new_tables(v11_db, migrations_mod, ledger_mod):
    con = ledger_mod._connect(v11_db)
    try:
        migrations_mod.run_migrations(con)
    finally:
        con.close()
    con = sqlite3.connect(v11_db)
    try:
        for table in PHASE3_NEW_TABLES:
            assert _table_exists(con, table), f"{table} missing after v11->v12"
    finally:
        con.close()


def test_v12_migration_is_idempotent(v11_db, migrations_mod, ledger_mod):
    """Running migration 12 twice on a v11 DB is a clean no-op on the second run."""
    con = ledger_mod._connect(v11_db)
    try:
        first = migrations_mod.run_migrations(con)
        second = migrations_mod.run_migrations(con)
    finally:
        con.close()
    assert 12 in first, f"first run should have applied migration 12; got {first}"
    assert second == [], f"second run must be a no-op; got {second}"


def test_individual_migration_12_fn_is_idempotent(v11_db, migrations_mod, ledger_mod):
    """Calling the migration-12 function body directly twice must not raise
    or duplicate rows (house pattern from migration 10's equivalent test)."""
    con = ledger_mod._connect(v11_db)
    try:
        migrations_mod._m012_phase3_execution_tables(con)
        con.commit()
        migrations_mod._m012_phase3_execution_tables(con)
        con.commit()
        for table in PHASE3_NEW_TABLES:
            assert _table_exists(con, table)
    finally:
        con.close()


# ---------------------------------------------------------------------------
# schema_version + MIGRATIONS registration
# ---------------------------------------------------------------------------

def test_fresh_db_records_migration_12(fresh_db, migrations_mod):
    con = sqlite3.connect(fresh_db)
    try:
        versions = [r[0] for r in con.execute(
            "SELECT version FROM schema_version ORDER BY version"
        )]
    finally:
        con.close()
    expected = [m[0] for m in migrations_mod.MIGRATIONS]
    assert 12 in versions, f"schema_version missing migration 12; has {versions}"
    assert versions == expected, f"versions {versions} != registered {expected}"


def test_migration_12_is_registered_last(migrations_mod):
    """MIGRATIONS includes version 12 in append-only, version-ordered,
    gap-free form, appended after migration 11 (paper_equity.funding); later
    migrations are appended after it (no max-version literal here — board
    ruling on #15 — so this survives future migrations without churn)."""
    versions = [m[0] for m in migrations_mod.MIGRATIONS]
    assert 12 in versions, "migration 12 not registered in MIGRATIONS"
    assert versions == sorted(versions), "MIGRATIONS must stay version-ordered"
    assert versions == list(range(1, len(versions) + 1)), (
        "MIGRATIONS must stay contiguous 1..N (append only, never renumber)")


# ---------------------------------------------------------------------------
# canonical SCHEMA in ledger.py mirrors the new tables
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("table", PHASE3_NEW_TABLES)
def test_canonical_schema_mirrors_phase3_table(ledger_mod, table):
    """ledger.SCHEMA includes each Phase-3 table so fresh DBs get it without migration."""
    assert table in ledger_mod.SCHEMA, (
        f"ledger.SCHEMA missing {table} — fresh init would rely on migration only"
    )
