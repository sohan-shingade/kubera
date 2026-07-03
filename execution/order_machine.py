"""Order state machine core (KUBERA_V2_DESIGN.md §2b "Live Executor: Order
State Machine", board task P3-OSM-1).

Lifecycle (design's stateDiagram):
    intent -> sent -> acked -> {filled, partial}
    sent -> unknown                      (crash/timeout before ack, rule 2)
    unknown -> {acked, not_found}        (resolved by execution/resolver.py, P3-OSM-2)
    partial -> {filled, cancelled}
    acked -> cancelled
    sent -> cancelled                    (definitive exchange-side rejection —
                                           never entered the book, so it is
                                           NOT ambiguous the way `unknown` is)

Cloid (client order ID): the `orders.cloid` primary key is the FULL
SHA256(strategy_id || intent_seq) hex digest (64 chars) — the idempotency
key. The WIRE cloid handed to the exchange client must be exactly 16 bytes
(`0x` + 32 hex chars, hyperliquid.utils.types.Cloid's own constraint),
derived deterministically as the first 16 bytes of that same hash. Because
the PK is a pure function of (strategy_id, intent_seq), a caller retrying
the same intent after a crash reproduces the same cloid and this module
returns the existing row instead of re-persisting or re-sending — the
idempotent-order-ID invariant (rule 1).

Rejection taxonomy (rule 3): every synchronous exchange-side rejection
(order never entered the book, so unlike `unknown` there is nothing
ambiguous to resolve) maps to an action. `fix_retry_once` and
`reprice_or_abort` are left for the caller to act on (they need market
precision/price context this module doesn't own); `abort_alert` and
`abort_reconcile` additionally page via orchestrator.alerts.alert.
"""
from __future__ import annotations

import hashlib
import logging
import sqlite3
from datetime import datetime, timezone
from typing import Any, Optional

from orchestrator.alerts import alert
from execution import ExchangeClient

_LOG = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Cloid derivation
# ---------------------------------------------------------------------------

def compute_cloid_pk(strategy_id: str, intent_seq: int) -> str:
    """orders.cloid PK: full SHA256(strategy_id || intent_seq) hex (64 chars)."""
    return hashlib.sha256(f"{strategy_id}{intent_seq}".encode()).hexdigest()


def compute_wire_cloid(cloid_pk: str) -> str:
    """Exchange-facing cloid: first 16 bytes (32 hex chars) of the PK, 0x-prefixed."""
    return "0x" + cloid_pk[:32]


# ---------------------------------------------------------------------------
# State transitions
# ---------------------------------------------------------------------------

ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    # intent->not_found and not_found->sent aren't drawn in the design's
    # mermaid diagram (it only shows the happy intent->sent edge and leaves
    # not_found as a leaf), but rule 1's prose requires both: a crash
    # between persist and send leaves an `intent` row the startup resolver
    # (execution/resolver.py, P3-OSM-2) confirms was never sent -> not_found;
    # rule 1 also permits "(optionally) retry exactly once" from that
    # confirmed-absent state, which needs not_found->sent to re-send under
    # the same cloid. Same category of diagram/prose gap as sent->filled
    # below.
    "intent": frozenset({"sent", "not_found"}),
    "sent": frozenset({"acked", "unknown", "cancelled"}),
    "acked": frozenset({"filled", "partial", "cancelled"}),
    "partial": frozenset({"filled", "cancelled"}),
    "unknown": frozenset({"acked", "not_found"}),
    "filled": frozenset(),
    "cancelled": frozenset(),
    "not_found": frozenset({"sent"}),
}

_UPDATABLE_FIELDS = frozenset({"exchange_oid", "filled_size", "avg_fill_px", "fees_paid"})


class IllegalTransition(RuntimeError):
    """Raised when a state transition is not in ALLOWED_TRANSITIONS."""


class StrategyPaused(RuntimeError):
    """place_order refused: the strategy is stage='paused' (board #29).

    'paused' is the halt mechanism shared by the reconciler's drift-halt
    (execution/reconciler.py::_halt_strategy) and the operator's
    `kub strategy pause`. Before this exception the halt was advisory at the
    order chokepoint — only paper/engine.py's TestnetFillSource checked it
    (belt); place_order enforcing it is the suspenders. The only exemption
    is emergency=True, reserved for the reduce-only deadman/degraded flatten
    path (execution/deadman.py), which must keep working on a paused
    strategy — that is exactly when it runs."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def transition(conn: sqlite3.Connection, cloid: str, new_state: str, **fields: Any) -> None:
    """Move `cloid`'s order row to `new_state`, validated against
    ALLOWED_TRANSITIONS. `fields` are additional columns to set in the same
    UPDATE (exchange_oid, filled_size, avg_fill_px, fees_paid only).

    An illegal transition raises IllegalTransition and leaves the row
    untouched (validated before any write).
    """
    row = conn.execute("SELECT state FROM orders WHERE cloid = ?", (cloid,)).fetchone()
    if row is None:
        raise IllegalTransition(f"no such order: cloid={cloid}")
    current = row[0]
    allowed = ALLOWED_TRANSITIONS.get(current, frozenset())
    if new_state not in allowed:
        _LOG.error("order_machine: illegal transition cloid=%s %s -> %s", cloid, current, new_state)
        raise IllegalTransition(f"illegal transition for cloid={cloid}: {current} -> {new_state}")

    bad_fields = set(fields) - _UPDATABLE_FIELDS
    if bad_fields:
        raise ValueError(f"transition(): not updatable order field(s): {sorted(bad_fields)}")

    set_clauses = ["state = ?", "updated_at = ?"]
    params: list[Any] = [new_state, _now_iso()]
    for col, val in fields.items():
        set_clauses.append(f"{col} = ?")
        params.append(val)
    params.append(cloid)
    conn.execute(f"UPDATE orders SET {', '.join(set_clauses)} WHERE cloid = ?", params)
    conn.commit()


# ---------------------------------------------------------------------------
# Rejection taxonomy
# ---------------------------------------------------------------------------

# (substring to match in the exchange's rejection reason, lowercased) -> action
_REJECTION_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("tick", "fix_retry_once"),
    ("lot", "fix_retry_once"),
    ("post only", "reprice_or_abort"),
    ("insufficient margin", "abort_alert"),
    ("reduce only", "abort_reconcile"),
)


def classify_rejection(reason: str) -> str:
    """Map an exchange rejection reason to a §2b rule-3 action. Unrecognized
    reasons default to `abort_alert` — the safe choice when we don't know
    what went wrong."""
    lowered = reason.lower()
    for keyword, action in _REJECTION_KEYWORDS:
        if keyword in lowered:
            return action
    _LOG.warning("order_machine: unclassified rejection reason %r — defaulting to abort_alert", reason)
    return "abort_alert"


_TIF_BY_ORDER_TYPE = {"limit": "Gtc", "market": "Ioc", "reduce_only_ioc": "Ioc"}


def to_hl_order_type(order_type: str) -> dict:
    """Map an orders.order_type enum value to the SDK's order-type dict.
    Public so execution/resolver.py's retry-once path can build the same
    shape without duplicating the TIF mapping."""
    return {"limit": {"tif": _TIF_BY_ORDER_TYPE[order_type]}}


def get_order(conn: sqlite3.Connection, cloid: str) -> Optional[dict]:
    """Fetch one orders row as a dict, or None if cloid doesn't exist.
    Public so execution/resolver.py can read order state without going
    through an OrderMachine instance."""
    row = conn.execute("SELECT * FROM orders WHERE cloid = ?", (cloid,)).fetchone()
    if row is None:
        return None
    cols = [c[1] for c in conn.execute("PRAGMA table_info(orders)")]
    return dict(zip(cols, row))


def apply_order_response(conn: sqlite3.Connection, cloid_pk: str, resp: dict) -> dict:
    """Parse an exchange order-placement (or retry) response and apply the
    resulting transition(s). Public so execution/resolver.py's retry-once
    path shares this parsing/transition logic with OrderMachine.place_order
    instead of duplicating it."""
    if resp.get("status") == "err":
        return apply_rejection(conn, cloid_pk, str(resp.get("response", "unknown error")))

    statuses = resp.get("response", {}).get("data", {}).get("statuses", [])
    entry = statuses[0] if statuses else {}

    if "error" in entry:
        return apply_rejection(conn, cloid_pk, str(entry["error"]))

    if "resting" in entry:
        oid = entry["resting"].get("oid")
        transition(conn, cloid_pk, "acked", exchange_oid=str(oid) if oid is not None else None)
        return get_order(conn, cloid_pk)

    if "filled" in entry:
        # The design's diagram has no sent->filled edge (only
        # acked->filled) — an IOC/market order can fill in the same
        # response that acks it, so route through `acked` first rather
        # than widening ALLOWED_TRANSITIONS beyond the spec.
        fill = entry["filled"]
        oid = fill.get("oid")
        avg_px = fill.get("avgPx")
        transition(conn, cloid_pk, "acked", exchange_oid=str(oid) if oid is not None else None)
        transition(
            conn, cloid_pk, "filled",
            filled_size=float(fill.get("totalSz", 0)),
            avg_fill_px=float(avg_px) if avg_px is not None else None,
        )
        return get_order(conn, cloid_pk)

    # Unrecognized response shape — can't tell if it's live or not.
    _LOG.warning("order_machine: unrecognized response shape for cloid=%s: %r", cloid_pk, resp)
    transition(conn, cloid_pk, "unknown")
    return get_order(conn, cloid_pk)


def apply_rejection(conn: sqlite3.Connection, cloid_pk: str, reason: str) -> dict:
    """Classify + apply a definitive exchange-side rejection. Public for the
    same reuse reason as apply_order_response."""
    action = classify_rejection(reason)
    # Definitive rejection: the order never entered the book, so unlike
    # `unknown` there is nothing ambiguous left to resolve.
    transition(conn, cloid_pk, "cancelled")

    if action == "abort_alert":
        alert("critical", "order rejected: insufficient margin",
              f"cloid={cloid_pk} reason={reason!r} — order aborted, no retry")
    elif action == "abort_reconcile":
        alert("warning", "order rejected: reduce-only violation",
              f"cloid={cloid_pk} reason={reason!r} — ledger position belief may be "
              f"stale; reconciler should run")
    elif action == "reprice_or_abort":
        alert("warning", "order rejected: post-only would match",
              f"cloid={cloid_pk} reason={reason!r} — caller must reprice or abort")
    # fix_retry_once: routine, self-healing on the caller's retry — no page.

    row = get_order(conn, cloid_pk)
    row["rejection_action"] = action
    row["rejection_reason"] = reason
    return row


class OrderMachine:
    """Places and tracks orders through the §2b lifecycle against a single
    ExchangeClient. One instance per (ledger connection, exchange client)
    pair — callers own connection lifecycle."""

    def __init__(self, conn: sqlite3.Connection, client: ExchangeClient) -> None:
        self._conn = conn
        self._client = client

    def _get(self, cloid: str) -> Optional[dict]:
        return get_order(self._conn, cloid)

    def place_order(
        self,
        *,
        strategy_id: str,
        intent_seq: int,
        market: str,
        side: str,
        order_type: str,
        size: float,
        limit_px: Optional[float],
        reduce_only: bool = False,
        emergency: bool = False,
    ) -> dict:
        """Idempotent: replaying the same (strategy_id, intent_seq) returns
        the existing row without persisting or sending again (rule 1's
        idempotent-cloid guarantee).

        Refuses (StrategyPaused) when the strategy's stage is 'paused' —
        the reconciler drift-halt / operator-pause chokepoint (board #29).
        emergency=True exempts the reduce-only deadman/degraded flatten
        path ONLY; it is a ValueError on any non-reduce-only order."""
        if limit_px is None:
            raise ValueError("place_order: limit_px is required (HL orders are always priced)")

        effective_reduce_only = reduce_only or order_type == "reduce_only_ioc"
        if emergency and not effective_reduce_only:
            raise ValueError(
                "place_order: emergency=True is reserved for the reduce-only "
                "deadman/degraded flatten path — it never exempts a "
                "risk-increasing order from a strategy pause")

        cloid_pk = compute_cloid_pk(strategy_id, intent_seq)
        existing = self._get(cloid_pk)
        if existing is not None:
            return existing

        if not emergency:
            stage_row = self._conn.execute(
                "SELECT stage FROM strategies WHERE strategy_id = ?",
                (strategy_id,),
            ).fetchone()
            if stage_row is not None and stage_row[0] == "paused":
                raise StrategyPaused(
                    f"place_order: strategy {strategy_id!r} is stage='paused' "
                    "(reconciler drift-halt or operator pause) — refusing to "
                    "place; deadman reduce-only flatten may pass emergency=True")

        now = _now_iso()
        self._conn.execute(
            "INSERT INTO orders (cloid, strategy_id, market, side, order_type, "
            "size, limit_px, state, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (cloid_pk, strategy_id, market, side, order_type, size, limit_px, "intent", now, now),
        )
        self._conn.commit()  # RULE 1: intent row persisted BEFORE any send

        transition(self._conn, cloid_pk, "sent")

        wire_cloid = compute_wire_cloid(cloid_pk)
        try:
            resp = self._client.order(
                market,
                side == "buy",
                size,
                limit_px,
                to_hl_order_type(order_type),
                reduce_only=effective_reduce_only,
                cloid=wire_cloid,
            )
        except Exception as exc:  # noqa: BLE001 — any client failure is ambiguous
            # RULE 2: crash/timeout after send, before ack -> unknown. Never
            # retried automatically — execution/resolver.py (P3-OSM-2) settles it.
            _LOG.error("order_machine: send failed for cloid=%s — %s: %s", cloid_pk, type(exc).__name__, exc)
            transition(self._conn, cloid_pk, "unknown")
            return self._get(cloid_pk)

        return apply_order_response(self._conn, cloid_pk, resp)
