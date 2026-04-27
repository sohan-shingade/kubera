"""Token cost summary — windowed token counts + per-event cost ratios."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone, timedelta

from orchestrator.routes.cockpit import token_cost_summary, TOKEN_COST_USD


def _seed_session_tokens(ledger_path, tokens: int, hours_ago: float):
    ts = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)
          ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    con = sqlite3.connect(ledger_path)
    con.execute(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25T00:00:00Z',1,500000,50)"
    )
    con.execute(
        "INSERT INTO sessions (role, prompt, started_at, agent_id, tokens_used) "
        "VALUES ('researcher','-',?, 'researcher_so', ?)",
        (ts, tokens),
    )
    con.commit()
    con.close()


def test_today_window_sums_only_last_24h(fixture_ledger):
    _seed_session_tokens(fixture_ledger, tokens=10_000, hours_ago=2)
    _seed_session_tokens(fixture_ledger, tokens=99_000, hours_ago=48)
    s = token_cost_summary(fixture_ledger)
    assert s["today_tokens"] == 10_000


def test_week_window_sums_last_7d(fixture_ledger):
    _seed_session_tokens(fixture_ledger, tokens=10_000, hours_ago=2)
    _seed_session_tokens(fixture_ledger, tokens=20_000, hours_ago=24 * 5)
    _seed_session_tokens(fixture_ledger, tokens=99_000, hours_ago=24 * 10)
    s = token_cost_summary(fixture_ledger)
    assert s["week_tokens"] == 30_000


def test_inception_includes_all_rows(fixture_ledger):
    _seed_session_tokens(fixture_ledger, tokens=10_000, hours_ago=2)
    _seed_session_tokens(fixture_ledger, tokens=99_000, hours_ago=24 * 30)
    s = token_cost_summary(fixture_ledger)
    assert s["inception_tokens"] == 109_000


def test_cost_uses_constant_rate(fixture_ledger):
    _seed_session_tokens(fixture_ledger, tokens=1_000_000, hours_ago=1)
    s = token_cost_summary(fixture_ledger)
    expected = round(1_000_000 * TOKEN_COST_USD, 2)
    assert s["today_cost_usd"] == expected


def test_per_accepted_signal_ratio(fixture_ledger):
    """spend_per_accepted_signal = inception_tokens * rate / accepted_count."""
    _seed_session_tokens(fixture_ledger, tokens=1_000_000, hours_ago=2)
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25T00:00:00Z',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_a', 'researcher_so', '2026-04-26', 'crypto_perps', '/tmp/a.json', 'approved'),"
        "('sig_b', 'researcher_so', '2026-04-26', 'crypto_perps', '/tmp/b.json', 'approved'),"
        "('sig_c', 'researcher_so', '2026-04-26', 'crypto_perps', '/tmp/c.json', 'rejected');"
    )
    s = token_cost_summary(fixture_ledger)
    expected_ratio = round((1_000_000 * TOKEN_COST_USD) / 2, 2)  # 2 approved
    assert s["per_accepted_signal_usd"] == expected_ratio


def test_zero_acceptances_yields_none_for_ratio(fixture_ledger):
    """Avoid div-by-zero when no signals have been accepted yet."""
    _seed_session_tokens(fixture_ledger, tokens=1_000, hours_ago=1)
    s = token_cost_summary(fixture_ledger)
    assert s["per_accepted_signal_usd"] is None
