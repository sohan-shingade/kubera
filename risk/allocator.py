"""Capital allocator — deterministic owner of "who gets capital" (E10).

Implements the 5 rules of KUBERA_V2_DESIGN.md §4 Capital Allocator
(lines ~2275-2290):

  1. Invariant on every promotion: Σ target_pct of live strategies
     ≤ 100% AND projected margin utilization < 60%.  The margin
     threshold is read from the seeded ``risk_limits`` table
     (``margin_utilization_max``), never hardcoded.
  2. Promotion request when the book is full → strategy waits in
     ``deferred``.  ALL admission is serialized through this component
     inside the single ledger transaction/connection (single-writer):
     two parallel researchers cannot both observe headroom and both
     fund — this kills the parallel-researcher concentration race
     (design flow #4).
  3. Funding floor: never fund below max(strategy.min_capital_usd,
     $1,500 venue floor).
  4. Rebalancing on retire/demote: freed capital (the released
     strategy's target_pct, treated as this pass's budget) first tops
     up under-target LIVE strategies by yield rank, then funds the
     best deferred candidate(s) — lowest yield rank first, FIFO within
     equal rank — while both budget and the rule-1 invariants permit.
  5. Every decision is logged as an ``events_log`` row (actor
     ``allocator``) plus a ``capital_allocation`` row update.

Margin projection model (documented simplification): every strategy is
assumed to deploy its full target at the venue default leverage
(``leverage_default``, design §2: default 3x ⇒ initial margin = 1/3 of
notional).  Hence

    projected_margin_util_pct = Σ target_pct * (1 / leverage_default)

This is deliberately conservative and position-agnostic; the live risk
engine (risk/monitors.py) owns the real-time margin number.

Yield rank + FIFO state lives in the allocator-private
``allocator_queue`` table (created idempotently here); the canonical
allocation state lives in ``capital_allocation`` (migration 9).
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

# HL venue minimum viable funding (design rule 3). Used only if no
# 'venue_funding_floor_usd' row exists in risk_limits.
_DEFAULT_VENUE_FLOOR_USD = 1500.0

_RELEASE_REASONS = ("retire", "demote")

_QUEUE_SCHEMA = """
CREATE TABLE IF NOT EXISTS allocator_queue (
    seq             INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_id     TEXT UNIQUE NOT NULL,
    yield_rank      REAL NOT NULL,
    min_capital_usd REAL NOT NULL,
    requested_at    TEXT NOT NULL
)
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Allocator:
    """Single-writer capital admission over a ledger connection.

    All mutations go through the supplied ``conn``; callers own commit
    boundaries (each public method commits on success so every decision
    is durable with its event row).
    """

    def __init__(self, conn: sqlite3.Connection, *, nav_usd: float,
                 leverage_default: float = 3.0) -> None:
        if nav_usd <= 0:
            raise ValueError(f"nav_usd must be positive, got {nav_usd}")
        if leverage_default <= 0:
            raise ValueError("leverage_default must be positive")
        self._conn = conn
        self._conn.row_factory = sqlite3.Row
        self.nav_usd = float(nav_usd)
        self.leverage_default = float(leverage_default)
        self._conn.execute(_QUEUE_SCHEMA)

    # -- threshold reads (DB-sourced, never constants) ------------------

    def _margin_cap_pct(self) -> float:
        row = self._conn.execute(
            "SELECT threshold FROM risk_limits "
            "WHERE limit_id = 'margin_utilization_max' AND enabled = 1"
        ).fetchone()
        if row is None:
            raise RuntimeError(
                "risk_limits missing 'margin_utilization_max' — ledger "
                "not seeded (orchestrator/seeds.py)")
        return float(row[0])

    def _venue_floor_usd(self) -> float:
        row = self._conn.execute(
            "SELECT threshold FROM risk_limits "
            "WHERE limit_id = 'venue_funding_floor_usd' AND enabled = 1"
        ).fetchone()
        return float(row[0]) if row is not None else _DEFAULT_VENUE_FLOOR_USD

    # -- internals -------------------------------------------------------

    def _sum_live_target_pct(self) -> float:
        return float(self._conn.execute(
            "SELECT COALESCE(SUM(target_pct), 0.0) FROM capital_allocation "
            "WHERE status = 'live'").fetchone()[0])

    def _fits(self, add_target_pct: float) -> bool:
        """Rule-1 invariant check for funding ``add_target_pct`` more."""
        post_sum = self._sum_live_target_pct() + add_target_pct
        if post_sum > 100.0 + 1e-9:
            return False
        projected_margin = post_sum * (1.0 / self.leverage_default)
        return projected_margin < self._margin_cap_pct() - 1e-9

    def _log_event(self, type_: str, strategy_id: str, payload: dict) -> None:
        self._conn.execute(
            "INSERT INTO events_log (at, actor, type, target, payload) "
            "VALUES (?, ?, ?, ?, ?)",
            (_now(), "allocator", type_, strategy_id, json.dumps(payload)))

    def _upsert_queue(self, strategy_id: str, yield_rank: float,
                      min_capital_usd: float) -> None:
        # INSERT OR REPLACE issues a fresh seq, so a re-request goes to
        # the back of the FIFO within its rank.
        self._conn.execute(
            "INSERT OR REPLACE INTO allocator_queue "
            "(strategy_id, yield_rank, min_capital_usd, requested_at) "
            "VALUES (?, ?, ?, ?)",
            (strategy_id, float(yield_rank), float(min_capital_usd), _now()))

    def _write_allocation(self, strategy_id: str, *, status: str,
                          target_pct: float, current_pct: float,
                          allocated_usd: float,
                          min_capital_usd: float) -> None:
        now = _now()
        self._conn.execute(
            """
            INSERT INTO capital_allocation
                (strategy_id, status, target_pct, current_pct,
                 allocated_usd, min_capital_usd, promoted_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(strategy_id) DO UPDATE SET
                status = excluded.status,
                target_pct = excluded.target_pct,
                current_pct = excluded.current_pct,
                allocated_usd = excluded.allocated_usd,
                min_capital_usd = excluded.min_capital_usd,
                promoted_at = CASE WHEN excluded.status = 'live'
                                   THEN excluded.promoted_at
                                   ELSE capital_allocation.promoted_at END,
                updated_at = excluded.updated_at
            """,
            (strategy_id, status, target_pct, current_pct, allocated_usd,
             min_capital_usd, now if status == "live" else None, now))

    def _fund(self, strategy_id: str, floor_usd: float, target_pct: float,
              min_capital_usd: float, *, via: str) -> None:
        self._write_allocation(
            strategy_id, status="live", target_pct=target_pct,
            current_pct=target_pct, allocated_usd=floor_usd,
            min_capital_usd=min_capital_usd)
        self._log_event("allocation_funded", strategy_id, {
            "allocated_usd": floor_usd, "target_pct": target_pct,
            "nav_usd": self.nav_usd, "via": via})

    # -- public API -------------------------------------------------------

    def request_promotion(self, strategy_id: str, min_capital_usd: float,
                          yield_rank_hint: float) -> str:
        """Serialized admission: fund if invariants hold, else defer.

        Returns ``'funded'`` or ``'deferred'``.
        """
        existing = self._conn.execute(
            "SELECT status FROM capital_allocation WHERE strategy_id = ?",
            (strategy_id,)).fetchone()
        if existing is not None and existing["status"] == "live":
            return "funded"  # idempotent re-request

        floor_usd = max(float(min_capital_usd), self._venue_floor_usd())
        target_pct = floor_usd / self.nav_usd * 100.0
        self._upsert_queue(strategy_id, yield_rank_hint, min_capital_usd)

        if self._fits(target_pct):
            self._fund(strategy_id, floor_usd, target_pct, min_capital_usd,
                       via="request_promotion")
            self._conn.commit()
            return "funded"

        self._write_allocation(
            strategy_id, status="deferred", target_pct=target_pct,
            current_pct=0.0, allocated_usd=0.0,
            min_capital_usd=min_capital_usd)
        self._log_event("allocation_deferred", strategy_id, {
            "requested_usd": floor_usd, "target_pct": target_pct,
            "yield_rank": yield_rank_hint,
            "sum_live_target_pct": self._sum_live_target_pct()})
        self._conn.commit()
        return "deferred"

    def release(self, strategy_id: str, reason: str) -> None:
        """Retire/demote a live strategy and rebalance (rule 4)."""
        if reason not in _RELEASE_REASONS:
            raise ValueError(
                f"reason must be one of {_RELEASE_REASONS}, got {reason!r}")
        row = self._conn.execute(
            "SELECT * FROM capital_allocation WHERE strategy_id = ?",
            (strategy_id,)).fetchone()
        if row is None or row["status"] != "live":
            raise KeyError(f"{strategy_id} is not a live allocation")

        freed_pct = float(row["target_pct"] or 0.0)
        # 'retired' is not in the status CHECK set; retire -> paused
        # (terminal here), demote -> paper (back to paper stage).
        new_status = "paused" if reason == "retire" else "paper"
        now = _now()
        self._conn.execute(
            "UPDATE capital_allocation SET status = ?, target_pct = 0.0, "
            "current_pct = 0.0, allocated_usd = 0.0, updated_at = ? "
            "WHERE strategy_id = ?", (new_status, now, strategy_id))
        self._log_event("allocation_released", strategy_id, {
            "reason": reason, "freed_pct": freed_pct,
            "new_status": new_status})

        # (4a) top up under-target live strategies by yield rank, FIFO.
        budget = freed_pct
        under = self._conn.execute(
            """
            SELECT ca.strategy_id, ca.target_pct, ca.current_pct
            FROM capital_allocation ca
            JOIN allocator_queue q ON q.strategy_id = ca.strategy_id
            WHERE ca.status = 'live' AND ca.current_pct < ca.target_pct - 1e-12
            ORDER BY q.yield_rank ASC, q.seq ASC
            """).fetchall()
        for u in under:
            if budget <= 1e-12:
                break
            deficit = float(u["target_pct"]) - float(u["current_pct"])
            topup = min(deficit, budget)
            budget -= topup
            new_current = float(u["current_pct"]) + topup
            self._conn.execute(
                "UPDATE capital_allocation SET current_pct = ?, "
                "allocated_usd = ?, updated_at = ? WHERE strategy_id = ?",
                (new_current, new_current * self.nav_usd / 100.0, _now(),
                 u["strategy_id"]))
            self._log_event("allocation_topup", u["strategy_id"], {
                "topup_pct": topup, "current_pct": new_current,
                "source": strategy_id})

        # (4b) fund best deferred candidate(s): lowest rank, FIFO within
        # rank, first-fit against remaining budget + rule-1 invariants.
        deferred = self._conn.execute(
            """
            SELECT ca.strategy_id, ca.min_capital_usd
            FROM capital_allocation ca
            JOIN allocator_queue q ON q.strategy_id = ca.strategy_id
            WHERE ca.status = 'deferred'
            ORDER BY q.yield_rank ASC, q.seq ASC
            """).fetchall()
        for d in deferred:
            floor_usd = max(float(d["min_capital_usd"]),
                            self._venue_floor_usd())
            target_pct = floor_usd / self.nav_usd * 100.0
            if target_pct <= budget + 1e-9 and self._fits(target_pct):
                budget -= target_pct
                self._fund(d["strategy_id"], floor_usd, target_pct,
                           float(d["min_capital_usd"]), via="release")

        self._conn.commit()
