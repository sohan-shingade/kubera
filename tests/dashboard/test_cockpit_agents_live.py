"""AGENTS · LIVE — vertical list of agents with state + time-in-state."""
from __future__ import annotations

import sqlite3


def test_agents_live_route_returns_200(client):
    r = client.get("/partials/cockpit/agents_live")
    assert r.status_code == 200


def test_agents_live_lists_all_registered_agents(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) VALUES "
        "('researcher_so','researcher','2026-04-25',1,500000,50),"
        "('qsd_so','qsd','2026-04-25',1,500000,NULL),"
        "('tech_so','tech','2026-04-25',1,500000,NULL);"
    )
    body = client.get("/partials/cockpit/agents_live").get_data(as_text=True)
    for aid in ("researcher_so", "qsd_so", "tech_so"):
        assert aid in body


def test_agents_live_shows_idle_when_no_sessions(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).execute(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50)"
    ).connection.commit()
    body = client.get("/partials/cockpit/agents_live").get_data(as_text=True)
    assert "idle" in body.lower()
