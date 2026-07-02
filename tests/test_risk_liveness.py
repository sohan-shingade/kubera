"""P3-ELA: risk/liveness.py — economic-liveness alerts (D-8, RED-first per
CLAUDE.md bug loop).

KUBERA_V2_IMPL_PLAN.md D-8: "running bot != trading bot" — process-health
monitoring (is the scheduler alive) misses this entire failure class. Three
checks:
  (a) fill silence: zero fills in N hours while >=1 strategy is in a live
      stage and should be trading; escalates to a page (critical) at 2xN.
  (b) position drift: reuses P3-REC's reconciliation_log output (delta_usd,
      action) — does NOT recompute the ledger-vs-exchange diff itself.
  (c) fee-rate drift: observed fee rate from fill history (orders table)
      diverges from the fee_schedule taker assumption.

All thresholds are seeded risk_limits rows (orchestrator/seeds.py) — no
hardcoded constants (house rule: "no configurable without a value"). All DB
tests use temp ledgers (tmp_path); firm/ledger.db is never touched.
"""
from __future__ import annotations

import importlib
import sqlite3
from datetime import datetime, timezone

import pytest

liveness = importlib.import_module("risk.liveness")

NOW = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _mute_alerts(monkeypatch):
    """Never route real alerts from tests — a critical alert fail-pings
    Healthchecks.io (pages the operator). Alert-assertion tests re-monkeypatch
    liveness.alert with their own capture."""
    monkeypatch.setattr(liveness, "alert", lambda sev, title, body: None)


@pytest.fixture
def conn(tmp_path):
    """Temp ledger with migrations + seeded risk_limits (incl. the new
    econ_liveness_* rows)."""
    ledger_mod = importlib.import_module("orchestrator.ledger")
    db_path = tmp_path / "ledger.db"
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    con = ledger_mod._connect(db_path)
    yield con
    con.close()


def _make_agent_and_signal(conn, *, agent_id="agent1", signal_id="sig1"):
    conn.execute(
        "INSERT INTO agents (agent_id, role, created_at) "
        "VALUES (?, 'researcher', ?)",
        (agent_id, "2026-01-01T00:00:00Z"),
    )
    conn.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, "
        "asset_class, artifact_path, status) VALUES (?, ?, "
        "'2026-01-01T00:00:00Z', 'crypto', '/tmp/x.py', 'approved')",
        (signal_id, agent_id),
    )


def _make_strategy(conn, strategy_id, *, stage, signal_id="sig1"):
    conn.execute(
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "artifact_path, created_at) VALUES (?, ?, ?, '/tmp/s.py', "
        "'2026-01-01T00:00:00Z')",
        (strategy_id, signal_id, stage),
    )


def _make_order(conn, cloid, strategy_id, *, state, updated_at,
                 filled_size=0.0, avg_fill_px=None, fees_paid=0.0,
                 market="BTC"):
    conn.execute(
        "INSERT INTO orders (cloid, strategy_id, market, side, order_type, "
        "size, state, filled_size, avg_fill_px, fees_paid, created_at, "
        "updated_at) VALUES (?, ?, ?, 'buy', 'limit', 1.0, ?, ?, ?, ?, ?, ?)",
        (cloid, strategy_id, market, state, filled_size, avg_fill_px,
         fees_paid, updated_at, updated_at),
    )


def _make_recon_row(conn, recon_id, *, delta_usd, market="BTC",
                     action="none", resolved_at=None, ts="2026-07-02T11:00:00Z"):
    conn.execute(
        "INSERT INTO reconciliation_log (recon_id, ts, market, ledger_size, "
        "exchange_size, delta_usd, action, resolved_at) VALUES "
        "(?, ?, ?, 1.0, 1.0, ?, ?, ?)",
        (recon_id, ts, market, delta_usd, action, resolved_at),
    )


# ---------------------------------------------------------------------------
# (a) fill silence
# ---------------------------------------------------------------------------

def test_fill_silence_no_breach_within_threshold(conn):
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_simulated")
    _make_order(conn, "c1", "S1", state="filled",
                updated_at="2026-07-02T07:00:00Z")  # 5h before NOW
    conn.commit()
    assert liveness.check_fill_silence(conn, now=NOW) == []


def test_fill_silence_fires_warning_above_threshold(conn):
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_simulated")
    _make_order(conn, "c1", "S1", state="filled",
                updated_at="2026-07-02T05:00:00Z")  # 7h before NOW (>6h)
    conn.commit()
    breaches = liveness.check_fill_silence(conn, now=NOW)
    assert len(breaches) == 1
    assert breaches[0]["strategy_id"] == "S1"
    assert breaches[0]["severity"] == "warning"


def test_fill_silence_escalates_to_page_after_2x_threshold(conn):
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_pending_signoff")
    _make_order(conn, "c1", "S1", state="filled",
                updated_at="2026-07-01T23:00:00Z")  # 13h before NOW (>2*6h)
    conn.commit()
    breaches = liveness.check_fill_silence(conn, now=NOW)
    assert len(breaches) == 1
    assert breaches[0]["severity"] == "critical"


def test_fill_silence_never_filled_strategy_flags_indefinite_silence(conn):
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_real")
    conn.commit()
    breaches = liveness.check_fill_silence(conn, now=NOW)
    assert len(breaches) == 1
    assert breaches[0]["silent_hours"] == float("inf")
    assert breaches[0]["severity"] == "critical"


def test_fill_silence_ignores_non_live_stages(conn):
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="backtested")
    conn.commit()
    assert liveness.check_fill_silence(conn, now=NOW) == []


def test_fill_silence_fires_alert(conn, monkeypatch):
    calls = []
    monkeypatch.setattr(liveness, "alert",
                         lambda sev, title, body: calls.append((sev, title, body)))
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_simulated")
    _make_order(conn, "c1", "S1", state="filled",
                updated_at="2026-07-02T05:00:00Z")
    conn.commit()
    liveness.check_fill_silence(conn, now=NOW)
    assert len(calls) == 1
    assert calls[0][0] == "warning"


def test_fill_silence_disabled_limit_skips_check(conn):
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_real")
    conn.commit()
    conn.execute(
        "UPDATE risk_limits SET enabled = 0 WHERE limit_id = ?",
        (liveness.SILENCE_LIMIT_ID,),
    )
    conn.commit()
    assert liveness.check_fill_silence(conn, now=NOW) == []


# ---------------------------------------------------------------------------
# (b) position drift (reuses reconciliation_log — does not recompute)
# ---------------------------------------------------------------------------

def test_position_drift_no_breach_below_threshold(conn):
    _make_recon_row(conn, "r1", delta_usd=10.0)
    conn.commit()
    assert liveness.check_position_drift(conn) == []


def test_position_drift_fires_above_threshold(conn):
    _make_recon_row(conn, "r1", delta_usd=75.0, market="ETH")
    conn.commit()
    breaches = liveness.check_position_drift(conn)
    assert len(breaches) == 1
    assert breaches[0]["market"] == "ETH"
    assert breaches[0]["delta_usd"] == 75.0


def test_position_drift_negative_delta_uses_absolute_value(conn):
    _make_recon_row(conn, "r1", delta_usd=-75.0)
    conn.commit()
    breaches = liveness.check_position_drift(conn)
    assert len(breaches) == 1


def test_position_drift_ignores_resolved_rows(conn):
    _make_recon_row(conn, "r1", delta_usd=500.0, resolved_at="2026-07-02T11:30:00Z")
    conn.commit()
    assert liveness.check_position_drift(conn) == []


def test_position_drift_fires_alert(conn, monkeypatch):
    calls = []
    monkeypatch.setattr(liveness, "alert",
                         lambda sev, title, body: calls.append((sev, title, body)))
    _make_recon_row(conn, "r1", delta_usd=75.0)
    conn.commit()
    liveness.check_position_drift(conn)
    assert len(calls) == 1


def test_position_drift_disabled_limit_skips_check(conn):
    conn.execute(
        "UPDATE risk_limits SET enabled = 0 WHERE limit_id = ?",
        (liveness.DRIFT_LIMIT_ID,),
    )
    _make_recon_row(conn, "r1", delta_usd=999.0)
    conn.commit()
    assert liveness.check_position_drift(conn) == []


# ---------------------------------------------------------------------------
# (c) fee-rate drift
# ---------------------------------------------------------------------------

def test_fee_drift_no_breach_within_threshold(conn):
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_real")
    # notional = 1 * 100_000 = 100_000; fees_paid=46 -> 4.6bps vs 4.5bps
    # seeded assumption = 2.2% drift, well under the 20% threshold.
    _make_order(conn, "c1", "S1", state="filled", updated_at="2026-07-02T10:00:00Z",
                filled_size=1.0, avg_fill_px=100_000.0, fees_paid=46.0)
    conn.commit()
    assert liveness.check_fee_drift(conn) == []


def test_fee_drift_fires_above_threshold(conn):
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_real")
    # observed 6.0bps vs seeded 4.5bps taker assumption = 33% drift (>20%).
    _make_order(conn, "c1", "S1", state="filled", updated_at="2026-07-02T10:00:00Z",
                filled_size=1.0, avg_fill_px=100_000.0, fees_paid=60.0)
    conn.commit()
    breaches = liveness.check_fee_drift(conn)
    assert len(breaches) == 1
    assert breaches[0]["observed_bps"] == pytest.approx(6.0)
    assert breaches[0]["drift_pct"] > 20.0


def test_fee_drift_ignores_unfilled_orders(conn):
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_real")
    _make_order(conn, "c1", "S1", state="sent", updated_at="2026-07-02T10:00:00Z",
                filled_size=0.0, avg_fill_px=None, fees_paid=0.0)
    conn.commit()
    assert liveness.check_fee_drift(conn) == []


def test_fee_drift_no_fill_history_no_breach(conn):
    conn.commit()
    assert liveness.check_fee_drift(conn) == []


def test_fee_drift_fires_alert(conn, monkeypatch):
    calls = []
    monkeypatch.setattr(liveness, "alert",
                         lambda sev, title, body: calls.append((sev, title, body)))
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_real")
    _make_order(conn, "c1", "S1", state="filled", updated_at="2026-07-02T10:00:00Z",
                filled_size=1.0, avg_fill_px=100_000.0, fees_paid=60.0)
    conn.commit()
    liveness.check_fee_drift(conn)
    assert len(calls) == 1


def test_fee_drift_disabled_limit_skips_check(conn):
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_real")
    _make_order(conn, "c1", "S1", state="filled", updated_at="2026-07-02T10:00:00Z",
                filled_size=1.0, avg_fill_px=100_000.0, fees_paid=60.0)
    conn.execute(
        "UPDATE risk_limits SET enabled = 0 WHERE limit_id = ?",
        (liveness.FEE_DRIFT_LIMIT_ID,),
    )
    conn.commit()
    assert liveness.check_fee_drift(conn) == []


# ---------------------------------------------------------------------------
# combined entrypoint
# ---------------------------------------------------------------------------

def test_run_liveness_checks_aggregates_all_three(conn):
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_simulated")
    _make_order(conn, "c1", "S1", state="filled",
                updated_at="2026-07-02T05:00:00Z")
    _make_recon_row(conn, "r1", delta_usd=75.0)
    conn.commit()
    result = liveness.run_liveness_checks(conn, now=NOW)
    assert set(result.keys()) == {"fill_silence", "position_drift", "fee_drift"}
    assert len(result["fill_silence"]) == 1
    assert len(result["position_drift"]) == 1
    assert result["fee_drift"] == []


def test_seeded_risk_limits_rows_present(conn):
    """House rule: no 'configurable' without a value — every threshold this
    module reads must have a seeded risk_limits row."""
    for limit_id in (
        liveness.SILENCE_LIMIT_ID,
        liveness.DRIFT_LIMIT_ID,
        liveness.FEE_DRIFT_LIMIT_ID,
    ):
        row = conn.execute(
            "SELECT threshold FROM risk_limits WHERE limit_id = ?", (limit_id,)
        ).fetchone()
        assert row is not None, f"missing seeded risk_limits row for {limit_id}"
        assert row["threshold"] is not None
