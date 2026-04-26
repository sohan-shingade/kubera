"""FIRM COST LEDGER — token spend over windows + per-event ratios."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone, timedelta


def test_route_returns_200(client):
    r = client.get("/partials/cockpit/cost_ledger")
    assert r.status_code == 200


def test_renders_today_week_inception(client, fixture_ledger):
    body = client.get("/partials/cockpit/cost_ledger").get_data(as_text=True)
    for label in ("today", "week", "inception"):
        assert label in body.lower()


def test_renders_token_count_and_dollar_for_today(client, fixture_ledger):
    ts = (datetime.now(timezone.utc) - timedelta(hours=1)
          ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        f"INSERT INTO sessions (role, prompt, started_at, agent_id, tokens_used) "
        f"VALUES ('researcher','-','{ts}','researcher_so',427000);"
    )
    body = client.get("/partials/cockpit/cost_ledger").get_data(as_text=True)
    assert "427K" in body or "427,000" in body
    # 427_000 * 0.000003 = 1.281 → "$1.28"
    assert "$1.28" in body or "1.28" in body


def test_renders_per_accepted_signal_when_acceptances_exist(client, fixture_ledger):
    ts = (datetime.now(timezone.utc) - timedelta(hours=1)
          ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        f"INSERT INTO sessions (role, prompt, started_at, agent_id, tokens_used) "
        f"VALUES ('researcher','-','{ts}','researcher_so',1000000);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_a','researcher_so','2026-04-26','crypto_perps','/tmp/a.json','approved');"
    )
    body = client.get("/partials/cockpit/cost_ledger").get_data(as_text=True)
    assert "spend / accepted" in body.lower() or "per accepted" in body.lower()
    assert "$3.00" in body or "3.00" in body  # 1M * 0.000003 / 1 = 3.00


def test_inception_ratios_render_in_caption_not_table_rows(client, fixture_ledger):
    """Both per-event ratios are inception-scoped — they belong in a footer
    caption, not in per-window table rows."""
    body = client.get("/partials/cockpit/cost_ledger").get_data(as_text=True)
    # Header should NOT include 'ratio' (we dropped that col).
    import re
    headers = re.findall(r"<th[^>]*>([^<]+)</th>", body)
    assert "ratio" not in [h.strip().lower() for h in headers], \
        "ratio column still present — should be dropped in favor of caption"
