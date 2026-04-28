"""
Ledger: audit trail of the firm.

Extended for autonomous-across-time POC:
- sessions: every headless Claude Code invocation the scheduler spawns
- promotion_rules: declarative thresholds for auto-promotion between stages
- paper_fills: simulated trades when a paper/live_simulated strategy runs
- strategy stages: backtested, paper_trading, live_simulated,
  live_pending_signoff, live_real, paused, killed
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from contextlib import contextmanager

LEDGER_PATH = Path(__file__).parent.parent / "firm" / "ledger.db"


def _now_iso() -> str:
    """Return current UTC time as ISO-8601 string with Z suffix."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS agents (
    agent_id TEXT PRIMARY KEY,
    role TEXT NOT NULL CHECK(role IN ('researcher', 'qsd', 'tech', 'qt', 'risk')),
    created_at TEXT NOT NULL,
    daily_token_budget INTEGER NOT NULL DEFAULT 500000,
    daily_signal_quota INTEGER,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS signals (
    signal_id TEXT PRIMARY KEY,
    researcher_id TEXT NOT NULL REFERENCES agents(agent_id),
    created_at TEXT NOT NULL,
    asset_class TEXT NOT NULL,
    artifact_path TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN (
        'submitted', 'under_review', 'rejected', 'approved',
        'in_implementation', 'live', 'archived'
    )),
    tokens_used INTEGER NOT NULL DEFAULT 0,
    direct_code TEXT,
    payload TEXT
);
CREATE INDEX IF NOT EXISTS idx_signals_status ON signals(status);
CREATE INDEX IF NOT EXISTS idx_signals_researcher ON signals(researcher_id);

CREATE TABLE IF NOT EXISTS strategies (
    strategy_id TEXT PRIMARY KEY,
    parent_signal_id TEXT NOT NULL REFERENCES signals(signal_id),
    created_at TEXT NOT NULL,
    artifact_path TEXT NOT NULL,
    stage TEXT NOT NULL CHECK(stage IN (
        'backtested',
        'paper_trading', 'live_simulated',
        'live_pending_signoff', 'live_real',
        'paused', 'killed'
    )),
    oos_sharpe REAL,
    walk_forward_sharpe REAL,
    correlation_to_book REAL,
    paper_pnl_usd REAL DEFAULT 0,
    paper_sharpe REAL,
    paper_days_completed INTEGER DEFAULT 0,
    live_pnl_usd REAL DEFAULT 0,
    live_sharpe REAL,
    stage_entered_at TEXT,
    human_signed_off_by TEXT,
    human_signed_off_at TEXT,
    initial_capital_usd REAL DEFAULT 0,
    live_capital_usd REAL DEFAULT 0,
    live_venue TEXT,
    live_positions_json TEXT,
    live_drawdown_pct REAL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_strategies_stage ON strategies(stage);

CREATE TABLE IF NOT EXISTS rejections (
    rejection_id TEXT PRIMARY KEY,
    target_id TEXT NOT NULL,
    target_type TEXT NOT NULL CHECK(target_type IN ('signal', 'strategy')),
    rejected_by TEXT NOT NULL,
    rejected_at TEXT NOT NULL,
    stage TEXT NOT NULL,
    category TEXT NOT NULL,
    reasoning TEXT NOT NULL,
    resubmission_allowed INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_rejections_target ON rejections(target_id);
CREATE INDEX IF NOT EXISTS idx_rejections_category ON rejections(category);

CREATE TABLE IF NOT EXISTS transitions (
    transition_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type TEXT NOT NULL CHECK(entity_type IN ('signal', 'strategy')),
    entity_id TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    actor TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    reasoning TEXT,
    metadata_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_transitions_entity ON transitions(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_transitions_time ON transitions(occurred_at);

CREATE TABLE IF NOT EXISTS agent_performance (
    agent_id TEXT PRIMARY KEY REFERENCES agents(agent_id),
    signals_submitted INTEGER DEFAULT 0,
    signals_approved INTEGER DEFAULT 0,
    strategies_live INTEGER DEFAULT 0,
    live_pnl_attributed_usd REAL DEFAULT 0,
    last_computed_at TEXT
);

CREATE TABLE IF NOT EXISTS token_usage (
    agent_id TEXT NOT NULL REFERENCES agents(agent_id),
    usage_date TEXT NOT NULL,
    tokens_used INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (agent_id, usage_date)
);

CREATE TABLE IF NOT EXISTS positions (
    position_id TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL REFERENCES strategies(strategy_id),
    instrument TEXT NOT NULL,
    venue TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('long', 'short')),
    size REAL NOT NULL,
    entry_price REAL NOT NULL,
    entry_at TEXT NOT NULL,
    current_price REAL,
    unrealized_pnl_usd REAL,
    last_updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_positions_strategy ON positions(strategy_id);

CREATE TABLE IF NOT EXISTS sessions (
    session_id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL,
    prompt TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    exit_code INTEGER,
    tokens_used INTEGER DEFAULT 0,
    artifacts_produced TEXT,
    notes TEXT,
    session_key TEXT UNIQUE,
    agent_id TEXT,
    kill_reason TEXT,
    killed_at TEXT,
    killed_by TEXT,
    reason TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_role ON sessions(role);
CREATE INDEX IF NOT EXISTS idx_sessions_started ON sessions(started_at);

CREATE TABLE IF NOT EXISTS promotion_rules (
    rule_id TEXT PRIMARY KEY,
    from_stage TEXT NOT NULL,
    to_stage TEXT NOT NULL,
    min_oos_sharpe REAL,
    min_walk_forward_sharpe REAL,
    max_correlation_to_book REAL,
    min_paper_days INTEGER,
    min_paper_sharpe REAL,
    max_live_paper_sharpe_gap REAL,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS paper_fills (
    fill_id INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_id TEXT NOT NULL REFERENCES strategies(strategy_id),
    instrument TEXT NOT NULL,
    side TEXT NOT NULL,
    size REAL NOT NULL,
    fill_price REAL NOT NULL,
    filled_at TEXT NOT NULL,
    pnl_contribution_usd REAL
);
CREATE INDEX IF NOT EXISTS idx_paper_fills_strategy ON paper_fills(strategy_id);

-- Task 12 (dashboard.events_log page) consumes this table to show the operator a
-- chronological audit trail of every ledger mutation. Seeded here in Task 4 so
-- no schema migration is needed between tasks 4 and 12.
CREATE TABLE IF NOT EXISTS events_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    type TEXT NOT NULL,
    target TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_log_at ON events_log(at);
CREATE INDEX IF NOT EXISTS idx_events_log_type ON events_log(type);

-- Task 14: strategy equity curve for the drawer chart.
CREATE TABLE IF NOT EXISTS strategy_equity_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_id TEXT NOT NULL REFERENCES strategies(strategy_id),
    t TEXT NOT NULL,
    equity REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_seh_strategy ON strategy_equity_history(strategy_id, t);

-- Task 15: aggregate paper PnL time-series for the paper page chart.
CREATE TABLE IF NOT EXISTS paper_pnl_aggregate (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    t TEXT NOT NULL,
    pnl REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ppa_t ON paper_pnl_aggregate(t);
"""

# Backward-compat alias — existing code that references SCHEMA still works.
SCHEMA = SCHEMA_SQL


DEFAULT_PROMOTION_RULES = [
    {
        "rule_id": "bt_to_paper",
        "from_stage": "backtested",
        "to_stage": "paper_trading",
        "min_oos_sharpe": 0.8,
        "min_walk_forward_sharpe": 0.6,
        "max_correlation_to_book": 0.7,
    },
    {
        "rule_id": "paper_to_livesim",
        "from_stage": "paper_trading",
        "to_stage": "live_simulated",
        "min_paper_days": 14,
        "min_paper_sharpe": 0.8,
        "max_live_paper_sharpe_gap": 0.5,
    },
    {
        "rule_id": "livesim_to_pending",
        "from_stage": "live_simulated",
        "to_stage": "live_pending_signoff",
        "min_paper_days": 30,
        "min_paper_sharpe": 1.0,
    },
]


def apply_session_agent_id_migration(path: Path) -> None:
    """Adds `sessions.agent_id TEXT` so we can attribute each session to a
    specific agent (not just a role). Idempotent.

    Bug context (2026-04-22): the dashboard agents pane was marking ALL
    researchers as 'busy' whenever ANY researcher session was in flight,
    because the in-flight count was joined by ROLE not by agent. With
    parallel dispatch (3 researchers per tick), the visual was always
    misleading. Fix is to record agent_id per session and join on it.
    """
    conn = sqlite3.connect(path)
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(sessions)")}
        if "agent_id" not in cols:
            conn.execute("ALTER TABLE sessions ADD COLUMN agent_id TEXT")
        conn.commit()
    finally:
        conn.close()


def apply_paper_lifetime_migration(path: Path) -> None:
    """Adds columns to `strategies` so the public mirror can render data
    that lives only on disk / Flint locally. Idempotent.

    - oos_pnl_usd / oos_trades / oos_days: backtest summary stats (so
      `backtested`-stage strats show OOS PnL on the cloud, where
      firm/strategies/<id>/raw/ artifacts aren't available).
    - market / venue: trading-book identity (so the paper page shows
      "hyperliquid · BTC-PERP" instead of the opaque flint session id).
    - paper_pnl_baseline_usd: lifetime PnL accumulator across paper
      session restarts. Without it, restarting a risk_stopped session
      zeroed out the prior PnL (e.g. strat_07efecc0's +$527 vanished
      when it was restarted with a fresh session).
    """
    conn = sqlite3.connect(path)
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(strategies)")}
        for col, ddl in [
            ("oos_pnl_usd",            "ALTER TABLE strategies ADD COLUMN oos_pnl_usd REAL"),
            ("oos_trades",             "ALTER TABLE strategies ADD COLUMN oos_trades INTEGER"),
            ("oos_days",               "ALTER TABLE strategies ADD COLUMN oos_days INTEGER"),
            ("market",                 "ALTER TABLE strategies ADD COLUMN market TEXT"),
            ("venue",                  "ALTER TABLE strategies ADD COLUMN venue TEXT"),
            ("paper_pnl_baseline_usd", "ALTER TABLE strategies ADD COLUMN paper_pnl_baseline_usd REAL DEFAULT 0"),
            ("exposure_usd",           "ALTER TABLE strategies ADD COLUMN exposure_usd REAL"),
            ("unrealized_pnl_usd",     "ALTER TABLE strategies ADD COLUMN unrealized_pnl_usd REAL"),
            ("paper_n_trades",         "ALTER TABLE strategies ADD COLUMN paper_n_trades INTEGER"),
            ("paper_total_return_pct", "ALTER TABLE strategies ADD COLUMN paper_total_return_pct REAL"),
            ("paper_first_seen_ts",    "ALTER TABLE strategies ADD COLUMN paper_first_seen_ts INTEGER"),
            ("paper_max_dd_pct",       "ALTER TABLE strategies ADD COLUMN paper_max_dd_pct REAL"),
            ("paper_win_rate",         "ALTER TABLE strategies ADD COLUMN paper_win_rate REAL"),
            ("paper_avg_win",          "ALTER TABLE strategies ADD COLUMN paper_avg_win REAL"),
            ("paper_avg_loss",         "ALTER TABLE strategies ADD COLUMN paper_avg_loss REAL"),
            ("paper_total_fees",       "ALTER TABLE strategies ADD COLUMN paper_total_fees REAL"),
            ("paper_position_size",    "ALTER TABLE strategies ADD COLUMN paper_position_size REAL"),
            ("paper_position_side",    "ALTER TABLE strategies ADD COLUMN paper_position_side TEXT"),
        ]:
            if col not in cols:
                conn.execute(ddl)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS paper_equity_snapshots ("
            "  ts INTEGER PRIMARY KEY,"
            "  equity REAL NOT NULL,"
            "  refreshed_at TEXT NOT NULL)"
        )
        conn.commit()
    finally:
        conn.close()


def apply_strategy_name_migration(path: Path) -> None:
    """Adds `strategies.strategy_name TEXT` so Tech can persist the
    Strategy class's `.name` property at file time. Idempotent.

    User-facing rationale (2026-04-22): the dashboard's strategies table
    used to show only the opaque strategy_id (e.g. strat_8dba0a115f8f).
    Researchers picked meaningful class names (CapitulationFade,
    SolSystemicCapitulationFadeStrategy) but those weren't surfaced.
    With this column, the dashboard can render `name (id)` instead of
    `id` alone.
    """
    conn = sqlite3.connect(path)
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(strategies)")}
        if "strategy_name" not in cols:
            conn.execute("ALTER TABLE strategies ADD COLUMN strategy_name TEXT")
        conn.commit()
    finally:
        conn.close()


def apply_phase_a1_migration(path: Path) -> None:
    """Phase A-1 (2026-04-21): direct-code submission columns.

    Adds two columns to `signals`:
      strategy_py_path       TEXT — path to researcher-submitted Flint Strategy class
      prelim_backtest_path   TEXT — path to researcher's own pre-submission backtest result JSON

    Idempotent. Called from init_ledger and safe to re-run.

    See docs/architecture/05-migration.md (Phase A step 1) for context.
    """
    conn = sqlite3.connect(path)
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(signals)")}
        if "strategy_py_path" not in cols:
            conn.execute("ALTER TABLE signals ADD COLUMN strategy_py_path TEXT")
        if "prelim_backtest_path" not in cols:
            conn.execute("ALTER TABLE signals ADD COLUMN prelim_backtest_path TEXT")
        conn.commit()
    finally:
        conn.close()


def apply_tech_fail_count_migration(path: Path) -> None:
    """Adds signals.tech_fail_count INTEGER DEFAULT 0.

    Tracks how many times real_run_tech has failed on a signal so we can
    auto-reject after a threshold and stop infinite retries that block
    the approved queue (e.g. sig_978d7e015c24 with the Rust funding bug).

    Idempotent.
    """
    conn = sqlite3.connect(path)
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(signals)")}
        if "tech_fail_count" not in cols:
            conn.execute(
                "ALTER TABLE signals ADD COLUMN tech_fail_count INTEGER DEFAULT 0"
            )
        conn.commit()
    finally:
        conn.close()


def init_ledger(path: Path = LEDGER_PATH, seed_rules: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA_SQL)
    if seed_rules:
        for rule in DEFAULT_PROMOTION_RULES:
            cols = ", ".join(rule.keys())
            placeholders = ", ".join("?" for _ in rule)
            conn.execute(
                f"INSERT OR IGNORE INTO promotion_rules ({cols}) VALUES ({placeholders})",
                tuple(rule.values()),
            )
    conn.commit()
    conn.close()

    # Idempotent post-schema migrations. Order matters within each migration;
    # between migrations, order is independent.
    from .flint_bridge import apply_flint_migrations
    apply_flint_migrations(path)
    apply_phase_a1_migration(path)
    apply_strategy_name_migration(path)
    apply_session_agent_id_migration(path)
    apply_paper_lifetime_migration(path)
    apply_tech_fail_count_migration(path)


@contextmanager
def ledger(path: Path | None = None):
    # Resolve LEDGER_PATH at CALL TIME (not function-definition time) so that
    # monkeypatched `orchestrator.ledger.LEDGER_PATH` actually redirects writes.
    # The old `path: Path = LEDGER_PATH` captured the module-level value at def
    # time, letting pytest fixtures leak into the real ledger.
    if path is None:
        import sys as _sys
        path = _sys.modules[__name__].LEDGER_PATH
    from orchestrator import db as _db
    conn = _db.connect(path)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
    except Exception:
        # libSQL may not support PRAGMA foreign_keys; non-fatal for reads.
        pass
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()


# ---------- Event emission helpers ----------
# Import deferred to avoid circular imports at module load time.
# The events module has no dependency on ledger, so the deferred import
# is purely defensive given that both modules live in orchestrator/.
def _emit(event_type: str, actor: str, target: str, payload: dict) -> None:
    """Emit a ledger event after a successful commit."""
    from orchestrator.events import emit, Event
    emit(Event(type=event_type, at=_now_iso(), actor=actor, target=target, payload=payload))


# ---------- Dashboard mutation helpers ----------
# These thin wrappers live here so Task 4 tests can import them from
# orchestrator.ledger without depending on orchestrator/__init__.py
# (which has heavier dependencies). Each helper emits AFTER commit so
# subscriber errors can never roll back ledger writes.

def seed_test_parents(
    conn_or_path,
    *,
    researcher_id: str | None = None,
    signal_id: str | None = None,
    strategy_id: str | None = None,
) -> None:
    """Seed minimal parent rows for use in tests.

    Production code must NOT call this function. It exists solely so tests
    can explicitly create the FK chain (agent → signal → strategy) before
    exercising strict write helpers. Passing None for any parameter skips
    that level of seeding.

    Example usage::

        seed_test_parents(db, researcher_id="researcher_so", signal_id="sig_1")
        insert_signal(db, signal_id="sig_1", researcher_id="researcher_so", payload={})
    """
    with ledger(conn_or_path) as conn:
        if researcher_id is not None:
            conn.execute(
                """INSERT OR IGNORE INTO agents
                   (agent_id, role, created_at, daily_token_budget)
                   VALUES (?, 'researcher', ?, 500000)""",
                (researcher_id, _now_iso()),
            )
        if signal_id is not None and researcher_id is not None:
            conn.execute(
                """INSERT OR IGNORE INTO signals
                   (signal_id, researcher_id, created_at, asset_class, artifact_path, status)
                   VALUES (?, ?, ?, 'unknown', '', 'submitted')""",
                (signal_id, researcher_id, _now_iso()),
            )
        if strategy_id is not None and signal_id is not None:
            conn.execute(
                """INSERT OR IGNORE INTO strategies
                   (strategy_id, parent_signal_id, created_at, artifact_path,
                    stage, stage_entered_at)
                   VALUES (?, ?, ?, '', 'backtested', ?)""",
                (strategy_id, signal_id, _now_iso(), _now_iso()),
            )


def insert_signal(
    conn_or_path: str,
    signal_id: str,
    researcher_id: str,
    payload: dict,
) -> None:
    """Insert a minimal signals row and emit signal.submitted.

    The researcher must already be registered in the agents table.
    Raises ValueError if the researcher is not found.
    """
    import json as _json
    with ledger(conn_or_path) as conn:
        existing_agent = conn.execute(
            "SELECT agent_id FROM agents WHERE agent_id = ?", (researcher_id,)
        ).fetchone()
        if not existing_agent:
            raise ValueError(f"Researcher {researcher_id} not found")
        conn.execute(
            """INSERT OR IGNORE INTO signals
               (signal_id, researcher_id, created_at, asset_class, artifact_path, status,
                direct_code, payload)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (signal_id, researcher_id, _now_iso(), "unknown", "", "submitted",
             payload.get("direct_code"), _json.dumps(payload) if payload else None),
        )
    _emit("signal.submitted", researcher_id, signal_id,
          {k: payload[k] for k in ("title", "direct_code") if k in payload})


def update_signal_status(
    conn_or_path: str,
    signal_id: str,
    status: str,
    reviewer: str,
    reason: str,
) -> None:
    """Update a signal's status and emit signal.reviewed."""
    with ledger(conn_or_path) as conn:
        conn.execute(
            "UPDATE signals SET status = ? WHERE signal_id = ?",
            (status, signal_id),
        )
    _emit("signal.reviewed", reviewer, signal_id, {"verdict": status, "reason": reason})


def record_rejection(
    conn_or_path: str,
    signal_id: str,
    reviewer: str,
    category: str,
    reason: str,
) -> None:
    """Insert a rejections row and emit rejection.recorded."""
    import uuid as _uuid
    rejection_id = f"rej_{_uuid.uuid4().hex[:12]}"
    with ledger(conn_or_path) as conn:
        conn.execute(
            """INSERT INTO rejections
               (rejection_id, target_id, target_type, rejected_by, rejected_at,
                stage, category, reasoning, resubmission_allowed)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (rejection_id, signal_id, "signal", reviewer, _now_iso(),
             "qsd_review", category, reason, 1),
        )
        conn.execute(
            "UPDATE signals SET status = 'rejected' WHERE signal_id = ?",
            (signal_id,),
        )
    _emit("rejection.recorded", reviewer, signal_id, {"category": category, "reason": reason})


def promote_strategy_stage(
    conn_or_path: str,
    strategy_id: str,
    from_stage: str,
    to_stage: str,
    actor: str,
) -> None:
    """Advance a strategy's stage and emit transition.stage_changed.

    The strategy must already exist in the strategies table.
    Raises ValueError if the strategy is not found.
    """
    with ledger(conn_or_path) as conn:
        existing = conn.execute(
            "SELECT strategy_id FROM strategies WHERE strategy_id = ?",
            (strategy_id,),
        ).fetchone()
        if not existing:
            raise ValueError(f"Strategy {strategy_id} not found")
        conn.execute(
            "UPDATE strategies SET stage = ?, stage_entered_at = ? WHERE strategy_id = ?",
            (to_stage, _now_iso(), strategy_id),
        )
        conn.execute(
            """INSERT INTO transitions
               (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning)
               VALUES ('strategy', ?, ?, ?, ?, ?, ?)""",
            (strategy_id, from_stage, to_stage, actor, _now_iso(), "stage promotion"),
        )
    _emit("transition.stage_changed", actor, strategy_id,
          {"old_stage": from_stage, "new_stage": to_stage})


def record_backtest_result(
    conn_or_path: str,
    strategy_id: str,
    actor: str,
    oos_sharpe: float,
    walk_forward_sharpe: float,
) -> None:
    """Update a strategy's backtest metrics and emit strategy.backtested."""
    with ledger(conn_or_path) as conn:
        conn.execute(
            """UPDATE strategies
               SET oos_sharpe = ?, walk_forward_sharpe = ?
               WHERE strategy_id = ?""",
            (oos_sharpe, walk_forward_sharpe, strategy_id),
        )
    _emit("strategy.backtested", actor, strategy_id,
          {"oos_sharpe": oos_sharpe, "walk_forward": walk_forward_sharpe})


def start_session(
    conn_or_path: str,
    session_id: str,
    agent_id: str,
    role: str,
) -> None:
    """Insert a sessions row and emit session.started.

    The session_id here is a stable string key stored in sessions.session_key
    (NOT the INTEGER PK) so tests can identify sessions with predictable ids.
    The scheduler uses its own start_session (in scheduler.py) which uses the
    auto-increment integer PK.
    """
    with ledger(conn_or_path) as conn:
        conn.execute(
            """INSERT OR IGNORE INTO sessions
               (role, prompt, started_at, session_key)
               VALUES (?, ?, ?, ?)""",
            (role, "", _now_iso(), session_id),
        )
    _emit("session.started", agent_id, session_id, {"role": role})


def end_session(
    conn_or_path: str,
    session_id: str,
    agent_id: str,
    outcome: str = "completed",
) -> None:
    """Mark a session ended (by session_key) and emit session.ended.

    Args:
        conn_or_path: Path to the SQLite ledger file (or None for default).
        session_id: The session_key of the session to end.
        agent_id: The agent that owned this session; used as the event actor.
        outcome: A short description of how the session ended (default: "completed").
    """
    with ledger(conn_or_path) as conn:
        conn.execute(
            "UPDATE sessions SET ended_at = ?, exit_code = 0 WHERE session_key = ?",
            (_now_iso(), session_id),
        )
    _emit("session.ended", agent_id, session_id, {"outcome": outcome})


def kill_session(
    conn_or_path: str,
    session_id: str,
    reason: str,
    by: str,
) -> None:
    """Mark a session killed (by session_key) and emit session.killed."""
    with ledger(conn_or_path) as conn:
        conn.execute(
            """UPDATE sessions SET ended_at = ?, exit_code = -1, notes = ?
               WHERE session_key = ?""",
            (_now_iso(), f"killed by {by}: {reason}", session_id),
        )
    _emit("session.killed", by, session_id, {"reason": reason})


def human_approve_live(
    conn_or_path: str,
    strategy_id: str,
    operator: str,
    reason: str,
) -> None:
    """Promote a strategy to live_real (human signoff gate).

    Emits human.signoff and transition.stage_changed (→ live_real).
    The strategy must be in live_pending_signoff stage.
    """
    with ledger(conn_or_path) as conn:
        current = conn.execute(
            "SELECT stage FROM strategies WHERE strategy_id = ?", (strategy_id,)
        ).fetchone()
        if not current:
            raise ValueError(f"Strategy {strategy_id} not found")
        if current["stage"] != "live_pending_signoff":
            raise ValueError(
                f"Strategy {strategy_id} is in stage '{current['stage']}', "
                f"not 'live_pending_signoff'. Cannot promote."
            )
        conn.execute(
            """UPDATE strategies
               SET stage = 'live_real', human_signed_off_by = ?, human_signed_off_at = ?
               WHERE strategy_id = ?""",
            (operator, _now_iso(), strategy_id),
        )
        conn.execute(
            """INSERT INTO transitions
               (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning)
               VALUES ('strategy', ?, 'live_pending_signoff', 'live_real', ?, ?, ?)""",
            (strategy_id, f"human:{operator}", _now_iso(), reason),
        )
    _emit("human.signoff", operator, strategy_id, {"reason": reason})
    _emit("transition.stage_changed", "human", strategy_id,
          {"old_stage": "live_pending_signoff", "new_stage": "live_real"})


if __name__ == "__main__":
    init_ledger()
    print(f"Ledger initialized at {LEDGER_PATH}")
