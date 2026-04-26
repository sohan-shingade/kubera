"""Trading book — paper sub-section + live sub-section in one panel."""
from __future__ import annotations

import sqlite3


def test_route_returns_200(client):
    r = client.get("/partials/cockpit/trading_book")
    assert r.status_code == 200


def test_paper_subsection_renders_strategies(client, fixture_ledger, monkeypatch):
    monkeypatch.setattr(
        "orchestrator.routes.partials._flint_paper_state",
        lambda: ({"active": 1, "equity": 10527, "pnl": 527,
                  "pnl_pct": 5.27, "_initial": 10000.0},
                 [{"strategy_id": "strat_demo", "strategy_name": "DemoStrat",
                   "stage": "paper_trading", "venue_paper_id": "vp1",
                   "market": "BTC-PERP", "venue": "hyperliquid", "status": "live",
                   "initial_capital_usd": 10000, "paper_pnl_usd": 527,
                   "paper_sharpe": None, "paper_days_completed": 0,
                   "started_at": 0}]),
    )
    body = client.get("/partials/cockpit/trading_book").get_data(as_text=True)
    assert "PAPER" in body
    assert "strat_demo" in body
    assert "+527" in body or "527" in body


def test_live_subsection_renders_idle_message_when_zero(client, fixture_ledger):
    body = client.get("/partials/cockpit/trading_book").get_data(as_text=True)
    assert "LIVE" in body
    assert "no live capital deployed" in body.lower()


def test_live_subsection_renders_rows_when_present(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_l','researcher_so','2026-04-26','crypto_perps','/tmp/l.json','approved');"
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "                         created_at, artifact_path, strategy_name, "
        "                         live_capital_usd, live_pnl_usd) VALUES "
        "('strat_live','sig_l','live_real','2026-04-26','/tmp/s.py','LiveDemo',2500,12);"
    )
    body = client.get("/partials/cockpit/trading_book").get_data(as_text=True)
    assert "strat_live" in body
    assert "2,500" in body or "2500" in body
