"""Phase 2 command-palette target pickers."""

from orchestrator.ledger import seed_test_parents, promote_strategy_stage, start_session


def test_promotable_strategies_partial_lists_pending(client, fixture_ledger):
    seed_test_parents(fixture_ledger, researcher_id="r_p", signal_id="sig_p", strategy_id="str_p")
    promote_strategy_stage(fixture_ledger, "str_p",
                           "live_simulated", "live_pending_signoff", "auto")
    r = client.get("/partials/promotable_strategies")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert "str_p" in body
    assert 'data-id="str_p"' in body


def test_promotable_strategies_partial_empty_when_none(client, fixture_ledger):
    body = client.get("/partials/promotable_strategies").get_data(as_text=True)
    assert "no strategies pending signoff" in body


def test_running_sessions_partial_lists_open_sessions(client, fixture_ledger):
    seed_test_parents(fixture_ledger, researcher_id="researcher_so")
    start_session(fixture_ledger, "sess_palette", "researcher_so", "researcher")
    r = client.get("/partials/running_sessions")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert "sess_palette" in body


def test_running_sessions_partial_empty_when_idle(client, fixture_ledger):
    body = client.get("/partials/running_sessions").get_data(as_text=True)
    assert "no running sessions" in body
