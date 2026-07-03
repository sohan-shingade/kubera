"""P0.5b: scheduler ↔ Honker coordination wiring (behind coordination_backend flag).

Discipline (CLAUDE.md): tests first, real honker (no mocks — honker is local
SQLite, the boundary is the DB file). Every test uses a temp ledger + temp firm
root and NEVER touches firm/ledger.db.

The flag default is 'polling' → ZERO behavior change: a polling-mode tick must
not create any honker tables in the ledger. Flipped to 'honker', the scheduler:
  * drains + acks a `wake` queue at the start of each tick,
  * enqueues a wake job when a researcher session produces new work,
  * publishes a per-tick summary to the durable `events` stream,
  * registers cron tasks once at startup, idempotent on a second startup.
"""
from __future__ import annotations

import asyncio
import importlib
import sqlite3

import pytest


def _sched():
    return importlib.import_module("orchestrator.scheduler")


def _coord_mod():
    return importlib.import_module("orchestrator.coordination")


def _ledger_mod():
    return importlib.import_module("orchestrator.ledger")


def _orchestrator_mod():
    return importlib.import_module("orchestrator")


@pytest.fixture
def temp_firm(tmp_path, monkeypatch):
    """Redirect the ledger AND the firm root to a temp tree, then init a real
    kubera schema. Returns the temp ledger path.

    Mirrors the call-time-resolution monkeypatch pattern used by the coordination
    and scheduler suites (ledger.LEDGER_PATH + orchestrator.FIRM_ROOT are both
    read at call time, not bound at def time). orchestrator.FIRM_ROOT is the
    canonical knob (P3, closing the wart #27 duality) — orchestrator/scheduler.py
    resolves it via _firm_root() at call time; scheduler.FIRM_ROOT is a
    deprecated alias no longer read internally, patched here too for
    belt-and-suspenders."""
    ledger = _ledger_mod()
    sched = _sched()
    orchestrator = _orchestrator_mod()
    firm = tmp_path / "firm"
    firm.mkdir()
    db = firm / "ledger.db"
    monkeypatch.setattr(ledger, "LEDGER_PATH", db)
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", firm)
    monkeypatch.setattr(sched, "FIRM_ROOT", firm)
    ledger.init_ledger(path=db, seed_rules=True)
    # Register one researcher + qsd + tech so mock dispatch has agents to pick.
    from orchestrator import _now
    with ledger.ledger(db) as conn:
        conn.execute(
            "INSERT INTO agents (agent_id, role, created_at, active, daily_signal_quota) "
            "VALUES ('researcher_t', 'researcher', ?, 1, 50)",
            (_now(),),
        )
        conn.execute(
            "INSERT INTO agents (agent_id, role, created_at, active) VALUES ('qsd_t', 'qsd', ?, 1)",
            (_now(),),
        )
        conn.execute(
            "INSERT INTO agents (agent_id, role, created_at, active) VALUES ('tech_t', 'tech', ?, 1)",
            (_now(),),
        )
    return db


def _set_backend(monkeypatch, value: str):
    """Force coordination_backend() without rewriting the YAML cache."""
    sc = importlib.import_module("orchestrator.strategy_config")
    monkeypatch.setattr(sc, "coordination_backend", lambda: value)


# --- polling mode: zero honker footprint ------------------------------------


def test_polling_tick_creates_no_honker_tables(temp_firm, monkeypatch):
    """Flag = polling → a mock tick must not create any _honker_* tables. This
    is the load-bearing 'fallback is untouched' invariant."""
    _set_backend(monkeypatch, "polling")
    sched = _sched()
    sched.tick(mock=True)

    conn = sqlite3.connect(temp_firm)
    honker_tables = conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name LIKE '_honker_%'"
    ).fetchone()[0]
    conn.close()
    assert honker_tables == 0, "polling mode must not touch honker"


# --- honker mode: wake enqueue + drain + events -----------------------------


def test_honker_tick_enqueues_wake_on_researcher_work(temp_firm, monkeypatch):
    """Flag = honker → a mock tick that produces a researcher signal enqueues a
    wake job on the `wake` queue (shortens next-tick latency)."""
    _set_backend(monkeypatch, "honker")
    sched = _sched()
    # Force the researcher dispatch path to fire (queue is empty → researcher_needed).
    summary = sched.tick(mock=True)
    assert any(a["type"] == "researcher_session" for a in summary["actions"]), \
        "precondition: researcher session must have run"

    coord = _coord_mod().Coordination(temp_firm)
    try:
        wq = coord.db.queue("wake", visibility_timeout_s=2700, max_attempts=3)
        # The tick drains at its own start; a wake enqueued DURING this tick is
        # still claimable now (it was produced after the drain).
        job = wq.claim_one("test-worker")
        assert job is not None, "researcher work should have enqueued a wake job"
        job.ack()
    finally:
        coord.close()


def test_honker_tick_drains_wake_queue_at_start(temp_firm, monkeypatch):
    """A wake job sitting in the queue before a tick is drained+acked by the
    tick (so the queue doesn't grow unbounded)."""
    _set_backend(monkeypatch, "honker")
    sched = _sched()

    # Pre-seed a stale wake job.
    coord = _coord_mod().Coordination(temp_firm)
    try:
        wq = coord.db.queue("wake", visibility_timeout_s=2700, max_attempts=3)
        wq.enqueue({"reason": "stale"})
    finally:
        coord.close()

    sched.tick(mock=True)

    # The pre-seeded job must have been claimed+acked at tick start. (A fresh
    # wake from this tick's own researcher work may exist; we assert the stale
    # one is gone by checking the acked count via _honker_dead/live emptiness of
    # the stale payload — simplest: confirm at most the in-tick wake remains.)
    coord = _coord_mod().Coordination(temp_firm)
    try:
        wq = coord.db.queue("wake", visibility_timeout_s=2700, max_attempts=3)
        remaining = []
        while True:
            j = wq.claim_one("drain-check")
            if j is None:
                break
            remaining.append(j.payload)
            j.ack()
        assert {"reason": "stale"} not in remaining, \
            "stale wake job must have been drained at tick start"
    finally:
        coord.close()


def test_honker_tick_publishes_event_to_stream(temp_firm, monkeypatch):
    """Each honker-mode tick publishes a summary event to the durable events
    stream (observability; tx-less publish is fine)."""
    _set_backend(monkeypatch, "honker")
    sched = _sched()
    sched.tick(mock=True)

    coord = _coord_mod().Coordination(temp_firm)
    try:
        async def drain():
            it = coord.events.subscribe(from_offset=0)
            return await asyncio.wait_for(it.__anext__(), timeout=5.0)

        ev = asyncio.run(drain())
        assert ev.payload.get("type") == "tick", \
            f"expected a tick event, got {ev.payload!r}"
    finally:
        coord.close()


def test_polling_tick_publishes_no_event(temp_firm, monkeypatch):
    """Polling mode publishes nothing — no events stream, no honker tables."""
    _set_backend(monkeypatch, "polling")
    sched = _sched()
    sched.tick(mock=True)

    conn = sqlite3.connect(temp_firm)
    has_events = conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE name LIKE '_honker_%'"
    ).fetchone()[0]
    conn.close()
    assert has_events == 0


# --- cron registration: once, idempotent ------------------------------------


def test_honker_startup_registers_cron_idempotently(temp_firm, monkeypatch):
    """The scheduler's honker-startup hook registers the design's cron tasks and
    is safe to call twice (second startup re-adds the same names without error
    and without duplicating rows)."""
    _set_backend(monkeypatch, "honker")
    sched = _sched()

    sched._honker_startup()
    sched._honker_startup()

    conn = sqlite3.connect(temp_firm)
    n = conn.execute("SELECT count(*) FROM _honker_scheduler_tasks").fetchone()[0]
    conn.close()
    assert n == 3, "exactly the 3 design cron tasks, no duplicates"


def test_polling_startup_is_noop(temp_firm, monkeypatch):
    """Polling-mode startup hook must not create honker tables."""
    _set_backend(monkeypatch, "polling")
    sched = _sched()
    sched._honker_startup()

    conn = sqlite3.connect(temp_firm)
    n = conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE name LIKE '_honker_%'"
    ).fetchone()[0]
    conn.close()
    assert n == 0
