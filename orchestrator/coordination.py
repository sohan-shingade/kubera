"""Honker coordination backbone for Kubera v2 (KUBERA_V2_DESIGN.md §0).

Standalone module. Nothing in the v1 system imports or invokes this yet — wiring
into the scheduler happens in a later task and only takes effect when the
`coordination.backend` config flag is flipped from the default 'polling' to
'honker'. Until then v1 polling behavior is unchanged.

Honker (v0.2.6) provides Postgres-style durable queues, event streams, and
NOTIFY/LISTEN on the SAME SQLite ledger.db file — no broker, no Redis. Honker's
tables (`_honker_*`) coexist with the kubera schema in one file, so every
backup/restore covers both. honker.open() tolerates an existing non-honker
schema and a WAL journal already set.

Design corrections baked in (verified against the installed package source
2026-06-11):
  * `job.ack()` takes NO `tx=` — ack auto-commits separately, AFTER the business
    transaction. So "wrote but didn't ack" is possible (handled by the
    idempotency check); "acked but didn't write" is impossible.
  * Dead-lettering is NOT automatic on bare no-ack redelivery. The source only
    moves a job into `_honker_dead` on an explicit `retry()`/`fail()` once
    attempts are exhausted (or `sweep_expired()`). So the failure path here calls
    `job.retry()` to obtain the design's "after max_attempts, dead-lettered"
    semantics.
  * `db.scheduler()` does NOT exist; construct `honker.Scheduler(db)` directly.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional

import honker
from honker import Scheduler, crontab

from orchestrator import strategy_config

# Visibility timeout: 45 min. Must exceed the max agent session length (v1 caps
# sessions at 30 min). 300s default would re-dispatch healthy long sessions and
# duplicate LLM spend (KUBERA_V2_DESIGN.md §0 failure-modes table).
VISIBILITY_TIMEOUT_S = 2700
MAX_ATTEMPTS = 3

QUEUE_NAMES = ("research", "data_requests", "backtest", "code_review")
EVENTS_STREAM = "events"
RISK_ALERTS_CHANNEL = "risk_alerts"
CIRCUIT_BREAKERS_CHANNEL = "circuit_breakers"


def backend() -> str:
    """Active coordination backend: 'honker' or 'polling' (default 'polling').

    Thin pass-through to strategy_config so callers depend on coordination, not
    the config module layout.
    """
    return strategy_config.coordination_backend()


class Coordination:
    """Wraps a honker Database over the kubera ledger.db.

    Constructs the four agent-dispatch queues (all 45-min visibility, 3
    attempts), the durable `events` stream, and exposes helpers for the
    transactional worker pattern and cron registration.
    """

    def __init__(self, path: Path | str):
        self.path = str(path)
        self.db = honker.open(self.path)

        self.research = self.db.queue(
            "research", visibility_timeout_s=VISIBILITY_TIMEOUT_S, max_attempts=MAX_ATTEMPTS
        )
        self.data_requests = self.db.queue(
            "data_requests", visibility_timeout_s=VISIBILITY_TIMEOUT_S, max_attempts=MAX_ATTEMPTS
        )
        self.backtest = self.db.queue(
            "backtest", visibility_timeout_s=VISIBILITY_TIMEOUT_S, max_attempts=MAX_ATTEMPTS
        )
        self.code_review = self.db.queue(
            "code_review", visibility_timeout_s=VISIBILITY_TIMEOUT_S, max_attempts=MAX_ATTEMPTS
        )

        self.events = self.db.stream(EVENTS_STREAM)

    def queue(self, name: str):
        """Look up one of the configured dispatch queues by name."""
        if name not in QUEUE_NAMES:
            raise KeyError(f"unknown coordination queue: {name!r}; expected one of {QUEUE_NAMES}")
        return self.db.queue(
            name, visibility_timeout_s=VISIBILITY_TIMEOUT_S, max_attempts=MAX_ATTEMPTS
        )

    def close(self) -> None:
        self.db.close()

    # --- worker pattern ----------------------------------------------------

    def process_job(
        self,
        job,
        fn: Callable[[Any, Any], None],
        idempotency_table: Optional[str],
        idempotency_key: Optional[str],
    ) -> bool:
        """Run `fn` for one claimed `job` under the corrected worker contract.

        Sequence (KUBERA_V2_DESIGN.md §0, corrected 2026-06-11):
          1. Idempotency check: if `idempotency_table`/`idempotency_key` are
             given and a row already exists, the job's output already landed
             (crash-after-commit-before-ack redelivery). Ack and return without
             running fn.
          2. Open ONE db.transaction(). `fn(tx, job.payload)` does all business
             writes plus any transactional `enqueue(tx=tx)` / `publish(tx=tx)` —
             all commit or roll back together (kills the dual-write bug class).
          3. `job.ack()` AFTER the with-block commits — ack does not take tx and
             auto-commits separately. Crash in the commit→ack gap = redelivery,
             absorbed by the idempotency check above.

        On fn exception: the transaction rolls back (no business row, no
        downstream job), a non-transactional failure event is published, and the
        job is handed to `job.retry()` so honker redelivers with backoff and
        dead-letters once attempts are exhausted. The original exception is then
        re-raised for the caller's visibility.

        Returns True if the job was acked (success or idempotent skip).
        """
        payload = job.payload

        if idempotency_table is not None and idempotency_key is not None:
            rows = self.db.query(
                f"SELECT 1 FROM {idempotency_table} WHERE idempotency_key = ?",
                [idempotency_key],
            )
            if rows:
                job.ack()
                return True

        try:
            with self.db.transaction() as tx:
                fn(tx, payload)
            # Commit happened at with-block exit. Ack separately, after commit.
            job.ack()
            return True
        except Exception as exc:
            # Transaction already rolled back. Surface a failure event (best
            # effort, non-transactional) and request a retry so honker can
            # redeliver / eventually dead-letter at max_attempts.
            try:
                self.events.publish(
                    {"type": "job_failed", "queue": job.queue_name, "error": str(exc)}
                )
            except Exception:
                # Never let failure-reporting mask the original error.
                pass
            job.retry(delay_s=0, error=str(exc))
            raise

    # --- notify (low-latency wake-ups; durability lives in the stream) -----

    def notify_risk_alert(self, tx, payload: Any) -> None:
        """Fire a low-latency risk-alert wake on the configured channel inside
        an existing transaction. Durability is the stream's job, not Notify's."""
        tx.notify(RISK_ALERTS_CHANNEL, payload)

    def notify_circuit_breaker(self, tx, payload: Any) -> None:
        """Fire a circuit-breaker wake inside the firing transaction. Per design
        §0, the canonical durable path is the circuit_breaker_log row + the
        events_stream publish in the SAME transaction; this Notify is only a
        fire-and-forget low-latency nudge for a live listener."""
        tx.notify(CIRCUIT_BREAKERS_CHANNEL, payload)

    def listen(self, channel: str):
        """Async iterator of Notifications on `channel` (e.g. risk_alerts,
        circuit_breakers). Starts from the current head — not durable; use the
        stream for replay."""
        return self.db.listen(channel)

    # --- cron registration -------------------------------------------------

    def register_cron(self) -> Scheduler:
        """Register the recurring tasks from KUBERA_V2_DESIGN.md §0 and return
        the Scheduler. NOT invoked anywhere yet — wiring is a later task. The
        scheduler must be .run() by a single leader process to actually fire;
        registrations persist in `_honker_scheduler_tasks`.
        """
        sched = Scheduler(self.db)
        sched.add(name="risk_snapshot", queue="risk_snapshots", schedule=crontab("*/5 * * * *"))
        sched.add(name="data_freshness", queue="data_checks", schedule=crontab("*/15 * * * *"))
        sched.add(name="regime_update", queue="regime", schedule=crontab("0 * * * *"))
        return sched
