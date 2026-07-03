"""execution/deadman.py — 3-Leg Deadman, legs 1 + 3 (P3-DM, board task #8).

KUBERA_V2_DESIGN.md §2b "3-Leg Deadman" (resolves flow #13 — "a heartbeat
ping alerts a sleeping human while leveraged positions ride unmanaged"):

  Leg 1 (this module): HL native `scheduleCancel` — schedule cancel-all at
    T+10min, pushed forward every tick (`push_schedule_cancel`). Process
    death simply stops the pushes; the venue itself cancels every resting
    order at the last-pushed T, with zero further Kubera code required for
    leg 1 to do its job.
  Leg 2 (already shipped, Phase 0): external Healthchecks.io heartbeat —
    orchestrator/deadman.py, tests/test_deadman.py. Out of scope here.
  Leg 3 (this module): position policy on fire. Positions at/under the
    seeded `position_ride_notional_usd` threshold ($500 design default,
    orchestrator/seeds.py) may ride until human intervention; above it, the
    degraded-mode loop (§2 Layer 3 breaker priority 3, "venue outage")
    flattens via reduce-only IOC orders (`DeadmanFlattener.tick`).

Both legs spend EXCLUSIVELY from execution.ratelimit's reserved cancel
headroom (`reserve_spend`) — never the normal trading budget (`spend`).
That split is the entire point of the reserve (§2b Rate-Limit Budget
Manager): a chatty order manager burning the trading budget must never be
able to starve the deadman itself.

risk.breakers.DegradedModeState already tracks enter/exit + the
critical/info alert on transition (Phase 1); its docstring calls out that
"the Phase 3 execution layer adds the reduce-only IOC flatten loop + 15-min
operator paging" — that is exactly `DeadmanFlattener` here. Order placement
reuses execution.order_machine.OrderMachine (not a raw client.order() call)
so deadman-issued orders get the same cloid persistence / idempotency /
state-machine guarantees as normal flow — there is no separate "emergency"
order path to audit.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional, Protocol

from execution.order_machine import OrderMachine
from execution.ratelimit import RateLimitManager
from orchestrator.alerts import alert
from risk.breakers import DegradedModeState

# Leg 1 — design: "schedules cancel-all at T+10min and pushes T forward
# every tick".
SCHEDULE_CANCEL_HORIZON_MS = 10 * 60 * 1000

# Leg 3 paging cadence — design flow #16 composition note: "pages the
# operator every 15 min until flat or human override".
PAGE_INTERVAL_SECONDS = 15 * 60

# risk_limits row (orchestrator/seeds.py): "positions <= $500 notional may
# ride until human intervention" (§2b line ~1291).
RIDE_LIMIT_ID = "position_ride_notional_usd"

_NOTIONAL_EPSILON = 1e-9


def _now_ms(now: datetime) -> int:
    return int(now.timestamp() * 1000)


# ---------------------------------------------------------------------------
# Leg 1 — scheduleCancel push
# ---------------------------------------------------------------------------

class ScheduleCancelClient(Protocol):
    def schedule_cancel(self, time_ms: Optional[int]) -> object: ...


def push_schedule_cancel(
    client: ScheduleCancelClient,
    rate_limit: RateLimitManager,
    *,
    account: str,
    now: datetime,
    horizon_ms: int = SCHEDULE_CANCEL_HORIZON_MS,
) -> int:
    """Leg 1. Push HL's native scheduleCancel forward to now + horizon_ms.

    Call on every scheduler tick (or WS heartbeat) while the process is
    alive. Spends from the reserved cancel headroom, never the normal
    trading budget (`RateLimitManager.reserve_spend` raises
    `ReserveExhausted` rather than silently skipping — a silent skip would
    mean the exchange-side deadman quietly stops advancing). Returns the
    target_ms pushed to.
    """
    target_ms = _now_ms(now) + horizon_ms
    rate_limit.reserve_spend(account, kind="schedule_cancel")
    client.schedule_cancel(target_ms)
    return target_ms


# ---------------------------------------------------------------------------
# Leg 3 — position ride/flatten policy
# ---------------------------------------------------------------------------

def _ride_limit_usd(conn: sqlite3.Connection) -> float:
    row = conn.execute(
        "SELECT threshold FROM risk_limits WHERE limit_id = ? AND enabled = 1",
        (RIDE_LIMIT_ID,),
    ).fetchone()
    if row is None:
        raise RuntimeError(
            f"risk_limits missing enabled '{RIDE_LIMIT_ID}' row — ledger "
            "not seeded (orchestrator/seeds.py) or the row was disabled; "
            "deadman leg 3 cannot run without a ride/flatten threshold")
    return float(row["threshold"])


def positions_to_flatten(
    conn: sqlite3.Connection,
    positions: dict[str, float],
    price_lookup: Callable[[str], float],
) -> dict[str, float]:
    """Leg 3 position policy: filter `positions` (market -> signed size,
    e.g. exchange truth from execution.reconciler.get_reconciled_positions)
    down to markets whose |notional| exceeds the seeded ride threshold.
    Markets at or under the threshold are simply excluded from the
    result — they are left to ride, not force-closed.
    """
    limit = _ride_limit_usd(conn)
    return {
        market: size
        for market, size in positions.items()
        if abs(size) > _NOTIONAL_EPSILON and abs(size) * price_lookup(market) > limit
    }


@dataclass
class DeadmanFlattener:
    """Drives risk.breakers.DegradedModeState through the leg-3 flatten
    loop: each `tick()` places reduce-only IOC orders (via OrderMachine) for
    every position over the ride threshold, pages the operator at most once
    per PAGE_INTERVAL_SECONDS while degraded mode stays active, and exits
    degraded mode once no position needs flattening. One instance per
    strategy/sub-account (mirrors OrderMachine/HLClient's one-per-signer
    convention).
    """

    conn: sqlite3.Connection
    order_machine: OrderMachine
    rate_limit: RateLimitManager
    account: str
    strategy_id: str
    state: DegradedModeState = field(default_factory=DegradedModeState)
    _last_page_at: Optional[datetime] = field(default=None, repr=False)
    _seq: int = field(default=0, repr=False)

    def tick(
        self,
        now: datetime,
        positions: dict[str, float],
        price_lookup: Callable[[str], float],
        reason: str = "venue_outage",
    ) -> list[dict]:
        """One degraded-mode tick. `positions` must be exchange-truth (e.g.
        execution.reconciler.get_reconciled_positions output), not raw
        ledger belief. Returns the order rows placed this tick (empty if
        nothing needed flattening, whether because nothing is over the ride
        threshold or degraded mode was never entered).
        """
        to_flatten = positions_to_flatten(self.conn, positions, price_lookup)

        if not to_flatten:
            self.state.exit(now)
            return []

        self.state.enter(now, reason)
        self._maybe_page(now, to_flatten)

        placed: list[dict] = []
        for market in sorted(to_flatten):
            size = to_flatten[market]
            self.rate_limit.reserve_spend(self.account, kind="cancel")
            self._seq += 1
            row = self.order_machine.place_order(
                strategy_id=self.strategy_id,
                intent_seq=_now_ms(now) * 1000 + self._seq,
                market=market,
                side="sell" if size > 0 else "buy",
                order_type="reduce_only_ioc",
                size=abs(size),
                limit_px=price_lookup(market),
                reduce_only=True,
                # Board #29: exempt from order_machine's StrategyPaused
                # chokepoint — a paused strategy (reconciler drift-halt) is
                # exactly when this reduce-only flatten must still run.
                emergency=True,
            )
            placed.append(row)
        return placed

    def _maybe_page(self, now: datetime, to_flatten: dict[str, float]) -> None:
        if (self._last_page_at is not None
                and (now - self._last_page_at).total_seconds() < PAGE_INTERVAL_SECONDS):
            return
        self._last_page_at = now
        entered_at = self.state.entered_at.isoformat() if self.state.entered_at else "?"
        alert(
            "critical",
            f"degraded mode: flattening {self.strategy_id}",
            f"markets={sorted(to_flatten)} entered_at={entered_at}",
        )
