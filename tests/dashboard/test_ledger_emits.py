"""After every ledger write helper, a matching Event must have been emitted.
Each helper test below is independent — use the reset fixture."""
import pytest
from orchestrator.events import subscribe, reset_bus_for_tests, Event
from orchestrator.ledger import (
    insert_signal, update_signal_status,
    record_rejection, start_session, end_session, kill_session,
    promote_strategy_stage, human_approve_live,
    seed_test_parents,
)
import orchestrator

@pytest.fixture
def bus_capture():
    reset_bus_for_tests()
    received: list[Event] = []
    subscribe(received.append)
    yield received
    reset_bus_for_tests()

def test_insert_signal_emits_signal_submitted(fixture_ledger, bus_capture):
    seed_test_parents(fixture_ledger, researcher_id="researcher_so")
    insert_signal(fixture_ledger, signal_id="sig_t1", researcher_id="researcher_so",
                  payload={"title": "test"})
    assert any(e.type == "signal.submitted" and e.target == "sig_t1" for e in bus_capture)

def test_update_signal_status_emits_signal_reviewed(fixture_ledger, bus_capture):
    seed_test_parents(fixture_ledger, researcher_id="r_reviewer", signal_id="sig_t2")
    insert_signal(fixture_ledger, signal_id="sig_t2", researcher_id="r_reviewer", payload={})
    update_signal_status(fixture_ledger, "sig_t2", status="approved", reviewer="qsd_so", reason="ok")
    types = [e.type for e in bus_capture]
    assert "signal.reviewed" in types

def test_promote_strategy_stage_emits_transition(fixture_ledger, bus_capture):
    seed_test_parents(fixture_ledger, researcher_id="_r_t1", signal_id="_sig_t1",
                      strategy_id="str_t1")
    promote_strategy_stage(fixture_ledger, strategy_id="str_t1",
                           from_stage="backtested", to_stage="paper_trading",
                           actor="auto")
    hit = [e for e in bus_capture if e.type == "transition.stage_changed"]
    assert len(hit) == 1
    assert hit[0].payload["new_stage"] == "paper_trading"

def test_kill_session_emits_session_killed(fixture_ledger, bus_capture):
    start_session(fixture_ledger, session_id="sess_t1", agent_id="tech_so", role="tech")
    kill_session(fixture_ledger, "sess_t1", reason="test", by="human")
    assert any(e.type == "session.killed" and e.target == "sess_t1" for e in bus_capture)


def test_end_session_uses_agent_id_as_actor(fixture_ledger, bus_capture):
    """end_session must emit session.ended with actor == agent_id (not 'unknown')."""
    start_session(fixture_ledger, session_id="sess_end1", agent_id="qt_so", role="qt")
    bus_capture.clear()  # discard the session.started event
    end_session(fixture_ledger, "sess_end1", agent_id="qt_so", outcome="completed")
    ended = [e for e in bus_capture if e.type == "session.ended"]
    assert len(ended) == 1, f"expected 1 session.ended event, got {ended}"
    assert ended[0].target == "sess_end1"
    assert ended[0].actor == "qt_so", (
        f"actor should be 'qt_so' (the agent_id arg), got '{ended[0].actor}'"
    )
    assert ended[0].payload["outcome"] == "completed"


def test_human_approve_live_emits_via_production_path(fixture_ledger, bus_capture):
    """orchestrator.human_approve_live (the production path) must emit
    human.signoff and transition.stage_changed → live_real."""
    # Seed parent rows so promote_strategy_stage finds the strategy.
    seed_test_parents(fixture_ledger, researcher_id="_r_so1", signal_id="_sig_so1",
                      strategy_id="str_signoff1")
    # Advance a strategy to live_pending_signoff using the ledger helper.
    promote_strategy_stage(
        fixture_ledger, strategy_id="str_signoff1",
        from_stage="live_simulated", to_stage="live_pending_signoff",
        actor="auto",
    )
    bus_capture.clear()  # only care about the signoff events

    # Call the canonical production path: orchestrator.human_approve_live
    # (which now delegates to ledger.human_approve_live via the thin wrapper).
    # LEDGER_PATH is already monkeypatched to fixture_ledger by the fixture_ledger
    # fixture (via conftest.py), so the call resolves to the right DB.
    orchestrator.human_approve_live("str_signoff1", human_name="ops_team", notes="cleared for live")

    types = [e.type for e in bus_capture]
    assert "human.signoff" in types, f"human.signoff not emitted; got: {types}"
    assert "transition.stage_changed" in types, f"transition.stage_changed not emitted; got: {types}"

    signoff = next(e for e in bus_capture if e.type == "human.signoff")
    assert signoff.actor == "ops_team"
    assert signoff.target == "str_signoff1"
    assert signoff.payload["reason"] == "cleared for live"

    transition = next(e for e in bus_capture if e.type == "transition.stage_changed")
    assert transition.actor == "human"
    assert transition.payload["old_stage"] == "live_pending_signoff"
    assert transition.payload["new_stage"] == "live_real"

