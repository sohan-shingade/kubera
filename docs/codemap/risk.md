# codemap: risk/
generated from eed35fe by scripts/codemap.py — regen after merges; if HEAD has moved far past this hash, regenerate before trusting.

## risk/__init__.py
> Kubera v2 risk engine — monitors, breakers, sizing, allocator (Phase 1).

## risk/allocator.py
> Capital allocator — deterministic owner of "who gets capital" (E10).
- `def _now() -> str`
- `class Allocator()` — Single-writer capital admission over a ledger connection.
    - `def __init__(self, conn, *, nav_usd, leverage_default=3.0) -> None`
    - `def _margin_cap_pct(self) -> float`
    - `def _venue_floor_usd(self) -> float`
    - `def _sum_live_target_pct(self) -> float`
    - `def _fits(self, add_target_pct) -> bool` — Rule-1 invariant check for funding ``add_target_pct`` more.
    - `def _log_event(self, type_, strategy_id, payload) -> None`
    - `def _upsert_queue(self, strategy_id, yield_rank, min_capital_usd) -> None`
    - `def _write_allocation(self, strategy_id, *, status, target_pct, current_pct, allocated_usd, min_capital_usd) -> None`
    - `def _fund(self, strategy_id, floor_usd, target_pct, min_capital_usd, *, via) -> None`
    - `def request_promotion(self, strategy_id, min_capital_usd, yield_rank_hint) -> str` — Serialized admission: fund if invariants hold, else defer.
    - `def release(self, strategy_id, reason) -> None` — Retire/demote a live strategy and rebalance (rule 4).

## risk/breakers.py
> Circuit breakers — Layer 3 of the risk engine (E8).
imports: orchestrator.alerts
- `class BreakerInputs()` — Snapshot of everything the breakers evaluate. All injected — no I/O
- `class RecoveryInputs()` — Recovery-side observations. *_since timestamps mark the start of the
- `class FiredBreaker()`
- `class BreakerState()` — Minimal persisted state of a previously fired breaker, for recovery.
- `class Decision()` — Composed outcome: single governing action + every fired breaker with
- `class RecoveryResult()`
- `class DegradedModeState()` — Phase 1 degraded mode = state + alert hooks. The Phase 3 execution
    - `def enter(self, now, reason) -> None`
    - `def exit(self, now) -> None`
- `def load_thresholds(conn) -> dict[str, float]` — Read enabled breaker thresholds from risk_limits.
- `def evaluate(inputs, thresholds) -> list[FiredBreaker]` — Return fired breakers sorted by priority. Deterministic given inputs.
- `def compose(fired) -> Decision` — Single governing action by priority. Breakers at the governing priority
- `def log_decision(conn, decision, now) -> list[str]` — Write one circuit_breaker_log row per fired breaker (executed actions
- `def mark_resolved(conn, event_id, now, resolution) -> None` — Stamp resolved_at + resolution on a circuit_breaker_log row.
- `def _held_for(since, now, seconds) -> bool`
- `def check_recovery(state, inputs, now, thresholds, human_ack=False) -> RecoveryResult` — Per-breaker recovery decision. Human-gated recoveries NEVER auto-resume:

## risk/liquidation.py
> risk.liquidation — liquidation-distance monitor (board #25).
- `def liquidation_price(*, entry_price, position_size, isolated_margin, max_leverage) -> float` — Deterministic isolated-margin liquidation price (formula + source in
- `def atr_24h(conn, market, *, interval='1h', now=None) -> Optional[float]` — 24h ATR from the market-data store (datax candles schema): simple
- `def check_liquidation_distance(positions, *, price_lookup, atr_lookup, atr_multiple=DEFAULT_ATR_MULTIPLE) -> list[dict]` — §2 L2 check. `positions` are injected isolated positions, one dict

## risk/liveness.py
> risk.liveness — economic-liveness alerts (P3-ELA, KUBERA_V2_IMPL_PLAN.md D-8).
imports: orchestrator.alerts
- `def _limit(conn, limit_id) -> sqlite3.Row | None` — Fetch one risk_limits row (threshold/action/enabled) by limit_id.
- `def _utcnow() -> datetime`
- `def _parse_iso(ts) -> datetime`
- `def check_fill_silence(conn, *, now=None) -> list[dict]` — Flag any live-stage strategy with zero fills in the seeded silence
- `def check_position_drift(conn) -> list[dict]` — Flag unresolved reconciliation_log rows whose |delta_usd| exceeds the
- `def check_fee_drift(conn) -> list[dict]` — Flag when the observed effective fee rate (fees_paid / filled notional
- `def run_liveness_checks(conn, *, now=None) -> dict[str, list[dict]]` — Run all three D-8 checks and return their breaches keyed by check

## risk/monitors.py
> risk.monitors — pure-math risk monitors + risk_snapshots writer (E7).
- `def _utcnow_iso() -> str`
- `def _limit(conn, limit_id) -> sqlite3.Row | None` — Fetch one risk_limits row (threshold/action/enabled) by limit_id.
- `def cvar(returns, alpha=0.99, horizon_days=1.0, ew_lambda=0.997, stressed_windows=None, periods_per_day=24) -> float` — Historical-simulation expected shortfall (CVaR) at `alpha`.
- `class DrawdownTracker()` — Maintains per-strategy HWM/drawdown state in the drawdown_tracker table.
    - `def __init__(self, conn)`
    - `def update(self, strategy_id, equity, now=None) -> bool`
- `def rolling_sharpe(returns, windows=(30, 60, 90)) -> dict[int, float | None]` — Annualized Sharpe over the trailing N days, per window.
- `def sharpe_pause(conn, sharpes) -> bool` — Auto-pause signal: any computed window below the threshold.
- `def funding_exposure(funding_cashflows, nav, conn) -> tuple[float, bool]` — Cumulative monthly funding PnL as % of NAV, plus breach flag.
- `def staleness(last_update_ts, interval_s, now=None, multiplier=2.0) -> bool` — True if data age exceeds `multiplier` x the expected update interval.
- `def write_risk_snapshot(conn, *, portfolio_cvar, gross_exposure, net_exposure, total_funding, margin_util, strategy_count, usdc_peg, breaches, timestamp=None) -> str` — Insert one risk_snapshots row (§2 Risk Schema). Returns snapshot_id.

## risk/sizing.py
> E9 — position sizing + executable rounding (KUBERA_V2_DESIGN.md §2 Position Sizing).
- `def target_size(target_vol, realized_vol, capital_allocation, max_leverage=3.0) -> float` — Primary sizing: vol targeting, leverage-capped.
- `def round_to_executable(raw_size_usd, price, size_step, min_order_notional=10.0) -> float` — Round a raw USD delta to an executable size in venue units.
- `class DriftAccumulator()` — Per-strategy cumulative skipped/unrounded drift, in USD.
    - `def __init__(self, min_drift_usd=10.0, drift_pct_of_book=0.005) -> None`
    - `def record(self, strategy_id, raw_size_usd, executed_notional_usd) -> float` — Accumulate the delta between intended and executed notional.
    - `def drift(self, strategy_id) -> float` — Current cumulative drift for a strategy (0.0 if never recorded).
    - `def rebalance_due(self, strategy_id, book_value) -> bool` — True when |drift| > max(min_drift_usd, drift_pct_of_book * book).
    - `def reset(self, strategy_id) -> None` — Zero a strategy's drift — call after the rebalance order executes.
- `def kelly_size(*, win_rate, avg_win, avg_loss, kelly_fraction, capital_allocation, trades, min_trades=100) -> float | None` — Secondary sizing: fractional Kelly (§2 pseudocode).
