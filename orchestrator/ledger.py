from __future__ import annotations
"""
Ledger: audit trail of the firm.

Extended for autonomous-across-time POC:
- sessions: every headless Claude Code invocation the scheduler spawns
- promotion_rules: declarative thresholds for auto-promotion between stages
- paper_fills: simulated trades when a paper/live_simulated strategy runs
- strategy stages: backtested, paper_trading, live_simulated,
  live_pending_signoff, live_real, paused, killed
"""
import sqlite3
from pathlib import Path
from contextlib import contextmanager

LEDGER_PATH = Path(__file__).parent.parent / "firm" / "ledger.db"


def _connect(path: Path | str) -> sqlite3.Connection:
    """Open a ledger connection with the standard pragmas (P0.3).

    Every connection in the system goes through here so the invariants hold
    uniformly:
      - journal_mode=WAL: concurrent readers don't block on a writer (the
        scheduler writes while the dashboard reads). WAL is a DB-file property
        that persists across reconnects; the PRAGMA is a no-op once set but is
        issued every time so a fresh file gets it.
      - busy_timeout=5000: per-connection; absorbs brief lock contention
        (e.g. WAL checkpoint) instead of raising 'database is locked'.
      - foreign_keys=ON: per-connection; SQLite defaults it OFF.
      - row_factory=sqlite3.Row: name-based column access for callers.
    """
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.row_factory = sqlite3.Row
    return conn


SCHEMA = """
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
    -- Required by the dashboard's signal_drawer to render hypothesis text
    -- and the strategy source. Recovery scripts populate these from
    -- firm/signals/<id>/{signal.json,strategy.py}; live scheduler writes
    -- these alongside the artifact files.
    payload TEXT,
    direct_code TEXT,
    strategy_py_path TEXT,
    prelim_backtest_path TEXT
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
    -- Dashboard reads these for the paper/live tables and the kiosk view.
    strategy_name TEXT,
    venue_paper_id TEXT,
    venue_live_id TEXT,
    last_paper_poll_ts TEXT,
    initial_capital_usd REAL DEFAULT 10000,
    live_capital_usd REAL DEFAULT 0,
    live_venue TEXT,
    live_positions_json TEXT,
    live_drawdown_pct REAL DEFAULT 0,
    -- D-6 (KUBERA_V2_IMPL_PLAN.md): authoring model knowledge cutoff, e.g.
    -- '2025-03-01'.  OOS windows are weighted to post-cutoff data; nullable
    -- because v1 strategies predate this field.
    model_cutoff TEXT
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
    -- Agent SDK bookkeeping (P0.6 / migration 6). cost_usd = ResultMessage
    -- total_cost_usd; session_sdk_id = SDK session_id; model = alias used.
    cost_usd REAL,
    session_sdk_id TEXT,
    model TEXT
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

-- Dashboard event log (rendered by /log). Closed-set actor/type appended on
-- every state-changing scheduler action; events not surfaced through this
-- table do not appear in the live event feed.
CREATE TABLE IF NOT EXISTS events_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT,
    actor TEXT,
    type TEXT,
    target TEXT,
    payload TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_log_at ON events_log(at);

-- Per-strategy equity sample, used by the strategy_drawer chart for
-- strategies whose paper sessions live in Kubera (vs. read from Flint).
CREATE TABLE IF NOT EXISTS strategy_equity_history (
    strategy_id TEXT,
    t TEXT,
    equity REAL
);
CREATE INDEX IF NOT EXISTS idx_strategy_equity_history_strategy ON strategy_equity_history(strategy_id);

-- Aggregate paper PnL series for the /paper page chart.
CREATE TABLE IF NOT EXISTS paper_pnl_aggregate (
    t TEXT,
    pnl REAL
);

-- Trace/span hierarchy (P0.7, migration 7; KUBERA_V2_DESIGN.md §8). One trace
-- per research cycle, one span per agent session, child spans per tool call.
-- cost_usd/tokens are per-call ground truth the spend breaker (§7) keys off.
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
);
CREATE INDEX IF NOT EXISTS idx_spans_trace ON spans(trace_id);

-- Fee schedule (P0.8, migration 8; KUBERA_V2_DESIGN.md §4 fill model).
-- Versioned fee rows per venue/tier pair so fee changes are data, not code.
-- PK: (venue, tier, effective_from). Seeded by orchestrator/seeds.py.
CREATE TABLE IF NOT EXISTS fee_schedule (
    venue           TEXT NOT NULL,
    tier            TEXT NOT NULL,
    taker_bps       REAL NOT NULL,
    maker_bps       REAL NOT NULL,
    effective_from  TEXT NOT NULL,
    PRIMARY KEY (venue, tier, effective_from)
);

-- Risk limits (P0.8, migration 8; KUBERA_V2_DESIGN.md §2 Risk Schema).
-- Every L1/L2/L3 threshold from §2 as an operator-editable row.
-- Seeded by orchestrator/seeds.py with conservative defaults.
CREATE TABLE IF NOT EXISTS risk_limits (
    limit_id   TEXT PRIMARY KEY,
    scope      TEXT,
    metric     TEXT,
    threshold  REAL,
    action     TEXT,
    recovery   TEXT,
    enabled    BOOLEAN DEFAULT 1
);

-- Numbered migration ledger (P0.4). One row per applied migration; the
-- runner in orchestrator/migrations.py records (version, applied_at,
-- description). Created canonically so a fresh DB has it before the runner.
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL,
    description TEXT
);

-- Gauntlet scorecard (Phase 1 / migration 9; KUBERA_V2_DESIGN.md §3b Fix 2).
-- Per-test value+pass+margin columns plus aggregate roll-up and classification.
-- PK (strategy_id, run_id) — re-runs allowed for recalibration/data refresh.
CREATE TABLE IF NOT EXISTS gauntlet_results (
    strategy_id         TEXT NOT NULL,
    run_id              TEXT NOT NULL,
    -- mandatory tier: OOS Sharpe (threshold 0.8 net/fold)
    oos_sharpe          REAL,
    oos_sharpe_pass     BOOLEAN,
    oos_sharpe_margin   REAL,
    -- mandatory tier: Monte Carlo permutation p-value (<0.05)
    monte_carlo_p       REAL,
    monte_carlo_pass    BOOLEAN,
    -- mandatory tier: max drawdown (<20%)
    max_drawdown        REAL,
    max_dd_pass         BOOLEAN,
    -- mandatory tier: cost sensitivity Sharpe at 3x costs
    cost_sens_sharpe    REAL,
    cost_sens_pass      BOOLEAN,
    -- mandatory tier: Deflated Sharpe Ratio p-value (<0.05)
    deflated_sharpe_p   REAL,
    dsr_pass            BOOLEAN,
    -- pre-gate: book correlation (>0.4 hard reject before tier tests)
    book_corr           REAL,
    book_corr_pass      BOOLEAN,
    -- quality tier: profit factor (>1.5)
    profit_factor       REAL,
    pf_pass             BOOLEAN,
    -- quality tier: regime score (fraction of vol-tercile regimes profitable)
    regime_score        REAL,
    regime_pass         BOOLEAN,
    -- quality tier: stationarity (ADF+KPSS pair)
    stationarity_p      REAL,
    stationarity_pass   BOOLEAN,
    -- bonus tier: complexity (AST node count)
    complexity          INTEGER,
    complexity_pass     BOOLEAN,
    -- first-class cost drag (fee+spread at declared execution_style, annualised)
    annualized_cost_drag REAL,
    -- aggregate roll-up
    mandatory_passed    INTEGER,
    quality_passed      INTEGER,
    tests_passed        INTEGER,
    overall_pass        BOOLEAN,
    nearest_miss        TEXT,
    nearest_margin      REAL,
    classification      TEXT,
    created_at          TEXT,
    PRIMARY KEY (strategy_id, run_id)
);

-- Firm-wide trial log for Deflated Sharpe N (Phase 1 / migration 9).
-- Every backtest/gauntlet/variation run ever is logged here; DSR uses the
-- cumulative count as N to correct for multiple-testing inflation.
CREATE TABLE IF NOT EXISTS gauntlet_trials (
    trial_id    TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL,
    run_id      TEXT NOT NULL,
    kind        TEXT NOT NULL CHECK(kind IN ('gauntlet', 'backtest', 'variation')),
    sharpe      REAL,
    created_at  TEXT NOT NULL
);

-- Risk snapshots (Phase 1 / migration 9; KUBERA_V2_DESIGN.md §2 Risk Schema).
-- Written by risk/monitors.py every 5 minutes; breaches is a JSON array.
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
);

-- Per-strategy drawdown tracker (Phase 1 / migration 9; KUBERA_V2_DESIGN.md §2).
-- HWM and current drawdown maintained by risk/monitors.py.
CREATE TABLE IF NOT EXISTS drawdown_tracker (
    strategy_id TEXT,
    hwm         REAL,
    current_dd  REAL,
    max_dd      REAL,
    dd_start    TEXT,
    updated_at  TEXT
);

-- Circuit breaker log (Phase 1 / migration 9; KUBERA_V2_DESIGN.md §2).
-- Written by risk/breakers.py on each breaker fire/resolution.
CREATE TABLE IF NOT EXISTS circuit_breaker_log (
    event_id      TEXT PRIMARY KEY,
    trigger_type  TEXT,
    trigger_value REAL,
    action_taken  TEXT,
    triggered_at  TEXT,
    resolved_at   TEXT,
    resolution    TEXT
);

-- Capital allocation (Phase 1 / migration 9; KUBERA_V2_DESIGN.md §4).
-- One row per live/deferred/paper/paused strategy; the allocator enforces
-- Σ target_pct <= 100% and projected margin_util < 60% as invariants.
-- status CHECK mirrors the allocator's deferred queue design.
CREATE TABLE IF NOT EXISTS capital_allocation (
    strategy_id     TEXT PRIMARY KEY,
    stage           TEXT,     -- 'paper'|'live'|'paused'|'deferred'
    status          TEXT CHECK(status IN ('live', 'deferred', 'paper', 'paused')),
    target_pct      REAL,     -- allocator target % of portfolio
    current_pct     REAL,     -- actual % (inverse-ramp output)
    allocated_usd   REAL,     -- USD allocated at current target
    min_capital_usd REAL,     -- funding floor: max(this, $1,500 venue floor)
    kelly_fraction  REAL,     -- 0.25 until 100 live trades
    sub_account     TEXT,     -- HL sub-account (isolated margin)
    promoted_at     TEXT,
    signoff_by      TEXT,     -- human who signed the live promotion
    trade_count     INTEGER,
    live_hwm        REAL,     -- all-time live HWM for inverse ramp
    updated_at      TEXT
);

-- Phase 2 tables (migration 10; KUBERA_V2_DESIGN.md §3/§3b/§4/§6). Mirrored
-- here so a fresh init_ledger() carries them canonically, exactly as the
-- migration-9 Phase-1 tables are mirrored above.
CREATE TABLE IF NOT EXISTS research_allocation (
    mode         TEXT PRIMARY KEY, -- 'new_hypothesis'|'variation'|'combination'
    weight       REAL,
    yield_30d    REAL,
    attempts_30d INTEGER,
    updated_at   TEXT
);
CREATE TABLE IF NOT EXISTS experience_store (
    entry_id         TEXT PRIMARY KEY,
    entry_type       TEXT,
    category         TEXT,
    hypothesis       TEXT,
    factor_code      TEXT,
    test_results     TEXT,
    failure_reason   TEXT,
    lesson           TEXT,
    source_factor_id TEXT,
    variation_count  INTEGER DEFAULT 0,
    created_at       TEXT,
    asset            TEXT,
    data_sources     TEXT
);
CREATE TABLE IF NOT EXISTS forbidden_directions (
    direction_id  TEXT PRIMARY KEY,
    description   TEXT,
    reason        TEXT,
    failure_count INTEGER,
    last_attempt  TEXT,
    status        TEXT
);
CREATE TABLE IF NOT EXISTS factor_registry (
    factor_id      TEXT PRIMARY KEY,
    name           TEXT,
    category       TEXT,
    code_path      TEXT,
    ic_insample    REAL,
    ic_oos         REAL,
    ic_rolling_30d REAL,
    sharpe_oos     REAL,
    max_drawdown   REAL,
    complexity     INTEGER,
    status         TEXT,
    created_at     TEXT,
    retired_at     TEXT,
    retire_reason  TEXT
);
CREATE TABLE IF NOT EXISTS factor_correlations (
    factor_a    TEXT,
    factor_b    TEXT,
    correlation REAL,
    computed_at TEXT,
    PRIMARY KEY (factor_a, factor_b)
);
CREATE TABLE IF NOT EXISTS lessons (
    lesson_id       TEXT PRIMARY KEY,
    created_at      TEXT,
    lesson_type     TEXT,
    title           TEXT,
    observation     TEXT,
    hypothesis      TEXT,
    prescription    TEXT,
    conditions      TEXT,
    source_type     TEXT,
    source_ids      TEXT,
    evidence_count  INTEGER DEFAULT 1,
    importance      REAL DEFAULT 2.0,
    confidence      REAL DEFAULT 0.5,
    half_life_days  INTEGER NOT NULL, -- set from lesson_type; no DEFAULT 90
    failure_margin  REAL,
    causal_verified BOOLEAN DEFAULT 0,
    last_validated  TEXT,
    superseded_by   TEXT
);
CREATE TABLE IF NOT EXISTS strategy_outcomes (
    outcome_id        TEXT PRIMARY KEY,
    strategy_id       TEXT,
    outcome_stage     TEXT,
    hypothesis        TEXT,
    strategy_family   TEXT,
    metrics           TEXT,
    failure_reasons   TEXT,
    market_regime     TEXT,
    lessons_extracted BOOLEAN DEFAULT 0,
    created_at        TEXT
);
CREATE TABLE IF NOT EXISTS strategy_health (
    strategy_id        TEXT,
    timestamp          TEXT,
    rolling_sharpe_30d REAL,
    rolling_sharpe_90d REAL,
    drawdown_from_hwm  REAL,
    slippage_vs_model  REAL,
    funding_pnl_30d    REAL,
    PRIMARY KEY (strategy_id, timestamp)
);
CREATE TABLE IF NOT EXISTS yield_metrics (
    week             TEXT,
    mode             TEXT,
    submitted        INTEGER,
    garbage          INTEGER,
    weak             INTEGER,
    near_miss        INTEGER,
    passed           INTEGER,
    pass_rate        REAL,
    near_miss_rate   REAL,
    avg_sharpe       REAL,
    avg_tests_passed REAL,
    PRIMARY KEY (week, mode)
);
CREATE TABLE IF NOT EXISTS gauntlet_calibration (
    metric            TEXT PRIMARY KEY,
    threshold         REAL,
    pass_rate_30d     REAL,
    avg_margin_30d    REAL,
    last_adjusted     TEXT,
    adjustment_reason TEXT
);
CREATE TABLE IF NOT EXISTS launch_config (
    config_key TEXT PRIMARY KEY,
    value      TEXT
);
CREATE TABLE IF NOT EXISTS paper_positions (
    strategy_id TEXT,
    instrument  TEXT,
    size        REAL,
    avg_price   REAL,
    updated_at  TEXT,
    PRIMARY KEY (strategy_id, instrument)
);
CREATE TABLE IF NOT EXISTS paper_equity (
    strategy_id TEXT,
    t           TEXT,
    equity      REAL,
    pnl         REAL,
    funding     REAL,
    PRIMARY KEY (strategy_id, t)
);
CREATE TABLE IF NOT EXISTS system_metrics (
    metric      TEXT,
    value       REAL,
    recorded_at TEXT,
    context     TEXT
);

-- Phase 3 tables (migration 12; KUBERA_V2_DESIGN.md §2b lines 1222-1267).
-- Mirrored here so a fresh init_ledger() carries them canonically, exactly
-- as the migration-9/10 Phase-1/2 tables are mirrored above.
CREATE TABLE IF NOT EXISTS orders (
    cloid           TEXT PRIMARY KEY,
    strategy_id     TEXT NOT NULL,
    market          TEXT NOT NULL,
    side            TEXT NOT NULL CHECK(side IN ('buy', 'sell')),
    order_type      TEXT NOT NULL CHECK(order_type IN (
        'limit', 'market', 'reduce_only_ioc'
    )),
    size            REAL NOT NULL,
    limit_px        REAL,
    state           TEXT NOT NULL CHECK(state IN (
        'intent', 'sent', 'acked', 'partial', 'filled',
        'cancelled', 'unknown', 'not_found'
    )),
    exchange_oid    TEXT,
    filled_size     REAL DEFAULT 0,
    avg_fill_px     REAL,
    fees_paid       REAL DEFAULT 0,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
-- strategy_id + resolution + paged_delta_usd landed in migration 14 (board
-- #22/#24): strategy_id disambiguates same-market positions across
-- sub-accounts; resolution/paged_delta_usd are the episode-lifecycle columns
-- owned by execution/reconciler.py::ensure_episode_schema.
CREATE TABLE IF NOT EXISTS reconciliation_log (
    recon_id        TEXT PRIMARY KEY,
    ts              TEXT NOT NULL,
    market          TEXT,
    strategy_id     TEXT,
    ledger_size     REAL,
    exchange_size   REAL,
    delta_usd       REAL,
    action          TEXT CHECK(action IN ('none', 'halted_strategy', 'paged')),
    resolved_at     TEXT,
    resolution      TEXT,
    paged_delta_usd REAL
);

-- Phase 3 Data Team (migration 13; KUBERA_V2_DESIGN.md §1 lines 700-742).
-- Mirrored here so a fresh init_ledger() carries it canonically, exactly as
-- the migration-12 tables are mirrored above.
CREATE TABLE IF NOT EXISTS data_requests (
    request_id      TEXT PRIMARY KEY,
    requested_by    TEXT,
    status          TEXT NOT NULL DEFAULT 'pending' CHECK(status IN (
        'pending', 'building', 'qa', 'available', 'failed'
    )),
    dataset_name    TEXT NOT NULL,
    description     TEXT NOT NULL,
    required_columns TEXT NOT NULL,
    frequency       TEXT NOT NULL,
    market          TEXT NOT NULL,
    min_start_date  TEXT NOT NULL,
    ideal_start_date TEXT,
    source_hint     TEXT,
    source_docs_url TEXT,
    alternative_sources TEXT,
    priority        INTEGER DEFAULT 1,
    blocked_strategies TEXT DEFAULT '[]',
    script_path     TEXT,
    duckdb_table    TEXT,
    quality_score   REAL,
    created_at      TEXT,
    fulfilled_at    TEXT,
    failure_reason  TEXT
);

-- Data catalog + PIT listings (migration 14; adopted from the former lazy
-- creation in datax/catalog.py::ensure_schema — that module documents
-- migration 14 as the source of truth for these schemas). Mirrored here so
-- a fresh init_ledger() carries them canonically, exactly as the
-- migration-12/13 tables are mirrored above.
CREATE TABLE IF NOT EXISTS data_catalog (
    dataset_id      TEXT PRIMARY KEY,
    name            TEXT,
    description     TEXT,
    source          TEXT,
    asset_class     TEXT,
    frequency       TEXT,
    start_date      TEXT,
    end_date        TEXT,
    update_schedule TEXT,
    duckdb_table    TEXT,
    schema          TEXT,
    row_count       INTEGER,
    quality_score   REAL,
    quality_notes   TEXT,
    pit_verified    BOOLEAN,
    last_qa_at      TEXT,
    status          TEXT
);
CREATE TABLE IF NOT EXISTS listings (
    market       TEXT NOT NULL,
    venue        TEXT NOT NULL,
    listed_at    TEXT NOT NULL,
    delisted_at  TEXT,
    PRIMARY KEY (market, venue, listed_at)
);

-- Durable per-fill ledger (migration 15; board #28). Every fill observed by
-- execution/risk_wiring.py::_apply_fill_to_orders is INSERT OR IGNORE'd here
-- keyed on (cloid, tid) BEFORE being applied; orders.filled_size/
-- avg_fill_px/fees_paid are then derived (SUM / notional-weighted average)
-- from this table, making replay of an already-applied tid (e.g. a WS
-- snapshot re-delivery after restart) a true no-op. Mirrored here so a
-- fresh init_ledger() carries it canonically, exactly as the migration-12/
-- 13/14 tables are mirrored above.
CREATE TABLE IF NOT EXISTS applied_fills (
    cloid   TEXT NOT NULL,
    tid     TEXT,
    size    REAL NOT NULL,
    px      REAL,
    fee     REAL DEFAULT 0,
    ts      TEXT,
    PRIMARY KEY (cloid, tid)
);
"""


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


def apply_killed_sessions_migration(path: Path) -> None:
    """Creates `killed_sessions` so we can audit which paper sessions were
    shut down, when, by whom, and why. Idempotent.

    Operational rationale (2026-04-23): we discovered orphan flint sessions
    (in flint serve but not in ledger.strategies) — one RSI(14) session
    over-traded itself to -31% PnL with no kill switch trip. Killing it
    without a record loses the evidence; this table keeps the story.

    `strategy_id` is nullable: orphan sessions have no corresponding Kubera
    strategy row.
    """
    conn = sqlite3.connect(path)
    try:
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
        conn.commit()
    finally:
        conn.close()


def record_killed_session(
    path: Path,
    *,
    session_id: str,
    strategy_id: str | None,
    strategy_name: str | None,
    market: str | None,
    venue: str | None,
    initial_capital: float | None,
    final_equity: float | None,
    final_pnl: float | None,
    total_trades: int | None,
    killed_by: str,
    reason: str | None = None,
    killed_at: str | None = None,
) -> None:
    """Inserts or replaces one row in killed_sessions. `killed_at` defaults
    to now (UTC, ISO-8601). `killed_by` is a short tag (e.g. 'orphan_cleanup',
    'manual', 'kill_switch')."""
    from datetime import datetime, timezone
    if killed_at is None:
        killed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO killed_sessions (
                session_id, strategy_id, strategy_name, market, venue,
                initial_capital, final_equity, final_pnl, total_trades,
                killed_at, killed_by, reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id, strategy_id, strategy_name, market, venue,
                initial_capital, final_equity, final_pnl, total_trades,
                killed_at, killed_by, reason,
            ),
        )
        conn.commit()
    finally:
        conn.close()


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


def init_ledger(path: Path | None = None, seed_rules: bool = True) -> None:
    # Resolve LEDGER_PATH at CALL TIME (not def time) so that a monkeypatched
    # `orchestrator.ledger.LEDGER_PATH` actually redirects init. The old
    # `path: Path = LEDGER_PATH` default bound the prod path at def time, so a
    # caller that reassigned LEDGER_PATH and called init_ledger() with no arg
    # silently wrote to the real production ledger. Mirrors ledger().
    if path is None:
        import sys as _sys
        path = _sys.modules[__name__].LEDGER_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = _connect(path)
    conn.executescript(SCHEMA)
    if seed_rules:
        for rule in DEFAULT_PROMOTION_RULES:
            cols = ", ".join(rule.keys())
            placeholders = ", ".join("?" for _ in rule)
            conn.execute(
                f"INSERT OR IGNORE INTO promotion_rules ({cols}) VALUES ({placeholders})",
                tuple(rule.values()),
            )
    conn.commit()

    # Numbered migration runner (P0.4). Applies versions > current max, each in
    # its own transaction, recording a schema_version row per migration. Each
    # migration body is idempotent, so a pre-existing production DB (columns
    # already present, schema_version empty) is baselined cleanly with no
    # destructive ALTERs.
    from . import migrations as _migrations
    _migrations.run_migrations(conn)

    # Seed fee_schedule + risk_limits defaults (P0.8). INSERT OR IGNORE, so
    # operator edits survive re-init. Must run after migrations so the tables
    # exist.
    from . import seeds as _seeds
    _seeds.seed_defaults(conn)
    conn.commit()

    conn.close()


@contextmanager
def ledger(path: Path | None = None):
    # Resolve LEDGER_PATH at CALL TIME (not function-definition time) so that
    # monkeypatched `orchestrator.ledger.LEDGER_PATH` actually redirects writes.
    # The old `path: Path = LEDGER_PATH` captured the module-level value at def
    # time, letting pytest fixtures leak into the real ledger.
    if path is None:
        import sys as _sys
        path = _sys.modules[__name__].LEDGER_PATH
    conn = _connect(path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    init_ledger()
    print(f"Ledger initialized at {LEDGER_PATH}")
