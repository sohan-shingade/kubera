"""E7 — risk/monitors.py: pure-math risk monitors + snapshot writer.

Tests-first (CLAUDE.md bug loop). Covers:
  - cvar: historical-simulation ES matches analytic tail mean on known
    distributions; exponential weighting demonstrably downweights old
    observations; forced stressed windows raise CVaR.
  - DrawdownTracker: HWM/current_dd/max_dd/dd_start math against the
    drawdown_tracker table; breach threshold read from risk_limits.
  - rolling_sharpe: 30/60/90d windows on daily-resampled returns; pause
    signal threshold from risk_limits where present (default 0).
  - funding_exposure: cumulative monthly funding PnL vs NAV; breach
    threshold from risk_limits funding_bleed_monthly.
  - staleness: stale if older than 2x expected interval.
  - write_risk_snapshot: persists a risk_snapshots row with JSON breaches.

Threshold tests mutate risk_limits and observe behavior change — proving
no hardcoded constants. All DB tests use temp ledgers (tmp_path) with the
full migration stack applied; firm/ledger.db is never touched.
"""
from __future__ import annotations

import importlib
import json
import math

import numpy as np
import pandas as pd
import pytest

from risk import monitors


@pytest.fixture
def conn(tmp_path):
    """Temp ledger with migrations + seeds applied (see test_ledger_wal_migrations)."""
    ledger_mod = importlib.import_module("orchestrator.ledger")
    db_path = tmp_path / "ledger.db"
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    con = ledger_mod._connect(db_path)
    yield con
    con.close()


# ---------------------------------------------------------------------------
# cvar
# ---------------------------------------------------------------------------

def test_cvar_uniform_matches_analytic_tail_mean():
    """Losses uniform on [0,1]: 99% VaR = 0.99, ES = mean of tail = 0.995."""
    losses = np.linspace(0.0, 1.0, 100_001)
    returns = -losses
    es = monitors.cvar(
        returns, alpha=0.99, horizon_days=1, ew_lambda=1.0, periods_per_day=1
    )
    assert es == pytest.approx(0.995, abs=1e-3)


def test_cvar_normal_matches_analytic_es():
    """Seeded N(0, sigma): ES_99 = sigma * phi(z_99) / (1 - 0.99)."""
    from scipy.stats import norm

    sigma = 0.02
    rng = np.random.default_rng(42)
    returns = rng.normal(0.0, sigma, 400_000)
    analytic = sigma * norm.pdf(norm.ppf(0.99)) / 0.01  # ~2.665 * sigma
    es = monitors.cvar(
        returns, alpha=0.99, horizon_days=1, ew_lambda=1.0, periods_per_day=1
    )
    assert es == pytest.approx(analytic, rel=0.03)


def test_cvar_horizon_scaling_is_sqrt_time():
    """1-day ES from hourly obs = per-obs ES * sqrt(24)."""
    losses = np.linspace(0.0, 1.0, 10_001)
    es_1h = monitors.cvar(-losses, ew_lambda=1.0, periods_per_day=1)
    es_1d = monitors.cvar(-losses, ew_lambda=1.0, periods_per_day=24)
    assert es_1d == pytest.approx(es_1h * math.sqrt(24), rel=1e-12)


def test_cvar_ew_downweights_old_observations():
    """The same crash loss contributes more to ES when recent than when old."""
    mild = np.full(2000, -0.001)
    crash = np.array([-0.30])
    crash_old = np.concatenate([crash, mild])
    crash_recent = np.concatenate([mild, crash])
    kw = dict(alpha=0.99, ew_lambda=0.997, periods_per_day=1)
    es_old = monitors.cvar(crash_old, **kw)
    es_recent = monitors.cvar(crash_recent, **kw)
    assert es_recent > es_old
    # With equal weights the ordering disappears — the effect IS the weighting.
    kw_flat = dict(alpha=0.99, ew_lambda=1.0, periods_per_day=1)
    assert monitors.cvar(crash_old, **kw_flat) == pytest.approx(
        monitors.cvar(crash_recent, **kw_flat)
    )


def test_cvar_stressed_windows_raise_cvar():
    """Forced stressed windows (full weight) push ES up vs calm history alone."""
    rng = np.random.default_rng(7)
    calm = rng.normal(0.0, 0.002, 5000)
    stressed = [np.full(48, -0.08), np.full(24, -0.12)]  # synthetic crash windows
    kw = dict(alpha=0.99, ew_lambda=0.997, periods_per_day=1)
    es_calm = monitors.cvar(calm, **kw)
    es_stressed = monitors.cvar(calm, stressed_windows=stressed, **kw)
    assert es_stressed > es_calm


def test_cvar_empty_returns_rejected():
    with pytest.raises(ValueError):
        monitors.cvar(np.array([]))


def test_cvar_boundary_observation_fractionally_weighted():
    """Acerbi-Tasche: when cumulative weight lands exactly on alpha, the
    VaR-boundary observation contributes ZERO tail weight — ES must equal the
    exact analytic tail mean (worst 1% of 1000 obs = worst 10), not be
    dragged low by the boundary obs at full weight (anti-conservative)."""
    losses = np.arange(1000) / 999.0  # uniform grid on [0, 1], n=1000
    es = monitors.cvar(
        -losses, alpha=0.99, horizon_days=1, ew_lambda=1.0, periods_per_day=1
    )
    expected = float(losses[-10:].mean())  # exact ES_99 = mean of worst 10
    assert es == pytest.approx(expected, rel=1e-9), (
        f"ES {es} != analytic tail mean {expected} — boundary observation "
        "included at full weight (anti-conservative)")


# ---------------------------------------------------------------------------
# DrawdownTracker
# ---------------------------------------------------------------------------

def test_drawdown_tracker_hwm_math(conn):
    t = monitors.DrawdownTracker(conn)
    sid = "strat_a"

    assert t.update(sid, 100.0) is False  # first obs: HWM = equity, dd = 0
    assert t.update(sid, 110.0) is False  # new HWM
    row = conn.execute(
        "SELECT * FROM drawdown_tracker WHERE strategy_id = ?", (sid,)
    ).fetchone()
    assert row["hwm"] == pytest.approx(110.0)
    assert row["current_dd"] == pytest.approx(0.0)
    assert row["dd_start"] is None

    t.update(sid, 99.0)  # 10% drawdown from 110
    row = conn.execute(
        "SELECT * FROM drawdown_tracker WHERE strategy_id = ?", (sid,)
    ).fetchone()
    assert row["hwm"] == pytest.approx(110.0)
    assert row["current_dd"] == pytest.approx(10.0)
    assert row["max_dd"] == pytest.approx(10.0)
    assert row["dd_start"] is not None
    dd_start_first = row["dd_start"]

    t.update(sid, 104.5)  # partial recovery: dd 5%, max_dd stays 10, dd_start kept
    row = conn.execute(
        "SELECT * FROM drawdown_tracker WHERE strategy_id = ?", (sid,)
    ).fetchone()
    assert row["current_dd"] == pytest.approx(5.0)
    assert row["max_dd"] == pytest.approx(10.0)
    assert row["dd_start"] == dd_start_first

    t.update(sid, 120.0)  # new HWM: dd resets, dd_start cleared, max_dd persists
    row = conn.execute(
        "SELECT * FROM drawdown_tracker WHERE strategy_id = ?", (sid,)
    ).fetchone()
    assert row["hwm"] == pytest.approx(120.0)
    assert row["current_dd"] == pytest.approx(0.0)
    assert row["dd_start"] is None
    assert row["max_dd"] == pytest.approx(10.0)

    # exactly one row per strategy
    n = conn.execute(
        "SELECT COUNT(*) FROM drawdown_tracker WHERE strategy_id = ?", (sid,)
    ).fetchone()[0]
    assert n == 1


def test_drawdown_breach_threshold_from_risk_limits(conn):
    """Seeded threshold = 20%; mutate the table and the breach point moves."""
    t = monitors.DrawdownTracker(conn)
    t.update("s1", 100.0)
    assert t.update("s1", 85.0) is False  # 15% dd < seeded 20%
    assert t.update("s1", 75.0) is True   # 25% dd > 20%

    # Tighten the limit in the DB — same 15% dd must now breach.
    conn.execute(
        "UPDATE risk_limits SET threshold = 10.0 "
        "WHERE limit_id = 'strategy_max_drawdown'"
    )
    t2 = monitors.DrawdownTracker(conn)
    t2.update("s2", 100.0)
    assert t2.update("s2", 85.0) is True  # 15% dd > mutated 10%


def test_drawdown_breach_respects_enabled_flag(conn):
    conn.execute(
        "UPDATE risk_limits SET enabled = 0 WHERE limit_id = 'strategy_max_drawdown'"
    )
    t = monitors.DrawdownTracker(conn)
    t.update("s1", 100.0)
    assert t.update("s1", 50.0) is False  # 50% dd, but limit disabled


# ---------------------------------------------------------------------------
# rolling_sharpe
# ---------------------------------------------------------------------------

def _hourly_series(daily_means: np.ndarray, seed: int = 0) -> pd.Series:
    """Hourly return series whose daily sums equal daily_means + small noise."""
    rng = np.random.default_rng(seed)
    n_days = len(daily_means)
    idx = pd.date_range("2026-01-01", periods=n_days * 24, freq="h")
    hourly = np.repeat(daily_means / 24.0, 24) + rng.normal(0, 1e-5, n_days * 24)
    return pd.Series(hourly, index=idx)


def test_rolling_sharpe_windows_and_signs():
    # 100 days of steady positive drift: all three windows positive.
    rets = _hourly_series(np.full(100, 0.002))
    sharpes = monitors.rolling_sharpe(rets, windows=(30, 60, 90))
    assert set(sharpes) == {30, 60, 90}
    assert all(s is not None and s > 0 for s in sharpes.values())

    # Last 30 days strongly negative: 30d window flips negative, 90d may not.
    daily = np.concatenate([np.full(70, 0.003), np.full(30, -0.004)])
    sharpes2 = monitors.rolling_sharpe(_hourly_series(daily), windows=(30, 60, 90))
    assert sharpes2[30] < 0
    assert sharpes2[90] > sharpes2[30]


def test_rolling_sharpe_insufficient_history_is_none():
    rets = _hourly_series(np.full(40, 0.001))
    sharpes = monitors.rolling_sharpe(rets, windows=(30, 60, 90))
    assert sharpes[30] is not None
    assert sharpes[60] is None
    assert sharpes[90] is None


def test_sharpe_pause_default_threshold_zero(conn):
    assert monitors.sharpe_pause(conn, {30: 1.2, 60: 0.5, 90: 0.1}) is False
    assert monitors.sharpe_pause(conn, {30: -0.1, 60: 0.5, 90: 0.1}) is True
    # None (insufficient history) never triggers
    assert monitors.sharpe_pause(conn, {30: 0.5, 60: None, 90: None}) is False


def test_sharpe_pause_threshold_from_seeded_risk_limits_row(conn):
    """The rolling_sharpe_pause row is SEEDED ('thresholds never hardcoded');
    mutating the seeded row must change behavior."""
    row = conn.execute(
        "SELECT threshold, action, enabled FROM risk_limits "
        "WHERE limit_id = 'rolling_sharpe_pause'"
    ).fetchone()
    assert row is not None, (
        "rolling_sharpe_pause row not seeded — threshold is a code constant")
    assert row["threshold"] == 0.0
    assert row["action"] == "pause"
    # Operator raises the bar: 0.3 < 0.5 → pause, even though positive.
    conn.execute(
        "UPDATE risk_limits SET threshold = 0.5 "
        "WHERE limit_id = 'rolling_sharpe_pause'"
    )
    assert monitors.sharpe_pause(conn, {30: 0.3, 60: 1.0, 90: 1.0}) is True
    conn.execute(
        "UPDATE risk_limits SET threshold = 0.1 "
        "WHERE limit_id = 'rolling_sharpe_pause'"
    )
    assert monitors.sharpe_pause(conn, {30: 0.3, 60: 1.0, 90: 1.0}) is False


def test_sharpe_pause_disabled_seeded_row_disables_signal(conn):
    """Disabling the seeded rolling_sharpe_pause row turns the signal off."""
    n = conn.execute(
        "UPDATE risk_limits SET enabled = 0 "
        "WHERE limit_id = 'rolling_sharpe_pause'"
    ).rowcount
    assert n == 1, "rolling_sharpe_pause row not seeded — nothing to disable"
    assert monitors.sharpe_pause(conn, {30: -5.0, 60: -5.0, 90: -5.0}) is False


# ---------------------------------------------------------------------------
# funding_exposure
# ---------------------------------------------------------------------------

def test_funding_exposure_pct_and_breach(conn):
    nav = 10_000.0
    # -3% of NAV cumulative funding this month → breach (seeded limit 2%/month).
    pct, breach = monitors.funding_exposure([-100.0, -150.0, -50.0], nav, conn)
    assert pct == pytest.approx(-3.0)
    assert breach is True

    # -1% → no breach.
    pct, breach = monitors.funding_exposure([-100.0], nav, conn)
    assert pct == pytest.approx(-1.0)
    assert breach is False

    # Positive funding (earning) never breaches.
    pct, breach = monitors.funding_exposure([200.0, 100.0], nav, conn)
    assert pct == pytest.approx(3.0)
    assert breach is False


def test_funding_breach_threshold_from_risk_limits(conn):
    nav = 10_000.0
    # Loosen limit to 5%/month: the -3% case must stop breaching.
    conn.execute(
        "UPDATE risk_limits SET threshold = 5.0 "
        "WHERE limit_id = 'funding_bleed_monthly'"
    )
    pct, breach = monitors.funding_exposure([-300.0], nav, conn)
    assert pct == pytest.approx(-3.0)
    assert breach is False


def test_funding_exposure_rejects_nonpositive_nav(conn):
    with pytest.raises(ValueError):
        monitors.funding_exposure([-1.0], 0.0, conn)


# ---------------------------------------------------------------------------
# staleness
# ---------------------------------------------------------------------------

def test_staleness_two_x_interval_rule():
    now = 1_000_000.0
    # age 90s vs 60s interval → 1.5x, fresh.
    assert monitors.staleness(now - 90, 60, now=now) is False
    # age exactly 2x → not yet stale (strictly greater).
    assert monitors.staleness(now - 120, 60, now=now) is False
    # age 150s → 2.5x, stale.
    assert monitors.staleness(now - 150, 60, now=now) is True


# ---------------------------------------------------------------------------
# write_risk_snapshot
# ---------------------------------------------------------------------------

def test_write_risk_snapshot_persists_row(conn):
    breaches = [
        {"limit_id": "portfolio_cvar_alert", "value": 6.2, "threshold": 5.0},
    ]
    sid = monitors.write_risk_snapshot(
        conn,
        portfolio_cvar=6.2,
        gross_exposure=12_000.0,
        net_exposure=3_000.0,
        total_funding=-42.5,
        margin_util=31.0,
        strategy_count=4,
        usdc_peg=0.9995,
        breaches=breaches,
    )
    row = conn.execute(
        "SELECT * FROM risk_snapshots WHERE snapshot_id = ?", (sid,)
    ).fetchone()
    assert row is not None
    assert row["portfolio_cvar"] == pytest.approx(6.2)
    assert row["gross_exposure"] == pytest.approx(12_000.0)
    assert row["net_exposure"] == pytest.approx(3_000.0)
    assert row["total_funding"] == pytest.approx(-42.5)
    assert row["margin_util"] == pytest.approx(31.0)
    assert row["strategy_count"] == 4
    assert row["usdc_peg"] == pytest.approx(0.9995)
    assert row["timestamp"] is not None
    assert json.loads(row["breaches"]) == breaches


def test_write_risk_snapshot_unique_ids(conn):
    ids = {
        monitors.write_risk_snapshot(
            conn,
            portfolio_cvar=1.0,
            gross_exposure=0.0,
            net_exposure=0.0,
            total_funding=0.0,
            margin_util=0.0,
            strategy_count=0,
            usdc_peg=1.0,
            breaches=[],
        )
        for _ in range(3)
    }
    assert len(ids) == 3
    n = conn.execute("SELECT COUNT(*) FROM risk_snapshots").fetchone()[0]
    assert n == 3
