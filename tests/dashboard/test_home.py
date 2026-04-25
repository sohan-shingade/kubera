# tests/dashboard/test_home.py
from orchestrator.ledger import insert_signal, promote_strategy_stage, start_session, seed_test_parents


def _seed(db):
    # Seed parent rows so FK chain is intact
    for i in range(12):
        seed_test_parents(db, researcher_id=f"r_b{i}", signal_id=f"sig_b{i}", strategy_id=f"str_b{i}")
        promote_strategy_stage(db, f"str_b{i}", "backtested", "backtested", "auto")
    for i in range(4):
        seed_test_parents(db, researcher_id=f"r_p{i}", signal_id=f"sig_p{i}", strategy_id=f"str_p{i}")
        promote_strategy_stage(db, f"str_p{i}", "backtested", "paper_trading", "auto")
    seed_test_parents(db, researcher_id="researcher_so")
    insert_signal(db, "sig_h1", "researcher_so", {"title": "demo"})
    start_session(db, "sess_h1", "tech_so", "tech")


def test_home_renders_pipeline_with_live_counts(client, fixture_ledger):
    _seed(fixture_ledger)
    body = client.get("/").get_data(as_text=True)
    assert 'data-stage="backtested"' in body and ">12<" in body
    assert 'data-stage="paper_trading"' in body and ">4<" in body


def test_home_renders_vitals_and_agent_heartbeat(client, fixture_ledger):
    _seed(fixture_ledger)
    body = client.get("/").get_data(as_text=True)
    for label in ["sessions/hr", "paper equity", "live capital", "pending signoff", "HALT"]:
        assert label in body


def test_home_sessions_in_flight_shows_running_session(client, fixture_ledger):
    _seed(fixture_ledger)
    body = client.get("/").get_data(as_text=True)
    assert "sess_h1" in body and "tech_so" in body


def test_home_partials_endpoints_respond(client, fixture_ledger):
    _seed(fixture_ledger)
    for name in ["pipeline", "vitals", "ticker", "sessions_in_flight"]:
        r = client.get(f"/partials/{name}")
        assert r.status_code == 200
        assert r.mimetype == "text/html"


def test_home_renders_live_agent_diagram(client, fixture_ledger):
    body = client.get("/").get_data(as_text=True)
    assert "AGENTS · LIVE TOPOLOGY" in body
    for role in ["researcher", "qsd", "tech", "qt"]:
        assert f'data-role="{role}"' in body
