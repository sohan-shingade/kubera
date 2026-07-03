# codemap: research/
generated from 071484e by scripts/codemap.py — regen after merges; if HEAD has moved far past this hash, regenerate before trusting.

## research/__init__.py
> Kubera v2 Phase 2 research layer (KUBERA_V2_DESIGN.md §3/§3b).

## research/calibration.py
> Researcher gauntlet calibration block (KUBERA_V2_DESIGN.md §3b Fix 3).
- `def _pct(n, total) -> str`
- `def _load_threshold(conn, limit_id) -> float | None`
- `def _fmt_threshold(value) -> str`
- `def build_calibration_context(conn) -> str` — Build the gauntlet-awareness block from gauntlet_results (last 30 days).
- `def _format_calibration(conn, total, counts, avg_sharpe, fm, near_misses) -> str`

## research/code_review.py
> Code Reviewer (E6, KUBERA_V2_DESIGN.md §4) — code review, NOT market review.
imports: orchestrator.agent_runtime
- `class Finding()` — One structured code-review finding.
    - `def to_dict(self) -> dict[str, Any]`
- `def _strategy_source(strategy) -> str` — Resolve the strategy's Python source text.
- `def _parse(source) -> Optional[ast.AST]`
- `def _strip_docstrings_and_comments(source) -> str` — Return the source with comments and docstrings removed.
- `def detect_look_ahead(source) -> list[Finding]` — Flag constructs that read future bars relative to the decision bar.
- `def detect_data_snooping(source) -> list[Finding]` — Flag peeking at the evaluation set / using global (future-aware) stats.
- `def check_survivorship(conn, strategy) -> list[Finding]` — Cross-ref the strategy against the point-in-time `listings` table.
- `def _read_columns(source) -> set[str]` — Best-effort set of dataframe column names the strategy reads.
- `def check_data_dependency(conn, strategy) -> list[Finding]` — Cross-ref the strategy's data dependencies against catalog quality_notes.
- `def _catalog_quality_notes(conn, data_sources) -> dict[str, str]` — Return {source: quality_notes} from a catalog table if one exists.
- `def deterministic_findings(conn, strategy) -> list[Finding]` — Run every deterministic detector and return the combined findings.
- `def run_code_review(conn, strategy, *, run_llm=True, max_budget_usd=9.0) -> dict` — Structured code-review verdict for one gauntlet survivor.
- `def _run_llm_review(conn, strategy, *, max_budget_usd) -> Optional[list[Finding]]` — Hermetic LLM review via run_agent_session + code_reviewer_v1.md.
- `def _build_review_prompt(strategy, source) -> str`
- `def _prompt_version(conn) -> str`
- `def _route_failure_to_learn(conn, strategy, findings) -> None` — Record the failure as a strategy_outcomes row for the Learn module.
- `def _is_method_call(node, *names) -> bool`
- `def _negative_arg(call) -> bool`
- `def _is_true(node) -> bool`
- `def _str_const(node) -> Optional[str]`
- `def _has_windowed_base(call) -> bool` — True if the reducer is chained off a rolling/expanding/ewm/groupby base
- `def _reducers_in_windowed_apply(tree) -> set[int]` — ids of _GLOBAL_REDUCERS calls nested inside a windowed .apply(...).
- `def _is_next_row_index(node) -> bool` — True for <something>[i + <positive int>] indexing the NEXT row.
- `def _dedup(findings) -> list[Finding]`

## research/context.py
> Dynamic research-context assembly (KUBERA_V2_DESIGN.md §3).
imports: learn.lessons, research.calibration
- `def get_lessons_for_prompt(conn) -> dict[str, list[dict]]` — Thin indirection over learn.lessons.get_lessons_for_prompt.
- `def _format_lessons(conn) -> str`
- `def _format_forbidden(conn) -> str`
- `def _factor_registry_summary(conn) -> str`
- `def _market_awareness_block(conn) -> str` — Regime + Fear&Greed snapshot.
- `def _capital_constraints(conn) -> str` — Capacity-aware design block (§3 Capacity-Aware Strategy Design).
- `def _mode_section_new(conn) -> str`
- `def _mode_section_variation(conn, source_strategy_id) -> str`
- `def _variation_suggestions(failed_test) -> str`
- `def _mode_section_combination(conn, factor_ids) -> str`
- `def _pair_corr(conn, a, b) -> float | None`
- `def build_dynamic_context(conn, mode, source_strategy_id=None, factor_ids=None) -> str` — Assemble the dynamic user message for a researcher session.

## research/mode_select.py
> Research scheduler — mode selection (KUBERA_V2_DESIGN.md §3, exit box E3).
- `def _now() -> str`
- `def variation_queue_depth(conn) -> int` — Number of eligible near-miss entries available for variation.
- `def _eligible_weights(conn) -> dict[str, float]` — Weights for currently-eligible modes, floor-applied and renormalized.
- `def select_mode(conn, rng) -> str` — Pick a research mode by weighted round-robin. Deterministic given `rng`.
- `def recompute_weights(conn) -> dict[str, float]` — Operator-only monthly weight recompute (§3 rule, audit M17).

## research/preflight.py
> research.preflight — pre-flight sanity check (KUBERA_V2_DESIGN.md §3b Fix 1).
imports: gauntlet, research
- `def _failed(check, detail) -> dict`
- `def _resolve_prelim_sharpe_min(conn) -> float`
- `def _fixture_closes(n=240) -> list[float]` — Deterministic trending fixture with mean-reverting noise, so a
- `def _quick_sharpe(conn, signal, closes, execution_style) -> float` — Quick backtest Sharpe via the SHARED gauntlet engine + cost model.
- `def _keywords(text) -> set[str]`
- `def _forbidden_match(conn, declared_meta) -> str | None` — Exact theme/market match + keyword overlap vs forbidden_directions
- `def run_preflight(conn, strategy_code, declared_meta) -> dict` — Run the six §3b Fix 1 checks. Returns {"preflight":"passed", ...} or a

## research/sandbox.py
> research.sandbox — strategy-code sandbox (KUBERA_V2_DESIGN.md §2b).
- `class SandboxViolation(Exception)` — Raised when strategy code trips the static AST denylist.
- `def check_ast(code, scratch_dir=None) -> None` — Static AST denylist (§2b layer 1). Raises SandboxViolation on any
- `def _is_dunder(name) -> bool` — A dunder identifier/attribute (e.g. __class__, __subclasses__) — these
- `def _check_open(node, scratch) -> None` — open() is allowed ONLY when its literal path argument lives under the
- `def _build_seatbelt_profile(scratch_realpath, *, allow_network) -> str` — macOS Seatbelt (`sandbox-exec`) profile — the process-level backstop
- `def _rlimit_preexec(cpu_seconds, max_open_files)` — Return a preexec_fn applying best-effort POSIX resource limits inside
- `def run_in_sandbox(code, market_data_arrays, scratch_dir, *, timeout=10.0, mode='strategy', allowed_hosts=None, cpu_seconds=None, max_open_files=64) -> dict` — Execute strategy (or Data Agent ETL, `mode="data_agent"`) code in a

## research/submit.py
> research.submit — submit_strategy pre-flight loop (KUBERA_V2_DESIGN.md §3b
imports: orchestrator, research
- `class SubmitSession()` — Per-session pre-flight state. Lives for the duration of one agent
- `def submit_strategy(conn, strategy_code, declared_meta, session) -> dict` — Run pre-flight synchronously. On failure return the structured result
- `def finalize_session(conn, session) -> None` — Record the session's preflight_failures count into system_metrics. Called

## research/variation.py
> Near-miss auto-variation + combination pipeline (KUBERA_V2_DESIGN.md §3 +
imports: research.mode_select
- `class BudgetExhausted(Exception)` — Raised when a source factor has already used its full mutation budget.
- `def _now() -> str`
- `def _get(gauntlet_result, key, default=None)` — Read a column from a sqlite3.Row or a plain dict uniformly.
- `def classify_failure(gauntlet_result) -> str` — Route a gauntlet near-miss to a targeted variation kind (§3b Fix 6).
- `def register_source_factor(conn, strategy_id) -> None` — Record the parent near-miss in experience_store (idempotent).
- `def remaining_variations(conn, strategy_id) -> int` — How many variations remain for this source factor (>= 0).
- `def _latest_gauntlet(conn, strategy_id)`
- `def build_variation_task(conn, strategy_id) -> dict` — Build a Mode-B variation task for a near-miss strategy (§3b Fix 6 shape).
- `def _failed_value(gr, kind)` — The actual measured value of the failed test (for the root-cause line).
- `def enqueue_variation(conn, strategy_id) -> str` — Push one variation of ``strategy_id`` onto the variation queue.
- `def is_parameter_only(change_type) -> bool` — True iff a change is parameter-only (a number tweak), not structural.
- `def route_parameter_change(strategy_id) -> dict` — Flag a parameter-only change for Optuna instead of an LLM session (§3).
- `def build_combination_task(conn) -> dict | None` — Build a Mode-C combination task from the least-correlated factor pair.
- `def _factor_summary(conn, factor_id) -> dict`
