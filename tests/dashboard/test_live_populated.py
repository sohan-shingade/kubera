def test_live_populated_shows_capital_and_positions(client, fixture_ledger, monkeypatch):
    from orchestrator import ledger as L
    import sys
    import importlib
    importlib.import_module("orchestrator.ledger")
    LM = sys.modules["orchestrator.ledger"]
    # Insert a live_real row with fake capital/positions
    # Need parent rows first
    import sqlite3
    conn = sqlite3.connect(fixture_ledger)
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute(
        "INSERT INTO strategies (strategy_id, stage, live_capital_usd, live_pnl_usd, "
        "live_venue, live_positions_json, live_drawdown_pct, parent_signal_id, "
        "created_at, artifact_path) "
        "VALUES ('str_lr1','live_real',50000,1250,'drift','[{\"mkt\":\"SOL-PERP\",\"size\":12}]',"
        "0.5,'sig_dummy','2026-01-01T00:00:00Z','')"
    )
    conn.commit()
    conn.close()
    body = client.get("/live").get_data(as_text=True)
    assert "str_lr1" in body
    assert "$50,000" in body
    assert "SOL-PERP" in body
    assert "KILL ALL" in body
