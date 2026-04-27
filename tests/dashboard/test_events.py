import pytest
from orchestrator.events import (
    EventBus, Event, EVENT_TYPES,
    subscribe, unsubscribe, emit, reset_bus_for_tests,
)

@pytest.fixture(autouse=True)
def _reset():
    reset_bus_for_tests()
    yield
    reset_bus_for_tests()

def test_closed_event_type_set_is_frozen():
    assert "transition.stage_changed" in EVENT_TYPES
    assert "firm.halt" in EVENT_TYPES
    with pytest.raises(ValueError):
        emit(Event(type="not.a.real.type", at="2026-04-24T00:00:00Z",
                   actor="x", target="y", payload={}))

def test_subscribe_receives_every_emitted_event_in_order():
    received = []
    sub = subscribe(received.append)
    emit(Event("signal.submitted", "2026-04-24T00:00:00Z", "researcher_so", "sig_1", {}))
    emit(Event("signal.reviewed",  "2026-04-24T00:00:01Z", "qsd_so",        "sig_1", {"verdict":"approved"}))
    assert [e.type for e in received] == ["signal.submitted", "signal.reviewed"]
    unsubscribe(sub)

def test_unsubscribe_stops_delivery():
    received = []
    sub = subscribe(received.append)
    unsubscribe(sub)
    emit(Event("session.started", "2026-04-24T00:00:00Z", "tech_so", "sess_1", {}))
    assert received == []

def test_emitter_tolerates_subscriber_exceptions():
    good = []
    def boom(e): raise RuntimeError("bad sub")
    subscribe(boom)
    subscribe(good.append)
    emit(Event("firm.halt", "2026-04-24T00:00:00Z", "human", "firm", {}))
    assert len(good) == 1
