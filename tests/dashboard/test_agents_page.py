def test_agents_page_renders_roster_with_sparklines(client, fixture_ledger):
    from orchestrator.ledger import seed_test_parents
    seed_test_parents(fixture_ledger, researcher_id="researcher_so")
    body = client.get("/agents").get_data(as_text=True)
    assert "AGENTS" in body
    assert 'sparkline-ascii' in body
    # 24h-window labels — 2026-04-26 replaced empty BUDGET bar + hatched
    # QUOTA bar + hardcoded `—` reviewed/rejected with real counts.
    for label in ["tokens 24h","submitted 24h","reviewed 24h"]:
        assert label in body

def test_agent_drawer_endpoint(client, fixture_ledger):
    r = client.get("/partials/agent/researcher_so")
    assert r.status_code in (200, 404)  # 404 if no such agent in fixture
