"""REJECTIONS — last 12 with category rollup."""
from __future__ import annotations

import sqlite3


def test_route_returns_200(client):
    r = client.get("/partials/cockpit/rejections")
    assert r.status_code == 200


def test_renders_recent_rejections(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('qsd_so','qsd','2026-04-25',1,500000,NULL);"
        "INSERT INTO rejections (rejection_id, target_id, target_type, rejected_by, "
        "                         rejected_at, stage, category, reasoning) VALUES "
        "('rej1','sig_a','signal','qsd_so','2026-04-26T05:00:00Z',"
        "  'qsd_review','insufficient_economic_hypothesis','vague mechanism'),"
        "('rej2','sig_b','signal','qsd_so','2026-04-26T05:10:00Z',"
        "  'qsd_review','insufficient_economic_hypothesis','vague mechanism'),"
        "('rej3','sig_c','signal','qsd_so','2026-04-26T05:20:00Z',"
        "  'qsd_review','prelim_not_reproducible','sharpe diff > 0.3');"
    )
    body = client.get("/partials/cockpit/rejections").get_data(as_text=True)
    assert "insufficient_economic_hypothesis" in body
    assert "prelim_not_reproducible" in body
    # rollup count for category 2
    assert "2" in body and "1" in body


def test_rejection_row_renders_timestamp(client, fixture_ledger):
    """The 'at' column must show the rejection timestamp, not a dash."""
    import sqlite3
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('qsd_so','qsd','2026-04-25',1,500000,NULL);"
        "INSERT INTO rejections (rejection_id, target_id, target_type, rejected_by, "
        "                         rejected_at, stage, category, reasoning) VALUES "
        "('rej_ts','sig_x','signal','qsd_so','2026-04-26T07:42:11Z',"
        "  'qsd_review','other','test')"
    )
    body = client.get("/partials/cockpit/rejections").get_data(as_text=True)
    assert "2026-04-26T07:42:11" in body, \
        "rejection timestamp not rendered (template likely keyed 'at' not 'rejected_at')"
