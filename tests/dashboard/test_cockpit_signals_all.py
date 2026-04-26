"""SIGNALS · ALL — full history with status filter chips."""
from __future__ import annotations

import sqlite3


def test_route_returns_200(client):
    r = client.get("/partials/cockpit/signals_all")
    assert r.status_code == 200


def test_default_lists_every_signal(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_a','researcher_so','2026-04-26','crypto_perps','/tmp/a.json','approved'),"
        "('sig_b','researcher_so','2026-04-26','crypto_perps','/tmp/b.json','rejected');"
    )
    body = client.get("/partials/cockpit/signals_all").get_data(as_text=True)
    assert "sig_a" in body and "sig_b" in body


def test_status_filter_narrows_results(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_a','researcher_so','2026-04-26','crypto_perps','/tmp/a.json','approved'),"
        "('sig_b','researcher_so','2026-04-26','crypto_perps','/tmp/b.json','rejected');"
    )
    body = client.get("/partials/cockpit/signals_all?status=rejected").get_data(as_text=True)
    assert "sig_b" in body
    assert "sig_a" not in body


def test_filter_chips_present(client, fixture_ledger):
    body = client.get("/partials/cockpit/signals_all").get_data(as_text=True)
    for chip in ("all", "submitted", "under_review", "approved", "rejected"):
        assert chip in body.lower()


def test_row_is_clickable_via_drawer(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_x','researcher_so','2026-04-26','crypto_perps','/tmp/x.json','approved');"
    )
    body = client.get("/partials/cockpit/signals_all").get_data(as_text=True)
    assert 'hx-get="/partials/signal/sig_x"' in body
