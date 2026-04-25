"""Bug-loop discipline (CLAUDE.md): the dashboard's /api/command 'force-tick'
action and any external caller must be able to import force_tick from the
scheduler. The function was missing prior to 2026-04-25, causing the command
endpoint to 500 with AttributeError."""

def test_scheduler_exposes_force_tick_callable():
    from orchestrator import scheduler
    assert hasattr(scheduler, 'force_tick'), \
        "scheduler.force_tick is required by the dashboard command endpoint"
    assert callable(scheduler.force_tick), \
        "scheduler.force_tick must be callable"


def test_force_tick_delegates_to_tick_mock_false(monkeypatch):
    """force_tick is a thin wrapper around tick(mock=False); it must return
    the same dict shape so the command endpoint can pass it back as JSON."""
    from orchestrator import scheduler
    sentinel = {"timestamp": "fake", "actions": []}
    captured = {}
    def fake_tick(**kw):
        captured.update(kw)
        return sentinel
    monkeypatch.setattr(scheduler, "tick", fake_tick)
    out = scheduler.force_tick()
    assert out is sentinel
    assert captured.get("mock") is False, \
        f"force_tick must call tick(mock=False); got mock={captured.get('mock')}"
