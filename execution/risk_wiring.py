"""execution.risk_wiring — event-driven risk wiring (P3-EDR, board task #10).

KUBERA_V2_DESIGN.md §2 "Latency Assumptions" (GAP-13): paper trading checks
run per scheduler tick (60s) — "adequate, not real positions" — but live
trading must be event-driven (every fill + price), because "crypto moves 10%
in seconds." This module is the WIRING layer only. All risk math is Phase
1's (risk/breakers.py); nothing here recomputes a threshold or invents a new
check ("the risk checks live in risk/ from Phase 1" — board task brief).

Two paths:

  1. Event-driven (this module's main job): binds execution.ws_listener's
     five hook signatures (board task #6) to Phase-1 risk checks. On every
     fill/price event, RiskEventWiring assembles a risk.breakers.BreakerInputs
     snapshot from live DB state + the event payload and runs
     evaluate -> compose -> durable-fire. This covers the two per-event
     checks GAP-13 calls latency-critical: stale price (L3 priority 8, via
     per-market price-age tracking finer-grained than WSListener's own
     connection-level staleness) and daily loss (L3 priority 2), plus
     strategy drawdown (L3 priority 7, READ from drawdown_tracker — the
     table risk/monitors.py's DrawdownTracker maintains elsewhere; this
     module does not recompute equity or drawdown itself).

     NOTE on scope: design's Layer-2 "liquidation distance" monitor has no
     risk/ implementation as of Phase 1/2 (grep confirms no liq_px/
     distance-to-liquidation function anywhere in risk/). Wiring a check
     that doesn't exist would mean inventing new risk math here, which is
     explicitly out of this task's scope — not wired. Re-add trigger: once
     risk/ ships a liquidation-distance monitor, wire it the same way as
     drawdown (read the persisted state, feed BreakerInputs).

     "Paper-live consistency accumulation" (design §2b WS Layer, last
     bullet): on_fill's orders-table update (filled_size/avg_fill_px/
     fees_paid, reusing execution.order_machine.transition) IS the
     accumulation substrate — it is exactly the data paper.engine's
     consistency_check() needs (latency = updated_at - created_at, slippage
     = avg_fill_px vs the modeled price) once a live/testnet consistency
     batch job reads the orders table. No new schema is introduced here;
     migrations are a different task's ownership boundary.

     Fill idempotency across restarts (board #28): _apply_fill_to_orders
     records every observed fill in applied_fills (migration 15, keyed on
     (cloid, tid)) BEFORE applying it, and derives orders.filled_size /
     avg_fill_px / fees_paid as a SUM / notional-weighted-average over that
     table rather than accumulating prior+new. This makes a WS snapshot
     replay of an already-seen tid a true no-op — ws_listener.py's
     _seen_fill_tids dedup is in-memory only and does not survive a
     restart. Precedence vs execution/resolver.py's startup resolver
     (rule 2), which writes orders.filled_size ABSOLUTELY from a REST
     query and does NOT touch applied_fills (REST gives a total, not
     per-fill tids): the resolver's absolute write is authoritative
     immediately after it runs — it is what filled_size reads as until the
     next fill event — but the moment on_fill next fires, the
     applied_fills-derived sum takes over as the value going forward. In
     the normal case (a partial fill only ever reaches that state via a
     prior on_fill call) applied_fills already reflects the resolver's
     number and derivation is a no-op; the periodic reconciler
     (execution/reconciler.py) is the fail-safe for the residual edge case
     where WS history is incomplete (e.g. fills applied before migration
     15 existed).

  2. Periodic (thin wiring, NOT a reimplementation): execution.reconciler.
     run_ops_cron already IS the 5-min reconciliation + economic-liveness
     entrypoint (P3-REC/P3-ELA, landed in e23344b). run_ops_cron_tick() is
     this module's scheduler-tick-loop wiring for it, per team-lead's
     course-correction on board task #10 (2026-07-02): "invoke it from the
     scheduler tick loop, not build it."

Durable breaker firing (design §0 / orchestrator.coordination.Coordination):
"the canonical durable path is the circuit_breaker_log row + the
events_stream publish in the SAME transaction." fire_breakers() does exactly
that when a Coordination is supplied (honker backend); in the default
'polling' backend (no queue/stream infra to publish into) it falls back to
risk/breakers.py's own log_decision(conn, ...) + commit — already durable
enough for a single-process SQLite executor. Whether to construct a
Coordination is the caller's decision (mirrors orchestrator/scheduler.py's
own `_get_coordination() if _honker_enabled() else None` gate) — this module
never imports orchestrator.coordination or checks the backend flag itself.

No live network calls anywhere in this module or its tests: WSListener
already isolates the socket; HLClient's Exchange is only ever touched by a
CALLER-injected hl_client_factory (never constructed here).
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from execution import order_machine
from execution import reconciler as _reconciler
from risk import breakers

_LOG = logging.getLogger(__name__)

# WSListener hooks re-run the full L2/L3 check on every event; a market never
# observed via on_price_update but named by on_stale_price is forced to this
# age so it reads as maximally stale regardless of any seeded threshold.
_FORCED_STALE_AGE = timedelta(days=3650)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class PortfolioSnapshot:
    """Portfolio-wide breaker inputs this module does NOT compute — no live
    NAV/open-interest/funding aggregator exists in risk/ or execution/ yet
    (building one would be new risk math, out of P3-EDR's "wire risk/ from
    Phase 1" scope). Required from every caller (no default), so event-driven
    breaker checks can never silently run against a fabricated "all calm"
    snapshot — the caller must make an explicit, visible choice.
    """

    daily_loss_pct: float
    venue_outage: bool
    usdc_deviation_pct: float
    oi_drop_pct_1h: float
    funding_rate_pct_per_hr: float


# ---------------------------------------------------------------------------
# Durable breaker firing (§0 canonical pattern)
# ---------------------------------------------------------------------------

def fire_breakers(
    conn: sqlite3.Connection,
    decision: "breakers.Decision",
    now: datetime,
    *,
    coord: Optional[Any] = None,
) -> list[str]:
    """Log + durably publish a composed breaker Decision.

    No-op ([]) if nothing fired. `coord` is an
    orchestrator.coordination.Coordination: when given, the write goes
    through ONE honker transaction — circuit_breaker_log row(s)
    (breakers.log_decision, which is duck-typed to any object exposing
    .execute(), so it works unmodified against a honker tx) + an events
    stream publish + a low-latency circuit_breakers Notify, all committing
    or rolling back together. Without `coord`, falls back to
    breakers.log_decision(conn, ...) + an explicit commit.
    """
    if decision.action is None:
        return []

    if coord is not None:
        with coord.db.transaction() as tx:
            event_ids = breakers.log_decision(tx, decision, now)
            payload = {
                "type": "circuit_breaker_fired",
                "priority": decision.priority,
                "action": decision.action,
                "event_ids": event_ids,
                "triggered_at": now.isoformat(),
            }
            coord.events.publish(payload, tx=tx)
            coord.notify_circuit_breaker(tx, payload)
        return event_ids

    event_ids = breakers.log_decision(conn, decision, now)
    conn.commit()
    return event_ids


def evaluate_and_fire(
    conn: sqlite3.Connection,
    inputs: "breakers.BreakerInputs",
    now: datetime,
    *,
    coord: Optional[Any] = None,
) -> "breakers.Decision":
    """The one call every event hook makes: Phase 1's evaluate -> compose,
    then durable fire. Thresholds are read fresh from risk_limits on every
    call (never cached across events) so an operator's live threshold edit
    takes effect on the very next event."""
    thresholds = breakers.load_thresholds(conn)
    fired = breakers.evaluate(inputs, thresholds)
    decision = breakers.compose(fired)
    fire_breakers(conn, decision, now, coord=coord)
    return decision


# ---------------------------------------------------------------------------
# Live state readers (existing tables only — no new math)
# ---------------------------------------------------------------------------

def _read_drawdowns(conn: sqlite3.Connection) -> dict[str, float]:
    """strategy_id -> current_dd, read from drawdown_tracker (written by
    risk/monitors.py's DrawdownTracker elsewhere) — read-only here."""
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT strategy_id, current_dd FROM drawdown_tracker").fetchall()
    return {r["strategy_id"]: r["current_dd"] for r in rows}


def _order_row_by_exchange_oid(conn: sqlite3.Connection, exchange_oid: str):
    conn.row_factory = sqlite3.Row
    return conn.execute(
        "SELECT cloid, state, size, filled_size, avg_fill_px, fees_paid FROM orders "
        "WHERE exchange_oid = ?",
        (str(exchange_oid),),
    ).fetchone()


# ---------------------------------------------------------------------------
# WSListener hook wiring (signatures per execution/ws_listener.py, board #6)
# ---------------------------------------------------------------------------

class RiskEventWiring:
    """Binds WSListener's five hooks to Phase-1 risk checks + durable
    breaker firing. One instance per live signer/account (matches
    WSListener's one-account-per-instance contract).

    `conn` is owned by the caller (opened/closed around the WSListener's
    `run()` lifetime) — this class never opens or closes it.
    """

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        halt_file: Path,
        portfolio_snapshot_fn: Callable[[], PortfolioSnapshot],
        coord: Optional[Any] = None,
        clock: Callable[[], datetime] = _utcnow,
        liq_positions_fn: Optional[Callable[[], list]] = None,
        liq_price_lookup: Optional[Callable[[str], float]] = None,
        liq_atr_lookup: Optional[Callable[[str], Optional[float]]] = None,
    ) -> None:
        self._conn = conn
        self._halt_file = halt_file
        self._portfolio_snapshot_fn = portfolio_snapshot_fn
        self._coord = coord
        self._clock = clock
        self._price_seen_at: dict[str, datetime] = {}
        # Liquidation-distance monitor (board #25, §2 L2). liq_positions_fn
        # supplies the isolated positions to assess (risk.liquidation
        # check_liquidation_distance input shape); None (the pre-live
        # default) disables the check — never fabricate positions. Lookups
        # default to the market-data store (price: most recent close; ATR:
        # risk.liquidation.atr_24h) at CALL time.
        self._liq_positions_fn = liq_positions_fn
        self._liq_price_lookup = liq_price_lookup or _market_data_price_lookup
        self._liq_atr_lookup = liq_atr_lookup or _market_data_atr_lookup

    # -- shared BreakerInputs assembly ----------------------------------

    def _price_age_seconds(self, now: datetime) -> dict[str, float]:
        return {
            market: (now - seen_at).total_seconds()
            for market, seen_at in self._price_seen_at.items()
        }

    def _assemble_inputs(self, now: datetime) -> "breakers.BreakerInputs":
        snap = self._portfolio_snapshot_fn()
        return breakers.BreakerInputs(
            halt_file=self._halt_file,
            daily_loss_pct=snap.daily_loss_pct,
            venue_outage=snap.venue_outage,
            usdc_deviation_pct=snap.usdc_deviation_pct,
            oi_drop_pct_1h=snap.oi_drop_pct_1h,
            funding_rate_pct_per_hr=snap.funding_rate_pct_per_hr,
            strategy_drawdown_pct=_read_drawdowns(self._conn),
            price_age_seconds=self._price_age_seconds(now),
        )

    def _check(self) -> "breakers.Decision":
        now = self._clock()
        inputs = self._assemble_inputs(now)
        decision = evaluate_and_fire(self._conn, inputs, now, coord=self._coord)
        self._check_liquidation()
        return decision

    def _check_liquidation(self) -> None:
        """Per-event liquidation-distance check (board #25, §2 L2): every
        hook that runs _check() also assesses liq distance vs 3x 24h ATR.
        Pages critically per breach with the reduce_50pct action — order
        execution of the reduction is the degraded-mode/ops loop's job
        (execution/deadman.py owns emergency order placement), not a WS
        callback's."""
        if self._liq_positions_fn is None:
            return  # not configured (pre-live) — never fabricate positions
        from orchestrator.alerts import alert
        from risk import liquidation as _liquidation

        breaches = _liquidation.check_liquidation_distance(
            self._liq_positions_fn(),
            price_lookup=self._liq_price_lookup,
            atr_lookup=self._liq_atr_lookup,
        )
        for b in breaches:
            alert(
                "critical",
                f"liquidation distance breach: {b['market']}",
                f"strategy={b['strategy_id']} mark={b['mark_price']:.2f} "
                f"liq={b['liq_price']:.2f} distance=${b['distance_usd']:.2f} "
                f"< floor ${b['floor_usd']:.2f} (3x 24h ATR "
                f"{b['atr_24h']:.2f}) — action {b['action']}",
            )

    # -- hooks (WSListener calling convention: sync, single positional arg) -

    def on_price_update(self, data: dict) -> None:
        """allMids body: {"mids": {coin: price_str, ...}}. Records a
        per-market last-seen timestamp — finer-grained than WSListener's own
        connection-level staleness detector — then re-runs the L2/L3 checks:
        a fast price move can breach daily-loss/drawdown before the next
        fill arrives."""
        now = self._clock()
        mids = (data or {}).get("mids", {})
        for market in mids:
            self._price_seen_at[market] = now
        self._check()

    def on_fill(self, fill: dict) -> None:
        """Every fill: best-effort orders-table update (matched by
        exchange_oid — the field HL's fill payload reliably carries; NOT the
        wire cloid, which is a lossy truncation of the orders.cloid PK) via
        execution.order_machine.transition (reused, not reimplemented), then
        re-run L2/L3 checks — a fill is the moment position/exposure most
        likely changed. An unmatched or already-terminal order is a no-op
        for the table update but the risk check still runs."""
        self._apply_fill_to_orders(fill)
        self._check()

    def on_order_update(self, update: dict) -> None:
        """Deliberately does NOT mutate order state: impl-plan D-4 —
        `orderUpdates` has no snapshot semantics on resubscribe, so trusting
        it here would race the 5-min REST reconciler / the startup resolver
        (P3-OSM-2), which own that authority. Observed only."""
        _LOG.debug("risk_wiring: order_update observed (not applied): %r", update)

    def on_stale_price(self, markets: list[str]) -> None:
        """WSListener already detected connection-level silence for these
        markets (no data for stale_after_seconds). Forces their tracked age
        to a maximal value — covering a market never seen via
        on_price_update at all — then re-runs the SAME evaluate/compose/fire
        path as every other breaker (no separate code path for this one)."""
        now = self._clock()
        for market in markets:
            self._price_seen_at[market] = now - _FORCED_STALE_AGE
        self._check()

    def on_reconnect_reconcile_orders(self) -> None:
        """Per WSListener's contract, fires after every reconnect's
        resubscribe so the caller backfills state via REST. Full order-state
        gap-fill is the startup resolver's job (P3-OSM-2, not landed) — this
        hook intentionally does not fabricate that. A caller running live
        position reconciliation on this signal should call
        execution.reconciler.reconcile_all() out of band; a caller with no
        use for it can pass on_reconnect_reconcile_orders=None to WSListener
        instead of this method."""
        _LOG.info(
            "risk_wiring: reconnect observed — order-state gap-fill is "
            "P3-OSM-2 (not landed); run execution.reconciler.reconcile_all() "
            "out of band if position-level reconciliation is needed now"
        )

    # -- fill application (reuses execution.order_machine, never reinvents) -

    def _apply_fill_to_orders(self, fill: dict) -> None:
        exchange_oid = fill.get("oid")
        if exchange_oid is None:
            return  # no reliable order-row match; the risk check still runs in on_fill

        row = _order_row_by_exchange_oid(self._conn, exchange_oid)
        if row is None or row["state"] not in ("acked", "partial"):
            return  # unknown order, or already terminal — never re-apply a fill

        fill_size = fill.get("sz")
        fill_px = fill.get("px")
        if fill_size is None or fill_px is None:
            return

        cloid = row["cloid"]
        tid = fill.get("tid")
        tid_key = str(tid) if tid is not None else None
        new_size = float(fill_size)
        new_px = float(fill_px)
        new_fee = float(fill.get("fee") or 0.0)

        # Durable, cross-restart fill dedup (board #28): record this fill in
        # applied_fills BEFORE applying it. INSERT OR IGNORE means a replayed
        # tid (e.g. a WS snapshot re-delivery after restart — ws_listener's
        # _seen_fill_tids dedup is in-memory only) is a genuine no-op — skip
        # processing entirely rather than re-deriving from an unchanged sum.
        cur = self._conn.execute(
            "INSERT OR IGNORE INTO applied_fills (cloid, tid, size, px, fee, ts) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (cloid, tid_key, new_size, new_px, new_fee, self._clock().isoformat()),
        )
        self._conn.commit()  # persist the fill record regardless of transition outcome
        if cur.rowcount == 0:
            return  # already applied — replay, not a new fill

        # filled_size/avg_fill_px/fees_paid are DERIVED from applied_fills
        # (SUM / notional-weighted average), not accumulated prior+new. See
        # this module's docstring for why: it makes replay idempotent AND
        # avoids the REST-absolute-vs-WS-additive war with resolver.py's
        # startup writes.
        agg = self._conn.execute(
            "SELECT SUM(size), SUM(size * px), SUM(fee) FROM applied_fills "
            "WHERE cloid = ?",
            (cloid,),
        ).fetchone()
        new_filled = float(agg[0] or 0.0)
        new_avg_px = (agg[1] / new_filled) if new_filled > 0.0 else None
        new_fees = float(agg[2] or 0.0)
        new_state = "filled" if new_filled >= float(row["size"]) - 1e-9 else "partial"

        try:
            order_machine.transition(
                self._conn, cloid, new_state,
                filled_size=new_filled,
                avg_fill_px=new_avg_px,
                fees_paid=new_fees,
            )
        except order_machine.IllegalTransition as e:
            _LOG.warning("risk_wiring: fill for cloid=%s rejected: %s", cloid, e)


# ---------------------------------------------------------------------------
# Periodic path — scheduler-tick-loop wiring for the landed run_ops_cron
# ---------------------------------------------------------------------------

def _unconfigured_hl_client_factory(sub_account: str):
    """Placeholder hl_client_factory for run_ops_cron_tick(). Raises clearly
    rather than fabricating a client: reconcile_all() only calls this when a
    capital_allocation row already has a real `sub_account`, which does not
    exist until P3-TFS (#11) wires real credentials AND an operator promotes
    a strategy to live/testnet trading. If this ever fires, that precondition
    changed and real credential wiring (P3-SEC/#14) must land first — never
    silently proceed with a fake client."""
    raise RuntimeError(
        "execution.risk_wiring: no live/testnet HLClient wiring configured — "
        f"reconcile_all() tried to build a client for sub_account={sub_account!r}. "
        "A capital_allocation row now has a real sub_account before P3-TFS "
        "(#11) wired real credentials; do not proceed without that."
    )


def _market_data_price_lookup(market: str) -> float:
    """Most recent close price for `market` from firm/market_data.db.
    References datax.store.MARKET_DATA_PATH at CALL time (never a bound
    default arg) so a monkeypatched path in tests actually takes effect —
    the same class of def-time-binding bug flagged by the 2026-06-05 ledger
    incident (see tests/test_smoke_test_safety.py)."""
    from datax import store as _store

    conn = _store.connect(_store.MARKET_DATA_PATH)
    try:
        row = conn.execute(
            "SELECT close FROM candles WHERE coin = ? ORDER BY t_open DESC LIMIT 1",
            (market,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise RuntimeError(
            f"execution.risk_wiring: no market_data price for {market!r} — "
            "run `kub market add` / the backfill job first"
        )
    return float(row["close"])


def _market_data_atr_lookup(market: str) -> Optional[float]:
    """24h ATR for `market` from firm/market_data.db via
    risk.liquidation.atr_24h. Same call-time MARKET_DATA_PATH binding rule
    as _market_data_price_lookup (2026-06-05 incident class)."""
    from datax import store as _store
    from risk import liquidation as _liquidation

    conn = _store.connect(_store.MARKET_DATA_PATH)
    try:
        return _liquidation.atr_24h(conn, market)
    finally:
        conn.close()


def run_ops_cron_tick(conn: sqlite3.Connection, *, now: Optional[datetime] = None) -> dict:
    """Scheduler-tick-loop wiring for execution.reconciler.run_ops_cron
    (P3-REC + P3-ELA, landed e23344b) — NOT a reimplementation. Builds the
    two callables run_ops_cron needs from real infra:
      - price_lookup: firm/market_data.db (real, not stubbed)
      - hl_client_factory: raises clearly (see _unconfigured_hl_client_factory)
        until #11 wires real credentials; never invoked in practice today
        because reconcile_all() only calls it when a capital_allocation row
        has a real sub_account.
    """
    return _reconciler.run_ops_cron(
        conn, _unconfigured_hl_client_factory,
        price_lookup=_market_data_price_lookup, now=now,
    )
