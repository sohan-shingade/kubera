"""Tests for embedded dashboard ticker + scheduler.force_tick().

Both pieces let the dashboard process run pipeline ticks itself when no
standalone scheduler daemon is available (e.g. cloud deploys or single-
process local runs).
"""
import time


def _patch_scheduler_tick(monkeypatch):
    import sys
    import importlib
    importlib.import_module("orchestrator.scheduler")
    SCH = sys.modules["orchestrator.scheduler"]
    counter = {"n": 0}

    def fake_tick(*a, **kw):
        counter["n"] += 1

    monkeypatch.setattr(SCH, "tick", fake_tick)
    return SCH, counter


def test_force_tick_runs_tick_in_background(monkeypatch):
    SCH, counter = _patch_scheduler_tick(monkeypatch)
    SCH.force_tick()
    # background thread — give it a moment
    for _ in range(20):
        if counter["n"] >= 1:
            break
        time.sleep(0.05)
    assert counter["n"] == 1


def test_command_force_tick_endpoint_uses_force_tick(client, monkeypatch, fixture_ledger):
    SCH, counter = _patch_scheduler_tick(monkeypatch)
    r = client.post("/api/command", json={"action": "force-tick"})
    assert r.status_code == 200, r.data
    assert r.json["ok"] is True
    for _ in range(20):
        if counter["n"] >= 1:
            break
        time.sleep(0.05)
    assert counter["n"] == 1


def test_create_app_no_ticker_when_env_unset(monkeypatch):
    monkeypatch.delenv("KUBERA_DASH_TICK_INTERVAL", raising=False)
    SCH, counter = _patch_scheduler_tick(monkeypatch)
    from orchestrator.dashboard import create_app
    create_app(testing=True)
    time.sleep(0.3)
    assert counter["n"] == 0


def test_create_app_starts_ticker_when_env_set(monkeypatch):
    monkeypatch.setenv("KUBERA_DASH_TICK_INTERVAL", "0.05")
    SCH, counter = _patch_scheduler_tick(monkeypatch)
    from orchestrator.dashboard import create_app
    create_app(testing=True)
    for _ in range(40):
        if counter["n"] >= 1:
            break
        time.sleep(0.05)
    assert counter["n"] >= 1


def test_create_app_ticker_singleton_per_process(monkeypatch):
    """Calling create_app twice with the env set must not stack two tickers.

    Two ticker threads would mean every interval gets two tick() invocations,
    racing each other and doubling work — exactly what we don't want.
    """
    monkeypatch.setenv("KUBERA_DASH_TICK_INTERVAL", "0.05")
    SCH, counter = _patch_scheduler_tick(monkeypatch)
    from orchestrator.dashboard import create_app
    create_app(testing=True)
    create_app(testing=True)
    time.sleep(0.3)
    # first ticker fires every 0.05s; in 0.3s that's ~6 calls.
    # If two tickers stacked we'd see ~12. Allow generous slack but cap.
    assert 1 <= counter["n"] <= 10
