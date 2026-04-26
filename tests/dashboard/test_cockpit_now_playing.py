"""NOW PLAYING — most recent in-flight session, or last completed."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone, timedelta


def test_now_playing_route_returns_200(client):
    r = client.get("/partials/cockpit/now_playing")
    assert r.status_code == 200


def test_now_playing_shows_idle_when_no_sessions(client, fixture_ledger):
    body = client.get("/partials/cockpit/now_playing").get_data(as_text=True)
    assert "no session" in body.lower() or "idle" in body.lower()


def test_now_playing_shows_in_flight_session(client, fixture_ledger):
    ts = (datetime.now(timezone.utc) - timedelta(minutes=14, seconds=32)
          ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_alice','researcher','2026-04-25T00:00:00Z',1,500000,50);"
        f"INSERT INTO sessions (role, prompt, started_at, agent_id) "
        f"VALUES ('researcher','-','{ts}','researcher_alice');"
    )
    body = client.get("/partials/cockpit/now_playing").get_data(as_text=True)
    assert "researcher_alice" in body
    # elapsed shown — minutes:seconds form
    assert "0:14" in body or "14:" in body


def test_now_playing_shows_last_completed_when_idle(client, fixture_ledger):
    ts = (datetime.now(timezone.utc) - timedelta(hours=1)
          ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    end_ts = (datetime.now(timezone.utc) - timedelta(minutes=30)
              ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('qsd_so','qsd','2026-04-25T00:00:00Z',1,500000,NULL);"
        f"INSERT INTO sessions (role, prompt, started_at, ended_at, agent_id) "
        f"VALUES ('qsd','-','{ts}','{end_ts}','qsd_so');"
    )
    body = client.get("/partials/cockpit/now_playing").get_data(as_text=True)
    assert "qsd_so" in body
    assert "last" in body.lower()
