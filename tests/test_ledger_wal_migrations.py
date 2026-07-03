"""P0.3 + P0.4 — WAL connection factory + numbered migration runner.

Tests-first (CLAUDE.md bug loop). Two feature groups:

(a) WAL connection factory: every connection opened by the ledger must set
    journal_mode=WAL, busy_timeout=5000, foreign_keys=ON, sqlite3.Row factory.
    A concurrent writer holding a write txn must not cause a reader to raise
    'database is locked' within the busy_timeout window. WAL is a DB-file
    property that persists across reconnects; busy_timeout is per-connection.

(b) Numbered migration runner + schema_version: a fresh empty DB gets all
    migrations 001-005 applied and recorded; a copy of the current prod schema
    (columns already present, schema_version empty) is baselined to version 5
    with no destructive ALTERs. Migrations stay idempotent.

All tests run on temp DBs. The production firm/ledger.db is never touched.
"""
from __future__ import annotations

import importlib
import sqlite3
import threading
import time
from pathlib import Path

import pytest


@pytest.fixture
def ledger_mod():
    # `from .ledger import ledger` in orchestrator/__init__.py shadows the
    # submodule attribute; reach into the real module via importlib.
    return importlib.import_module("orchestrator.ledger")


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
# (a) WAL connection factory
# ---------------------------------------------------------------------------

def test_journal_mode_is_wal_after_init(fresh_db):
    """After init_ledger, the DB file reports journal_mode='wal'."""
    con = sqlite3.connect(fresh_db)
    mode = con.execute("PRAGMA journal_mode").fetchone()[0]
    con.close()
    assert mode.lower() == "wal", f"expected wal, got {mode!r}"


def test_connect_factory_sets_pragmas_and_row_factory(fresh_db, ledger_mod):
    """The factory sets WAL, busy_timeout=5000, foreign_keys=ON, Row factory."""
    con = ledger_mod._connect(fresh_db)
    try:
        assert con.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert con.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert con.row_factory is sqlite3.Row
    finally:
        con.close()


def test_busy_timeout_set_per_connection_on_reconnect(fresh_db, ledger_mod):
    """WAL persists in the file (a DB-file property); busy_timeout is a
    per-connection property re-applied by the factory on every new conn.

    Note: this platform's sqlite default busy_timeout is already 5000, so we
    prove per-connection application by setting a *different* value on a plain
    connection and confirming the factory still lands on 5000 on a new conn.
    """
    # WAL persists across reconnects regardless of the connecting code.
    plain = sqlite3.connect(fresh_db)
    assert plain.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    # busy_timeout is per-connection: override it here; it does not stick to
    # the file.
    plain.execute("PRAGMA busy_timeout=123")
    assert plain.execute("PRAGMA busy_timeout").fetchone()[0] == 123
    plain.close()
    # A fresh factory connection applies its own 5000 — the 123 did not persist.
    con2 = ledger_mod._connect(fresh_db)
    assert con2.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    con2.close()


def test_concurrent_writer_does_not_lock_out_reader(fresh_db, ledger_mod):
    """A writer thread holding an open write txn must not make a reader raise
    'database is locked' within the busy_timeout window (WAL allows concurrent
    reads during a write; busy_timeout absorbs the brief checkpoint contention).
    """
    writer_holding = threading.Event()
    release_writer = threading.Event()
    errors = []

    def writer():
        w = ledger_mod._connect(fresh_db)
        try:
            w.execute("BEGIN IMMEDIATE")
            w.execute(
                "INSERT INTO agents (agent_id, role, created_at) VALUES (?,?,?)",
                ("a_writer", "researcher", "2026-06-11T00:00:00Z"),
            )
            writer_holding.set()
            release_writer.wait(timeout=10)
            w.commit()
        except Exception as e:  # pragma: no cover - surfaced via errors list
            errors.append(("writer", repr(e)))
        finally:
            w.close()

    t = threading.Thread(target=writer)
    t.start()
    assert writer_holding.wait(timeout=5), "writer never acquired its txn"

    # Reader opens a separate connection while the writer holds its write txn.
    r = ledger_mod._connect(fresh_db)
    try:
        rows = r.execute("SELECT count(*) FROM agents").fetchall()
        assert rows is not None
    except sqlite3.OperationalError as e:  # pragma: no cover
        errors.append(("reader", repr(e)))
    finally:
        r.close()
        release_writer.set()
        t.join(timeout=10)

    assert not errors, f"concurrent read/write produced errors: {errors}"


def test_symlinked_db_sidecars_land_next_to_real_file(tmp_path, ledger_mod):
    """Opening the DB through a symlink must place -wal/-shm sidecars next to
    the REAL file (mirrors kubera-dashboard/firm/ledger.db -> kubera/firm/
    ledger.db), and both connections must see consistent data.

    Documents actual SQLite behavior for symlink sidecar placement.
    """
    real_dir = tmp_path / "real"
    real_dir.mkdir()
    real_db = real_dir / "ledger.db"
    ledger_mod.init_ledger(path=real_db, seed_rules=False)

    link_dir = tmp_path / "link"
    link_dir.mkdir()
    link_db = link_dir / "ledger.db"
    link_db.symlink_to(real_db)

    # Write through the symlink and keep the connection OPEN: WAL sidecars
    # exist only while a connection is open; SQLite checkpoints and removes
    # them on the last clean close. We must inspect mid-flight.
    via_link = ledger_mod._connect(link_db)
    via_link.execute(
        "INSERT INTO agents (agent_id, role, created_at) VALUES (?,?,?)",
        ("a_sym", "researcher", "2026-06-11T00:00:00Z"),
    )
    via_link.commit()

    # DOCUMENTED ACTUAL BEHAVIOR (sqlite on this platform): opening via a
    # symlink resolves to the real file, so -wal/-shm sidecars land next to
    # the REAL file, never in the symlink's directory.
    real_wal = real_dir / "ledger.db-wal"
    real_shm = real_dir / "ledger.db-shm"
    link_wal = link_dir / "ledger.db-wal"
    link_shm = link_dir / "ledger.db-shm"
    assert real_wal.exists(), "expected -wal sidecar next to the real db file"
    assert real_shm.exists(), "expected -shm sidecar next to the real db file"
    assert not link_wal.exists(), "no -wal should appear in the symlink directory"
    assert not link_shm.exists(), "no -shm should appear in the symlink directory"

    # Read through the real path: must see the row (same underlying file).
    via_real = ledger_mod._connect(real_db)
    n = via_real.execute(
        "SELECT count(*) FROM agents WHERE agent_id='a_sym'"
    ).fetchone()[0]
    via_link.close()
    via_real.close()
    assert n == 1, "write via symlink not visible via real path — not same file"


# ---------------------------------------------------------------------------
# (b) Migration runner + schema_version
# ---------------------------------------------------------------------------

def test_schema_version_table_exists_after_init(fresh_db):
    con = sqlite3.connect(fresh_db)
    got = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_version'"
    ).fetchone()
    con.close()
    assert got, "init_ledger did not create schema_version"


def test_fresh_db_records_all_migrations(fresh_db, migrations_mod):
    """A fresh DB has every migration recorded with applied_at + description."""
    con = sqlite3.connect(fresh_db)
    rows = con.execute(
        "SELECT version, applied_at, description FROM schema_version ORDER BY version"
    ).fetchall()
    con.close()
    versions = [r[0] for r in rows]
    expected = [m[0] for m in migrations_mod.MIGRATIONS]
    assert versions == expected, f"recorded {versions}, expected {expected}"
    # Contiguous 1..N, registry-derived (no max-version literal, so this
    # survives future migrations without churn — board ruling on #15).
    assert versions == list(range(1, len(versions) + 1)), (
        f"expected contiguous migrations 1..N, got {versions}")
    for v, applied_at, desc in rows:
        assert applied_at, f"version {v} missing applied_at"
        assert desc, f"version {v} missing description"


def test_fresh_db_has_all_migrated_columns(fresh_db):
    """End-state schema after migrations includes every ported column."""
    con = sqlite3.connect(fresh_db)

    def cols(table):
        return {r[1] for r in con.execute(f"PRAGMA table_info({table})")}

    def table(name):
        return bool(con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone())

    strat = cols("strategies")
    assert {"venue_paper_id", "venue_live_id", "last_paper_poll_ts",
            "strategy_name"} <= strat
    assert "is_mock" in cols("paper_fills")
    assert {"strategy_py_path", "prelim_backtest_path"} <= cols("signals")
    assert "agent_id" in cols("sessions")
    assert table("killed_sessions")
    con.close()


def test_runner_is_idempotent_second_run_noops(fresh_db, migrations_mod, ledger_mod):
    """Re-running the runner on an already-migrated DB applies nothing new."""
    con = ledger_mod._connect(fresh_db)
    try:
        before = con.execute("SELECT max(version) FROM schema_version").fetchone()[0]
        applied = migrations_mod.run_migrations(con)
        after = con.execute("SELECT max(version) FROM schema_version").fetchone()[0]
    finally:
        con.close()
    assert applied == [], f"expected no-op, runner re-applied {applied}"
    expected_max = max(m[0] for m in migrations_mod.MIGRATIONS)
    assert before == after == expected_max


def test_prod_like_db_with_columns_but_no_schema_version_is_baselined(
    tmp_path, migrations_mod, ledger_mod
):
    """CRITICAL backward-compat: a DB that already has all migration columns
    (old idempotent ALTERs ran) but an empty schema_version must be cleanly
    baselined to version 5 with NO destructive re-ALTER and NO error.

    This simulates the current production firm/ledger.db.
    """
    db = tmp_path / "prod_like.db"
    # Build a DB with the canonical schema + all migration columns, but do NOT
    # create schema_version (mirrors prod, which predates the runner).
    con = sqlite3.connect(db)
    con.executescript(ledger_mod.SCHEMA)
    # SCHEMA already contains the ported columns canonically; additionally the
    # migrations' columns (strategy_py_path, agent_id, is_mock, killed_sessions)
    # may or may not be present. Apply the standalone idempotent migrations to
    # reach the prod end-state, then drop schema_version to mimic pre-runner.
    con.commit()
    con.close()
    from orchestrator.flint_bridge import apply_flint_migrations
    apply_flint_migrations(db)
    ledger_mod.apply_phase_a1_migration(db)
    ledger_mod.apply_strategy_name_migration(db)
    ledger_mod.apply_session_agent_id_migration(db)
    ledger_mod.apply_killed_sessions_migration(db)

    # Mimic a pre-runner production DB: schema_version did not exist before
    # P0.4, so drop the canonically-created table to reproduce that state.
    con = sqlite3.connect(db)
    con.execute("DROP TABLE IF EXISTS schema_version")
    con.commit()
    assert not con.execute(
        "SELECT 1 FROM sqlite_master WHERE name='schema_version'"
    ).fetchone(), "precondition: prod-like db has no schema_version yet"
    # capture column fingerprints to prove the runner does not mutate columns
    strat_before = {r[1] for r in con.execute("PRAGMA table_info(strategies)")}
    sig_before = {r[1] for r in con.execute("PRAGMA table_info(signals)")}
    con.close()

    # Run the runner via the factory connection.
    con = ledger_mod._connect(db)
    try:
        applied = migrations_mod.run_migrations(con)
        rows = con.execute(
            "SELECT version, description FROM schema_version ORDER BY version"
        ).fetchall()
        strat_after = {r[1] for r in con.execute("PRAGMA table_info(strategies)")}
        sig_after = {r[1] for r in con.execute("PRAGMA table_info(signals)")}
    finally:
        con.close()

    versions = [r[0] for r in rows]
    expected = [m[0] for m in migrations_mod.MIGRATIONS]
    assert versions == expected, (
        f"prod-like db must baseline to every registered migration, got {versions}"
    )
    # No column should have been dropped/changed by the baseline run.
    assert strat_after == strat_before, "runner mutated strategies columns"
    assert sig_after == sig_before, "runner mutated signals columns"
    # Re-running is a no-op.
    con = ledger_mod._connect(db)
    try:
        again = migrations_mod.run_migrations(con)
    finally:
        con.close()
    assert again == [], "second run on baselined db should no-op"


def test_init_ledger_resolves_ledger_path_at_call_time(tmp_path, monkeypatch, ledger_mod):
    """init_ledger() with no path arg must resolve the CURRENT module-level
    LEDGER_PATH, not the value captured when the function was defined.

    Regression: the `path: Path = LEDGER_PATH` default bound the prod path at
    def-time, so monkeypatching orchestrator.ledger.LEDGER_PATH did not
    redirect init_ledger() — letting a test that reassigned LEDGER_PATH write
    to the real production ledger. The ledger() context manager already guards
    against this exact trap; init_ledger() must too.
    """
    redirected = tmp_path / "redirected" / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", redirected)
    ledger_mod.init_ledger(seed_rules=False)  # no path arg
    assert redirected.exists(), (
        "init_ledger() ignored the monkeypatched LEDGER_PATH — it wrote "
        "somewhere else (the def-time prod path)."
    )


def test_individual_migration_fns_are_idempotent(tmp_path, migrations_mod, ledger_mod):
    """Each migration fn(conn) must be safe to run twice on the same conn."""
    db = tmp_path / "m.db"
    con = ledger_mod._connect(db)
    try:
        con.executescript(ledger_mod.SCHEMA)
        con.commit()
        for version, desc, fn in migrations_mod.MIGRATIONS:
            fn(con)
            fn(con)  # second application must not raise
        con.commit()
    finally:
        con.close()


# ---------------------------------------------------------------------------
# Migration 6 (P0.6): SDK session bookkeeping columns on `sessions`.
# ---------------------------------------------------------------------------

def test_migration_6_is_registered(migrations_mod):
    """The Agent SDK migration is appended as version 6 (append-only list)."""
    versions = [m[0] for m in migrations_mod.MIGRATIONS]
    assert 6 in versions, "migration 6 (SDK session columns) not registered"
    assert versions == sorted(versions), "MIGRATIONS must stay version-ordered"


def test_fresh_db_has_sdk_session_columns(fresh_db):
    """A fresh DB gets sessions.{cost_usd, session_sdk_id, model}."""
    con = sqlite3.connect(fresh_db)
    cols = {r[1] for r in con.execute("PRAGMA table_info(sessions)")}
    con.close()
    assert {"cost_usd", "session_sdk_id", "model"} <= cols, (
        f"sessions missing SDK columns; has {cols}"
    )


def test_fresh_db_records_migration_6(fresh_db, migrations_mod):
    con = sqlite3.connect(fresh_db)
    versions = [r[0] for r in con.execute(
        "SELECT version FROM schema_version ORDER BY version"
    )]
    con.close()
    assert versions == [m[0] for m in migrations_mod.MIGRATIONS]
    assert 6 in versions


def test_pre_6_db_upgrades_to_sdk_columns(tmp_path, migrations_mod, ledger_mod):
    """A DB stuck at version 5 (no SDK columns) must upgrade cleanly to 6."""
    db = tmp_path / "pre6.db"
    con = ledger_mod._connect(db)
    try:
        con.executescript(ledger_mod.SCHEMA)
        con.commit()
        # Drop the canonical SDK columns to simulate a true pre-6 sessions table,
        # then baseline schema_version to 5 (SDK columns absent, migrations 1-5
        # recorded) — exactly the on-disk state of a DB that predates this work.
        con.execute("DROP TABLE sessions")
        con.execute(
            "CREATE TABLE sessions ("
            " session_id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " role TEXT NOT NULL, prompt TEXT NOT NULL, started_at TEXT NOT NULL,"
            " ended_at TEXT, exit_code INTEGER, tokens_used INTEGER DEFAULT 0,"
            " artifacts_produced TEXT, notes TEXT, agent_id TEXT)"
        )
        con.execute(
            "CREATE TABLE IF NOT EXISTS schema_version "
            "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL, description TEXT)"
        )
        for v in (1, 2, 3, 4, 5):
            con.execute(
                "INSERT OR IGNORE INTO schema_version (version, applied_at, description) "
                "VALUES (?, '2026-06-11T00:00:00', 'baseline')", (v,))
        con.commit()
        pre_cols = {r[1] for r in con.execute("PRAGMA table_info(sessions)")}
        assert "cost_usd" not in pre_cols, "precondition: pre-6 db lacks SDK cols"

        applied = migrations_mod.run_migrations(con)
        post_cols = {r[1] for r in con.execute("PRAGMA table_info(sessions)")}
    finally:
        con.close()

    expected_applied = [m[0] for m in migrations_mod.MIGRATIONS if m[0] >= 6]
    assert applied == expected_applied, (
        f"expected migrations {expected_applied} to apply, got {applied}")
    assert {"cost_usd", "session_sdk_id", "model"} <= post_cols


def test_canonical_schema_has_sdk_session_columns(ledger_mod):
    """The canonical SCHEMA in ledger.py must carry the SDK columns so a fresh
    init has them before the runner even touches the DB (mirrors how other
    migrated columns live canonically in SCHEMA)."""
    assert "cost_usd" in ledger_mod.SCHEMA
    assert "session_sdk_id" in ledger_mod.SCHEMA
    # `model` is too generic to grep; assert the sessions block carries it.
    sessions_block = ledger_mod.SCHEMA.split("CREATE TABLE IF NOT EXISTS sessions")[1]
    sessions_block = sessions_block.split("CREATE")[0]
    assert "model" in sessions_block
