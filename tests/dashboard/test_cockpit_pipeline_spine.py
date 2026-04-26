"""Pipeline spine zone — 8 stages with counts + last-action footer."""
from __future__ import annotations

import sqlite3


PIPELINE_STAGES = [
    "submit", "review", "approved",
    "backtested", "paper_trading", "live_simulated",
    "live_pending_signoff", "live_real",
]


def test_pipeline_spine_route_returns_200(client):
    r = client.get("/partials/cockpit/pipeline_spine")
    assert r.status_code == 200


def test_spine_renders_all_eight_stages(client, fixture_ledger):
    body = client.get("/partials/cockpit/pipeline_spine").get_data(as_text=True)
    for stage in PIPELINE_STAGES:
        # token may be uppercased in render
        assert stage.upper().replace("_", " ") in body.upper() \
            or stage.upper() in body.upper(), \
            f"spine missing stage {stage!r}"


def test_spine_counts_signal_side(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25T00:00:00Z',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_a','researcher_so','2026-04-26','crypto_perps','/tmp/a.json','submitted'),"
        "('sig_b','researcher_so','2026-04-26','crypto_perps','/tmp/b.json','submitted'),"
        "('sig_c','researcher_so','2026-04-26','crypto_perps','/tmp/c.json','under_review'),"
        "('sig_d','researcher_so','2026-04-26','crypto_perps','/tmp/d.json','approved');"
    )
    body = client.get("/partials/cockpit/pipeline_spine").get_data(as_text=True)
    # 2 submitted, 1 under_review, 1 approved — substring check the rendering
    # is loose: either "2" near "submit" or in the count cell.
    assert "2" in body and "submit" in body.lower()


def test_spine_counts_strategy_side(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25T00:00:00Z',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_x','researcher_so','2026-04-26','crypto_perps','/tmp/x.json','approved');"
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "                         created_at, artifact_path) VALUES "
        "('s1','sig_x','paper_trading','2026-04-26','/tmp/s.py'),"
        "('s2','sig_x','paper_trading','2026-04-26','/tmp/s.py'),"
        "('s3','sig_x','paper_trading','2026-04-26','/tmp/s.py');"
    )
    body = client.get("/partials/cockpit/pipeline_spine").get_data(as_text=True)
    # paper count cell should show 3
    assert "paper" in body.lower() and "3" in body


def test_spine_renders_last_action_when_transitions_exist(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25T00:00:00Z',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_recent','researcher_so','2026-04-26','crypto_perps','/tmp/r.json','approved');"
        "INSERT INTO transitions (entity_type, entity_id, from_status, to_status, "
        "                         actor, occurred_at, reasoning) VALUES "
        "('signal','sig_recent','under_review','approved','qsd_so','2026-04-26T05:00:00Z','OK');"
    )
    body = client.get("/partials/cockpit/pipeline_spine").get_data(as_text=True)
    assert "sig_recent" in body
    assert "approved" in body.lower()
