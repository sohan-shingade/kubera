"""Cockpit layout — / page renders all 8 zones in order, retired zones gone."""
from __future__ import annotations


def test_home_renders_all_eight_zones_in_order(client, fixture_ledger):
    body = client.get("/").get_data(as_text=True)
    # Markers (panel titles) we expect to find, in order
    markers = [
        "FIRM ▸ AUTONOMOUS",   # hero
        "PIPELINE",                  # spine
        "NOW PLAYING",               # zone 4
        "AGENTS · LIVE",        # zone 5
        "TRADING BOOK",              # zone 6
        "SIGNALS · ALL",        # zone 7
        "STRATEGIES · ALL",     # zone 8
        "RECENT ACTIVITY",           # zone 9
        "REJECTIONS",                # zone 10
        "FIRM COST LEDGER",          # zone 11
    ]
    last_idx = -1
    for label in markers:
        idx = body.find(label)
        assert idx >= 0, f"home is missing zone marker {label!r}"
        assert idx > last_idx, f"zone {label!r} is out of order"
        last_idx = idx


def test_retired_panels_no_longer_on_home(client, fixture_ledger):
    body = client.get("/").get_data(as_text=True)
    retired = [
        "AGENTS · LIVE TOPOLOGY",
        "AGENT HEARTBEAT",
        "SESSIONS IN FLIGHT",
        "AGENTS · ROSTER",
        "AUDIT · LAST 15",
        "PAPER · BOOK SUMMARY",
        "LIVE · REAL CAPITAL",
        "PROMOTION PIPELINE",      # promoted to PIPELINE spine
        "LIVE TICKER",
        "VITALS",                  # vitals fold into hero
    ]
    for r in retired:
        assert r not in body, f"retired panel {r!r} is still on home"


def test_status_strip_kept(client, fixture_ledger):
    body = client.get("/").get_data(as_text=True)
    assert "/partials/status_strip" in body


def test_initial_render_rejections_uses_categories_not_pipeline_stages(client, fixture_ledger):
    """Regression: /'s initial paint had `counts` shadowing collision —
    rejection rollup rendered pipeline stage names + counts instead of
    rejection categories. Pin the fix."""
    import sqlite3
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('qsd_so','qsd','2026-04-25',1,500000,NULL);"
        "INSERT INTO rejections (rejection_id, target_id, target_type, "
        "                         rejected_by, rejected_at, stage, category, reasoning) VALUES "
        "('rej_a','sig_a','signal','qsd_so','2026-04-26T05:00:00Z',"
        "  'qsd_review','insufficient_economic_hypothesis','vague mechanism');"
    )
    body = client.get("/").get_data(as_text=True)
    # Rejection rollup chip MUST show the rejection category, not a pipeline stage.
    # The category text is the regression signal — if the spine's `counts` dict
    # leaks into the rollup, it'll show 'submit'/'backtested'/etc. instead.
    assert "insufficient_economic_hypothesis" in body, \
        "rejection category missing from initial render — `counts` shadowing is back"
