# codemap: execution/
generated from 071484e by scripts/codemap.py — regen after merges; if HEAD has moved far past this hash, regenerate before trusting.

## execution/__init__.py
> execution/ — Phase 3 live-trading execution layer (KUBERA_V2_DESIGN.md §2b).
- `class ExchangeClient(Protocol)`
    - `def order(self, market, is_buy, size, limit_px, order_type, reduce_only=False, cloid=None) -> Any`
    - `def cancel_by_cloid(self, market, cloid) -> Any`
    - `def query_order_by_cloid(self, cloid, address=None) -> Any`

## execution/deadman.py
> execution/deadman.py — 3-Leg Deadman, legs 1 + 3 (P3-DM, board task #8).
imports: execution.order_machine, execution.ratelimit, orchestrator.alerts, risk.breakers
- `def _now_ms(now) -> int`
- `class ScheduleCancelClient(Protocol)`
    - `def schedule_cancel(self, time_ms) -> object`
- `def push_schedule_cancel(client, rate_limit, *, account, now, horizon_ms=SCHEDULE_CANCEL_HORIZON_MS) -> int` — Leg 1 primitive. Push HL's native scheduleCancel forward to
- `class ScheduleCancelHeartbeat()` — Leg 1 cadence gate (board #30): call `tick(now)` every scheduler tick;
    - `def tick(self, now) -> Optional[int]`
- `def _ride_limit_usd(conn) -> float`
- `def positions_to_flatten(conn, positions, price_lookup) -> dict[str, float]` — Leg 3 position policy: filter `positions` (market -> signed size,
- `class DeadmanFlattener()` — Drives risk.breakers.DegradedModeState through the leg-3 flatten
    - `def tick(self, now, positions, price_lookup, reason='venue_outage') -> list[dict]` — One degraded-mode tick. `positions` must be exchange-truth (e.g.
    - `def _maybe_page(self, now, to_flatten) -> None`

## execution/hl_client.py
> Thin wrapper over hyperliquid-python-sdk for Kubera's execution layer.
- `class NonceManager()` — Per-signer atomic, strictly-increasing ms-timestamp nonce guard.
    - `def __init__(self, clock_ms=lambda: int(time.time() * 1000)) -> None`
    - `def reserve(self)`
- `def _to_cloid(cloid) -> Optional[Cloid]`
- `class HLClient()`
    - `def __init__(self, private_key, base_url=TESTNET_API_URL, account_address=None, vault_address=None, key_created_at=None) -> None`
    - `def address(self) -> str`
    - `def _query_address(self, address) -> str`
    - `def order(self, market, is_buy, size, limit_px, order_type, reduce_only=False, cloid=None) -> Any`
    - `def cancel(self, market, oid) -> Any`
    - `def cancel_by_cloid(self, market, cloid) -> Any`
    - `def schedule_cancel(self, time_ms) -> Any`
    - `def create_sub_account(self, name) -> Any`
    - `def approve_agent(self, name=None) -> dict`
    - `def user_state(self, address=None) -> Any`
    - `def open_orders(self, address=None) -> Any`
    - `def user_fills(self, address=None) -> Any`
    - `def query_order_by_cloid(self, cloid, address=None) -> Any`
    - `def query_order_by_oid(self, oid, address=None) -> Any`

## execution/order_machine.py
> Order state machine core (KUBERA_V2_DESIGN.md §2b "Live Executor: Order
imports: execution, orchestrator.alerts
- `def compute_cloid_pk(strategy_id, intent_seq) -> str` — orders.cloid PK: full SHA256(strategy_id || intent_seq) hex (64 chars).
- `def compute_wire_cloid(cloid_pk) -> str` — Exchange-facing cloid: first 16 bytes (32 hex chars) of the PK, 0x-prefixed.
- `class IllegalTransition(RuntimeError)` — Raised when a state transition is not in ALLOWED_TRANSITIONS.
- `class StrategyPaused(RuntimeError)` — place_order refused: the strategy is stage='paused' (board #29).
- `def _now_iso() -> str`
- `def transition(conn, cloid, new_state, **fields) -> None` — Move `cloid`'s order row to `new_state`, validated against
- `def classify_rejection(reason) -> str` — Map an exchange rejection reason to a §2b rule-3 action. Unrecognized
- `def to_hl_order_type(order_type) -> dict` — Map an orders.order_type enum value to the SDK's order-type dict.
- `def get_order(conn, cloid) -> Optional[dict]` — Fetch one orders row as a dict, or None if cloid doesn't exist.
- `def apply_order_response(conn, cloid_pk, resp) -> dict` — Parse an exchange order-placement (or retry) response and apply the
- `def apply_rejection(conn, cloid_pk, reason) -> dict` — Classify + apply a definitive exchange-side rejection. Public for the
- `class OrderMachine()` — Places and tracks orders through the §2b lifecycle against a single
    - `def __init__(self, conn, client) -> None`
    - `def _get(self, cloid) -> Optional[dict]`
    - `def place_order(self, *, strategy_id, intent_seq, market, side, order_type, size, limit_px, reduce_only=False, emergency=False) -> dict` — Idempotent: replaying the same (strategy_id, intent_seq) returns

## execution/ratelimit.py
> Rate-limit budget manager (execution/ratelimit.py, P3-RLB).
imports: orchestrator.alerts
- `def _utcnow() -> str`
- `def base_budget(volume_earned_usd) -> int`
- `def cancel_budget(base) -> int`
- `class TradingBudgetExhausted(Exception)` — spend() would exceed the normal (non-reserve) trading budget.
- `class ReserveExhausted(Exception)` — reserve_spend() would exceed the reserved cancel headroom.
- `class HeartbeatBudgetExhausted(Exception)` — spend(bucket='heartbeat') would exceed HEARTBEAT_ALLOCATION.
- `class AccountBudget()`
    - `def base_budget(self) -> int`
    - `def cancel_budget(self) -> int`
    - `def reserve_capacity(self) -> int`
    - `def burn_rate(self) -> float`
    - `def record_volume(self, usd) -> None`
    - `def spend(self, n=1, bucket='trading') -> None` — Normal order-flow spend. bucket='info' is market-data traffic:
    - `def reserve_spend(self, n=1, kind='cancel') -> None` — Breaker/deadman-only spend into the cancel-headroom reserve.
    - `def _maybe_alert(self) -> None`
- `def apply_schema(conn) -> None` — Idempotent CREATE TABLE. exec-core's migration body should call this
- `class RateLimitStore()` — Loads/persists AccountBudget rows against an open sqlite3 connection.
    - `def __init__(self, conn) -> None`
    - `def load(self, account) -> AccountBudget`
    - `def save(self, budget) -> None`
- `class RateLimitManager()` — Facade combining persistence with per-account budget objects — the
    - `def __init__(self, conn) -> None`
    - `def _mutate(self, account, fn) -> None` — BEGIN IMMEDIATE -> load -> fn(budget) -> save (which commits).
    - `def record_volume(self, account, usd) -> None`
    - `def spend(self, account, n=1, bucket='trading') -> None`
    - `def reserve_spend(self, account, n=1, kind='cancel') -> None`
    - `def status(self, account) -> AccountBudget`

## execution/reconciler.py
> execution.reconciler — Position Reconciler (P3-REC).
imports: orchestrator.alerts, risk
- `class ExchangeClient(Protocol)` — Duck-typed subset of execution.hl_client.HLClient this module needs —
    - `def user_state(self, address=None) -> dict`
- `def _utcnow_iso() -> str`
- `def _log_columns(conn) -> set[str]`
- `def ensure_episode_schema(conn) -> None` — Idempotent, non-destructive: add the episode-lifecycle columns this
- `def _open_episode(conn, strategy_id, market, has_strategy_col) -> sqlite3.Row | None` — The unresolved episode row for this key, or None. Keyed on
- `def _drift_threshold(conn) -> float`
- `def ledger_position_sizes(conn, strategy_id) -> dict[str, float]` — Ledger belief: net signed position size per market, summed from the
- `class ExchangeStateUnreadable(RuntimeError)` — user_state() returned a payload that cannot be read as position
- `def exchange_position_sizes(hl_client, address) -> dict[str, float]` — Parse HLClient.user_state() into {market: signed_size} (long
- `class ReconciliationResult()`
- `def _halt_strategy(conn, strategy_id, reason) -> None` — Halt new orders for a strategy — same mechanism as the operator
- `def reconcile_strategy(conn, hl_client, *, strategy_id, sub_account, price_lookup, now=None) -> list[ReconciliationResult]` — Reconcile one strategy's exchange truth vs ledger belief.
- `def get_reconciled_positions(conn, hl_client, *, strategy_id, sub_account) -> dict[str, float]` — The Risk Engine's read path (§2b: "reads reconciled state, never raw
- `def run_ops_cron(conn, hl_client_factory, *, price_lookup, now=None) -> dict` — The 5-min risk/ops-cron entrypoint (KUBERA_V2_DESIGN.md §2b: run on
- `def reconcile_all(conn, hl_client_factory, *, price_lookup, now=None) -> dict[str, list[ReconciliationResult]]` — Reconcile every strategy with an active sub-account.

## execution/resolver.py
> Startup order resolution + graceful shutdown drain (KUBERA_V2_DESIGN.md
imports: execution.order_machine, orchestrator.alerts
- `class DrainTimeoutError(RuntimeError)` — Raised by drain_before_shutdown() when orders remain unresolved
- `def _apply_query_result(conn, cloid, resp) -> dict`
- `def resolve_one(conn, client, cloid) -> dict` — Resolve a single order against the exchange. No-op (returns the row
- `def resolve_pending_orders(conn, client) -> list[dict]` — Startup resolver entrypoint (rule 2): resolve every 'intent'/'sent'/
- `def retry_not_found_once(conn, client, cloid) -> dict` — Re-send a confirmed-absent ('not_found') order under the SAME cloid —
- `def _pending_cloids(conn) -> list[str]` — Orders still in-flight/ambiguous: 'sent' itself never lingers past
- `def drain_before_shutdown(conn, client, *, max_attempts=5, retry_interval_s=2.0, sleep_fn=None) -> None` — Rule 4: refuse to let the process exit while any order is still
- `def install_signal_handlers(conn, client, *, exit_fn=None, max_attempts=5, retry_interval_s=2.0, sleep_fn=None)` — Register a SIGTERM/SIGINT handler that drains before exiting (rule

## execution/risk_wiring.py
> execution.risk_wiring — event-driven risk wiring (P3-EDR, board task #10).
imports: datax, execution, orchestrator.alerts, risk
- `def _utcnow() -> datetime`
- `class PortfolioSnapshot()` — Portfolio-wide breaker inputs this module does NOT compute — no live
- `def fire_breakers(conn, decision, now, *, coord=None) -> list[str]` — Log + durably publish a composed breaker Decision.
- `def evaluate_and_fire(conn, inputs, now, *, coord=None) -> 'breakers.Decision'` — The one call every event hook makes: Phase 1's evaluate -> compose,
- `def _read_drawdowns(conn) -> dict[str, float]` — strategy_id -> current_dd, read from drawdown_tracker (written by
- `def _order_row_by_exchange_oid(conn, exchange_oid)`
- `class RiskEventWiring()` — Binds WSListener's five hooks to Phase-1 risk checks + durable
    - `def __init__(self, conn, *, halt_file, portfolio_snapshot_fn, coord=None, clock=_utcnow, liq_positions_fn=None, liq_price_lookup=None, liq_atr_lookup=None) -> None`
    - `def _price_age_seconds(self, now) -> dict[str, float]`
    - `def _assemble_inputs(self, now) -> 'breakers.BreakerInputs'`
    - `def _check(self) -> 'breakers.Decision'`
    - `def _check_liquidation(self) -> None` — Per-event liquidation-distance check (board #25, §2 L2): every
    - `def on_price_update(self, data) -> None` — allMids body: {"mids": {coin: price_str, ...}}. Records a
    - `def on_fill(self, fill) -> None` — Every fill: best-effort orders-table update (matched by
    - `def on_order_update(self, update) -> None` — Deliberately does NOT mutate order state: impl-plan D-4 —
    - `def on_stale_price(self, markets) -> None` — WSListener already detected connection-level silence for these
    - `def on_reconnect_reconcile_orders(self) -> None` — Per WSListener's contract, fires after every reconnect's
    - `def _apply_fill_to_orders(self, fill) -> None`
- `def _unconfigured_hl_client_factory(sub_account)` — Placeholder hl_client_factory for run_ops_cron_tick(). Raises clearly
- `def _market_data_price_lookup(market) -> float` — Most recent close price for `market` from firm/market_data.db.
- `def _market_data_atr_lookup(market) -> Optional[float]` — 24h ATR for `market` from firm/market_data.db via
- `def run_ops_cron_tick(conn, *, now=None) -> dict` — Scheduler-tick-loop wiring for execution.reconciler.run_ops_cron

## execution/ws_listener.py
> HL websocket risk-event listener (execution/ws_listener.py, P3-WS).
- `class WSDisconnected(Exception)` — Raised by a transport's recv() to signal the connection is closed.
- `def _ws_url(base_url) -> str`
- `class WSListener()`
    - `def __init__(self, base_url=TESTNET_API_URL, account='', markets=None, on_price_update=None, on_fill=None, on_order_update=None, on_stale_price=None, on_reconnect_reconcile_orders=None, stale_after_seconds=60.0, ping_interval_seconds=50.0, reconnect_delay_seconds=1.0, connect_fn=None, clock=time.monotonic) -> None`
    - `def _subscriptions(self) -> list[dict]`
    - `async def _subscribe_all(self, ws) -> None`
    - `async def _invoke(self, hook, *args) -> None`
    - `async def _handle_message(self, raw) -> None`
    - `async def _receive_loop(self, ws) -> None`
    - `async def run(self, max_iterations=None) -> None` — Connect, subscribe, receive forever (or `max_iterations`
