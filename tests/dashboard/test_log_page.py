def test_log_renders_events_with_filter_chips(client, fixture_ledger):
    from orchestrator.ledger import insert_signal, kill_session, start_session
    from orchestrator.ledger import seed_test_parents
    seed_test_parents(fixture_ledger, researcher_id="researcher_so", signal_id="sig_l1")
    insert_signal(fixture_ledger, "sig_l1", "researcher_so", {})
    seed_test_parents(fixture_ledger, researcher_id="tech_so_log")
    start_session(fixture_ledger, "sess_l1", "tech_so_log", "tech")
    kill_session(fixture_ledger, "sess_l1", "test", "human")
    body = client.get("/log").get_data(as_text=True)
    assert "sig_l1" in body and "sess_l1" in body
    assert "signal.submitted" in body
    # filter chips present
    for t in ["all","transitions","sessions","signoff","halt"]:
        assert t in body.lower()

def test_log_filter_query_narrows(client, fixture_ledger):
    body = client.get("/log?type=session.killed").get_data(as_text=True)
    assert "signal.submitted" not in body
