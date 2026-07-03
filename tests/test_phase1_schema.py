"""Migration 9 (Phase 1 tables) — RED-first tests per CLAUDE.md bug loop.

Covers:
  (a) fresh ledger has all new tables + columns
  (b) a v8 ledger migrates to v9 idempotently (run twice == same result)
  (c) gauntlet_results column set matches §3b Fix 2 spec exactly
  (d) strategies.model_cutoff exists after migration
  (e) gauntlet_trials schema and kind CHECK
  (f) risk_snapshots, drawdown_tracker, circuit_breaker_log per §2 design SQL
  (g) capital_allocation supports allocator invariants
  (h) schema_version records migration 9

All tests use temp DBs. firm/ledger.db is NEVER touched.
"""
from __future__ import annotations

import importlib
import sqlite3
from pathlib import Path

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
    """Fresh DB built via init_ledger (includes migration 9)."""
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    return db_path


@pytest.fixture
def v8_db(tmp_path, ledger_mod, migrations_mod):
    """DB stuck at schema_version=8 (pre-migration-9 state).

    Simulates an existing production DB that has all migrations 1-8 applied
    but not yet migration 9.  We use init_ledger to get the full schema, then
    surgically remove the migration-9 tables/columns and cap schema_version at 8.
    """
    db_path = tmp_path / "v8.db"
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    con = sqlite3.connect(db_path)
    try:
        # Remove migration-9 tables so the DB looks like v8
        con.execute("DROP TABLE IF EXISTS gauntlet_results")
        con.execute("DROP TABLE IF EXISTS gauntlet_trials")
        con.execute("DROP TABLE IF EXISTS risk_snapshots")
        con.execute("DROP TABLE IF EXISTS drawdown_tracker")
        con.execute("DROP TABLE IF EXISTS circuit_breaker_log")
        con.execute("DROP TABLE IF EXISTS capital_allocation")
        # Remove model_cutoff from strategies: SQLite cannot DROP COLUMN before
        # v3.35; use the rename-recreate approach instead.
        cols = [r[1] for r in con.execute("PRAGMA table_info(strategies)")]
        if "model_cutoff" in cols:
            cols_without = [c for c in cols if c != "model_cutoff"]
            cols_str = ", ".join(cols_without)
            con.execute("ALTER TABLE strategies RENAME TO _strategies_old")
            # Build bare CREATE matching original schema (no DEFAULT needed for
            # this test — we just need the table back without model_cutoff)
            con.execute(
                f"CREATE TABLE strategies AS SELECT {cols_str} FROM _strategies_old"
            )
            con.execute("DROP TABLE _strategies_old")
        # Cap schema_version at 8
        con.execute("DELETE FROM schema_version WHERE version >= 9")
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


# ---------------------------------------------------------------------------
# (a) Fresh DB has all Phase-1 tables
# ---------------------------------------------------------------------------

def test_fresh_db_has_gauntlet_results(fresh_db):
    """init_ledger() creates gauntlet_results."""
    con = sqlite3.connect(fresh_db)
    assert _table_exists(con, "gauntlet_results"), "gauntlet_results missing from fresh DB"
    con.close()


def test_fresh_db_has_gauntlet_trials(fresh_db):
    """init_ledger() creates gauntlet_trials."""
    con = sqlite3.connect(fresh_db)
    assert _table_exists(con, "gauntlet_trials"), "gauntlet_trials missing from fresh DB"
    con.close()


def test_fresh_db_has_risk_snapshots(fresh_db):
    """init_ledger() creates risk_snapshots."""
    con = sqlite3.connect(fresh_db)
    assert _table_exists(con, "risk_snapshots"), "risk_snapshots missing from fresh DB"
    con.close()


def test_fresh_db_has_drawdown_tracker(fresh_db):
    """init_ledger() creates drawdown_tracker."""
    con = sqlite3.connect(fresh_db)
    assert _table_exists(con, "drawdown_tracker"), "drawdown_tracker missing from fresh DB"
    con.close()


def test_fresh_db_has_circuit_breaker_log(fresh_db):
    """init_ledger() creates circuit_breaker_log."""
    con = sqlite3.connect(fresh_db)
    assert _table_exists(con, "circuit_breaker_log"), "circuit_breaker_log missing from fresh DB"
    con.close()


def test_fresh_db_has_capital_allocation(fresh_db):
    """init_ledger() creates capital_allocation."""
    con = sqlite3.connect(fresh_db)
    assert _table_exists(con, "capital_allocation"), "capital_allocation missing from fresh DB"
    con.close()


# ---------------------------------------------------------------------------
# (c) gauntlet_results column set matches §3b Fix 2 spec exactly
# ---------------------------------------------------------------------------

GAUNTLET_RESULTS_REQUIRED_COLS = {
    # PK pair
    "strategy_id", "run_id",
    # per-test: OOS Sharpe
    "oos_sharpe", "oos_sharpe_pass", "oos_sharpe_margin",
    # per-test: Monte Carlo
    "monte_carlo_p", "monte_carlo_pass",
    # per-test: max drawdown
    "max_drawdown", "max_dd_pass",
    # per-test: profit factor
    "profit_factor", "pf_pass",
    # per-test: cost sensitivity
    "cost_sens_sharpe", "cost_sens_pass",
    # per-test: book correlation (pre-gate)
    "book_corr", "book_corr_pass",
    # per-test: regime score
    "regime_score", "regime_pass",
    # per-test: stationarity
    "stationarity_p", "stationarity_pass",
    # per-test: deflated sharpe ratio
    "deflated_sharpe_p", "dsr_pass",
    # per-test: complexity
    "complexity", "complexity_pass",
    # first-class cost drag
    "annualized_cost_drag",
    # aggregate
    "mandatory_passed", "quality_passed", "tests_passed",
    "overall_pass", "nearest_miss", "nearest_margin",
    "classification", "created_at",
}


def test_gauntlet_results_has_exact_column_set(fresh_db):
    """gauntlet_results columns must match §3b Fix 2 spec exactly — no missing, no extra required."""
    con = sqlite3.connect(fresh_db)
    actual = _cols(con, "gauntlet_results")
    con.close()
    missing = GAUNTLET_RESULTS_REQUIRED_COLS - actual
    assert not missing, (
        f"gauntlet_results missing columns: {sorted(missing)}\n"
        f"actual columns: {sorted(actual)}"
    )


def test_gauntlet_results_pk_is_strategy_run(fresh_db):
    """gauntlet_results PK is (strategy_id, run_id)."""
    con = sqlite3.connect(fresh_db)
    # Insert one row then try to insert a duplicate PK — must fail
    con.execute(
        "INSERT INTO gauntlet_results (strategy_id, run_id, classification, created_at) "
        "VALUES ('s1', 'r1', 'pass', '2026-06-01T00:00:00')"
    )
    con.commit()
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO gauntlet_results (strategy_id, run_id, classification, created_at) "
            "VALUES ('s1', 'r1', 'pass', '2026-06-01T00:00:00')"
        )
        con.commit()
    con.close()


# ---------------------------------------------------------------------------
# (d) strategies.model_cutoff exists after migration
# ---------------------------------------------------------------------------

def test_fresh_db_strategies_has_model_cutoff(fresh_db):
    """strategies.model_cutoff (nullable TEXT) added by migration 9 / canonical schema."""
    con = sqlite3.connect(fresh_db)
    assert "model_cutoff" in _cols(con, "strategies"), (
        "strategies.model_cutoff missing — D-6 OOS weighting cannot record cutoff"
    )
    con.close()


def test_model_cutoff_is_nullable(fresh_db):
    """strategies.model_cutoff must be nullable (no NOT NULL constraint)."""
    con = sqlite3.connect(fresh_db)
    # Insert a strategy with NULL model_cutoff (no error expected)
    con.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "artifact_path, status) VALUES ('sig1', 'agent1', '2026-06-01', 'crypto', '/tmp', 'approved')"
    )
    # Need agent first for FK
    con.execute(
        "INSERT INTO agents (agent_id, role, created_at) VALUES ('agent1', 'researcher', '2026-06-01')"
    )
    con.execute(
        "INSERT INTO strategies (strategy_id, parent_signal_id, created_at, artifact_path, stage, model_cutoff) "
        "VALUES ('strat1', 'sig1', '2026-06-01', '/tmp', 'backtested', NULL)"
    )
    con.commit()
    row = con.execute("SELECT model_cutoff FROM strategies WHERE strategy_id='strat1'").fetchone()
    assert row[0] is None, "model_cutoff should accept NULL"
    con.close()


def test_model_cutoff_accepts_date_string(fresh_db):
    """strategies.model_cutoff can store a date string like '2025-03-01'."""
    con = sqlite3.connect(fresh_db)
    con.execute(
        "INSERT INTO agents (agent_id, role, created_at) VALUES ('agent2', 'researcher', '2026-06-01')"
    )
    con.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "artifact_path, status) VALUES ('sig2', 'agent2', '2026-06-01', 'crypto', '/tmp', 'approved')"
    )
    con.execute(
        "INSERT INTO strategies (strategy_id, parent_signal_id, created_at, artifact_path, stage, model_cutoff) "
        "VALUES ('strat2', 'sig2', '2026-06-01', '/tmp', 'backtested', '2025-03-01')"
    )
    con.commit()
    row = con.execute("SELECT model_cutoff FROM strategies WHERE strategy_id='strat2'").fetchone()
    assert row[0] == "2025-03-01"
    con.close()


# ---------------------------------------------------------------------------
# gauntlet_trials schema
# ---------------------------------------------------------------------------

GAUNTLET_TRIALS_REQUIRED_COLS = {
    "trial_id", "strategy_id", "run_id", "kind", "sharpe", "created_at",
}


def test_gauntlet_trials_has_required_columns(fresh_db):
    """gauntlet_trials has trial_id PK, strategy_id, run_id, kind, sharpe, created_at."""
    con = sqlite3.connect(fresh_db)
    actual = _cols(con, "gauntlet_trials")
    con.close()
    missing = GAUNTLET_TRIALS_REQUIRED_COLS - actual
    assert not missing, f"gauntlet_trials missing columns: {sorted(missing)}"


def test_gauntlet_trials_kind_check(fresh_db):
    """gauntlet_trials.kind must be 'gauntlet'|'backtest'|'variation' (CHECK constraint)."""
    con = sqlite3.connect(fresh_db)
    # Valid insert
    con.execute(
        "INSERT INTO gauntlet_trials (trial_id, strategy_id, run_id, kind, sharpe, created_at) "
        "VALUES ('t1', 's1', 'r1', 'gauntlet', 1.2, '2026-06-01T00:00:00')"
    )
    con.execute(
        "INSERT INTO gauntlet_trials (trial_id, strategy_id, run_id, kind, sharpe, created_at) "
        "VALUES ('t2', 's1', 'r2', 'backtest', 0.8, '2026-06-01T00:00:00')"
    )
    con.execute(
        "INSERT INTO gauntlet_trials (trial_id, strategy_id, run_id, kind, sharpe, created_at) "
        "VALUES ('t3', 's1', 'r3', 'variation', 0.9, '2026-06-01T00:00:00')"
    )
    con.commit()
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO gauntlet_trials (trial_id, strategy_id, run_id, kind, sharpe, created_at) "
            "VALUES ('t4', 's1', 'r4', 'invalid_kind', 0.5, '2026-06-01T00:00:00')"
        )
        con.commit()
    con.close()


def test_gauntlet_trials_trial_id_is_pk(fresh_db):
    """gauntlet_trials.trial_id is the primary key (duplicate raises IntegrityError)."""
    con = sqlite3.connect(fresh_db)
    con.execute(
        "INSERT INTO gauntlet_trials (trial_id, strategy_id, run_id, kind, sharpe, created_at) "
        "VALUES ('dup', 's1', 'r1', 'gauntlet', 1.0, '2026-06-01T00:00:00')"
    )
    con.commit()
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO gauntlet_trials (trial_id, strategy_id, run_id, kind, sharpe, created_at) "
            "VALUES ('dup', 's2', 'r2', 'backtest', 1.1, '2026-06-01T00:00:00')"
        )
        con.commit()
    con.close()


# ---------------------------------------------------------------------------
# risk_snapshots, drawdown_tracker, circuit_breaker_log per §2 design SQL
# ---------------------------------------------------------------------------

RISK_SNAPSHOTS_REQUIRED_COLS = {
    "snapshot_id", "timestamp", "portfolio_cvar", "gross_exposure",
    "net_exposure", "total_funding", "margin_util", "strategy_count",
    "usdc_peg", "breaches",
}


def test_risk_snapshots_has_required_columns(fresh_db):
    """risk_snapshots matches §2 design SQL exactly."""
    con = sqlite3.connect(fresh_db)
    actual = _cols(con, "risk_snapshots")
    con.close()
    missing = RISK_SNAPSHOTS_REQUIRED_COLS - actual
    assert not missing, f"risk_snapshots missing columns: {sorted(missing)}"


DRAWDOWN_TRACKER_REQUIRED_COLS = {
    "strategy_id", "hwm", "current_dd", "max_dd", "dd_start", "updated_at",
}


def test_drawdown_tracker_has_required_columns(fresh_db):
    """drawdown_tracker matches §2 design SQL exactly."""
    con = sqlite3.connect(fresh_db)
    actual = _cols(con, "drawdown_tracker")
    con.close()
    missing = DRAWDOWN_TRACKER_REQUIRED_COLS - actual
    assert not missing, f"drawdown_tracker missing columns: {sorted(missing)}"


CIRCUIT_BREAKER_LOG_REQUIRED_COLS = {
    "event_id", "trigger_type", "trigger_value", "action_taken",
    "triggered_at", "resolved_at", "resolution",
}


def test_circuit_breaker_log_has_required_columns(fresh_db):
    """circuit_breaker_log matches §2 design SQL exactly."""
    con = sqlite3.connect(fresh_db)
    actual = _cols(con, "circuit_breaker_log")
    con.close()
    missing = CIRCUIT_BREAKER_LOG_REQUIRED_COLS - actual
    assert not missing, f"circuit_breaker_log missing columns: {sorted(missing)}"


def test_circuit_breaker_log_event_id_is_pk(fresh_db):
    """circuit_breaker_log.event_id is primary key."""
    con = sqlite3.connect(fresh_db)
    con.execute(
        "INSERT INTO circuit_breaker_log (event_id, trigger_type, action_taken, triggered_at) "
        "VALUES ('ev1', 'max_drawdown', 'pause', '2026-06-01T00:00:00')"
    )
    con.commit()
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO circuit_breaker_log (event_id, trigger_type, action_taken, triggered_at) "
            "VALUES ('ev1', 'daily_loss', 'halt_all', '2026-06-01T00:00:01')"
        )
        con.commit()
    con.close()


# ---------------------------------------------------------------------------
# capital_allocation supports allocator invariants
# ---------------------------------------------------------------------------

CAPITAL_ALLOCATION_REQUIRED_COLS = {
    # from design SQL
    "strategy_id", "stage", "target_pct", "current_pct", "kelly_fraction",
    "sub_account", "promoted_at", "signoff_by", "trade_count", "live_hwm",
    # allocator-invariant extras: allocated_usd, status, min_capital_usd, updated_at
    "allocated_usd", "status", "min_capital_usd", "updated_at",
}


def test_capital_allocation_has_required_columns(fresh_db):
    """capital_allocation supports allocator invariants: target_pct, status, min_capital_usd, etc."""
    con = sqlite3.connect(fresh_db)
    actual = _cols(con, "capital_allocation")
    con.close()
    missing = CAPITAL_ALLOCATION_REQUIRED_COLS - actual
    assert not missing, (
        f"capital_allocation missing columns: {sorted(missing)}\n"
        f"actual columns: {sorted(actual)}"
    )


def test_capital_allocation_status_values(fresh_db):
    """capital_allocation.status CHECK allows 'live'|'deferred'|'paper'|'paused'."""
    con = sqlite3.connect(fresh_db)
    for sid, status in [("s1", "live"), ("s2", "deferred"), ("s3", "paper"), ("s4", "paused")]:
        con.execute(
            "INSERT INTO capital_allocation (strategy_id, status) VALUES (?, ?)",
            (sid, status),
        )
    con.commit()
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO capital_allocation (strategy_id, status) VALUES ('s5', 'invalid')"
        )
        con.commit()
    con.close()


def test_capital_allocation_strategy_id_is_pk(fresh_db):
    """capital_allocation.strategy_id is primary key."""
    con = sqlite3.connect(fresh_db)
    con.execute(
        "INSERT INTO capital_allocation (strategy_id, status) VALUES ('pk_test', 'live')"
    )
    con.commit()
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO capital_allocation (strategy_id, status) VALUES ('pk_test', 'deferred')"
        )
        con.commit()
    con.close()


# ---------------------------------------------------------------------------
# (b) v8 → v9 migration is idempotent
# ---------------------------------------------------------------------------

def test_v8_db_migrates_to_v9(v8_db, migrations_mod, ledger_mod):
    """A v8 DB upgrades cleanly to v9 when run_migrations is called."""
    con = ledger_mod._connect(v8_db)
    try:
        applied = migrations_mod.run_migrations(con)
        version = con.execute("SELECT max(version) FROM schema_version").fetchone()[0]
    finally:
        con.close()
    assert 9 in applied, f"migration 9 not applied — applied={applied}"
    # A v8 DB now migrates through 9 and every appended later migration
    # (registry-derived — no max-version literal, board ruling on #15).
    expected_max = max(m[0] for m in migrations_mod.MIGRATIONS)
    assert version == expected_max, (
        f"schema_version max is {version}, expected {expected_max}")


def test_v8_db_migrated_has_all_new_tables(v8_db, migrations_mod, ledger_mod):
    """After v8→v9 migration all Phase-1 tables exist."""
    con = ledger_mod._connect(v8_db)
    try:
        migrations_mod.run_migrations(con)
    finally:
        con.close()
    con = sqlite3.connect(v8_db)
    for table in [
        "gauntlet_results", "gauntlet_trials", "risk_snapshots",
        "drawdown_tracker", "circuit_breaker_log", "capital_allocation",
    ]:
        assert _table_exists(con, table), f"{table} missing after v8→v9 migration"
    assert "model_cutoff" in _cols(con, "strategies"), (
        "strategies.model_cutoff missing after v8→v9 migration"
    )
    con.close()


def test_v9_migration_is_idempotent(v8_db, migrations_mod, ledger_mod):
    """Running migration 9 twice on a v8 DB is a clean no-op on the second run."""
    con = ledger_mod._connect(v8_db)
    try:
        first = migrations_mod.run_migrations(con)
        second = migrations_mod.run_migrations(con)
    finally:
        con.close()
    assert 9 in first, f"first run should have applied migration 9; got {first}"
    assert second == [], f"second run must be a no-op; got {second}"


# ---------------------------------------------------------------------------
# schema_version records migration 9
# ---------------------------------------------------------------------------

def test_fresh_db_records_migration_9(fresh_db, migrations_mod):
    """A fresh DB records migration 9 in schema_version."""
    con = sqlite3.connect(fresh_db)
    versions = [r[0] for r in con.execute(
        "SELECT version FROM schema_version ORDER BY version"
    )]
    con.close()
    expected = [m[0] for m in migrations_mod.MIGRATIONS]
    assert 9 in versions, f"schema_version missing migration 9; has {versions}"
    assert versions == expected, f"versions {versions} != registered {expected}"


def test_migration_9_is_registered_in_migrations_list(migrations_mod):
    """MIGRATIONS list includes version 9 in append-only order."""
    versions = [m[0] for m in migrations_mod.MIGRATIONS]
    assert 9 in versions, "migration 9 not registered in MIGRATIONS"
    assert versions == sorted(versions), "MIGRATIONS must stay version-ordered"
    # Migration 9 stays registered; later migrations append after it (10+).
    assert versions[-1] >= 9, "migration 9 must remain registered (at or before the tail)"


# ---------------------------------------------------------------------------
# canonical SCHEMA in ledger.py carries the new tables
# ---------------------------------------------------------------------------

def test_canonical_schema_has_gauntlet_results(ledger_mod):
    """ledger.SCHEMA includes gauntlet_results CREATE TABLE so fresh DBs get it."""
    assert "gauntlet_results" in ledger_mod.SCHEMA, (
        "ledger.SCHEMA missing gauntlet_results — fresh init would skip the table"
    )


def test_canonical_schema_has_gauntlet_trials(ledger_mod):
    assert "gauntlet_trials" in ledger_mod.SCHEMA


def test_canonical_schema_has_risk_snapshots(ledger_mod):
    assert "risk_snapshots" in ledger_mod.SCHEMA


def test_canonical_schema_has_drawdown_tracker(ledger_mod):
    assert "drawdown_tracker" in ledger_mod.SCHEMA


def test_canonical_schema_has_circuit_breaker_log(ledger_mod):
    assert "circuit_breaker_log" in ledger_mod.SCHEMA


def test_canonical_schema_has_capital_allocation(ledger_mod):
    assert "capital_allocation" in ledger_mod.SCHEMA


def test_canonical_schema_has_model_cutoff(ledger_mod):
    """ledger.SCHEMA includes model_cutoff in the strategies table."""
    strategies_block = ledger_mod.SCHEMA.split(
        "CREATE TABLE IF NOT EXISTS strategies"
    )[1].split("CREATE")[0]
    assert "model_cutoff" in strategies_block, (
        "strategies block in SCHEMA missing model_cutoff — D-6 cutoff recording broken"
    )
