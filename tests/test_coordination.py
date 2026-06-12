"""Tests for orchestrator.coordination — the Honker coordination backbone (P0.5).

Discipline: real honker, no mocks. Honker is local SQLite; the boundary is the
DB file itself, so mocking it would test nothing. Every test uses a temp DB and
NEVER touches firm/ledger.db.

Async primitives (queue.claim iterator, stream.subscribe iterator) are driven
through asyncio.run + asyncio.wait_for with tight timeouts so a test can never
hang on a live-wait. The synchronous claim_one() path is preferred where the
async iterator isn't the thing under test.
"""
from __future__ import annotations

import asyncio
import importlib
import sqlite3

import pytest


def _coord():
    return importlib.import_module("orchestrator.coordination")


def _ledger_mod():
    # `from .ledger import ledger` in orchestrator/__init__.py shadows the
    # submodule attribute; reach into the real module via importlib.
    return importlib.import_module("orchestrator.ledger")


@pytest.fixture
def temp_db(tmp_path):
    """A bare temp DB path (no kubera schema). Never firm/ledger.db."""
    return tmp_path / "ledger.db"


@pytest.fixture
def coord(temp_db):
    c = _coord().Coordination(temp_db)
    yield c
    c.close()


# --- enqueue + claim + ack roundtrip ---------------------------------------


def test_enqueue_claim_ack_roundtrip(coord):
    q = coord.research
    job_id = q.enqueue({"idempotency_key": "k1", "ticker": "ETH"})
    assert isinstance(job_id, int) and job_id > 0

    job = q.claim_one("worker-1")
    assert job is not None
    assert job.payload["idempotency_key"] == "k1"
    assert job.payload["ticker"] == "ETH"

    assert job.ack() is True
    # Nothing left to claim.
    assert q.claim_one("worker-1") is None


def test_all_four_queues_have_45min_visibility_and_3_attempts(coord):
    for q in (coord.research, coord.data_requests, coord.backtest, coord.code_review):
        assert q.visibility_timeout_s == 2700
        assert q.max_attempts == 3


# --- transactional rollback -------------------------------------------------


def test_transactional_rollback_leaves_no_business_row_and_no_downstream_job(coord):
    """If fn raises inside the transaction, the business write AND the
    transactionally-enqueued downstream job both roll back together."""
    conn = sqlite3.connect(coord.path)
    conn.execute("CREATE TABLE biz (idempotency_key TEXT PRIMARY KEY, val TEXT)")
    conn.commit()
    conn.close()

    q = coord.research
    q.enqueue({"idempotency_key": "roll-1"})
    job = q.claim_one("w")

    def fn(tx, payload):
        tx.execute(
            "INSERT INTO biz (idempotency_key, val) VALUES (?, ?)",
            [payload["idempotency_key"], "x"],
        )
        # Downstream job enqueued in the SAME tx — must also roll back.
        coord.backtest.enqueue({"idempotency_key": "downstream-1"}, tx=tx)
        raise RuntimeError("boom mid-transaction")

    with pytest.raises(RuntimeError, match="boom"):
        coord.process_job(job, fn, idempotency_table="biz", idempotency_key="roll-1")

    conn = sqlite3.connect(coord.path)
    rows = conn.execute("SELECT count(*) FROM biz").fetchone()[0]
    conn.close()
    assert rows == 0, "business row should have rolled back"
    assert coord.backtest.claim_one("w2") is None, "downstream job should have rolled back"


# --- idempotency ------------------------------------------------------------


def test_idempotency_second_call_acks_without_running_fn(coord):
    conn = sqlite3.connect(coord.path)
    conn.execute("CREATE TABLE biz (idempotency_key TEXT PRIMARY KEY, val TEXT)")
    conn.commit()
    conn.close()

    calls = {"n": 0}

    def fn(tx, payload):
        calls["n"] += 1
        tx.execute(
            "INSERT INTO biz (idempotency_key, val) VALUES (?, ?)",
            [payload["idempotency_key"], "v"],
        )

    q = coord.research
    payload = {"idempotency_key": "idem-1"}

    q.enqueue(payload)
    job1 = q.claim_one("w")
    assert coord.process_job(job1, fn, "biz", "idem-1") is True

    # Same payload again (e.g. crash-after-commit-before-ack redelivery).
    q.enqueue(payload)
    job2 = q.claim_one("w")
    assert coord.process_job(job2, fn, "biz", "idem-1") is True

    assert calls["n"] == 1, "fn must run exactly once"
    conn = sqlite3.connect(coord.path)
    n = conn.execute("SELECT count(*) FROM biz").fetchone()[0]
    conn.close()
    assert n == 1, "exactly one business row"


# --- dead letter ------------------------------------------------------------


def test_dead_letter_after_max_attempts(temp_db):
    """A queue with max_attempts=1 plus a failing fn moves the job into
    _honker_dead once attempts are exhausted (via job.retry on failure)."""
    c = _coord().Coordination(temp_db)
    try:
        q = c.db.queue("dl_test", visibility_timeout_s=2700, max_attempts=1)

        def fn(tx, payload):
            raise RuntimeError("always fails")

        q.enqueue({"idempotency_key": "dead-1"})
        job = q.claim_one("w")
        with pytest.raises(RuntimeError, match="always fails"):
            c.process_job(job, fn, idempotency_table=None, idempotency_key=None)

        conn = sqlite3.connect(c.path)
        dead = conn.execute("SELECT count(*) FROM _honker_dead").fetchone()[0]
        live = conn.execute("SELECT count(*) FROM _honker_live").fetchone()[0]
        conn.close()
        assert dead == 1, "job should be dead-lettered after max_attempts"
        assert live == 0, "no live job remaining"
    finally:
        c.close()


# --- stream publish -> subscribe replay -------------------------------------


def test_stream_publish_then_subscribe_replays_from_offset_zero(coord):
    coord.events.publish({"type": "a", "n": 1})
    coord.events.publish({"type": "b", "n": 2})
    coord.events.publish({"type": "c", "n": 3})

    async def drain():
        out = []
        it = coord.events.subscribe(from_offset=0)
        for _ in range(3):
            ev = await asyncio.wait_for(it.__anext__(), timeout=5.0)
            out.append(ev.payload)
        return out

    got = asyncio.run(drain())
    assert [p["type"] for p in got] == ["a", "b", "c"]
    assert [p["n"] for p in got] == [1, 2, 3]


# --- coexistence with kubera schema -----------------------------------------


def test_honker_open_on_existing_kubera_schema_keeps_tables_intact(temp_db, monkeypatch):
    ledger = _ledger_mod()
    monkeypatch.setattr(ledger, "LEDGER_PATH", temp_db)
    ledger.init_ledger(path=temp_db, seed_rules=False)

    # Sanity: kubera tables exist before honker touches the file.
    conn = sqlite3.connect(temp_db)
    assert conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='signals'"
    ).fetchone()[0] == 1
    conn.close()

    c = _coord().Coordination(temp_db)
    try:
        # Honker works on the same file.
        jid = c.research.enqueue({"idempotency_key": "coexist-1"})
        assert jid > 0
        job = c.research.claim_one("w")
        assert job.ack() is True

        conn = sqlite3.connect(temp_db)
        # Kubera tables still intact.
        assert conn.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='signals'"
        ).fetchone()[0] == 1
        # WAL preserved.
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        # Honker tables present alongside.
        assert conn.execute(
            "SELECT count(*) FROM sqlite_master WHERE name='_honker_live'"
        ).fetchone()[0] == 1
        conn.close()
    finally:
        c.close()


# --- backend flag -----------------------------------------------------------


def test_backend_default_is_polling():
    assert _coord().backend() == "polling"
