"""After every ledger write helper, a matching Event must have been emitted.
Each helper test below is independent — use the reset fixture."""
import pytest
from orchestrator.events import subscribe, reset_bus_for_tests, Event
from orchestrator.ledger import (
    insert_signal, update_signal_status,
    record_rejection, start_session, end_session, kill_session,
    promote_strategy_stage, human_approve_live as _unused_import_check,
)

@pytest.fixture
def bus_capture():
    reset_bus_for_tests()
    received: list[Event] = []
    subscribe(received.append)
    yield received
    reset_bus_for_tests()

def test_insert_signal_emits_signal_submitted(fixture_ledger, bus_capture):
    insert_signal(fixture_ledger, signal_id="sig_t1", researcher_id="researcher_so",
                  payload={"title": "test"})
    assert any(e.type == "signal.submitted" and e.target == "sig_t1" for e in bus_capture)

def test_update_signal_status_emits_signal_reviewed(fixture_ledger, bus_capture):
    insert_signal(fixture_ledger, signal_id="sig_t2", researcher_id="r", payload={})
    update_signal_status(fixture_ledger, "sig_t2", status="approved", reviewer="qsd_so", reason="ok")
    types = [e.type for e in bus_capture]
    assert "signal.reviewed" in types

def test_promote_strategy_stage_emits_transition(fixture_ledger, bus_capture):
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
