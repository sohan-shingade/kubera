"""Hero zone — content invariants."""
from __future__ import annotations

import sqlite3


def test_hero_route_returns_200(client):
    r = client.get("/partials/cockpit/hero")
    assert r.status_code == 200


def test_hero_shows_firm_autonomous_label(client, fixture_ledger):
    body = client.get("/partials/cockpit/hero").get_data(as_text=True)
    assert "FIRM" in body
    assert "AUTONOMOUS" in body


def test_hero_shows_cycle_state(client, fixture_ledger):
    body = client.get("/partials/cockpit/hero").get_data(as_text=True)
    assert "CYCLE" in body and "IDLE" in body


def test_hero_shows_paper_book_value(client, fixture_ledger, monkeypatch):
    """Hero pulls paper equity from the same _flint_paper_state used elsewhere."""
    monkeypatch.setattr(
        "orchestrator.routes.partials._flint_paper_state",
        lambda: ({"active": 1, "equity": 90571.0, "pnl": 571.0,
                  "pnl_pct": 0.88, "_initial": 90000.0}, []),
    )
    body = client.get("/partials/cockpit/hero").get_data(as_text=True)
    assert "$90,571" in body
    assert "0.88" in body


def test_hero_shows_token_cost_today(client, fixture_ledger):
    from datetime import datetime, timezone, timedelta
    ts = (datetime.now(timezone.utc) - timedelta(hours=2)
          ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        f"VALUES ('researcher_so','researcher','2026-04-25T00:00:00Z',1,500000,50);"
        f"INSERT INTO sessions (role, prompt, started_at, agent_id, tokens_used) "
        f"VALUES ('researcher','-','{ts}','researcher_so',427000);"
    )
    body = client.get("/partials/cockpit/hero").get_data(as_text=True)
    # 427,000 → 427K
    assert "427K" in body or "427,000" in body


def test_hero_shows_pending_signoff_count(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_x','researcher_so','2026-04-26','crypto_perps','/tmp/x.json','approved');"
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "                         created_at, artifact_path) VALUES "
        "('strat_x','sig_x','live_pending_signoff','2026-04-26','/tmp/s.py');"
    )
    body = client.get("/partials/cockpit/hero").get_data(as_text=True)
    assert "pending signoff" in body.lower()
    # Count "1" appears next to it
    assert ">1<" in body or " 1\n" in body or " 1 " in body


def test_hero_renders_live_capital_zero_as_idle(client, fixture_ledger):
    body = client.get("/partials/cockpit/hero").get_data(as_text=True)
    assert "live capital" in body.lower()
    # "— idle" or "— idle (POC)" — POC suffix is fine, just must be 'idle'
    assert "idle" in body.lower()
