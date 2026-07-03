"""Migration 10 (Phase 2 tables) — RED-first tests per CLAUDE.md bug loop.

Covers exit box E11:
  (a) fresh ledger has every new Phase-2 table with the design's column set
  (b) a v9 ledger migrates to v10 idempotently (run twice == no-op)
  (c) launch_config + research_allocation seeds present (INSERT OR IGNORE)
  (d) capital_allocation (migration 9) and paper_fills (migration 1) NOT clobbered
  (e) system_metrics created (config-light: metric/value/recorded_at/context)
  (f) canonical SCHEMA in ledger.py mirrors the new tables
  (g) RED proof: the Phase-2 tables are absent at schema_version 9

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
    """Fresh DB built via init_ledger (includes migration 10)."""
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    return db_path


@pytest.fixture
def v9_db(tmp_path, ledger_mod):
    """DB capped at schema_version=9 (pre-migration-10 state).

    init_ledger gives the full schema; we drop the migration-10 tables and
    cap schema_version at 9 to simulate an existing production DB that has
    migrations 1-9 but not 10.
    """
    db_path = tmp_path / "v9.db"
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    con = sqlite3.connect(db_path)
    try:
        for table in PHASE2_NEW_TABLES + ["system_metrics"]:
            con.execute(f"DROP TABLE IF EXISTS {table}")
        con.execute("DELETE FROM schema_version WHERE version >= 10")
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


# Tables migration 10 must create (excludes capital_allocation/paper_fills which
# already exist, and system_metrics which is config-light and asserted separately).
PHASE2_NEW_TABLES = [
    "research_allocation",
    "experience_store",
    "forbidden_directions",
    "factor_registry",
    "factor_correlations",
    "lessons",
    "strategy_outcomes",
    "strategy_health",
    "yield_metrics",
    "gauntlet_calibration",
    "launch_config",
    "paper_positions",
    "paper_equity",
]


# Per-table required column sets, taken verbatim from KUBERA_V2_DESIGN.md.
REQUIRED_COLS = {
    "research_allocation": {
        "mode", "weight", "yield_30d", "attempts_30d", "updated_at",
    },
    "experience_store": {
        "entry_id", "entry_type", "category", "hypothesis", "factor_code",
        "test_results", "failure_reason", "lesson", "source_factor_id",
        "variation_count", "created_at", "asset", "data_sources",
    },
    "forbidden_directions": {
        "direction_id", "description", "reason", "failure_count",
        "last_attempt", "status",
    },
    "factor_registry": {
        "factor_id", "name", "category", "code_path", "ic_insample",
        "ic_oos", "ic_rolling_30d", "sharpe_oos", "max_drawdown",
        "complexity", "status", "created_at", "retired_at", "retire_reason",
    },
    "factor_correlations": {
        "factor_a", "factor_b", "correlation", "computed_at",
    },
    "lessons": {
        "lesson_id", "created_at", "lesson_type", "title", "observation",
        "hypothesis", "prescription", "conditions", "source_type",
        "source_ids", "evidence_count", "importance", "confidence",
        "half_life_days", "failure_margin", "causal_verified",
        "last_validated", "superseded_by",
    },
    "strategy_outcomes": {
        "outcome_id", "strategy_id", "outcome_stage", "hypothesis",
        "strategy_family", "metrics", "failure_reasons", "market_regime",
        "lessons_extracted", "created_at",
    },
    "strategy_health": {
        "strategy_id", "timestamp", "rolling_sharpe_30d", "rolling_sharpe_90d",
        "drawdown_from_hwm", "slippage_vs_model", "funding_pnl_30d",
    },
    "yield_metrics": {
        "week", "mode", "submitted", "garbage", "weak", "near_miss",
        "passed", "pass_rate", "near_miss_rate", "avg_sharpe",
        "avg_tests_passed",
    },
    "gauntlet_calibration": {
        "metric", "threshold", "pass_rate_30d", "avg_margin_30d",
        "last_adjusted", "adjustment_reason",
    },
    "launch_config": {"config_key", "value"},
}


# ---------------------------------------------------------------------------
# (g) RED proof — the Phase-2 tables are absent before migration 10
# ---------------------------------------------------------------------------

def test_phase2_tables_absent_at_v9(v9_db):
    """A v9 DB has NONE of the Phase-2 tables (proves the test sees the gap)."""
    con = sqlite3.connect(v9_db)
    try:
        version = con.execute("SELECT max(version) FROM schema_version").fetchone()[0]
        assert version == 9, f"v9 fixture should cap at 9, got {version}"
        for table in PHASE2_NEW_TABLES:
            assert not _table_exists(con, table), (
                f"{table} should be absent at v9 (RED baseline)"
            )
    finally:
        con.close()


# ---------------------------------------------------------------------------
# (a) Fresh DB has every Phase-2 table with the design's columns
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("table", PHASE2_NEW_TABLES)
def test_fresh_db_has_phase2_table(fresh_db, table):
    con = sqlite3.connect(fresh_db)
    try:
        assert _table_exists(con, table), f"{table} missing from fresh DB"
    finally:
        con.close()


@pytest.mark.parametrize("table", sorted(REQUIRED_COLS))
def test_phase2_table_columns_match_design(fresh_db, table):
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


def test_research_allocation_mode_is_pk(fresh_db):
    """research_allocation.mode is the primary key (duplicate raises)."""
    con = sqlite3.connect(fresh_db)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            # 'new_hypothesis' already seeded; re-insert with a hard INSERT
            con.execute(
                "INSERT INTO research_allocation (mode, weight) VALUES ('new_hypothesis', 0.9)"
            )
            con.commit()
    finally:
        con.close()


def test_launch_config_config_key_is_pk(fresh_db):
    """launch_config.config_key is the primary key (duplicate raises)."""
    con = sqlite3.connect(fresh_db)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO launch_config (config_key, value) VALUES ('launch_mode', 'x')"
            )
            con.commit()
    finally:
        con.close()


def test_lessons_half_life_days_not_null(fresh_db):
    """lessons.half_life_days is NOT NULL (no DEFAULT 90 — set from lesson_type)."""
    con = sqlite3.connect(fresh_db)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO lessons (lesson_id, lesson_type, title) "
                "VALUES ('l1', 'structural_pattern', 't')"
            )
            con.commit()
    finally:
        con.close()


# ---------------------------------------------------------------------------
# (c) Seeds present
# ---------------------------------------------------------------------------

def test_launch_config_seeds(fresh_db):
    """launch_config seeded: launch_mode=paper_only, prompt versions."""
    con = sqlite3.connect(fresh_db)
    try:
        rows = dict(con.execute("SELECT config_key, value FROM launch_config"))
    finally:
        con.close()
    assert rows.get("launch_mode") == "paper_only"
    assert rows.get("researcher_prompt_version") == "v2"
    assert rows.get("code_reviewer_prompt_version") == "v1"


def test_research_allocation_seeds(fresh_db):
    """research_allocation seeded new 0.5 / variation 0.35 / combination 0.15."""
    con = sqlite3.connect(fresh_db)
    try:
        rows = dict(con.execute("SELECT mode, weight FROM research_allocation"))
    finally:
        con.close()
    assert rows.get("new_hypothesis") == 0.5
    assert rows.get("variation") == 0.35
    assert rows.get("combination") == 0.15
    assert abs(sum(rows.values()) - 1.0) < 1e-9, "seed weights must sum to 1.0"


# ---------------------------------------------------------------------------
# (e) system_metrics config-light
# ---------------------------------------------------------------------------

def test_system_metrics_created(fresh_db):
    """system_metrics created config-light: metric/value/recorded_at/context."""
    con = sqlite3.connect(fresh_db)
    try:
        assert _table_exists(con, "system_metrics")
        cols = _cols(con, "system_metrics")
    finally:
        con.close()
    assert {"metric", "value", "recorded_at", "context"} <= cols, (
        f"system_metrics columns: {sorted(cols)}"
    )


# ---------------------------------------------------------------------------
# (d) capital_allocation + paper_fills NOT clobbered
# ---------------------------------------------------------------------------

def test_capital_allocation_not_clobbered(fresh_db):
    """capital_allocation keeps its full migration-9 column set."""
    con = sqlite3.connect(fresh_db)
    try:
        cols = _cols(con, "capital_allocation")
    finally:
        con.close()
    # allocated_usd/min_capital_usd/updated_at/status are the migration-9 extras
    for c in ("allocated_usd", "min_capital_usd", "updated_at", "status"):
        assert c in cols, f"capital_allocation lost column {c} — migration 9 clobbered"


def test_paper_fills_not_clobbered(fresh_db):
    """paper_fills keeps its migration-1 columns (fill_id PK, is_mock)."""
    con = sqlite3.connect(fresh_db)
    try:
        cols = _cols(con, "paper_fills")
    finally:
        con.close()
    for c in ("fill_id", "strategy_id", "instrument", "side", "size",
              "fill_price", "filled_at", "pnl_contribution_usd", "is_mock"):
        assert c in cols, f"paper_fills lost column {c} — migration 1 clobbered"


# ---------------------------------------------------------------------------
# (b) v9 → v10 migration is idempotent
# ---------------------------------------------------------------------------

def test_v9_db_migrates_to_v10(v9_db, migrations_mod, ledger_mod):
    """A v9 DB upgrades cleanly to v10."""
    con = ledger_mod._connect(v9_db)
    try:
        applied = migrations_mod.run_migrations(con)
        version = con.execute("SELECT max(version) FROM schema_version").fetchone()[0]
    finally:
        con.close()
    assert 10 in applied, f"migration 10 not applied — applied={applied}"
    expected_max = max(m[0] for m in migrations_mod.MIGRATIONS)
    assert version == expected_max, (
        f"schema_version max is {version}, expected {expected_max}")


def test_v9_db_migrated_has_all_new_tables(v9_db, migrations_mod, ledger_mod):
    """After v9→v10 migration all Phase-2 tables exist."""
    con = ledger_mod._connect(v9_db)
    try:
        migrations_mod.run_migrations(con)
    finally:
        con.close()
    con = sqlite3.connect(v9_db)
    try:
        for table in PHASE2_NEW_TABLES + ["system_metrics"]:
            assert _table_exists(con, table), f"{table} missing after v9→v10"
    finally:
        con.close()


def test_v10_migration_is_idempotent(v9_db, migrations_mod, ledger_mod):
    """Running migration 10 twice on a v9 DB is a clean no-op on the second run."""
    con = ledger_mod._connect(v9_db)
    try:
        first = migrations_mod.run_migrations(con)
        second = migrations_mod.run_migrations(con)
    finally:
        con.close()
    assert 10 in first, f"first run should have applied migration 10; got {first}"
    assert second == [], f"second run must be a no-op; got {second}"


def test_v10_idempotent_does_not_duplicate_seeds(v9_db, migrations_mod, ledger_mod):
    """Re-running migration 10 must not duplicate the INSERT OR IGNORE seeds."""
    con = ledger_mod._connect(v9_db)
    try:
        migrations_mod.run_migrations(con)
        # force a second application of the body (simulates re-run on same data)
        migrations_mod._m010_phase2_tables(con)
        con.commit()
        lc = con.execute("SELECT count(*) FROM launch_config").fetchone()[0]
        ra = con.execute("SELECT count(*) FROM research_allocation").fetchone()[0]
    finally:
        con.close()
    assert lc == 3, f"launch_config seeds duplicated: {lc} rows"
    assert ra == 3, f"research_allocation seeds duplicated: {ra} rows"


# ---------------------------------------------------------------------------
# schema_version + MIGRATIONS registration
# ---------------------------------------------------------------------------

def test_fresh_db_records_migration_10(fresh_db, migrations_mod):
    con = sqlite3.connect(fresh_db)
    try:
        versions = [r[0] for r in con.execute(
            "SELECT version FROM schema_version ORDER BY version"
        )]
    finally:
        con.close()
    expected = [m[0] for m in migrations_mod.MIGRATIONS]
    assert 10 in versions, f"schema_version missing migration 10; has {versions}"
    assert versions == expected, f"versions {versions} != registered {expected}"


def test_migration_10_is_registered_last(migrations_mod):
    """MIGRATIONS includes version 10 in append-only, version-ordered,
    gap-free form; later migrations are appended after it (no max-version
    literal here — board ruling on #15 — so this survives future
    migrations without churn)."""
    versions = [m[0] for m in migrations_mod.MIGRATIONS]
    assert 10 in versions, "migration 10 not registered in MIGRATIONS"
    assert versions == sorted(versions), "MIGRATIONS must stay version-ordered"
    assert versions == list(range(1, len(versions) + 1)), (
        "MIGRATIONS must stay contiguous 1..N (append only, never renumber)")


# ---------------------------------------------------------------------------
# canonical SCHEMA in ledger.py mirrors the new tables
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("table", PHASE2_NEW_TABLES + ["system_metrics"])
def test_canonical_schema_mirrors_phase2_table(ledger_mod, table):
    """ledger.SCHEMA includes each Phase-2 table so fresh DBs get it without migration."""
    assert table in ledger_mod.SCHEMA, (
        f"ledger.SCHEMA missing {table} — fresh init would rely on migration only"
    )
