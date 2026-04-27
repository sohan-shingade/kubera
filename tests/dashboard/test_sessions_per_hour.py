"""Bug-loop: sessions/hr counter must use real datetime comparison.

Discovered 2026-04-26 — VITALS panel said 12 sessions/hr but every row
was actually 9+ hours old. SQLite was string-comparing
`2026-04-26T00:34:47.123456Z` against `datetime('now','-1 hour')` which
returns `2026-04-26 17:31:14`. At character 11 the `T` (ASCII 84) is
greater than the space (ASCII 32), so every row stamped today (even at
00:34) string-passes `>=`. The widget counted every today-row.

Invariant: sessions older than 1h, stamped with today's ISO-T date,
must NOT be counted by `_vitals().sessions_hr`.
"""
from __future__ import annotations

import sqlite3


def _seed_session(ledger_path, started_at_iso: str, role: str = "researcher",
                  agent_id: str = "researcher_so"):
    con = sqlite3.connect(ledger_path)
    con.execute(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES (?, ?, '2026-04-25T00:00:00Z', 1, 500000, 50)",
        (agent_id, role),
    )
    con.execute(
        "INSERT INTO sessions (role, prompt, started_at, agent_id) "
        "VALUES (?, '-', ?, ?)",
        (role, started_at_iso, agent_id),
    )
    con.commit()
    con.close()


def test_old_today_session_not_counted_in_sessions_hr(client, fixture_ledger):
    """A session stamped 09:34 today but checked at 18:31 today must NOT
    count toward 'sessions in the last hour'."""
    # Today's date; 9 hours back.
    from datetime import datetime, timezone, timedelta
    nine_hours_ago = (datetime.now(timezone.utc) - timedelta(hours=9))
    iso_with_T = nine_hours_ago.isoformat(timespec="microseconds").replace("+00:00", "Z")
    _seed_session(fixture_ledger, iso_with_T)

    from orchestrator.routes.partials import _vitals
    v = _vitals()
    assert v["sessions_hr"] == 0, (
        f"sessions_hr should be 0 (only one stale row) but got {v['sessions_hr']}; "
        "the comparison is treating ISO-T strings as text, not datetimes"
    )


def test_recent_session_is_counted(client, fixture_ledger):
    """A row stamped 5 minutes ago must DO count."""
    from datetime import datetime, timezone, timedelta
    five_min_ago = (datetime.now(timezone.utc) - timedelta(minutes=5))
    iso_with_T = five_min_ago.isoformat(timespec="microseconds").replace("+00:00", "Z")
    _seed_session(fixture_ledger, iso_with_T)

    from orchestrator.routes.partials import _vitals
    v = _vitals()
    assert v["sessions_hr"] >= 1, \
        f"genuinely-recent session should count; got {v['sessions_hr']}"


def test_yesterday_session_not_counted(client, fixture_ledger):
    """A row from yesterday with the T separator must not slip through.
    (Yesterday's prefix is lower than 'datetime now -1h' by the date
    prefix already, so this passes today; pin the invariant.)"""
    from datetime import datetime, timezone, timedelta
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1, hours=2))
    iso_with_T = yesterday.isoformat(timespec="microseconds").replace("+00:00", "Z")
    _seed_session(fixture_ledger, iso_with_T)

    from orchestrator.routes.partials import _vitals
    v = _vitals()
    assert v["sessions_hr"] == 0, \
        f"yesterday's row leaked into sessions_hr; got {v['sessions_hr']}"
