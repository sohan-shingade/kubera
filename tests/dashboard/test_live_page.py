def test_live_empty_state_when_no_live_real(client, fixture_ledger):
    body = client.get("/live").get_data(as_text=True)
    assert "NO LIVE STRATEGIES" in body or "— idle —" in body
    assert "CLOSEST TO PROMOTION" in body
    assert "THRESHOLDS" in body


def test_live_empty_lists_pending_signoff_first(client, fixture_ledger):
    from orchestrator.ledger import promote_strategy_stage, seed_test_parents
    seed_test_parents(fixture_ledger, researcher_id="r_pend1", signal_id="sig_pend1", strategy_id="str_pend1")
    promote_strategy_stage(fixture_ledger, "str_pend1", "backtested", "live_pending_signoff", "auto")
    body = client.get("/live").get_data(as_text=True)
    assert "str_pend1" in body
    # pending section should appear before livesim section
    assert body.index("str_pend1") < body.index("CLOSEST IN PAPER") if "CLOSEST IN PAPER" in body else True
