"""Rate-limit budget manager (execution/ratelimit.py, P3-RLB).

KUBERA_V2_DESIGN.md §2b "Rate-Limit Budget Manager" (audit C7): HL's request
budget is address-based and volume-earned:

  base_budget   = 10,000 initial buffer + 1 request per 1 USDC of cumulative
                  trading volume (floored).
  cancel_budget = min(base_budget + 100_000, 2 * base_budget) — HL grants a
                  larger allowance for cancels specifically.

The gap between cancel_budget and base_budget is the RESERVE: headroom that
must stay untouched by normal order flow so a breaker/deadman flatten can
still cancel resting orders even when the trading budget is fully burned.
spend() (normal order flow) is hard-capped at base_budget and has no path to
the reserve; reserve_spend() (breaker/deadman only) draws from the reserve
pool exclusively. Market-data pulls (bucket="info") are tracked separately
and never decrement the trading budget — HL's info endpoints don't gate on
this address's trading quota.

Migration ownership: orchestrator/migrations.py belongs to exec-core
(P3-MIG). This module owns its own idempotent schema (apply_schema()) rather
than editing their file — exec-core wires one line (call apply_schema, or
import the SQL) into their MIGRATIONS list at the agreed version number.

Alerting: burn_rate = requests_spent / base_budget >= 50% pages via the
existing orchestrator.alerts.alert path, once per crossing (mirrors
risk.breakers' idempotent-alert pattern — the 'alerted' flag is persisted so
a process restart doesn't lose the debounce and re-page for the same
crossing).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone

from orchestrator.alerts import alert

INITIAL_BUFFER = 10_000
VOLUME_PER_REQUEST_USD = 1.0
CANCEL_RESERVE_CAP = 100_000
BURN_ALERT_THRESHOLD = 0.5

# Board #30: dedicated allocation for the deadman leg-1 scheduleCancel
# heartbeat (execution/deadman.py). Routine pushes charge THIS bucket —
# never the emergency cancel reserve (which reserve_spend keeps exclusively
# for breaker/flatten/emergency actions) and never the trading budget. At
# the push-near-expiry cadence (~every 5 min) 10k covers ~34 days of
# uptime; exhaustion falls back to the reserve (deadman.push_schedule_cancel)
# rather than letting the venue-side deadman quietly stop advancing.
HEARTBEAT_ALLOCATION = 10_000


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def base_budget(volume_earned_usd: float) -> int:
    return INITIAL_BUFFER + int(volume_earned_usd // VOLUME_PER_REQUEST_USD)


def cancel_budget(base: int) -> int:
    return min(base + CANCEL_RESERVE_CAP, base * 2)


class TradingBudgetExhausted(Exception):
    """spend() would exceed the normal (non-reserve) trading budget."""


class ReserveExhausted(Exception):
    """reserve_spend() would exceed the reserved cancel headroom."""


class HeartbeatBudgetExhausted(Exception):
    """spend(bucket='heartbeat') would exceed HEARTBEAT_ALLOCATION."""


@dataclass
class AccountBudget:
    account: str
    requests_spent: int = 0
    reserve_spent: int = 0
    volume_earned_usd: float = 0.0
    info_requests: int = 0
    heartbeat_spent: int = 0
    alerted: bool = False

    @property
    def base_budget(self) -> int:
        return base_budget(self.volume_earned_usd)

    @property
    def cancel_budget(self) -> int:
        return cancel_budget(self.base_budget)

    @property
    def reserve_capacity(self) -> int:
        return self.cancel_budget - self.base_budget

    @property
    def burn_rate(self) -> float:
        budget = self.base_budget
        return self.requests_spent / budget if budget else 1.0

    def record_volume(self, usd: float) -> None:
        if usd < 0:
            raise ValueError("volume must be non-negative")
        self.volume_earned_usd += usd

    def spend(self, n: int = 1, bucket: str = "trading") -> None:
        """Normal order-flow spend. bucket='info' is market-data traffic:
        tracked for observability only, never checked against base_budget.
        bucket='heartbeat' is the deadman leg-1 scheduleCancel allocation
        (board #30): gated at HEARTBEAT_ALLOCATION, structurally separate
        from both the trading budget and the emergency cancel reserve."""
        if bucket == "info":
            self.info_requests += n
            return
        if bucket == "heartbeat":
            if self.heartbeat_spent + n > HEARTBEAT_ALLOCATION:
                raise HeartbeatBudgetExhausted(
                    f"{self.account}: spend({n}, bucket='heartbeat') would "
                    f"exceed HEARTBEAT_ALLOCATION={HEARTBEAT_ALLOCATION} "
                    f"(heartbeat_spent={self.heartbeat_spent})"
                )
            self.heartbeat_spent += n
            return
        if self.requests_spent + n > self.base_budget:
            raise TradingBudgetExhausted(
                f"{self.account}: spend({n}) would exceed base_budget="
                f"{self.base_budget} (requests_spent={self.requests_spent})"
            )
        self.requests_spent += n
        self._maybe_alert()

    def reserve_spend(self, n: int = 1, kind: str = "cancel") -> None:
        """Breaker/deadman-only spend into the cancel-headroom reserve.
        Structurally separate from spend(): normal order flow has no path
        that reaches this method."""
        if self.reserve_spent + n > self.reserve_capacity:
            raise ReserveExhausted(
                f"{self.account}: reserve_spend({n}, kind={kind!r}) would "
                f"exceed reserve_capacity={self.reserve_capacity} "
                f"(reserve_spent={self.reserve_spent})"
            )
        self.reserve_spent += n

    def _maybe_alert(self) -> None:
        if self.alerted or self.burn_rate < BURN_ALERT_THRESHOLD:
            return
        self.alerted = True
        alert(
            "warning",
            "HL rate-limit burn-rate imbalance",
            f"account={self.account} requests_spent={self.requests_spent} "
            f"base_budget={self.base_budget} burn_rate={self.burn_rate:.2%}",
        )


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS rate_limit_budget (
    account            TEXT PRIMARY KEY,
    requests_spent     INTEGER NOT NULL DEFAULT 0,
    reserve_spent      INTEGER NOT NULL DEFAULT 0,
    volume_earned_usd  REAL NOT NULL DEFAULT 0,
    info_requests      INTEGER NOT NULL DEFAULT 0,
    heartbeat_spent    INTEGER NOT NULL DEFAULT 0,
    alerted            INTEGER NOT NULL DEFAULT 0,
    updated_at         TEXT
)
"""


def apply_schema(conn: sqlite3.Connection) -> None:
    """Idempotent CREATE TABLE. exec-core's migration body should call this
    (or replicate SCHEMA_SQL) at the agreed migration version. Tables
    created before the heartbeat bucket (board #30) gain heartbeat_spent via
    a column-guarded ALTER."""
    conn.execute(SCHEMA_SQL)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(rate_limit_budget)")}
    if "heartbeat_spent" not in cols:
        conn.execute(
            "ALTER TABLE rate_limit_budget ADD COLUMN "
            "heartbeat_spent INTEGER NOT NULL DEFAULT 0")
    conn.commit()


class RateLimitStore:
    """Loads/persists AccountBudget rows against an open sqlite3 connection."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        apply_schema(conn)

    def load(self, account: str) -> AccountBudget:
        row = self._conn.execute(
            "SELECT account, requests_spent, reserve_spent, volume_earned_usd, "
            "info_requests, heartbeat_spent, alerted "
            "FROM rate_limit_budget WHERE account = ?",
            (account,),
        ).fetchone()
        if row is None:
            return AccountBudget(account=account)
        return AccountBudget(
            account=row[0],
            requests_spent=row[1],
            reserve_spent=row[2],
            volume_earned_usd=row[3],
            info_requests=row[4],
            heartbeat_spent=row[5],
            alerted=bool(row[6]),
        )

    def save(self, budget: AccountBudget) -> None:
        self._conn.execute(
            """
            INSERT INTO rate_limit_budget
                (account, requests_spent, reserve_spent, volume_earned_usd,
                 info_requests, heartbeat_spent, alerted, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(account) DO UPDATE SET
                requests_spent=excluded.requests_spent,
                reserve_spent=excluded.reserve_spent,
                volume_earned_usd=excluded.volume_earned_usd,
                info_requests=excluded.info_requests,
                heartbeat_spent=excluded.heartbeat_spent,
                alerted=excluded.alerted,
                updated_at=excluded.updated_at
            """,
            (
                budget.account, budget.requests_spent, budget.reserve_spent,
                budget.volume_earned_usd, budget.info_requests,
                budget.heartbeat_spent, int(budget.alerted), _utcnow(),
            ),
        )
        self._conn.commit()


class RateLimitManager:
    """Facade combining persistence with per-account budget objects — the
    entry point order_machine/ws_listener/deadman use. Every call round-trips
    the ledger so a crash loses at most the last unflushed op (financial
    system: budgets must never silently reset on restart).

    Atomicity (board #31b): each load->mutate->save runs inside a single
    write transaction (BEGIN IMMEDIATE taken BEFORE the read), so a
    concurrent writer on another connection cannot interleave between the
    load and the save and get its spend silently clobbered — a lost update
    here means blowing through HL's real budget without knowing. If the
    caller already holds a transaction on this connection, that transaction
    provides the boundary instead."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._store = RateLimitStore(conn)

    def _mutate(self, account: str, fn) -> None:
        """BEGIN IMMEDIATE -> load -> fn(budget) -> save (which commits).
        Rolls back on any failure so a rejected spend releases the lock."""
        started = False
        if not self._conn.in_transaction:
            self._conn.execute("BEGIN IMMEDIATE")
            started = True
        try:
            b = self._store.load(account)
            fn(b)
            self._store.save(b)  # commits, ending the transaction
        except BaseException:
            if started and self._conn.in_transaction:
                self._conn.rollback()
            raise

    def record_volume(self, account: str, usd: float) -> None:
        self._mutate(account, lambda b: b.record_volume(usd))

    def spend(self, account: str, n: int = 1, bucket: str = "trading") -> None:
        self._mutate(account, lambda b: b.spend(n, bucket=bucket))

    def reserve_spend(self, account: str, n: int = 1, kind: str = "cancel") -> None:
        self._mutate(account, lambda b: b.reserve_spend(n, kind=kind))

    def status(self, account: str) -> AccountBudget:
        return self._store.load(account)
