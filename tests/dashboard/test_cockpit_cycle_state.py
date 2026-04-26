"""Cycle-state derivation — precedence + per-state coverage."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from orchestrator.routes.cockpit import derive_cycle_state


def _seed_session(ledger_path, role: str, agent_id: str = "researcher_so",
                   ended: bool = False, started_minutes_ago: int = 0):
    """Insert one sessions row with controllable end-state."""
    from datetime import datetime, timezone, timedelta
    ts = (datetime.now(timezone.utc) - timedelta(minutes=started_minutes_ago)
          ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    end_ts = ts if ended else None
    con = sqlite3.connect(ledger_path)
    con.execute(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES (?, ?, '2026-04-25T00:00:00Z', 1, 500000, 50)",
        (agent_id, role),
    )
    con.execute(
        "INSERT INTO sessions (role, prompt, started_at, ended_at, agent_id) "
        "VALUES (?, '-', ?, ?, ?)",
        (role, ts, end_ts, agent_id),
    )
    con.commit()
    con.close()


def test_idle_when_nothing_in_flight(fixture_ledger):
    assert derive_cycle_state(fixture_ledger) == "IDLE"


def test_researching_when_researcher_in_flight(fixture_ledger):
    _seed_session(fixture_ledger, role="researcher", ended=False)
    assert derive_cycle_state(fixture_ledger) == "RESEARCHING"


def test_reviewing_when_qsd_in_flight_no_researcher(fixture_ledger):
    _seed_session(fixture_ledger, role="qsd", agent_id="qsd_so", ended=False)
    assert derive_cycle_state(fixture_ledger) == "REVIEWING"


def test_implementing_when_tech_in_flight(fixture_ledger):
    _seed_session(fixture_ledger, role="tech", agent_id="tech_so", ended=False)
    assert derive_cycle_state(fixture_ledger) == "IMPLEMENTING"


def test_researcher_takes_precedence_over_qsd(fixture_ledger):
    _seed_session(fixture_ledger, role="qsd", agent_id="qsd_so", ended=False)
    _seed_session(fixture_ledger, role="researcher", agent_id="researcher_so",
                   ended=False)
    assert derive_cycle_state(fixture_ledger) == "RESEARCHING"


def test_pending_signoff_overrides_activity(fixture_ledger):
    _seed_session(fixture_ledger, role="researcher", ended=False)
    sqlite3.connect(fixture_ledger).execute(
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "                         created_at, artifact_path) "
        "VALUES ('strat_pending', 'sig_seed', 'live_pending_signoff', "
        "        '2026-04-26T00:00:00Z', '/tmp/x.py')"
    ).connection.commit()
    # need parent signal too — seed_test_parents is in conftest fixture; here
    # we use the seeded one provided implicitly. If not, dummy-insert:
    sqlite3.connect(fixture_ledger).execute(
        "INSERT OR IGNORE INTO signals (signal_id, researcher_id, created_at, "
        "                                 asset_class, artifact_path, status) "
        "VALUES ('sig_seed', 'researcher_so', '2026-04-26T00:00:00Z', "
        "        'crypto_perps', '/tmp/s.json', 'approved')"
    ).connection.commit()
    assert derive_cycle_state(fixture_ledger) == "AWAITING SIGNOFF"


def test_halted_overrides_everything(fixture_ledger, tmp_path, monkeypatch):
    # HALT file is checked relative to FIRM_ROOT; dashboard reads from
    # FIRM_ROOT in partials.py. Patch the cockpit module's FIRM_ROOT.
    from orchestrator.routes import cockpit as C
    halt_dir = tmp_path / "firm"
    halt_dir.mkdir()
    (halt_dir / "HALT").write_text("")
    monkeypatch.setattr(C, "FIRM_ROOT", halt_dir, raising=False)
    _seed_session(fixture_ledger, role="researcher", ended=False)
    assert derive_cycle_state(fixture_ledger) == "HALTED"
