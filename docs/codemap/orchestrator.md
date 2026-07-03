# codemap: orchestrator/
generated from 071484e by scripts/codemap.py — regen after merges; if HEAD has moved far past this hash, regenerate before trusting.

## orchestrator/__init__.py
- `def _gen_id(prefix) -> str`
- `def _now() -> str`
- `def register_agent(agent_id, role, daily_token_budget=500000, daily_signal_quota=None) -> None` — Register a new agent. Role determines which queue they pull from.
- `class BudgetExceeded(Exception)`
- `def check_and_reserve_budget(agent_id, estimated_tokens) -> None` — Call BEFORE dispatching an agent. Raises if budget exceeded.
- `def record_token_usage(agent_id, tokens) -> None` — Record actual token spend. Call after agent returns.
- `def check_signal_quota(researcher_id) -> None` — Researchers have a daily signal quota to prevent spray-and-pray.
- `def submit_signal(signal, strategy_py_content=None, prelim_backtest_result=None) -> tuple[bool, str, list[ValidationResult]]` — Researcher submits a signal. Runs mechanical validation immediately.
- `def reject_signal(signal_id, rejected_by, stage, category, reasoning, suggested_fix=None, resubmission_allowed=True) -> str`
- `def _transition_signal(signal_id, from_status, to_status, actor, reasoning) -> None`
- `def pending_qsd_review() -> list[dict]` — Signals awaiting QSD review (passed structural, need judgment).
- `def pending_implementation() -> list[dict]` — QSD-approved signals awaiting Tech implementation.
- `def pending_human_signoff() -> list[dict]` — Strategies that passed all agent gates and need human to promote to live.
- `def human_approve_live(strategy_id, human_name, notes) -> None` — The ONLY way a strategy reaches 'live' stage. Must be called by a human,

## orchestrator/agent_runtime.py
> P0.6 — the single Claude Agent SDK wrapper.
- `class SessionResult()`
- `def _build_pretool_firewall(allowed_tools)` — Build a PreToolUse hook that denies any tool not in `allowed_tools`.
- `def run_agent_session(role, prompt, *, model, allowed_tools=(), mcp_servers=None, max_turns=30, max_budget_usd, system_prompt=None, output_schema=None, cwd=ROOT, timeout_s=1800) -> SessionResult` — Run one Agent SDK session and collapse its ResultMessage to a

## orchestrator/agent_tools.py
> P0.6 — typed researcher submit tool for the Agent SDK.
imports: datax.requests, orchestrator, orchestrator.ledger, research.submit
- `async def submit_signal_tool(args) -> dict[str, Any]`
- `async def submit_strategy_tool(args) -> dict[str, Any]`
- `async def request_data_tool(args) -> dict[str, Any]`
- `def _get_submit_session()`
- `def reset_submit_session(session_id=None) -> None` — Start a fresh pre-flight session (call at the top of each researcher
- `def build_researcher_mcp_server()` — Create the in-process SDK MCP server exposing the researcher submit

## orchestrator/alerts.py
> Alert routing skeleton.
imports: orchestrator
- `def _channel_healthchecks_fail(severity, title, body) -> None` — Emit a Healthchecks.io fail-ping for critical alerts only.
- `def alert(severity, title, body) -> None` — Route an alert to all registered channels.

## orchestrator/cli.py
> kub CLI: the toolbox Claude Code subagents operate via bash tool calls.
imports: datax, datax.catalog, orchestrator, orchestrator.ledger, paper.engine, research, scripts, tests.bench_seeded.harness
- `def _ok(msg)`
- `def _err(msg, code=1)`
- `def _load_json(path)`
- `def cmd_init(args)`
- `def cmd_agent_register(args)`
- `def cmd_agent_list(args)`
- `def cmd_signal_submit(args)`
- `def cmd_signal_list(args)`
- `def cmd_signal_show(args)`
- `def cmd_signal_approve(args)`
- `def cmd_signal_reject(args)`
- `def cmd_strategy_list(args)`
- `def cmd_strategy_show(args)`
- `def _log_operator_event(conn, type_, target, payload) -> None` — Write an events_log row with actor='operator'.
- `def cmd_strategy_pause(args)`
- `def cmd_strategy_reduce(args)`
- `def cmd_strategy_retire(args)`
- `def cmd_allocation_adjust(args)`
- `def cmd_gauntlet_threshold(args)`
- `def cmd_halt(args)`
- `def cmd_resume(args)`
- `def cmd_human_approve_live(args)` — Promote live_pending_signoff -> live_real. Human-only.
- `def cmd_research_weights(args)` — Show research_allocation weights, or operator-recompute them (M17:
- `def cmd_paper_status(args)` — Per-strategy paper track record + §4 ramp signoff-eligibility.
- `def cmd_strategy_signoff(args)` — The human paper->live gate. Refuses unless the strategy is
- `def cmd_market_add(args)` — flow #6 (KUBERA_V2_DESIGN.md §10c): `kub market add DOGE-PERP` —
- `def cmd_lessons(args)`
- `def cmd_ledger_stats(args)`
- `def cmd_ledger_transitions(args)`
- `def build_parser()`
- `def main()`

## orchestrator/coordination.py
> Honker coordination backbone for Kubera v2 (KUBERA_V2_DESIGN.md §0).
imports: orchestrator
- `def backend() -> str` — Active coordination backend: 'honker' or 'polling' (default 'polling').
- `class Coordination()` — Wraps a honker Database over the kubera ledger.db.
    - `def __init__(self, path)`
    - `def queue(self, name)` — Look up one of the configured dispatch queues by name.
    - `def close(self) -> None`
    - `def process_job(self, job, fn, idempotency_table, idempotency_key) -> bool` — Run `fn` for one claimed `job` under the corrected worker contract.
    - `def notify_risk_alert(self, tx, payload) -> None` — Fire a low-latency risk-alert wake on the configured channel inside
    - `def notify_circuit_breaker(self, tx, payload) -> None` — Fire a circuit-breaker wake inside the firing transaction. Per design
    - `def listen(self, channel)` — Async iterator of Notifications on `channel` (e.g. risk_alerts,
    - `def register_cron(self) -> Scheduler` — Register the recurring tasks from KUBERA_V2_DESIGN.md §0 and return

## orchestrator/dashboard.py
> Dashboard: live observability of the firm.
imports: orchestrator, orchestrator.ledger, orchestrator.scheduler
- `def api_state()`
- `def api_transitions()`
- `def api_sessions()`
- `def api_rejections()`
- `def api_paper_pnl()` — Aggregate paper fills into a time series for the chart.
- `def api_paper_portfolio()` — Paper portfolio view: per-strategy live equity from flint serve +
- `def api_strategy_equity_history(strategy_id)` — Proxy flint's /api/v1/paper/<session_id>/equity-history for a strategy,
- `def api_killed_sessions()` — Recent paper sessions that were killed (orphan cleanup, manual,
- `def api_kill_session()` — Kill a live paper session via flint serve + record it in
- `def api_force_tick()` — Manually fire a scheduler tick. Returns immediately; tick runs async
- `def api_strategy_detail(strategy_id)` — Return strategy row + parent signal artifact + strategy.py + prelim
- `def api_signal_detail(signal_id)` — Per-signal breakdown — mirror of /api/strategy/<id> but for the
- `def api_human_approve()` — The one mutation: promote a live_pending_signoff strategy to live_real.
- `def index()`
- `def main()`

## orchestrator/deadman.py
> External deadman / heartbeat integration — Healthchecks.io leg 2.
- `def enabled() -> bool` — Return True when HEALTHCHECKS_PING_URL is configured.
- `def ping(kind='success') -> bool` — Send a heartbeat ping to Healthchecks.io.

## orchestrator/flint_bridge.py
> Kubera ↔ Flint integration bridge — Phase A-4 lean.
- `def apply_flint_migrations(ledger_path) -> None` — Add bridge-specific columns to ledger tables. Idempotent.
- `def _parse_market_from_universe(universe) -> str` — Extract the first XXX-PERP from a universe specification.
- `def _parse_markets_from_universe(universe) -> list[str]` — Extract ALL XXX-PERP markets from a universe specification, in order.
- `def _date_to_ts(date_str) -> int`
- `def _read_candles(conn, market, resolution_s, start_ts, end_ts) -> list` — Read candles for (market, resolution) in [start_ts, end_ts] from a
- `def _read_funding_rates(conn, venue, market, start_ts, end_ts) -> list` — Read venue-specific funding rates from a read-only DuckDB connection.
- `def run_backtest(strategy_path, config) -> dict` — Run a Flint backtest on the given strategy file and return Kubera-shaped metrics.
- `def run_walk_forward(strategy_path, config, n_folds=5) -> dict` — Real walk-forward analysis: divide [start_date, end_date] into N
- `def _http_post_json(url, payload, timeout=120) -> dict` — Minimal JSON POST. Raises RuntimeError with a useful message on failure.
- `def _http_get_json(url, timeout=30) -> dict`
- `def start_paper(strategy_path, config) -> str` — Start a Flint paper session and return its session_id.
- `def list_flint_paper_session_ids(api_base=_DEFAULT_FLINT_API_BASE) -> Optional[set[str]]` — List all paper session_ids Flint currently knows about.
- `def stop_flint_paper(session_id, api_base=_DEFAULT_FLINT_API_BASE, kill=False) -> bool` — Stop or kill a Flint paper session. kill=True closes positions first.
- `def poll_paper_fills(venue_paper_id, since, *, api_base=None, store_path=_DEFAULT_FLINT_STORE_PATH) -> list[dict]` — Return Kubera-shaped fills closed strictly after `since`.
- `def poll_live_fills(venue_live_id, since, store_path=_DEFAULT_FLINT_STORE_PATH) -> list[dict]` — Same shape as poll_paper_fills, but reads Flint's live_fills table.
- `def deploy_live(strategy_path, config) -> str` — Scaffold only.

## orchestrator/galea_bridge.py
> Galea observability bridge for Kubera scheduler.
imports: orchestrator.ledger
- `def _get_client()`
- `def _now_iso() -> str`
- `def _safe_emit(event) -> Optional[dict]`
- `class TickTrace()`
    - `def __init__(self, trace_id, parent_event_id)`
- `def tick_started(tick_number, mock) -> Optional[TickTrace]`
- `def tick_completed(tick, summary) -> None`
- `def _trigger_investigation(trace_id) -> None` — POST to /v1/traces/{trace_id}/summarize to auto-trigger a Galea
- `class SessionTrace()`
    - `def __init__(self, trace_id, run_id, event_id)`
- `def session_started(tick, role, agent_id, session_id, prompt_preview='', reason='') -> Optional[SessionTrace]`
- `def session_completed(session, role, agent_id, exit_code, tokens_used=0, artifacts=None, notes='', cost_usd=0.0, duration_ms=0, num_turns=0, stop_reason='', model_usage=None) -> None`
- `def researcher_output(session, agent_id) -> None` — Query ledger for signals this researcher just produced and emit tool events.
- `def reviewer_output(session, qsd_id) -> None` — Query ledger for signals this reviewer just processed and emit tool events.
- `def tech_output(session, produced, failed) -> None` — Emit tool events for each strategy produced or failed by tech.
- `def backtest_completed(session, strategy_id, signal_id, oos_sharpe, walk_forward_sharpe, max_drawdown_pct=0.0, venue_paper_id=None) -> None`
- `def promotion(tick, strategy_id, from_stage, to_stage, rule_id) -> None`
- `def signal_rejected(session, signal_id, category, reasoning, rejected_by) -> None`
- `def signal_approved(session, signal_id, approved_by) -> None`
- `def paper_fills_polled(tick, strategy_id, fills_count, paper_pnl_usd) -> None`
- `def ensure_project() -> bool`
- `def ensure_priorities() -> bool`
- `def request_live_signoff(strategy_id, strategy_name, paper_pnl, paper_sharpe, paper_days, *, trace_id=None, run_id=None) -> dict[str, Any]` — Ask Galea whether a strategy can be promoted to live_real.

## orchestrator/galea_ledger.py
> Galea-instrumented ledger wrappers.
imports: orchestrator, orchestrator.ledger, orchestrator.scheduler
- `def _now_iso() -> str`
- `def _get_trace_context() -> dict[str, str | None]` — Pull the current tick/session trace IDs from galea_bridge.
- `def _emit_tool_event(tool_id, agent_id, metadata, *, trace_id=None, run_id=None, parent_id=None) -> None` — Emit a Galea tool_called event. Soft-fail: never raises.
- `def submit_signal(signal, strategy_py_content=None, prelim_backtest_result=None, *, trace_id=None, run_id=None, parent_id=None) -> tuple[bool, str, list]` — Drop-in wrapper around orchestrator.submit_signal that emits a
- `def update_signal_status(signal_id, new_status, actor, reasoning='', *, trace_id=None, run_id=None, parent_id=None) -> None` — Wrap the signal status transition so Galea sees approve/reject
- `def advance_strategy_stage(strategy_id, from_stage, to_stage, actor='auto_promoter', rule_id=None, *, trace_id=None, run_id=None, parent_id=None) -> None` — Wrap a strategy stage promotion so Galea sees the transition.
- `def start_session(role, prompt, agent_id=None, *, trace_id=None, run_id=None, parent_id=None) -> int` — Drop-in wrapper around scheduler.start_session that emits a
- `def end_session(session_id, exit_code, tokens_used=0, artifacts=None, notes='', *, trace_id=None, run_id=None, parent_id=None) -> None` — Drop-in wrapper around scheduler.end_session that emits a
- `def record_paper_fill(strategy_id, instrument, side, size, fill_price, filled_at, pnl_contribution_usd, is_mock=True, *, trace_id=None, run_id=None, parent_id=None) -> None` — Insert a paper_fills row and emit a Galea tool_called event.

## orchestrator/ledger.py
- `def _connect(path) -> sqlite3.Connection` — Open a ledger connection with the standard pragmas (P0.3).
- `def apply_killed_sessions_migration(path) -> None` — Creates `killed_sessions` so we can audit which paper sessions were
- `def record_killed_session(path, *, session_id, strategy_id, strategy_name, market, venue, initial_capital, final_equity, final_pnl, total_trades, killed_by, reason=None, killed_at=None) -> None` — Inserts or replaces one row in killed_sessions. `killed_at` defaults
- `def apply_session_agent_id_migration(path) -> None` — Adds `sessions.agent_id TEXT` so we can attribute each session to a
- `def apply_strategy_name_migration(path) -> None` — Adds `strategies.strategy_name TEXT` so Tech can persist the
- `def apply_phase_a1_migration(path) -> None` — Phase A-1 (2026-04-21): direct-code submission columns.
- `def init_ledger(path=None, seed_rules=True) -> None`
- `def ledger(path=None)`

## orchestrator/migrations.py
> Numbered migration runner + schema_version (P0.4).
imports: execution.reconciler
- `def _utcnow() -> str`
- `def _table_columns(conn, table) -> set[str]`
- `def _m001_flint_columns(conn) -> None` — strategies.{venue_paper_id, venue_live_id, last_paper_poll_ts};
- `def _m002_phase_a1_signal_columns(conn) -> None` — signals.{strategy_py_path, prelim_backtest_path}.
- `def _m003_strategy_name(conn) -> None` — strategies.strategy_name. (was apply_strategy_name_migration)
- `def _m004_session_agent_id(conn) -> None` — sessions.agent_id. (was apply_session_agent_id_migration)
- `def _m006_sdk_session_columns(conn) -> None` — sessions.{cost_usd, session_sdk_id, model} (P0.6).
- `def _m007_spans(conn) -> None` — spans table + index on trace_id (P0.7, KUBERA_V2_DESIGN.md §8).
- `def _m009_phase1_tables(conn) -> None` — Phase 1 schema tables (migration 9, KUBERA_V2_DESIGN.md §3b/§2/§4).
- `def _m008_fee_schedule_and_risk_limits(conn) -> None` — fee_schedule + risk_limits tables (P0.8, KUBERA_V2_DESIGN.md §4 + §2).
- `def _m010_phase2_tables(conn) -> None` — Phase 2 schema tables (migration 10, KUBERA_V2_DESIGN.md §3/§3b/§4/§6).
- `def _m005_killed_sessions(conn) -> None` — killed_sessions table. (was apply_killed_sessions_migration)
- `def _m011_paper_equity_funding(conn) -> None` — paper_equity.funding — per-bar signed funding cash flow (USD).
- `def _m012_phase3_execution_tables(conn) -> None` — Phase 3 execution tables (migration 12, KUBERA_V2_DESIGN.md §2b lines 1222-1267).
- `def _m013_data_requests(conn) -> None` — Phase 3 Data Team request pipeline (migration 13, KUBERA_V2_DESIGN.md
- `def _m014_catalog_adoption_and_recon_strategy_id(conn) -> None` — Migration 14 (board #22), two parts:
- `def _m015_applied_fills(conn) -> None` — Migration 15 (board #28): applied_fills — durable per-fill ledger so
- `def _ensure_schema_version_table(conn) -> None`
- `def current_version(conn) -> int` — Highest applied migration version, or 0 if none / table missing.
- `def run_migrations(conn) -> list[int]` — Apply every migration with version > current max, each in its own

## orchestrator/scheduler.py
> Scheduler: the across-time autonomy loop.
imports: execution, learn, orchestrator, orchestrator.agent_runtime, orchestrator.agent_tools, orchestrator.coordination, orchestrator.ledger, paper, research
- `def _firm_root() -> Path` — Canonical firm root, resolved at call time from orchestrator.FIRM_ROOT
- `def log(msg) -> None`
- `def _honker_enabled() -> bool`
- `def _get_coordination()` — Open a fresh Coordination over the (call-time-resolved) ledger path.
- `def _honker_startup() -> None` — Scheduler-startup hook: when honker is enabled, register the design's
- `def _honker_drain_wake(coord) -> int` — Claim+ack every pending wake job (the tick is the executor; the wake job
- `def _honker_enqueue_wake(coord, reason) -> None` — Enqueue a wake job so the next tick fires sooner. Best-effort.
- `def _honker_publish_tick(coord, summary) -> None` — Publish a per-tick summary to the durable events stream. Best-effort.
- `def start_session(role, prompt, agent_id=None) -> int` — Open a session row. Phase A polish (2026-04-22): agent_id is now
- `def end_session(session_id, exit_code, tokens_used=0, artifacts=None, notes='', cost_usd=None, session_sdk_id=None, model=None) -> None`
- `def run_claude_headless(prompt, allowed_tools, max_turns=30, cwd=ROOT) -> tuple[int, str]` — Spawn `claude -p <prompt>` with scoped tools. Returns (exit_code, stdout).
- `def run_claude_headless_sdk(role, prompt, allowed_tools, max_turns=30, cwd=ROOT, mcp_servers=None, max_budget_usd=5.0, system_prompt=None) -> tuple[int, str, 'object']` — SDK-backed replacement for run_claude_headless (P0.6, agent_backend='sdk').
- `def _spawn_claude_headless(prompt, allowed_tools, max_turns=30, cwd=ROOT) -> subprocess.Popen` — Like run_claude_headless but returns the Popen instead of blocking.
- `def _parse_claude_tokens(stdout) -> int` — Extract effective token burn from claude -p --output-format json stdout.
- `def _parse_claude_session_meta(stdout) -> dict` — Extract rich session metadata from claude -p --output-format json stdout.
- `def mock_run_researcher(researcher_id) -> dict` — Pretend a researcher session happened. Submit a plausible signal directly.
- `def _mock_solana_signal(rid, theme, is_good) -> dict`
- `def _mock_equity_signal(rid, theme, is_good) -> dict`
- `def mock_run_qsd(qsd_id) -> dict` — Review every signal in under_review. Reject with ~80% rate, approve the rest.
- `def mock_run_tech() -> dict` — Take an approved signal, 'implement' it, create a Strategy in backtested stage.
- `def _resolve_paper_config(signal, flint_api_base) -> dict` — Build the paper_config dict for flint_bridge.start_paper from a signal.
- `def fetch_data_freshness(flint_api_base='http://127.0.0.1:8000', timeout_s=2.0) -> dict | None` — Return flint's /api/v1/data/freshness payload, or None if unreachable.
- `def _signal_target_markets(signal) -> set[str]` — Best-effort market extraction from signal.universe.specification.
- `def is_signal_market_fresh(signal, freshness_payload, max_age_s=86400) -> bool` — Gate: would the bridge's backtest run on actually-fresh data?
- `def fetch_correlation_matrix(markets, flint_api_base='http://127.0.0.1:8000', resolution_s=3600, days=30, timeout_s=4.0) -> dict | None` — Fetch flint's correlation matrix across `markets`. Returns the
- `def compute_correlation_to_paper_book(new_market, book_markets, flint_api_base='http://127.0.0.1:8000') -> dict | None` — Compute correlation of `new_market` against each market currently
- `def _market_from_signal_payload(payload) -> str | None` — Extract the trading market from a signal dict's universe.specification.
- `def current_paper_book_markets() -> list[str]` — Read the markets backing currently paper-trading strategies. Pulls
- `def start_optimize_run(code, market, flint_api_base='http://127.0.0.1:8000', trials=20, metric='sharpe_ratio', timeout_s=5.0) -> str | None` — Submit an Optuna study to flint. Returns run_id or None on failure.
- `def fetch_optimize_results(run_id, flint_api_base='http://127.0.0.1:8000', timeout_s=60.0, poll_interval_s=2.0) -> dict | None` — Poll flint for optimization results until completed or timeout.
- `def optimize_marginal_strategy(code, market, current_sharpe, marginal_band=(0.6, 1.0), improvement_min=0.2, flint_api_base='http://127.0.0.1:8000', trials=20, optimize_timeout_s=60.0) -> dict | None` — If `current_sharpe` is in the marginal band [low, high], run flint's
- `def real_run_tech(store_path='./data/flint.duckdb', bt_window_override=None, flint_api_base='http://127.0.0.1:8000', max_signals_per_tick=3) -> dict` — Take approved signals, run them through the Flint bridge, file results.
- `def auto_promote() -> list[dict]` — Apply promotion_rules to strategies. Returns list of promotions made.
- `def _meets_rule(strat, rule) -> bool`
- `def tick_paper_trading(mock_mode=True) -> int` — Advance MOCK paper + live_simulated strategies by one 'day' of simulated PnL.
- `def _real_tick_paper_trading(store_path='./data/flint.duckdb') -> int` — Real-mode: for each strategy with venue_paper_id, poll Flint for new fills.
- `def recover_crashed_sessions() -> int` — Close sessions that never ended — residue from a scheduler crash or
- `def reconcile_orphan_paper_sessions(flint_api_base='http://127.0.0.1:8000') -> int` — Kill any Flint paper session that Kubera doesn't own. Run at scheduler startup.
- `def _log_pipeline_event(conn, strategy_id, payload) -> None`
- `def _mock_research_dispatch(conn, mode, rng) -> dict` — MOCK researcher dispatch: synthesize one trivially-valid strategy with NO
- `def run_research_tick(conn, *, rng=None, mock=True, dispatch_researcher=None, gauntlet_runner=None, fill_source=None, run_preflight=True) -> dict` — One research-loop pass over `conn` (caller-owned; a temp ledger in tests).
- `def _ensure_experience_entry(conn, strategy_id) -> bool` — Ensure a near-miss experience_store row exists for `strategy_id` so it
- `def force_tick() -> dict` — Synchronous wrapper around tick(mock=False) so the dashboard's
- `def tick(mock=False, simulated_days_per_tick=1, _galea_tick=None) -> dict` — One scheduler iteration. Returns a summary of what happened.
- `def loop(interval, mock, max_ticks=None, simulated_days_per_tick=1)` — Main daemon loop. Ctrl-C or creating firm/HALT stops it.
- `def main()`

## orchestrator/secrets.py
> P3-SEC — secrets runtime for orchestrator/executor processes ONLY
imports: orchestrator
- `class SecretsUnavailable(RuntimeError)` — Raised when required secrets are missing from both the process env
- `def _read_env_file(path) -> dict[str, str]` — Parse a simple KEY=VALUE env file (one per line, '#' comments and
- `def load_secrets(required=REQUIRED_SECRETS, env_file=None, env=None, halt_file=None) -> dict[str, str]` — Ensure `required` secret env vars are available; return them as a
- `def check_key_expiry(key_expires_at, now=None, key_label='HL API wallet agent key', halt_file=None) -> Optional[dict]` — Alert on an approaching or passed HL API wallet expiry (impl plan
- `def _main(argv=None) -> int` — Operator entrypoint: `python -m orchestrator.secrets <verify|check-expiry>`.

## orchestrator/seeds.py
> Default seed data for fee_schedule and risk_limits tables (P0.8).
- `def seed_defaults(conn) -> None` — Insert default fee_schedule and risk_limits rows (idempotent).

## orchestrator/spans.py
> P0.7 — trace/span hierarchy (KUBERA_V2_DESIGN.md §8 OBSERVABILITY).
imports: orchestrator, orchestrator.ledger
- `def _gen_span_id() -> str`
- `def _gen_trace_id() -> str`
- `def _insert_span(span_id, trace_id, parent_span_id, operation, *, session_id=None, metadata=None) -> None`
- `def start_trace(operation, metadata=None) -> str` — Open a new trace and its root span. Returns the trace_id.
- `def start_span(trace_id, operation, parent_span_id=None, *, session_id=None, metadata=None) -> str` — Open a span within `trace_id`. Returns the span_id. `parent_span_id`
- `def end_span(span_id, status='ok', cost_usd=None, tokens_in=None, tokens_out=None) -> None` — Close a span: stamp ended_at, record status + cost + token counts.
- `def span(trace_id, operation, parent=None, *, session_id=None, metadata=None)` — Context-manager that opens a span, yields its span_id, and closes it.

## orchestrator/spend_breaker.py
> P0.7 — hard spend breaker (KUBERA_V2_DESIGN.md §7 THROUGHPUT, audit H5).
imports: orchestrator
- `def _firm_root() -> Path` — Canonical firm root, resolved at call time (orchestrator.FIRM_ROOT —
- `def _halt_file() -> Path`
- `def _today_prefix() -> str`
- `def _today_aggregates() -> tuple[float, int]` — (spend_today_usd, sessions_today) from the sessions table for today.
- `def breaker_status() -> dict` — Snapshot of today's spend/session aggregates vs. the configured limits.
- `def _trip(spend_today, sessions_today, spend_limit, sessions_limit) -> None` — Touch HALT (halts dispatch system-wide) and page the operator.
- `def check_and_record(cost_usd) -> bool` — Deterministic pre-dispatch check. Adds the pending `cost_usd` of the
- `def queue_has_room(queue_name, depth, cap=None) -> bool` — Queue-depth cap (§7): a bug that floods a queue trips the cap, not the
- `def should_block_dispatch() -> bool` — True if dispatch must be refused: HALT present (the breaker already

## orchestrator/strategy_config.py
> Centralized strategy configuration.
- `def load_config(*, force_reload=False) -> dict[str, Any]` — Load and cache the YAML config. Pass force_reload=True in tests.
- `def _validate(cfg) -> None`
- `def allowed_venues() -> list[str]`
- `def blocked_venues() -> list[str]`
- `def is_venue_allowed(venue) -> bool`
- `def default_paper_config() -> dict[str, Any]` — Returns a fresh dict suitable for passing to flint_bridge.start_paper.
- `def hourly_throttle_seconds() -> int`
- `def daily_signal_quota() -> int`
- `def coordination_backend() -> str` — Coordination backbone selector: 'honker' or 'polling'.
- `def spend_breaker_limits() -> tuple[float, int]` — Hard-spend-breaker limits (KUBERA_V2_DESIGN.md §7, audit H5).
- `def queue_depth_cap() -> int` — Max pending items per queue (KUBERA_V2_DESIGN.md §7). Default 20.
- `def agent_backend() -> str` — Real-mode agent dispatch backend: 'subprocess' or 'sdk'.

## orchestrator/validators.py
imports: orchestrator
- `class ValidationResult()`
- `def _load_schema(name) -> dict`
- `def _check_venue_allowlist(signal, failures) -> None` — Second-pass venue check against strategy_config.yaml.
- `def validate_signal_structure(signal) -> Tuple[bool, list[ValidationResult]]` — Run all structural checks on a signal. Returns (all_passed, failures).
- `def validate_strategy_structure(strategy) -> Tuple[bool, list[ValidationResult]]` — Structural checks on a strategy before human signoff gate.
