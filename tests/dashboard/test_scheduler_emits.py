"""
Verify that scheduler write paths emit the correct ledger events.

Fix A: auto_promote, start_session, and end_session were silent (no _emit
calls). These tests lock in the contract that each path emits the expected
event type with the correct actor, target, and payload after commit.
"""
import sys
import importlib
import sqlite3
import pytest
from orchestrator.events import reset_bus_for_tests, subscribe, Event


@pytest.fixture
def sched_ledger(tmp_path, monkeypatch):
    """Redirect orchestrator.ledger.LEDGER_PATH and scheduler.FIRM_ROOT to
    throwaway temp locations so tests never touch the real firm/ directory.

    NOTE: `import orchestrator.ledger` gives the *function* exported from
    orchestrator/__init__.py.  We use sys.modules to get the actual module.
    """
    # Ensure modules are loaded.
    importlib.import_module("orchestrator.ledger")
    importlib.import_module("orchestrator.scheduler")
    L = sys.modules["orchestrator.ledger"]
    S = sys.modules["orchestrator.scheduler"]

    db = tmp_path / "ledger.db"
    monkeypatch.setattr(L, "LEDGER_PATH", db)
    # scheduler.ledger() resolves LEDGER_PATH at call time via sys.modules so
    # patching the module attribute above is sufficient.

    # Point FIRM_ROOT so HALT-file checks use tmp_path.
    monkeypatch.setattr(S, "FIRM_ROOT", tmp_path)

    L.init_ledger(db, seed_rules=True)
    return db


@pytest.fixture
def bus_capture():
    reset_bus_for_tests()
    received: list[Event] = []
    subscribe(received.append)
    yield received
    reset_bus_for_tests()


def _seed_promotable_strategy(db, strategy_id: str) -> None:
    """Insert the minimal rows (agent → signal → strategy) needed for
    auto_promote to find and promote a 'backtested' strategy.  All FK
    constraints must be satisfied; FOREIGN KEYS are ON in the ledger() ctx.
    """
    conn = sqlite3.connect(str(db))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, daily_token_budget) "
        "VALUES ('researcher_test', 'researcher', '2026-01-01T00:00:00Z', 500000)"
    )
    sig_id = f"sig_for_{strategy_id}"
    conn.execute(
        "INSERT OR IGNORE INTO signals "
        "(signal_id, researcher_id, created_at, asset_class, artifact_path, status) "
        "VALUES (?, 'researcher_test', '2026-01-01T00:00:00Z', 'test', '', 'approved')",
        (sig_id,),
    )
    # Insert a strategy that clearly meets the bt_to_paper promotion rule:
    # min_oos_sharpe=0.8, min_walk_forward_sharpe=0.6, max_correlation_to_book=0.7
    conn.execute(
        """INSERT OR IGNORE INTO strategies
           (strategy_id, parent_signal_id, created_at, artifact_path, stage,
            oos_sharpe, walk_forward_sharpe, correlation_to_book, stage_entered_at)
           VALUES (?, ?, '2026-01-01T00:00:00Z', '', 'backtested',
                   1.5, 1.0, 0.2, '2026-01-01T00:00:00Z')""",
        (strategy_id, sig_id),
    )
    conn.commit()
    conn.close()


# ── Test 1: auto_promote emits transition.stage_changed ──────────────────────

def test_auto_promote_emits_transition(sched_ledger, bus_capture):
    """auto_promote must emit transition.stage_changed for each promoted
    strategy with actor='auto' and the correct old/new stage payload."""
    from orchestrator.scheduler import auto_promote

    _seed_promotable_strategy(sched_ledger, "strat_ap1")

    promotions = auto_promote()

    assert len(promotions) == 1, f"expected 1 promotion, got {promotions}"

    hits = [e for e in bus_capture if e.type == "transition.stage_changed"]
    assert len(hits) == 1, f"expected 1 transition.stage_changed event, got {hits}"

    ev = hits[0]
    assert ev.actor == "auto", f"actor should be 'auto', got '{ev.actor}'"
    assert ev.target == "strat_ap1", f"target should be 'strat_ap1', got '{ev.target}'"
    assert ev.payload["old_stage"] == "backtested", ev.payload
    assert ev.payload["new_stage"] == "paper_trading", ev.payload


# ── Test 2: scheduler.start_session emits session.started ────────────────────

def test_scheduler_start_session_emits(sched_ledger, bus_capture):
    """scheduler.start_session must emit session.started with actor == agent_id."""
    from orchestrator.scheduler import start_session

    session_id = start_session("researcher", "test prompt", agent_id="researcher_so")

    hits = [e for e in bus_capture if e.type == "session.started"]
    assert len(hits) == 1, f"expected 1 session.started event, got {hits}"

    ev = hits[0]
    assert ev.actor == "researcher_so", f"actor should be 'researcher_so', got '{ev.actor}'"
    assert ev.target == str(session_id), (
        f"target should be str(session_id)='{session_id}', got '{ev.target}'"
    )
    assert ev.payload["role"] == "researcher", ev.payload


# ── Test 3: scheduler.end_session emits session.ended ────────────────────────

def test_scheduler_end_session_emits(sched_ledger, bus_capture):
    """scheduler.end_session must emit session.ended with the correct actor."""
    from orchestrator.scheduler import start_session, end_session

    session_id = start_session("qsd", "review prompt", agent_id="qsd_agent")
    bus_capture.clear()  # discard the session.started event

    end_session(session_id, exit_code=0)

    hits = [e for e in bus_capture if e.type == "session.ended"]
    assert len(hits) == 1, f"expected 1 session.ended event, got {hits}"

    ev = hits[0]
    assert ev.target == str(session_id), (
        f"target should be str(session_id)='{session_id}', got '{ev.target}'"
    )
    assert ev.actor == "qsd_agent", (
        f"actor should be 'qsd_agent' (looked up from session row), got '{ev.actor}'"
    )
    assert ev.payload["outcome"] == "completed", ev.payload


def test_scheduler_end_session_null_agent_falls_back_to_scheduler(sched_ledger, bus_capture):
    """If a session has agent_id=NULL, end_session must use 'scheduler' as actor."""
    from orchestrator.scheduler import start_session, end_session

    session_id = start_session("tech", "tech prompt", agent_id=None)
    bus_capture.clear()

    end_session(session_id, exit_code=0)

    hits = [e for e in bus_capture if e.type == "session.ended"]
    assert len(hits) == 1, f"expected 1 session.ended event, got {hits}"
    assert hits[0].actor == "scheduler", (
        f"actor should be 'scheduler' when agent_id is NULL, got '{hits[0].actor}'"
    )
