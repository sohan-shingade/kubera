import pytest


def _seed_strategy(db, strategy_id, sig_id):
    from orchestrator.ledger import seed_test_parents
    seed_test_parents(db, researcher_id=f"researcher_{strategy_id}",
                      signal_id=sig_id, strategy_id=strategy_id)


def test_signoff_get_renders_summary_and_type_to_confirm(client, fixture_ledger):
    from orchestrator.ledger import promote_strategy_stage
    _seed_strategy(fixture_ledger, "str_so1", "sig_so1")
    promote_strategy_stage(fixture_ledger, "str_so1","live_simulated","live_pending_signoff","auto")
    body = client.get("/signoff/str_so1").get_data(as_text=True)
    assert "str_so1" in body
    assert 'id="confirm-name"' in body
    assert "RISK DISCLOSURES" in body
    assert 'name="reason"' in body

def test_signoff_post_blocks_when_name_does_not_match(client, fixture_ledger):
    from orchestrator.ledger import promote_strategy_stage
    _seed_strategy(fixture_ledger, "str_so2", "sig_so2")
    promote_strategy_stage(fixture_ledger, "str_so2","live_simulated","live_pending_signoff","auto")
    r = client.post("/signoff/str_so2", data={"confirm_name":"wrong","reason":"r"})
    assert r.status_code == 400

def test_signoff_post_promotes_when_name_matches(client, fixture_ledger):
    from orchestrator.ledger import promote_strategy_stage
    _seed_strategy(fixture_ledger, "str_so3", "sig_so3")
    promote_strategy_stage(fixture_ledger, "str_so3","live_simulated","live_pending_signoff","auto")
    r = client.post("/signoff/str_so3", data={"confirm_name":"str_so3","reason":"validated"})
    assert r.status_code == 302
    assert r.headers["Location"].endswith("/live") or r.headers["Location"].endswith("/")
