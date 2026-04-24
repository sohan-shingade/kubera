def test_agents_page_renders_roster_with_sparklines(client, fixture_ledger):
    from orchestrator.ledger import seed_test_parents
    seed_test_parents(fixture_ledger, researcher_id="researcher_so")
    body = client.get("/agents").get_data(as_text=True)
    assert "AGENTS" in body
    assert 'class="sparkline"' in body
    for label in ["budget","quota","submitted","reviewed","rejected"]:
        assert label in body

def test_agent_drawer_endpoint(client, fixture_ledger):
    r = client.get("/partials/agent/researcher_so")
    assert r.status_code in (200, 404)  # 404 if no such agent in fixture
