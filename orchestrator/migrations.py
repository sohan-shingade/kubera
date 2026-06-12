"""Numbered migration runner + schema_version (P0.4).

Replaces the ad-hoc, order-independent idempotent ALTERs that init_ledger()
used to call directly (apply_flint_migrations, apply_phase_a1_migration,
apply_strategy_name_migration, apply_session_agent_id_migration,
apply_killed_sessions_migration) with an ordered, versioned list.

Each migration is `(version: int, description: str, fn(conn) -> None)`.
`fn` operates on an open connection and must be idempotent (check column /
table existence before ALTER/CREATE) so that running it against a pre-runner
production database — which already has every column from the old idempotent
ALTERs — is a clean no-op.

The runner (`run_migrations`) applies every migration whose version exceeds the
current recorded max, each inside its own transaction, recording one
`schema_version` row per applied migration. On a production database that
predates the runner (schema_version empty, columns already present), this
baselines schema_version to the full set with no destructive ALTERs because
each fn is idempotent.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


# ---------------------------------------------------------------------------
# Migration bodies — each takes an open connection, idempotent.
# Ported verbatim (column-for-column) from the former ad-hoc migrations.
# ---------------------------------------------------------------------------

def _m001_flint_columns(conn: sqlite3.Connection) -> None:
    """strategies.{venue_paper_id, venue_live_id, last_paper_poll_ts};
    paper_fills.is_mock. (was apply_flint_migrations)"""
    strat = _table_columns(conn, "strategies")
    if "venue_paper_id" not in strat:
        conn.execute("ALTER TABLE strategies ADD COLUMN venue_paper_id TEXT")
    if "venue_live_id" not in strat:
        conn.execute("ALTER TABLE strategies ADD COLUMN venue_live_id TEXT")
    if "last_paper_poll_ts" not in strat:
        conn.execute("ALTER TABLE strategies ADD COLUMN last_paper_poll_ts TEXT")

    fills = _table_columns(conn, "paper_fills")
    if "is_mock" not in fills:
        conn.execute(
            "ALTER TABLE paper_fills ADD COLUMN is_mock INTEGER NOT NULL DEFAULT 1"
        )


def _m002_phase_a1_signal_columns(conn: sqlite3.Connection) -> None:
    """signals.{strategy_py_path, prelim_backtest_path}.
    (was apply_phase_a1_migration)"""
    cols = _table_columns(conn, "signals")
    if "strategy_py_path" not in cols:
        conn.execute("ALTER TABLE signals ADD COLUMN strategy_py_path TEXT")
    if "prelim_backtest_path" not in cols:
        conn.execute("ALTER TABLE signals ADD COLUMN prelim_backtest_path TEXT")


def _m003_strategy_name(conn: sqlite3.Connection) -> None:
    """strategies.strategy_name. (was apply_strategy_name_migration)"""
    cols = _table_columns(conn, "strategies")
    if "strategy_name" not in cols:
        conn.execute("ALTER TABLE strategies ADD COLUMN strategy_name TEXT")


def _m004_session_agent_id(conn: sqlite3.Connection) -> None:
    """sessions.agent_id. (was apply_session_agent_id_migration)"""
    cols = _table_columns(conn, "sessions")
    if "agent_id" not in cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN agent_id TEXT")


def _m006_sdk_session_columns(conn: sqlite3.Connection) -> None:
    """sessions.{cost_usd, session_sdk_id, model} (P0.6).

    Adds SDK session bookkeeping so end_session can persist the Agent SDK
    cost, the SDK-side session id, and the model alias used. Idempotent.
    """
    cols = _table_columns(conn, "sessions")
    if "cost_usd" not in cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN cost_usd REAL")
    if "session_sdk_id" not in cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN session_sdk_id TEXT")
    if "model" not in cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN model TEXT")


def _m007_spans(conn: sqlite3.Connection) -> None:
    """spans table + index on trace_id (P0.7, KUBERA_V2_DESIGN.md §8).

    Hierarchical trace/span model: one trace per research cycle, one span per
    agent session, child spans per tool call. Records cost/tokens per call so
    the spend breaker (§7) can key off ground-truth per-call spend. Idempotent.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS spans (
            span_id        TEXT PRIMARY KEY,
            trace_id       TEXT NOT NULL,
            parent_span_id TEXT,
            operation      TEXT NOT NULL,
            started_at     TEXT NOT NULL,
            ended_at       TEXT,
            status         TEXT,
            cost_usd       REAL,
            tokens_in      INTEGER,
            tokens_out     INTEGER,
            session_id     INTEGER,
            metadata_json  TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_spans_trace ON spans(trace_id)")


def _m009_phase1_tables(conn: sqlite3.Connection) -> None:
    """Phase 1 schema tables (migration 9, KUBERA_V2_DESIGN.md §3b/§2/§4).

    Adds:
      - gauntlet_results: per-test scorecard, §3b Fix 2 column set, PK (strategy_id, run_id).
      - gauntlet_trials: firm-wide trial log for Deflated Sharpe N.
      - risk_snapshots: portfolio risk monitor output (§2 Risk Schema).
      - drawdown_tracker: per-strategy HWM + drawdown (§2 Risk Schema).
      - circuit_breaker_log: breaker fire/resolution log (§2 Risk Schema).
      - capital_allocation: allocator table supporting Σ target_pct <= 100% invariant.
      - strategies.model_cutoff TEXT (nullable) — D-6 authoring-model knowledge cutoff.

    All idempotent via CREATE TABLE IF NOT EXISTS and column-existence checks.
    """
    # gauntlet_results
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS gauntlet_results (
            strategy_id         TEXT NOT NULL,
            run_id              TEXT NOT NULL,
            oos_sharpe          REAL,
            oos_sharpe_pass     BOOLEAN,
            oos_sharpe_margin   REAL,
            monte_carlo_p       REAL,
            monte_carlo_pass    BOOLEAN,
            max_drawdown        REAL,
            max_dd_pass         BOOLEAN,
            cost_sens_sharpe    REAL,
            cost_sens_pass      BOOLEAN,
            deflated_sharpe_p   REAL,
            dsr_pass            BOOLEAN,
            book_corr           REAL,
            book_corr_pass      BOOLEAN,
            profit_factor       REAL,
            pf_pass             BOOLEAN,
            regime_score        REAL,
            regime_pass         BOOLEAN,
            stationarity_p      REAL,
            stationarity_pass   BOOLEAN,
            complexity          INTEGER,
            complexity_pass     BOOLEAN,
            annualized_cost_drag REAL,
            mandatory_passed    INTEGER,
            quality_passed      INTEGER,
            tests_passed        INTEGER,
            overall_pass        BOOLEAN,
            nearest_miss        TEXT,
            nearest_margin      REAL,
            classification      TEXT,
            created_at          TEXT,
            PRIMARY KEY (strategy_id, run_id)
        )
        """
    )

    # gauntlet_trials
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS gauntlet_trials (
            trial_id    TEXT PRIMARY KEY,
            strategy_id TEXT NOT NULL,
            run_id      TEXT NOT NULL,
            kind        TEXT NOT NULL CHECK(kind IN ('gauntlet', 'backtest', 'variation')),
            sharpe      REAL,
            created_at  TEXT NOT NULL
        )
        """
    )

    # risk_snapshots
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS risk_snapshots (
            snapshot_id    TEXT PRIMARY KEY,
            timestamp      TEXT,
            portfolio_cvar REAL,
            gross_exposure REAL,
            net_exposure   REAL,
            total_funding  REAL,
            margin_util    REAL,
            strategy_count INTEGER,
            usdc_peg       REAL,
            breaches       TEXT
        )
        """
    )

    # drawdown_tracker
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS drawdown_tracker (
            strategy_id TEXT,
            hwm         REAL,
            current_dd  REAL,
            max_dd      REAL,
            dd_start    TEXT,
            updated_at  TEXT
        )
        """
    )

    # circuit_breaker_log
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS circuit_breaker_log (
            event_id      TEXT PRIMARY KEY,
            trigger_type  TEXT,
            trigger_value REAL,
            action_taken  TEXT,
            triggered_at  TEXT,
            resolved_at   TEXT,
            resolution    TEXT
        )
        """
    )

    # capital_allocation
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS capital_allocation (
            strategy_id     TEXT PRIMARY KEY,
            stage           TEXT,
            status          TEXT CHECK(status IN ('live', 'deferred', 'paper', 'paused')),
            target_pct      REAL,
            current_pct     REAL,
            allocated_usd   REAL,
            min_capital_usd REAL,
            kelly_fraction  REAL,
            sub_account     TEXT,
            promoted_at     TEXT,
            signoff_by      TEXT,
            trade_count     INTEGER,
            live_hwm        REAL,
            updated_at      TEXT
        )
        """
    )

    # strategies.model_cutoff (D-6: authoring model knowledge cutoff)
    strat_cols = _table_columns(conn, "strategies")
    if "model_cutoff" not in strat_cols:
        conn.execute("ALTER TABLE strategies ADD COLUMN model_cutoff TEXT")


def _m008_fee_schedule_and_risk_limits(conn: sqlite3.Connection) -> None:
    """fee_schedule + risk_limits tables (P0.8, KUBERA_V2_DESIGN.md §4 + §2).

    fee_schedule: versioned fee rows per venue/tier pair.  Design spec (§4
    fill model): venue, tier, taker_bps, maker_bps, effective_from; PK on
    (venue, tier, effective_from) so fee changes are data, not code edits.

    risk_limits: every L1/L2/L3 threshold from §2 Risk Engine as an operator-
    editable row.  Design spec (§2 Risk Schema): limit_id (PK), scope, metric,
    threshold, action, recovery, enabled.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS fee_schedule (
            venue           TEXT NOT NULL,
            tier            TEXT NOT NULL,
            taker_bps       REAL NOT NULL,
            maker_bps       REAL NOT NULL,
            effective_from  TEXT NOT NULL,
            PRIMARY KEY (venue, tier, effective_from)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS risk_limits (
            limit_id   TEXT PRIMARY KEY,
            scope      TEXT,
            metric     TEXT,
            threshold  REAL,
            action     TEXT,
            recovery   TEXT,
            enabled    BOOLEAN DEFAULT 1
        )
        """
    )


def _m005_killed_sessions(conn: sqlite3.Connection) -> None:
    """killed_sessions table. (was apply_killed_sessions_migration)"""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS killed_sessions (
            session_id        TEXT PRIMARY KEY,
            strategy_id       TEXT,
            strategy_name     TEXT,
            market            TEXT,
            venue             TEXT,
            initial_capital   REAL,
            final_equity      REAL,
            final_pnl         REAL,
            total_trades      INTEGER,
            killed_at         TEXT NOT NULL,
            killed_by         TEXT NOT NULL,
            reason            TEXT
        )
        """
    )


# Ordered list of (version, description, fn). Append only; never renumber.
MIGRATIONS: list[tuple[int, str, object]] = [
    (1, "flint bridge columns: strategies.venue_paper_id/venue_live_id/"
        "last_paper_poll_ts, paper_fills.is_mock", _m001_flint_columns),
    (2, "phase A-1: signals.strategy_py_path, signals.prelim_backtest_path",
        _m002_phase_a1_signal_columns),
    (3, "strategies.strategy_name", _m003_strategy_name),
    (4, "sessions.agent_id", _m004_session_agent_id),
    (5, "killed_sessions table", _m005_killed_sessions),
    (6, "P0.6: sessions.cost_usd/session_sdk_id/model (Agent SDK bookkeeping)",
        _m006_sdk_session_columns),
    (7, "P0.7: spans table (trace/span hierarchy) + index on trace_id",
        _m007_spans),
    (8, "P0.8: fee_schedule + risk_limits tables (KUBERA_V2_DESIGN.md §4/§2)",
        _m008_fee_schedule_and_risk_limits),
    (9, "Phase 1: gauntlet_results, gauntlet_trials, risk_snapshots, "
        "drawdown_tracker, circuit_breaker_log, capital_allocation, "
        "strategies.model_cutoff (KUBERA_V2_DESIGN.md §3b/§2/§4, D-6)",
        _m009_phase1_tables),
]


def _ensure_schema_version_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_version (
            version    INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL,
            description TEXT
        )
        """
    )


def current_version(conn: sqlite3.Connection) -> int:
    """Highest applied migration version, or 0 if none / table missing."""
    _ensure_schema_version_table(conn)
    row = conn.execute("SELECT max(version) FROM schema_version").fetchone()
    return row[0] if row and row[0] is not None else 0


def run_migrations(conn: sqlite3.Connection) -> list[int]:
    """Apply every migration with version > current max, each in its own
    transaction, recording one schema_version row per applied migration.

    Returns the list of versions applied this run (empty when up to date).

    Because each migration body is idempotent, a production database that
    predates the runner (columns already present, schema_version empty) is
    safely baselined: the ALTERs no-op and the schema_version rows are
    recorded.
    """
    _ensure_schema_version_table(conn)
    # Commit the table creation so it survives any per-migration rollback.
    conn.commit()

    cur = current_version(conn)
    applied: list[int] = []
    for version, description, fn in MIGRATIONS:
        if version <= cur:
            continue
        try:
            fn(conn)
            conn.execute(
                "INSERT INTO schema_version (version, applied_at, description) "
                "VALUES (?, ?, ?)",
                (version, _utcnow(), description),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        applied.append(version)
    return applied
