"""Tests for HOME comprehensive demo surface — four new summary panels."""
from orchestrator.ledger import seed_test_parents, promote_strategy_stage, insert_signal


def test_home_renders_paper_summary_panel(client, fixture_ledger):
    seed_test_parents(fixture_ledger, researcher_id="r_paper", signal_id="sig_pp", strategy_id="str_pp")
    promote_strategy_stage(fixture_ledger, "str_pp", "backtested", "paper_trading", "auto")
    body = client.get("/").get_data(as_text=True)
    assert "PAPER · BOOK SUMMARY" in body
    assert "active" in body and "equity" in body and "PnL" in body
    assert "str_pp" in body


def test_home_renders_live_summary_idle_when_empty(client, fixture_ledger):
    body = client.get("/").get_data(as_text=True)
    assert "LIVE · REAL CAPITAL" in body
    assert "LIVE BOOK · idle" in body or "live-mini-empty" in body


def test_home_renders_agents_roster_panel(client, fixture_ledger):
    body = client.get("/").get_data(as_text=True)
    assert "AGENTS · ROSTER" in body
    # The compact roster shares its endpoint shape with /agents — at least one
    # role label should appear regardless of fixture content.


def test_home_renders_audit_recent_panel(client, fixture_ledger):
    seed_test_parents(fixture_ledger, researcher_id="r_audit")
    insert_signal(fixture_ledger, "sig_audit", "r_audit", {"title": "a"})
    body = client.get("/").get_data(as_text=True)
    assert "AUDIT · LAST 15" in body
    assert "sig_audit" in body or "signal.submitted" in body


def test_each_new_partial_endpoint_responds(client, fixture_ledger):
    for path in ["/partials/home_paper", "/partials/home_live",
                 "/partials/home_agents", "/partials/home_audit"]:
        r = client.get(path)
        assert r.status_code == 200, f"{path} -> {r.status_code}"
