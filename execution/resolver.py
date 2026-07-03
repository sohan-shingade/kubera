"""Startup order resolution + graceful shutdown drain (KUBERA_V2_DESIGN.md
§2b "Live Executor: Order State Machine" rules 1/2/4, board task P3-OSM-2).

BOOT ORDER (binding on any process that wires this in — checked by #19's
integration review): this module's resolve_pending_orders() MUST run BEFORE
execution.reconciler.reconcile_all(), and before any new trading. The
reconciler's ledger-belief read (ledger_position_sizes(), summed from
orders.filled_size where state IN ('filled','partial')) is only accurate
once every in-flight 'intent'/'sent'/'unknown' row has been settled here —
running the reconciler first risks halting strategies on phantom mismatches
manufactured by not-yet-resolved order rows, or worse, missing a real fill
that hasn't been folded into `orders` yet. See execution/reconciler.py's own
docstring, "Scope boundary" paragraph, which defers order-state resolution
to this module for the same reason.

Rule 1 (crash between persist and send, row left in 'intent'): the exchange
was never called, so a query can only ever confirm absence -> 'not_found'.
If the exchange unexpectedly HAS a record for a still-'intent' cloid, that's
a structural anomaly (duplicate cloid collision, or a manual/out-of-band
order sharing the id) — surfaced as a critical alert, state left untouched
rather than guessed at.

Rule 2 (crash after send, before ack, row left in 'sent'): ambiguous by
definition, so the resolver always funnels a bare 'sent' row through
'unknown' first (the only ALLOWED_TRANSITIONS edge out of 'sent' besides
'acked'/'cancelled', neither of which apply until we've actually queried),
then resolves 'unknown' and 'sent' identically via one exchange query:
found+open -> acked (or 'partial' if the exchange's remaining size is below
the original), found+filled -> filled, found+canceled/rejected -> cancelled,
not found -> not_found. A query failure (network blip, timeout) leaves the
row exactly where it is — NEVER falls back to blindly re-sending, which is
rule 2's "double-position bug." The next resolver pass retries the query.

Rule 1's "(optionally) retry exactly once": retry_not_found_once() re-sends
a confirmed-absent order under the SAME cloid (safe — the exchange has
confirmed it never received or processed this client order id). The
function makes exactly one send attempt and never loops; a second call is a
distinct, explicit caller decision.

Rule 4 (graceful shutdown): drain_before_shutdown() refuses to report
success while any order is still in-flight (design rule 4 says "in 'sent'
state"; in this implementation that's 'intent'/'sent'/'unknown' — 'sent'
itself never lingers because resolve_one funnels it into 'unknown' on the
very first pass, so checking literal 'sent' alone would falsely declare
victory), repeatedly resolving until none remain or `max_attempts` is
exhausted, in which case it raises DrainTimeoutError and pages — the caller
must not proceed with process exit. install_signal_handlers() wires that
into SIGTERM/SIGINT: the handler only calls `exit_fn` after a successful
drain.
"""
from __future__ import annotations

import logging
import signal
import sys
from typing import Callable, Optional

import execution.order_machine as order_machine
from orchestrator.alerts import alert

_LOG = logging.getLogger(__name__)

_PENDING_STATES = ("intent", "sent", "unknown")


class DrainTimeoutError(RuntimeError):
    """Raised by drain_before_shutdown() when orders remain unresolved
    ('intent'/'sent'/'unknown') after max_attempts — the caller must NOT
    proceed with process exit."""


# ---------------------------------------------------------------------------
# Single-order resolution
# ---------------------------------------------------------------------------

def _apply_query_result(conn, cloid: str, resp: dict) -> dict:
    row = order_machine.get_order(conn, cloid)
    current = row["state"]

    if resp.get("status") == "unknownOid":
        order_machine.transition(conn, cloid, "not_found")
        return order_machine.get_order(conn, cloid)

    if resp.get("status") != "order":
        _LOG.warning("resolver: unrecognized query response for cloid=%s: %r", cloid, resp)
        return row

    if current == "intent":
        # Structurally shouldn't happen: 'intent' means client.order() was
        # never called for this cloid, so the exchange should have no
        # record. Surface loudly rather than guessing at a recovery path.
        alert(
            "critical",
            "resolver: exchange has unexpected record for an intent-only order",
            f"cloid={cloid} — order was never sent by this process; investigate "
            f"before resuming trading (possible cloid collision or manual order)",
        )
        return row

    order_info = resp.get("order", {}).get("order", {})
    exch_status = resp.get("order", {}).get("status")
    oid = order_info.get("oid")
    order_machine.transition(conn, cloid, "acked", exchange_oid=str(oid) if oid is not None else None)

    if exch_status == "filled":
        orig_sz = float(order_info.get("origSz", 0))
        avg_px = order_info.get("avgPx")
        order_machine.transition(
            conn, cloid, "filled",
            filled_size=orig_sz,
            avg_fill_px=float(avg_px) if avg_px is not None else None,
        )
    elif exch_status in ("canceled", "rejected", "marginCanceled"):
        order_machine.transition(conn, cloid, "cancelled")
    elif exch_status == "open":
        # These filled_size writes are ABSOLUTE (from REST's total, not a
        # per-fill delta) and intentionally do NOT touch applied_fills — REST
        # has no per-fill tids to record. This is authoritative immediately
        # after resolve, but execution.risk_wiring._apply_fill_to_orders'
        # applied_fills-derived sum takes over as the next fill event fires
        # (board #28; precedence documented in execution/risk_wiring.py's
        # module docstring).
        orig_sz = float(order_info.get("origSz", order_info.get("sz", 0)))
        remaining = float(order_info.get("sz", orig_sz))
        if remaining < orig_sz:
            order_machine.transition(conn, cloid, "partial", filled_size=orig_sz - remaining)
        # else: stays 'acked' — fully open, no fill yet.
    else:
        _LOG.warning("resolver: unrecognized exchange order status for cloid=%s: %r", cloid, exch_status)

    return order_machine.get_order(conn, cloid)


def resolve_one(conn, client, cloid: str) -> dict:
    """Resolve a single order against the exchange. No-op (returns the row
    unchanged) if it isn't in 'intent'/'sent'/'unknown'."""
    row = order_machine.get_order(conn, cloid)
    if row is None:
        raise ValueError(f"resolve_one: no such order cloid={cloid}")

    state = row["state"]
    if state not in _PENDING_STATES:
        return row

    if state == "sent":
        # Rule 2: a bare 'sent' row found at startup means the process died
        # before recording anything more specific — funnel through
        # 'unknown' so every subsequent hop stays inside ALLOWED_TRANSITIONS.
        order_machine.transition(conn, cloid, "unknown")

    wire_cloid = order_machine.compute_wire_cloid(cloid)
    try:
        resp = client.query_order_by_cloid(wire_cloid)
    except Exception as exc:  # noqa: BLE001 — a failed query is itself ambiguous
        _LOG.error(
            "resolver: query failed for cloid=%s (state=%s) — %s: %s",
            cloid, order_machine.get_order(conn, cloid)["state"], type(exc).__name__, exc,
        )
        return order_machine.get_order(conn, cloid)  # unresolved; next pass retries

    return _apply_query_result(conn, cloid, resp)


def resolve_pending_orders(conn, client) -> list[dict]:
    """Startup resolver entrypoint (rule 2): resolve every 'intent'/'sent'/
    'unknown' order against the exchange. Must run BEFORE any new trading
    and before execution.reconciler.reconcile_all() — see module docstring."""
    placeholders = ", ".join("?" for _ in _PENDING_STATES)
    rows = conn.execute(
        f"SELECT cloid FROM orders WHERE state IN ({placeholders}) ORDER BY created_at",
        _PENDING_STATES,
    ).fetchall()
    return [resolve_one(conn, client, r[0]) for r in rows]


# ---------------------------------------------------------------------------
# Retry-once (rule 1)
# ---------------------------------------------------------------------------

def retry_not_found_once(conn, client, cloid: str) -> dict:
    """Re-send a confirmed-absent ('not_found') order under the SAME cloid —
    safe because the exchange has confirmed it never received or processed
    this client order id. Exactly one send attempt; never loops. A second
    manual call is a distinct, explicit caller decision, not an automatic
    retry loop (rule 2: never retry an unresolved order automatically)."""
    row = order_machine.get_order(conn, cloid)
    if row is None:
        raise ValueError(f"retry_not_found_once: no such order cloid={cloid}")
    if row["state"] != "not_found":
        raise order_machine.IllegalTransition(
            f"retry_not_found_once: cloid={cloid} is '{row['state']}', not 'not_found'"
        )

    order_machine.transition(conn, cloid, "sent")
    wire_cloid = order_machine.compute_wire_cloid(cloid)
    effective_reduce_only = row["order_type"] == "reduce_only_ioc"
    try:
        resp = client.order(
            row["market"],
            row["side"] == "buy",
            row["size"],
            row["limit_px"],
            order_machine.to_hl_order_type(row["order_type"]),
            reduce_only=effective_reduce_only,
            cloid=wire_cloid,
        )
    except Exception as exc:  # noqa: BLE001 — ambiguous again, same as a first send
        _LOG.error("resolver: retry send failed for cloid=%s — %s: %s", cloid, type(exc).__name__, exc)
        order_machine.transition(conn, cloid, "unknown")
        return order_machine.get_order(conn, cloid)

    return order_machine.apply_order_response(conn, cloid, resp)


# ---------------------------------------------------------------------------
# Graceful shutdown drain (rule 4)
# ---------------------------------------------------------------------------

def _pending_cloids(conn) -> list[str]:
    """Orders still in-flight/ambiguous: 'sent' itself never lingers past
    the first resolve attempt (resolve_one funnels it into 'unknown'
    immediately), so "safe to exit" means none of intent/sent/unknown
    remain — checking literal 'sent' alone would falsely declare victory
    the moment a stuck order gets funneled to 'unknown'."""
    placeholders = ", ".join("?" for _ in _PENDING_STATES)
    return [r[0] for r in conn.execute(
        f"SELECT cloid FROM orders WHERE state IN ({placeholders})", _PENDING_STATES
    ).fetchall()]


def drain_before_shutdown(
    conn,
    client,
    *,
    max_attempts: int = 5,
    retry_interval_s: float = 2.0,
    sleep_fn: Callable[[float], None] = None,
) -> None:
    """Rule 4: refuse to let the process exit while any order is still
    in-flight ('intent'/'sent'/'unknown'). Repeatedly resolves pending
    orders until none remain, or raises DrainTimeoutError after
    max_attempts and pages — the caller (the executor daemon's SIGTERM
    handler) must not exit if this raises."""
    if sleep_fn is None:
        import time
        sleep_fn = time.sleep

    for _ in range(max_attempts):
        resolve_pending_orders(conn, client)
        if not _pending_cloids(conn):
            return
        sleep_fn(retry_interval_s)

    remaining = _pending_cloids(conn)
    alert(
        "critical",
        "graceful shutdown drain timed out",
        f"{len(remaining)} order(s) still unresolved after {max_attempts} attempts: {remaining}",
    )
    raise DrainTimeoutError(f"{len(remaining)} order(s) still unresolved: {remaining}")


def install_signal_handlers(
    conn,
    client,
    *,
    exit_fn: Optional[Callable[[int], None]] = None,
    max_attempts: int = 5,
    retry_interval_s: float = 2.0,
    sleep_fn: Callable[[float], None] = None,
):
    """Register a SIGTERM/SIGINT handler that drains before exiting (rule
    4). Returns the handler function (tests call it directly rather than
    raising a real OS signal, which would kill the test process itself).
    """
    exit_fn = exit_fn or sys.exit

    def _handler(signum, frame):
        _LOG.info("resolver: received signal %s, draining before exit (rule 4)", signum)
        try:
            drain_before_shutdown(
                conn, client, max_attempts=max_attempts,
                retry_interval_s=retry_interval_s, sleep_fn=sleep_fn,
            )
        except DrainTimeoutError:
            _LOG.critical("resolver: refusing to exit — orders still unresolved after drain")
            return  # do NOT call exit_fn: refuses to exit, per rule 4
        exit_fn(0)

    signal.signal(signal.SIGTERM, _handler)
    signal.signal(signal.SIGINT, _handler)
    return _handler
