def _seed(db, strategy_id, sig_id):
    from orchestrator.ledger import seed_test_parents
    seed_test_parents(db, researcher_id=f"researcher_{strategy_id}",
                      signal_id=sig_id, strategy_id=strategy_id)


def test_command_approve_requires_pending_stage(client, fixture_ledger):
    from orchestrator.ledger import promote_strategy_stage
    _seed(fixture_ledger, "str_c1", "sig_c1")
    promote_strategy_stage(fixture_ledger, "str_c1","submitted","backtested","auto")
    r = client.post("/api/command", json={"action":"approve","target":"str_c1","reason":"r"})
    assert r.status_code == 409

def test_command_approve_promotes_when_pending(client, fixture_ledger):
    from orchestrator.ledger import promote_strategy_stage
    _seed(fixture_ledger, "str_c2", "sig_c2")
    promote_strategy_stage(fixture_ledger, "str_c2","live_simulated","live_pending_signoff","auto")
    r = client.post("/api/command", json={"action":"approve","target":"str_c2","reason":"ok"})
    assert r.status_code == 200
    assert r.json["ok"] is True

def test_command_double_approve_is_idempotent_409(client, fixture_ledger):
    from orchestrator.ledger import promote_strategy_stage
    _seed(fixture_ledger, "str_c3", "sig_c3")
    promote_strategy_stage(fixture_ledger, "str_c3","live_simulated","live_pending_signoff","auto")
    client.post("/api/command", json={"action":"approve","target":"str_c3","reason":"ok"})
    r2 = client.post("/api/command", json={"action":"approve","target":"str_c3","reason":"ok"})
    assert r2.status_code == 409

def test_command_kill_requires_session_id(client, fixture_ledger):
    from orchestrator.ledger import start_session
    start_session(fixture_ledger, "sess_c1","tech_so","tech")
    r = client.post("/api/command", json={"action":"kill","target":"sess_c1","reason":"manual"})
    assert r.status_code == 200

def test_command_halt_toggles_firm_halt_file(tmp_path, client, monkeypatch, fixture_ledger):
    import sys
    import importlib
    importlib.import_module("orchestrator.scheduler")
    SCH = sys.modules["orchestrator.scheduler"]
    halt_file = tmp_path / "firm" / "HALT"
    monkeypatch.setattr(SCH, "HALT_FILE", halt_file)
    monkeypatch.setattr(SCH, "FIRM_ROOT", tmp_path / "firm")
    r = client.post("/api/command", json={"action":"halt"})
    assert r.status_code == 200
    assert halt_file.exists()
    r2 = client.post("/api/command", json={"action":"resume-firm"})
    assert r2.status_code == 200
    assert not halt_file.exists()

def test_command_rejects_unknown_action(client, fixture_ledger):
    assert client.post("/api/command", json={"action":"delete-everything"}).status_code == 400
