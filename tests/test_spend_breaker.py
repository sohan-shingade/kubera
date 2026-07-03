"""P0.7 — hard spend breaker (KUBERA_V2_DESIGN.md §7 THROUGHPUT, audit H5).

Tests-first (CLAUDE.md bug loop). Invariants this restores:

  - Under limits: check_and_record does not trip, does not touch HALT.
  - spend_today > $15  → touch firm/HALT + alerts.alert('critical', ...).
  - sessions_today > 25 → trip (touch HALT + critical alert).
  - queue_has_room enforces the 20-per-queue cap.
  - Simulated runaway: looping fake sessions until trip; once HALT exists the
    scheduler's dispatch gate refuses further dispatch.

CRITICAL: firm/HALT is a real production path. Every test uses tmp_path with a
monkeypatched orchestrator.FIRM_ROOT (the canonical firm root the breaker
resolves at call time — board #27; it previously bound its own copy at import
time) and a temp ledger DB. The real firm/ is never touched.
"""
from __future__ import annotations

import importlib

import pytest


@pytest.fixture
def ledger_mod():
    return importlib.import_module("orchestrator.ledger")


@pytest.fixture
def breaker_mod():
    return importlib.import_module("orchestrator.spend_breaker")


@pytest.fixture
def alerts_mod():
    return importlib.import_module("orchestrator.alerts")


@pytest.fixture
def env(tmp_path, monkeypatch, ledger_mod, breaker_mod):
    """Isolated firm root + ledger DB. Returns a namespace with handles."""
    firm = tmp_path / "firm"
    firm.mkdir()
    halt = firm / "HALT"
    db_path = firm / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    import orchestrator
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", firm)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)

    class Env:
        pass

    e = Env()
    e.firm = firm
    e.halt = halt
    e.db_path = db_path
    return e


def _record_session(ledger_mod, db_path, *, cost_usd, started_at=None):
    from orchestrator import _now
    started_at = started_at or _now()
    with ledger_mod.ledger(db_path) as conn:
        conn.execute(
            "INSERT INTO sessions (role, prompt, started_at, ended_at, cost_usd) "
            "VALUES ('researcher', 'p', ?, ?, ?)",
            (started_at, started_at, cost_usd),
        )


@pytest.fixture
def capture_alerts(monkeypatch, alerts_mod):
    """Capture alerts.alert calls without hitting the healthchecks channel."""
    calls = []
    monkeypatch.setattr(alerts_mod, "alert",
                        lambda sev, title, body: calls.append((sev, title, body)))
    return calls


# ---------------------------------------------------------------------------
# Under limits: no trip
# ---------------------------------------------------------------------------

def test_under_limits_does_not_trip(env, ledger_mod, breaker_mod, capture_alerts):
    _record_session(ledger_mod, env.db_path, cost_usd=2.0)
    tripped = breaker_mod.check_and_record(1.0)
    assert tripped is False
    assert not env.halt.exists(), "must NOT touch HALT under limits"
    assert capture_alerts == [], "no critical alert under limits"


def test_breaker_status_reports_today(env, ledger_mod, breaker_mod):
    _record_session(ledger_mod, env.db_path, cost_usd=3.0)
    _record_session(ledger_mod, env.db_path, cost_usd=4.0)
    st = breaker_mod.breaker_status()
    assert st["spend_today_usd"] == pytest.approx(7.0)
    assert st["sessions_today"] == 2
    assert st["spend_limit_usd"] == 15
    assert st["sessions_limit"] == 25
    assert st["tripped"] is False


# ---------------------------------------------------------------------------
# Spend trip: $15.01 → HALT + critical alert
# ---------------------------------------------------------------------------

def test_spend_over_limit_trips_and_touches_halt(env, ledger_mod, breaker_mod, capture_alerts):
    _record_session(ledger_mod, env.db_path, cost_usd=14.0)
    # The pending call pushes today's spend to 15.01.
    tripped = breaker_mod.check_and_record(1.01)
    assert tripped is True
    assert env.halt.exists(), "spend over $15 must touch HALT"
    assert any(sev == "critical" for sev, _t, _b in capture_alerts), \
        "spend trip must raise a critical alert"


def test_spend_exactly_at_limit_does_not_trip(env, ledger_mod, breaker_mod, capture_alerts):
    """Spec is strict >: spend_today_usd > 15. Exactly $15.00 must NOT trip."""
    tripped = breaker_mod.check_and_record(15.0)
    assert tripped is False
    assert not env.halt.exists()


# ---------------------------------------------------------------------------
# Session-count trip: 26 sessions → trip
# ---------------------------------------------------------------------------

def test_session_count_over_limit_trips(env, ledger_mod, breaker_mod, capture_alerts):
    # 26 sessions already today (> 25). cost trivial so spend isn't the trigger.
    for _ in range(26):
        _record_session(ledger_mod, env.db_path, cost_usd=0.01)
    tripped = breaker_mod.check_and_record(0.0)
    assert tripped is True, "26 sessions today (>25) must trip"
    assert env.halt.exists()
    assert any(sev == "critical" for sev, _t, _b in capture_alerts)


# ---------------------------------------------------------------------------
# Queue cap
# ---------------------------------------------------------------------------

def test_queue_has_room_under_cap(breaker_mod):
    assert breaker_mod.queue_has_room("research", depth=19) is True


def test_queue_full_at_cap(breaker_mod):
    assert breaker_mod.queue_has_room("research", depth=20) is False
    assert breaker_mod.queue_has_room("research", depth=21) is False


# ---------------------------------------------------------------------------
# Simulated runaway: loop fake sessions until trip; dispatch refused after.
# ---------------------------------------------------------------------------

def test_runaway_loop_trips_then_dispatch_refused(env, ledger_mod, breaker_mod, capture_alerts):
    """The §7 audit-H5 scenario: a successful-loop bug spins sessions. The
    deterministic breaker must trip BEFORE unbounded spend, and once HALT
    exists the scheduler's dispatch gate must refuse to dispatch."""
    tripped_at = None
    for i in range(100):
        # $1/session — trips on spend before session count.
        if breaker_mod.check_and_record(1.0):
            tripped_at = i
            break
        _record_session(ledger_mod, env.db_path, cost_usd=1.0)
    assert tripped_at is not None, "runaway loop never tripped the breaker"
    assert env.halt.exists(), "runaway must have touched HALT"

    # The scheduler's pre-dispatch gate consults the same breaker. Once HALT
    # exists, dispatch must be refused.
    assert breaker_mod.should_block_dispatch() is True, \
        "after trip, dispatch must be blocked"
