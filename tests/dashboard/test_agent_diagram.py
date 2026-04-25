def test_agent_diagram_partial_renders_each_role(client, fixture_ledger):
    body = client.get("/partials/agent_diagram").get_data(as_text=True)
    assert "<" in body  # is HTML
    for role in ["researcher", "qsd", "tech", "qt"]:
        assert f'data-role="{role}"' in body


def test_agent_diagram_state_reflects_in_flight_sessions(client, fixture_ledger):
    from orchestrator.ledger import seed_test_parents, start_session
    seed_test_parents(fixture_ledger, researcher_id="r_diag")
    start_session(fixture_ledger, "sess_diag", "r_diag", "researcher")
    body = client.get("/partials/agent_diagram").get_data(as_text=True)
    assert 'data-role="researcher"' in body
    # active state must appear once
    assert 'data-state="active"' in body
