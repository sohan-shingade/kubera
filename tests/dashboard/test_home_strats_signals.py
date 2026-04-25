def test_home_renders_signals_and_strategies_panels(client, fixture_ledger):
    from orchestrator.ledger import seed_test_parents, insert_signal, promote_strategy_stage
    seed_test_parents(fixture_ledger, researcher_id="researcher_so", signal_id="sig_h1", strategy_id="str_h1")
    insert_signal(fixture_ledger, "sig_h1", "researcher_so", {"title": "demo"})
    promote_strategy_stage(fixture_ledger, "str_h1", "submitted", "backtested", "auto")
    body = client.get("/").get_data(as_text=True)
    assert "SIGNALS" in body and "STRATEGIES" in body
    assert "sig_h1" in body and "str_h1" in body


def test_home_strategies_partial_filters_by_stage(client, fixture_ledger):
    from orchestrator.ledger import seed_test_parents, promote_strategy_stage
    seed_test_parents(fixture_ledger, researcher_id="r_f", signal_id="sig_f1", strategy_id="str_bt")
    seed_test_parents(fixture_ledger, researcher_id="r_f", signal_id="sig_f2", strategy_id="str_pp")
    promote_strategy_stage(fixture_ledger, "str_bt", "submitted", "backtested", "auto")
    promote_strategy_stage(fixture_ledger, "str_pp", "backtested", "paper_trading", "auto")
    body_pp = client.get("/partials/home_strategies?stage=paper_trading").get_data(as_text=True)
    assert "str_pp" in body_pp
    assert "str_bt" not in body_pp


def test_strategies_route_is_404(client, fixture_ledger):
    assert client.get("/strategies").status_code == 404
