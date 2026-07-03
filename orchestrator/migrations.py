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


def _m010_phase2_tables(conn: sqlite3.Connection) -> None:
    """Phase 2 schema tables (migration 10, KUBERA_V2_DESIGN.md §3/§3b/§4/§6).

    Adds the research/learn/paper layer tables every Phase-2 builder needs:
      - research_allocation (§3 Research Scheduler), seeded new/variation/combination.
      - experience_store + forbidden_directions (§3 Experience Store).
      - factor_registry + factor_correlations (§3 Factor Registry).
      - lessons + strategy_outcomes + strategy_health (§6 Schema).
      - yield_metrics (§3b Yield Tracking).
      - gauntlet_calibration (§3b Fix 4).
      - launch_config (§4 Launch Mode Schema), seeded launch_mode/prompt versions.
      - paper_positions + paper_equity (paper engine output, §4 Paper Trading).
      - system_metrics (config-light) if absent.

    capital_allocation (migration 9, §4) and paper_fills (migration 1) are NOT
    recreated here — they already carry their full column sets. All CREATEs are
    IF NOT EXISTS and all seeds are INSERT OR IGNORE, so re-running is a no-op.
    """
    # research_allocation (§3 Research Scheduler)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS research_allocation (
            mode         TEXT PRIMARY KEY,
            weight       REAL,
            yield_30d    REAL,
            attempts_30d INTEGER,
            updated_at   TEXT
        )
        """
    )

    # experience_store (§3 Experience Store)
    conn.execute(
        """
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
        )
        """
    )

    # forbidden_directions (§3 Experience Store)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS forbidden_directions (
            direction_id  TEXT PRIMARY KEY,
            description   TEXT,
            reason        TEXT,
            failure_count INTEGER,
            last_attempt  TEXT,
            status        TEXT
        )
        """
    )

    # factor_registry (§3 Factor Registry)
    conn.execute(
        """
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
        )
        """
    )

    # factor_correlations (§3 Factor Registry)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS factor_correlations (
            factor_a    TEXT,
            factor_b    TEXT,
            correlation REAL,
            computed_at TEXT,
            PRIMARY KEY (factor_a, factor_b)
        )
        """
    )

    # lessons (§6 Schema) — half_life_days NOT NULL (no DEFAULT 90)
    conn.execute(
        """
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
            half_life_days  INTEGER NOT NULL,
            failure_margin  REAL,
            causal_verified BOOLEAN DEFAULT 0,
            last_validated  TEXT,
            superseded_by   TEXT
        )
        """
    )

    # strategy_outcomes (§6 Schema)
    conn.execute(
        """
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
        )
        """
    )

    # strategy_health (§6 Schema)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS strategy_health (
            strategy_id        TEXT,
            timestamp          TEXT,
            rolling_sharpe_30d REAL,
            rolling_sharpe_90d REAL,
            drawdown_from_hwm  REAL,
            slippage_vs_model  REAL,
            funding_pnl_30d    REAL,
            PRIMARY KEY (strategy_id, timestamp)
        )
        """
    )

    # yield_metrics (§3b Yield Tracking)
    conn.execute(
        """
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
        )
        """
    )

    # gauntlet_calibration (§3b Fix 4)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS gauntlet_calibration (
            metric            TEXT PRIMARY KEY,
            threshold         REAL,
            pass_rate_30d     REAL,
            avg_margin_30d    REAL,
            last_adjusted     TEXT,
            adjustment_reason TEXT
        )
        """
    )

    # launch_config (§4 Launch Mode Schema)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS launch_config (
            config_key TEXT PRIMARY KEY,
            value      TEXT
        )
        """
    )

    # paper_positions / paper_equity (paper engine output, §4 Paper Trading)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS paper_positions (
            strategy_id TEXT,
            instrument  TEXT,
            size        REAL,
            avg_price   REAL,
            updated_at  TEXT,
            PRIMARY KEY (strategy_id, instrument)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS paper_equity (
            strategy_id TEXT,
            t           TEXT,
            equity      REAL,
            pnl         REAL,
            PRIMARY KEY (strategy_id, t)
        )
        """
    )

    # system_metrics — config-light (metric/value/recorded_at/context), only if absent.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS system_metrics (
            metric      TEXT,
            value       REAL,
            recorded_at TEXT,
            context     TEXT
        )
        """
    )

    # Seeds — INSERT OR IGNORE so operator edits and re-runs are safe.
    for key, value in (
        ("launch_mode", "paper_only"),
        ("researcher_prompt_version", "v2"),
        ("code_reviewer_prompt_version", "v1"),
    ):
        conn.execute(
            "INSERT OR IGNORE INTO launch_config (config_key, value) VALUES (?, ?)",
            (key, value),
        )
    for mode, weight in (
        ("new_hypothesis", 0.5),
        ("variation", 0.35),
        ("combination", 0.15),
    ):
        conn.execute(
            "INSERT OR IGNORE INTO research_allocation (mode, weight) VALUES (?, ?)",
            (mode, weight),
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


def _m011_paper_equity_funding(conn: sqlite3.Connection) -> None:
    """paper_equity.funding — per-bar signed funding cash flow (USD).

    The paper L2 funding-bleed monitor needs the REAL funding cash flows
    separately from total equity deltas (price PnL + funding - costs); without
    a dedicated column feed_l2_monitors could only diff equity, reporting the
    wrong sign/magnitude and never breaching funding_bleed_monthly. Idempotent.
    """
    cols = _table_columns(conn, "paper_equity")
    if "funding" not in cols:
        conn.execute("ALTER TABLE paper_equity ADD COLUMN funding REAL")


def _m012_phase3_execution_tables(conn: sqlite3.Connection) -> None:
    """Phase 3 execution tables (migration 12, KUBERA_V2_DESIGN.md §2b lines 1222-1267).

      - orders: the order state machine's ledger. cloid is the client-generated
        idempotent order ID (SHA256(strategy_id||intent_seq)), persisted BEFORE
        send (§2b rule 1). state/side/order_type are CHECK-constrained to the
        design's enum values, matching the capital_allocation.status precedent
        from migration 9.
      - reconciliation_log: one row per startup/5-min reconciliation pass that
        finds a ledger/exchange mismatch (§2b Position Reconciliation).

    Both CREATEs are IF NOT EXISTS, so re-running is a no-op.
    """
    conn.execute(
        """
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
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS reconciliation_log (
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
    )


def _m013_data_requests(conn: sqlite3.Connection) -> None:
    """Phase 3 Data Team request pipeline (migration 13, KUBERA_V2_DESIGN.md
    §1 lines 700-742).

      - data_requests: the researcher -> Data Agent request queue. A request
        carries the exact required-column schema (JSON), coverage (frequency,
        market, min_start_date) and source hints so the Data Agent can build
        the right dataset without guessing. status is CHECK-constrained to the
        design enum (pending | building | qa | available | failed), matching
        the orders.state precedent from migration 12. blocked_strategies
        defaults to '[]' so duplicate submissions can json_insert into it
        (design lines 818-846: duplicates bump priority + append, never
        re-enqueue).

    The CREATE is IF NOT EXISTS, so re-running is a no-op.
    """
    conn.execute(
        """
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
        )
        """
    )


def _m014_catalog_adoption_and_recon_strategy_id(conn: sqlite3.Connection) -> None:
    """Migration 14 (board #22), two parts:

      (a) ADOPT data_catalog + listings into the numbered flow. Both were
          created lazily by datax/catalog.py::ensure_schema (commit 521ce85)
          — invisible to schema_version and absent from fresh ledgers until
          `kub market add` happened to run. Schemas below are copied EXACTLY
          from datax/catalog.py (which now points here as the source of
          truth). CREATE TABLE IF NOT EXISTS — existing DBs whose tables
          were lazily created (possibly with rows) are unaffected.
      (b) reconciliation_log.strategy_id (nullable TEXT, column-guarded).
          Migration 12's table has market but no strategy_id, so same-market
          positions across sub-accounts were indistinguishable in the audit
          log. execution/reconciler.py (#24) keys episodes on
          (strategy_id, market) at runtime once this column exists — its
          INSERT already carries the column conditionally, nothing to change
          there. Also formalizes #24's episode-lifecycle columns
          (resolution, paged_delta_usd) by calling its own idempotent
          ensure_episode_schema, so fresh/migrated ledgers don't depend on a
          reconciliation pass having run. Import is function-local:
          execution.reconciler imports orchestrator.alerts, so a module-scope
          import here would create an import cycle at package-init time.
    """
    conn.execute(
        """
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
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS listings (
            market       TEXT NOT NULL,
            venue        TEXT NOT NULL,
            listed_at    TEXT NOT NULL,
            delisted_at  TEXT,
            PRIMARY KEY (market, venue, listed_at)
        )
        """
    )
    if "strategy_id" not in _table_columns(conn, "reconciliation_log"):
        conn.execute(
            "ALTER TABLE reconciliation_log ADD COLUMN strategy_id TEXT")
    from execution.reconciler import ensure_episode_schema
    ensure_episode_schema(conn)


def _m015_applied_fills(conn: sqlite3.Connection) -> None:
    """Migration 15 (board #28): applied_fills — durable per-fill ledger so
    fill application is idempotent across process restarts.

    Bug: execution/risk_wiring.py::_apply_fill_to_orders applied fills
    ADDITIVELY (prior_filled + new); execution/ws_listener.py's
    _seen_fill_tids replay-dedup is in-memory only (lost on restart); and
    execution/resolver.py's startup resolver writes orders.filled_size
    ABSOLUTELY from a REST query (rule 2). A restart mid-partial-fill (e.g.
    6 of 10 units filled, order still resting) let the resolver set
    filled_size=6 from REST, then a WS snapshot replay re-delivered the
    already-applied tid — the additive path double-counted it (6+6=12),
    slipping a bogus partial->filled transition past the guard meant to
    catch that, leaving the remaining 4 units unmanaged and eventually
    tripping a false reconciler halt.

    applied_fills(cloid, tid) is the durable, cross-restart fill-dedup key:
    every observed fill is INSERT OR IGNORE'd here before being applied, and
    orders.filled_size / avg_fill_px / fees_paid are DERIVED (SUM / notional-
    weighted average) from this table rather than accumulated incrementally
    — replaying the same tid is then a true no-op. See execution/
    risk_wiring.py's module docstring for the REST-absolute-vs-WS-additive
    precedence this establishes.

    CREATE TABLE IF NOT EXISTS — re-running is a no-op.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS applied_fills (
            cloid   TEXT NOT NULL,
            tid     TEXT,
            size    REAL NOT NULL,
            px      REAL,
            fee     REAL DEFAULT 0,
            ts      TEXT,
            PRIMARY KEY (cloid, tid)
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
    (10, "Phase 2: research_allocation, experience_store, forbidden_directions, "
         "factor_registry, factor_correlations, lessons, strategy_outcomes, "
         "strategy_health, yield_metrics, gauntlet_calibration, launch_config, "
         "paper_positions, paper_equity, system_metrics "
         "(KUBERA_V2_DESIGN.md §3/§3b/§4/§6)",
         _m010_phase2_tables),
    (11, "paper_equity.funding — per-bar signed funding cash flow (USD), so "
         "the L2 funding-bleed monitor reads real funding not equity deltas "
         "(KUBERA_V2_DESIGN.md §4 Paper Trading)",
         _m011_paper_equity_funding),
    (12, "Phase 3: orders + reconciliation_log (KUBERA_V2_DESIGN.md §2b "
         "lines 1222-1267 — order state machine + position reconciliation)",
         _m012_phase3_execution_tables),
    (13, "Phase 3: data_requests (KUBERA_V2_DESIGN.md §1 lines 700-742 — "
         "Data Team request pipeline, P3-DAG-1)",
         _m013_data_requests),
    (14, "Phase 3: adopt data_catalog + listings into the numbered flow "
         "(previously lazy via datax/catalog.py::ensure_schema) + "
         "reconciliation_log.strategy_id, resolution, paged_delta_usd "
         "(board #22 / #24 episode lifecycle)",
         _m014_catalog_adoption_and_recon_strategy_id),
    (15, "Phase 3: applied_fills — durable per-fill ledger for idempotent "
         "fill application across restarts (board #28)",
         _m015_applied_fills),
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
