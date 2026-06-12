"""E8 circuit breakers (risk/breakers.py) — RED-first tests per CLAUDE.md bug loop.

Covers (KUBERA_V2_DESIGN.md §2 Layer 3, lines ~1071-1117):
  (a) each of the 8 breakers fires strictly above its threshold (boundary
      tested on both sides); thresholds read from seeded risk_limits, never
      hardcoded
  (b) co-fire composition: highest priority (lowest number) governs; lower
      contradictory actions are recorded but NOT executed (flow #16 rule)
  (c) circuit_breaker_log rows written with trigger_value
  (d) recovery conditions per the design table; human-gated recoveries NEVER
      auto-resume without an explicit human ack
  (e) degraded-mode state object + alert hooks
  (f) firm/HALT check uses an injected path (tmp_path) — real firm/ untouched

All tests use temp DBs (tmp_path). firm/ledger.db is NEVER touched.
"""
from __future__ import annotations

import importlib
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

breakers = importlib.import_module("risk.breakers")


NOW = datetime(2026, 6, 5, 12, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _mute_alerts(monkeypatch):
    """Never route real alerts from tests — a critical alert fail-pings
    Healthchecks.io (pages the operator) when HEALTHCHECKS_URL is configured.
    Alert-assertion tests re-monkeypatch breakers.alert with their own capture."""
    monkeypatch.setattr(breakers, "alert", lambda sev, title, body: None)


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    """Fresh temp ledger with migrations + seeded risk_limits."""
    ledger_mod = importlib.import_module("orchestrator.ledger")
    path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", path)
    ledger_mod.init_ledger(path=path, seed_rules=False)
    return path


@pytest.fixture
def conn(db_path):
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    yield con
    con.close()


@pytest.fixture
def thresholds(conn):
    return breakers.load_thresholds(conn)


def calm_inputs(tmp_path, **overrides):
    """BreakerInputs where nothing fires. halt_file is an injected tmp path."""
    kwargs = dict(
        halt_file=tmp_path / "HALT",
        daily_loss_pct=0.0,
        venue_outage=False,
        usdc_deviation_pct=0.0,
        oi_drop_pct_1h=0.0,
        funding_rate_pct_per_hr=0.0,
        strategy_drawdown_pct={"s1": 0.0},
        price_age_seconds={"BTC": 1.0},
    )
    kwargs.update(overrides)
    return breakers.BreakerInputs(**kwargs)


def calm_recovery(tmp_path, **overrides):
    kwargs = dict(
        halt_file=tmp_path / "HALT",
        venue_healthy_since=None,
        usdc_within_band_since=None,
        funding_within_1sigma_since=None,
        cascade_normal_since=None,
        price_age_seconds={"BTC": 1.0},
    )
    kwargs.update(overrides)
    return breakers.RecoveryInputs(**kwargs)


def state(priority, trigger_type, *, scope=None, triggered_at=NOW):
    return breakers.BreakerState(
        priority=priority,
        trigger_type=trigger_type,
        scope=scope,
        triggered_at=triggered_at,
    )


# ---------------------------------------------------------------------------
# (a) Per-breaker firing at exact thresholds
# ---------------------------------------------------------------------------

def test_calm_inputs_fire_nothing(tmp_path, thresholds):
    assert breakers.evaluate(calm_inputs(tmp_path), thresholds) == []


def test_p1_firm_halt_fires_only_when_injected_file_exists(tmp_path, thresholds):
    inputs = calm_inputs(tmp_path)
    assert breakers.evaluate(inputs, thresholds) == []
    (tmp_path / "HALT").touch()
    fired = breakers.evaluate(inputs, thresholds)
    assert len(fired) == 1
    f = fired[0]
    assert f.priority == 1
    assert f.trigger_type == "firm_halt"
    assert f.action == "halt_all"


def test_p2_daily_loss_boundary(tmp_path, thresholds):
    # Seeded threshold: 3.0% (risk_limits.daily_loss_halt). Strictly >.
    at = calm_inputs(tmp_path, daily_loss_pct=3.0)
    assert breakers.evaluate(at, thresholds) == []
    above = calm_inputs(tmp_path, daily_loss_pct=3.0001)
    fired = breakers.evaluate(above, thresholds)
    assert [f.priority for f in fired] == [2]
    assert fired[0].action == "halt_all"
    assert fired[0].trigger_type == "daily_loss"
    assert fired[0].trigger_value == pytest.approx(3.0001)


def test_p3_venue_outage_fires_degraded(tmp_path, thresholds):
    fired = breakers.evaluate(calm_inputs(tmp_path, venue_outage=True), thresholds)
    assert [f.priority for f in fired] == [3]
    assert fired[0].action == "degraded"
    assert fired[0].trigger_type == "venue_outage"


def test_p4_usdc_depeg_boundaries(tmp_path, thresholds):
    # Seeded: 2.0% reduce (usdc_depeg_reduce); design: >5% flatten.
    assert breakers.evaluate(
        calm_inputs(tmp_path, usdc_deviation_pct=2.0), thresholds) == []
    fired = breakers.evaluate(
        calm_inputs(tmp_path, usdc_deviation_pct=2.01), thresholds)
    assert [f.priority for f in fired] == [4]
    assert fired[0].action == "reduce_all_50"
    # At exactly 5% still reduce, strictly above 5% escalates to flatten.
    fired = breakers.evaluate(
        calm_inputs(tmp_path, usdc_deviation_pct=5.0), thresholds)
    assert fired[0].action == "reduce_all_50"
    fired = breakers.evaluate(
        calm_inputs(tmp_path, usdc_deviation_pct=5.01), thresholds)
    assert [f.priority for f in fired] == [4]
    assert fired[0].action == "flatten_all"
    assert fired[0].trigger_type == "usdc_depeg"


def test_p5_liquidation_cascade_requires_oi_drop_and_funding_spike(tmp_path, thresholds):
    # Design: OI drop > 10%/1h AND funding spike. At OI boundary, no cascade
    # (the funding-spike breaker alone fires).
    at = calm_inputs(tmp_path, oi_drop_pct_1h=10.0, funding_rate_pct_per_hr=0.6)
    assert [f.priority for f in breakers.evaluate(at, thresholds)] == [6]
    above = calm_inputs(tmp_path, oi_drop_pct_1h=10.01, funding_rate_pct_per_hr=0.6)
    fired = breakers.evaluate(above, thresholds)
    assert [f.priority for f in fired] == [5, 6]
    assert fired[0].action == "defensive"
    assert fired[0].trigger_type == "liquidation_cascade"
    # OI drop alone (funding calm) is NOT a cascade.
    oi_only = calm_inputs(tmp_path, oi_drop_pct_1h=15.0)
    assert breakers.evaluate(oi_only, thresholds) == []


def test_p6_funding_spike_boundary(tmp_path, thresholds):
    # Seeded: 0.5%/hr (funding_spike_reduce). Strictly >.
    assert breakers.evaluate(
        calm_inputs(tmp_path, funding_rate_pct_per_hr=0.5), thresholds) == []
    fired = breakers.evaluate(
        calm_inputs(tmp_path, funding_rate_pct_per_hr=0.51), thresholds)
    assert [f.priority for f in fired] == [6]
    assert fired[0].action == "reduce_50"
    assert fired[0].trigger_type == "funding_spike"


def test_p7_strategy_max_dd_boundary_and_scope(tmp_path, thresholds):
    # Seeded: 20.0% (strategy_max_drawdown). Strictly >.
    at = calm_inputs(tmp_path, strategy_drawdown_pct={"s1": 20.0})
    assert breakers.evaluate(at, thresholds) == []
    above = calm_inputs(
        tmp_path, strategy_drawdown_pct={"s1": 20.01, "s2": 5.0, "s3": 25.0})
    fired = breakers.evaluate(above, thresholds)
    assert [f.priority for f in fired] == [7, 7]
    assert {f.scope for f in fired} == {"s1", "s3"}
    assert all(f.action == "retire" for f in fired)
    assert all(f.trigger_type == "strategy_max_dd" for f in fired)


def test_p8_stale_price_boundary_and_scope(tmp_path, thresholds):
    # Seeded: 60.0s (stale_price_halt). Strictly >.
    at = calm_inputs(tmp_path, price_age_seconds={"BTC": 60.0})
    assert breakers.evaluate(at, thresholds) == []
    above = calm_inputs(tmp_path, price_age_seconds={"BTC": 60.5, "ETH": 2.0})
    fired = breakers.evaluate(above, thresholds)
    assert [f.priority for f in fired] == [8]
    assert fired[0].action == "halt_pair"
    assert fired[0].scope == "BTC"
    assert fired[0].trigger_value == pytest.approx(60.5)


def test_thresholds_come_from_db_not_constants(tmp_path, conn):
    # Operator raises daily-loss halt to 5% in risk_limits; 4% must NOT fire.
    conn.execute(
        "UPDATE risk_limits SET threshold = 5.0 WHERE limit_id = 'daily_loss_halt'")
    conn.commit()
    th = breakers.load_thresholds(conn)
    inputs = calm_inputs(tmp_path, daily_loss_pct=4.0)
    assert breakers.evaluate(inputs, th) == []
    inputs = calm_inputs(tmp_path, daily_loss_pct=5.01)
    assert [f.priority for f in breakers.evaluate(inputs, th)] == [2]


def test_disabled_limit_does_not_fire(tmp_path, conn):
    conn.execute(
        "UPDATE risk_limits SET enabled = 0 WHERE limit_id = 'funding_spike_reduce'")
    conn.commit()
    th = breakers.load_thresholds(conn)
    inputs = calm_inputs(tmp_path, funding_rate_pct_per_hr=2.0)
    assert breakers.evaluate(inputs, th) == []


def test_disabled_usdc_flatten_row_disables_flatten_escalation(tmp_path, conn):
    """Module contract: 'a disabled row (enabled=0) disables its breaker'.
    A seeded-then-disabled usdc_depeg_flatten row must NOT silently resurrect
    the hardcoded 5.0 fallback — no flatten at ANY depeg; reduce leg intact."""
    conn.execute(
        "INSERT INTO risk_limits (limit_id, scope, metric, threshold, action, "
        "recovery, enabled) VALUES ('usdc_depeg_flatten', 'venue', "
        "'usdc_usd_deviation_pct', 5.0, 'flatten_all', "
        "'peg within 0.5% for 4hrs + human confirm', 0)")
    conn.commit()
    th = breakers.load_thresholds(conn)
    for dev in (5.01, 10.0, 50.0):
        fired = breakers.evaluate(
            calm_inputs(tmp_path, usdc_deviation_pct=dev), th)
        assert [f.action for f in fired] == ["reduce_all_50"], (
            f"flatten fired at {dev}% depeg despite disabled "
            f"usdc_depeg_flatten row: {[f.action for f in fired]}")


def test_cascade_breaker_independent_of_disabled_p6_row(tmp_path, conn):
    """Breakers are independent per design: disabling the P6
    funding_spike_reduce row must NOT kill the P5 liquidation-cascade
    breaker's funding-spike component."""
    conn.execute(
        "UPDATE risk_limits SET enabled = 0 WHERE limit_id = 'funding_spike_reduce'")
    conn.commit()
    th = breakers.load_thresholds(conn)
    inputs = calm_inputs(
        tmp_path, oi_drop_pct_1h=15.0, funding_rate_pct_per_hr=2.0)
    fired = breakers.evaluate(inputs, th)
    assert [f.priority for f in fired] == [5], (
        "disabling P6 funding_spike_reduce silently killed the P5 cascade "
        f"breaker; fired={[(f.priority, f.action) for f in fired]}")
    assert fired[0].action == "defensive"


def test_cascade_funding_threshold_has_own_limit_id(tmp_path, conn):
    """P5's funding-spike component resolves via its own risk_limits id
    (cascade_funding_spike), not P6's row."""
    conn.execute(
        "INSERT INTO risk_limits (limit_id, scope, metric, threshold, action, "
        "recovery, enabled) VALUES ('cascade_funding_spike', 'portfolio', "
        "'funding_rate_pct_per_hr', 1.5, 'defensive', "
        "'OI recovery + funding normal + 4hrs', 1)")
    conn.commit()
    th = breakers.load_thresholds(conn)
    # funding 1.0 > P6's 0.5 but <= cascade's own 1.5 → P6 fires, P5 does not.
    inputs = calm_inputs(
        tmp_path, oi_drop_pct_1h=15.0, funding_rate_pct_per_hr=1.0)
    fired = breakers.evaluate(inputs, th)
    assert [f.priority for f in fired] == [6], (
        "cascade ignored its own cascade_funding_spike row; "
        f"fired={[(f.priority, f.action) for f in fired]}")


# ---------------------------------------------------------------------------
# (b) Composition — flow #16 rule
# ---------------------------------------------------------------------------

def test_compose_empty_is_no_action(tmp_path):
    decision = breakers.compose([])
    assert decision.action is None
    assert decision.fired == []


def test_compose_highest_priority_governs_lower_recorded_not_executed(
        tmp_path, thresholds):
    # Daily loss + funding spike + stale price co-fire: priority 2 governs.
    inputs = calm_inputs(
        tmp_path,
        daily_loss_pct=4.0,
        funding_rate_pct_per_hr=1.0,
        price_age_seconds={"BTC": 120.0},
    )
    fired = breakers.evaluate(inputs, thresholds)
    assert [f.priority for f in fired] == [2, 6, 8]
    decision = breakers.compose(fired)
    assert decision.priority == 2
    assert decision.action == "halt_all"
    executed = [f for f in decision.fired if f.executed]
    recorded = [f for f in decision.fired if not f.executed]
    assert [f.priority for f in executed] == [2]
    assert sorted(f.priority for f in recorded) == [6, 8]


def test_compose_venue_outage_plus_flatten_resolves_to_degraded(tmp_path, thresholds):
    # Design flow #16: "close positions while venue is down" is infeasible —
    # resolves to degraded mode (priority 3); the flatten is recorded only.
    inputs = calm_inputs(tmp_path, venue_outage=True, usdc_deviation_pct=6.0)
    decision = breakers.compose(breakers.evaluate(inputs, thresholds))
    assert decision.priority == 3
    assert decision.action == "degraded"
    recorded = [f for f in decision.fired if not f.executed]
    assert [f.action for f in recorded] == ["flatten_all"]


def test_compose_same_priority_scoped_breakers_all_execute(tmp_path, thresholds):
    # Two strategies breach max DD at once: both retires execute (same priority,
    # not contradictory with each other).
    inputs = calm_inputs(
        tmp_path, strategy_drawdown_pct={"s1": 30.0, "s2": 40.0})
    decision = breakers.compose(breakers.evaluate(inputs, thresholds))
    assert decision.priority == 7
    assert decision.action == "retire"
    assert all(f.executed for f in decision.fired)
    assert {f.scope for f in decision.fired} == {"s1", "s2"}


# ---------------------------------------------------------------------------
# (c) Logging + alerts
# ---------------------------------------------------------------------------

def test_log_decision_writes_circuit_breaker_log_rows(tmp_path, conn, thresholds):
    inputs = calm_inputs(
        tmp_path, daily_loss_pct=4.0, funding_rate_pct_per_hr=1.0)
    decision = breakers.compose(breakers.evaluate(inputs, thresholds))
    breakers.log_decision(conn, decision, now=NOW)
    conn.commit()
    rows = conn.execute(
        "SELECT * FROM circuit_breaker_log ORDER BY trigger_type").fetchall()
    assert len(rows) == 2
    by_type = {r["trigger_type"]: r for r in rows}
    dl = by_type["daily_loss"]
    assert dl["trigger_value"] == pytest.approx(4.0)
    assert dl["action_taken"] == "halt_all"
    assert dl["triggered_at"] == NOW.isoformat()
    assert dl["resolved_at"] is None
    fs = by_type["funding_spike"]
    # Lower-priority contradictory action recorded, NOT executed.
    assert fs["action_taken"] == "recorded_not_executed:reduce_50"
    assert fs["trigger_value"] == pytest.approx(1.0)


def test_log_decision_fires_alerts(tmp_path, conn, thresholds, monkeypatch):
    calls = []
    monkeypatch.setattr(
        breakers, "alert", lambda sev, title, body: calls.append((sev, title)))
    inputs = calm_inputs(
        tmp_path, daily_loss_pct=4.0, funding_rate_pct_per_hr=1.0)
    decision = breakers.compose(breakers.evaluate(inputs, thresholds))
    breakers.log_decision(conn, decision, now=NOW)
    severities = [sev for sev, _ in calls]
    assert "critical" in severities       # executed governing action
    assert severities.count("warning") == 1  # recorded-not-executed breaker


def test_mark_resolved_sets_resolution(tmp_path, conn, thresholds):
    inputs = calm_inputs(tmp_path, daily_loss_pct=4.0)
    decision = breakers.compose(breakers.evaluate(inputs, thresholds))
    event_ids = breakers.log_decision(conn, decision, now=NOW)
    later = NOW + timedelta(days=1)
    breakers.mark_resolved(conn, event_ids[0], now=later,
                           resolution="human un-halt after next calendar day")
    conn.commit()
    row = conn.execute(
        "SELECT resolved_at, resolution FROM circuit_breaker_log "
        "WHERE event_id = ?", (event_ids[0],)).fetchone()
    assert row["resolved_at"] == later.isoformat()
    assert "human" in row["resolution"]


# ---------------------------------------------------------------------------
# (d) Recovery conditions — human gates NEVER auto-resume
# ---------------------------------------------------------------------------

def test_recovery_p1_firm_halt_requires_file_removed(tmp_path, thresholds):
    halt = tmp_path / "HALT"
    halt.touch()
    st = state(1, "firm_halt")
    rec = breakers.check_recovery(
        st, calm_recovery(tmp_path), now=NOW, thresholds=thresholds)
    assert not rec.can_resume
    halt.unlink()
    rec = breakers.check_recovery(
        st, calm_recovery(tmp_path), now=NOW, thresholds=thresholds)
    assert rec.can_resume  # file removal IS the human act


def test_recovery_p2_daily_loss_needs_next_day_and_human(tmp_path, thresholds):
    st = state(2, "daily_loss", triggered_at=NOW)
    rin = calm_recovery(tmp_path)
    next_day = NOW + timedelta(days=1)
    # Same calendar day, even with human ack: no.
    rec = breakers.check_recovery(st, rin, now=NOW + timedelta(hours=6),
                                  thresholds=thresholds, human_ack=True)
    assert not rec.can_resume
    # Next day, no human ack: NEVER auto-resumes.
    rec = breakers.check_recovery(st, rin, now=next_day,
                                  thresholds=thresholds)
    assert not rec.can_resume
    assert rec.needs_human
    # Next day + human ack: yes.
    rec = breakers.check_recovery(st, rin, now=next_day,
                                  thresholds=thresholds, human_ack=True)
    assert rec.can_resume


def test_recovery_p3_venue_outage_api_healthy_1h_plus_human(tmp_path, thresholds):
    st = state(3, "venue_outage", triggered_at=NOW - timedelta(hours=2))
    short = calm_recovery(
        tmp_path, venue_healthy_since=NOW - timedelta(minutes=59))
    rec = breakers.check_recovery(st, short, now=NOW, thresholds=thresholds,
                                  human_ack=True)
    assert not rec.can_resume
    healthy = calm_recovery(
        tmp_path, venue_healthy_since=NOW - timedelta(hours=1))
    # Conditions met but no human ack → refuse.
    rec = breakers.check_recovery(st, healthy, now=NOW, thresholds=thresholds)
    assert not rec.can_resume
    assert rec.needs_human
    rec = breakers.check_recovery(st, healthy, now=NOW, thresholds=thresholds,
                                  human_ack=True)
    assert rec.can_resume


def test_recovery_p4_usdc_peg_4h_plus_human(tmp_path, thresholds):
    st = state(4, "usdc_depeg", triggered_at=NOW - timedelta(hours=6))
    short = calm_recovery(
        tmp_path, usdc_within_band_since=NOW - timedelta(hours=3, minutes=59))
    rec = breakers.check_recovery(st, short, now=NOW, thresholds=thresholds,
                                  human_ack=True)
    assert not rec.can_resume
    stable = calm_recovery(
        tmp_path, usdc_within_band_since=NOW - timedelta(hours=4))
    rec = breakers.check_recovery(st, stable, now=NOW, thresholds=thresholds)
    assert not rec.can_resume and rec.needs_human
    rec = breakers.check_recovery(st, stable, now=NOW, thresholds=thresholds,
                                  human_ack=True)
    assert rec.can_resume


def test_recovery_p5_cascade_auto_after_4h_normal(tmp_path, thresholds):
    st = state(5, "liquidation_cascade", triggered_at=NOW - timedelta(hours=8))
    rec = breakers.check_recovery(
        st, calm_recovery(tmp_path, cascade_normal_since=NOW - timedelta(hours=4)),
        now=NOW, thresholds=thresholds)
    assert rec.can_resume
    assert not rec.needs_human  # auto-recovery per design table
    rec = breakers.check_recovery(
        st, calm_recovery(tmp_path, cascade_normal_since=NOW - timedelta(hours=3)),
        now=NOW, thresholds=thresholds)
    assert not rec.can_resume


def test_recovery_p6_funding_within_1sigma_4h_auto(tmp_path, thresholds):
    st = state(6, "funding_spike", triggered_at=NOW - timedelta(hours=8))
    rec = breakers.check_recovery(
        st, calm_recovery(
            tmp_path, funding_within_1sigma_since=NOW - timedelta(hours=4)),
        now=NOW, thresholds=thresholds)
    assert rec.can_resume
    assert not rec.needs_human
    rec = breakers.check_recovery(
        st, calm_recovery(
            tmp_path,
            funding_within_1sigma_since=NOW - timedelta(hours=3, minutes=59)),
        now=NOW, thresholds=thresholds)
    assert not rec.can_resume


def test_recovery_p7_retire_never_resumes(tmp_path, thresholds):
    st = state(7, "strategy_max_dd", scope="s1")
    rec = breakers.check_recovery(
        st, calm_recovery(tmp_path), now=NOW + timedelta(days=365),
        thresholds=thresholds, human_ack=True)
    assert not rec.can_resume  # no auto-recovery (dead), even with human ack


def test_recovery_p8_stale_price_fresh_price_auto(tmp_path, thresholds):
    st = state(8, "stale_price", scope="BTC")
    stale = calm_recovery(tmp_path, price_age_seconds={"BTC": 120.0})
    rec = breakers.check_recovery(st, stale, now=NOW, thresholds=thresholds)
    assert not rec.can_resume
    fresh = calm_recovery(tmp_path, price_age_seconds={"BTC": 0.5})
    rec = breakers.check_recovery(st, fresh, now=NOW, thresholds=thresholds)
    assert rec.can_resume
    assert not rec.needs_human


# ---------------------------------------------------------------------------
# (e) Degraded-mode state object
# ---------------------------------------------------------------------------

def test_degraded_mode_enter_exit_with_alerts(monkeypatch):
    calls = []
    monkeypatch.setattr(
        breakers, "alert", lambda sev, title, body: calls.append((sev, title)))
    dm = breakers.DegradedModeState()
    assert not dm.active
    dm.enter(now=NOW, reason="venue outage")
    assert dm.active
    assert dm.entered_at == NOW
    assert dm.reason == "venue outage"
    assert calls and calls[0][0] == "critical"
    # Idempotent re-entry: no duplicate alert.
    n = len(calls)
    dm.enter(now=NOW + timedelta(minutes=5), reason="venue outage")
    assert len(calls) == n
    assert dm.entered_at == NOW
    dm.exit(now=NOW + timedelta(hours=2))
    assert not dm.active
    assert dm.entered_at is None
    assert len(calls) == n + 1
