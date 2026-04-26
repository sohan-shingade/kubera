"""STRATEGIES · ALL — full history with stage filter chips and Flint PnL overlay."""
from __future__ import annotations

import sqlite3


def test_route_returns_200(client):
    r = client.get("/partials/cockpit/strategies_all")
    assert r.status_code == 200


def test_default_lists_every_strategy(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_x','researcher_so','2026-04-26','crypto_perps','/tmp/x.json','approved');"
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "                         created_at, artifact_path) VALUES "
        "('s1','sig_x','paper_trading','2026-04-26','/tmp/s.py'),"
        "('s2','sig_x','backtested','2026-04-26','/tmp/s.py');"
    )
    body = client.get("/partials/cockpit/strategies_all").get_data(as_text=True)
    assert "s1" in body and "s2" in body


def test_stage_filter_narrows_results(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_x','researcher_so','2026-04-26','crypto_perps','/tmp/x.json','approved');"
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "                         created_at, artifact_path) VALUES "
        "('s1','sig_x','paper_trading','2026-04-26','/tmp/s.py'),"
        "('s2','sig_x','backtested','2026-04-26','/tmp/s.py');"
    )
    body = client.get("/partials/cockpit/strategies_all?stage=backtested").get_data(as_text=True)
    assert "s2" in body and "s1" not in body


def test_pnl_overlays_flint(client, fixture_ledger, monkeypatch):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_x','researcher_so','2026-04-26','crypto_perps','/tmp/x.json','approved');"
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, venue_paper_id, "
        "                         created_at, artifact_path) VALUES "
        "('strat_07efecc0','sig_x','paper_trading','07efecc0','2026-04-26','/tmp/s.py');"
    )
    monkeypatch.setattr(
        "orchestrator.routes.partials._flint_paper_state",
        lambda: ({"active":1,"equity":0,"pnl":0,"pnl_pct":0,"_initial":0},
                 [{"strategy_id":"strat_07efecc0","venue_paper_id":"07efecc0",
                   "paper_pnl_usd":527,"paper_sharpe":None,
                   "paper_days_completed":0}]),
    )
    body = client.get("/partials/cockpit/strategies_all").get_data(as_text=True)
    assert "+527" in body, "Flint PnL overlay missing on strategies_all"
