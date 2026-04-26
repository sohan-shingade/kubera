"""Tests for HOME comprehensive demo surface — partial endpoint shape checks."""
from orchestrator.ledger import seed_test_parents, promote_strategy_stage, insert_signal


def test_each_new_partial_endpoint_responds(client, fixture_ledger):
    for path in ["/partials/home_paper", "/partials/home_live",
                 "/partials/home_agents", "/partials/home_audit"]:
        r = client.get(path)
        assert r.status_code == 200, f"{path} -> {r.status_code}"
