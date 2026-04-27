"""RECENT ACTIVITY — last 15 transitions."""
from __future__ import annotations

import sqlite3


def test_route_returns_200(client):
    r = client.get("/partials/cockpit/recent_activity")
    assert r.status_code == 200


def test_renders_recent_transitions(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_recent','researcher_so','2026-04-26','crypto_perps','/tmp/r.json','approved');"
        "INSERT INTO transitions (entity_type, entity_id, from_status, to_status, "
        "                         actor, occurred_at, reasoning) VALUES "
        "('signal','sig_recent','submitted','under_review','orchestrator','2026-04-26T05:00:00Z','OK'),"
        "('signal','sig_recent','under_review','approved','qsd_so','2026-04-26T05:01:00Z','OK');"
    )
    body = client.get("/partials/cockpit/recent_activity").get_data(as_text=True)
    assert "sig_recent" in body
    assert "approved" in body.lower()
    assert "qsd_so" in body
