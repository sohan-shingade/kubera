"""risk.monitors — pure-math risk monitors + risk_snapshots writer (E7).

KUBERA_V2_DESIGN.md §2 Layer 2 (Real-Time Monitoring):
  - cvar:             portfolio CVaR — 99% 1-day ES, historical simulation with
                      exponentially weighted observations + forced stressed
                      windows (GAP-12: CVaR replaces parametric VaR).
  - DrawdownTracker:  per-strategy HWM / current_dd / max_dd / dd_start,
                      persisted in the drawdown_tracker table.
  - rolling_sharpe:   30/60/90d windows on daily-resampled returns;
                      sharpe_pause emits the auto-pause signal.
  - funding_exposure: cumulative monthly funding PnL vs NAV (funding is an
                      hourly signed cash flow into the margin balance).
  - staleness:        data stale if older than 2x the expected interval.
  - write_risk_snapshot: persists one risk_snapshots row.

All math is deterministic, zero LLM. Every breach threshold is read from the
seeded risk_limits table via the caller's ledger connection — never hardcoded
(design mandate: "no 'configurable' without a value"). Functions that need no
DB take plain arrays/Series and are directly testable on synthetic data.
"""
from __future__ import annotations

import json
import math
import sqlite3
import time
import uuid
from datetime import datetime, timezone

import numpy as np
import pandas as pd

# risk_limits limit_ids consumed by this module (all rows seeded in
# orchestrator/seeds.py; the in-code 0.0 sharpe default is an absent-row
# fallback only — the seeded rolling_sharpe_pause row is authoritative).
DRAWDOWN_LIMIT_ID = "strategy_max_drawdown"
FUNDING_LIMIT_ID = "funding_bleed_monthly"
SHARPE_LIMIT_ID = "rolling_sharpe_pause"

# Annualization factor for daily crypto returns (24/7 market).
_DAYS_PER_YEAR = 365


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _limit(conn: sqlite3.Connection, limit_id: str) -> sqlite3.Row | None:
    """Fetch one risk_limits row (threshold/action/enabled) by limit_id."""
    return conn.execute(
        "SELECT threshold, action, enabled FROM risk_limits WHERE limit_id = ?",
        (limit_id,),
    ).fetchone()


# ---------------------------------------------------------------------------
# CVaR (expected shortfall, historical simulation)
# ---------------------------------------------------------------------------

def cvar(
    returns,
    alpha: float = 0.99,
    horizon_days: float = 1.0,
    ew_lambda: float = 0.997,
    stressed_windows: list | None = None,
    periods_per_day: int = 24,
) -> float:
    """Historical-simulation expected shortfall (CVaR) at `alpha`.

    Args:
      returns: per-observation returns at the native monitoring frequency
        (hourly by default — one observation per hour, newest last).
      alpha: tail confidence (0.99 = 99% 1-sided).
      horizon_days: horizon for sqrt-of-time scaling of the per-observation ES.
      ew_lambda: exponential observation weight per period (~0.997/hour);
        observation aged `k` periods gets weight ew_lambda**k. 1.0 = unweighted.
      stressed_windows: list of return arrays from stressed regimes (e.g.
        March 2020, May 2021, FTX collapse) forcibly included at FULL weight so
        exponential decay can never forget tail events (GAP-12).
      periods_per_day: observations per day (24 hourly, 1 daily). The result is
        scaled by sqrt(horizon_days * periods_per_day).

    Returns ES as a positive loss fraction: the weighted mean of losses at or
    beyond the weighted alpha-quantile VaR.
    """
    r = np.asarray(returns, dtype=float)
    if r.size == 0:
        raise ValueError("cvar: returns must be non-empty")

    losses = -r
    ages = np.arange(r.size - 1, -1, -1, dtype=float)  # newest obs age 0
    weights = ew_lambda ** ages

    for window in stressed_windows or []:
        w = np.asarray(window, dtype=float)
        losses = np.concatenate([losses, -w])
        weights = np.concatenate([weights, np.ones(w.size)])  # full weight

    order = np.argsort(losses)
    losses_sorted = losses[order]
    weights_sorted = weights[order] / weights[order].sum()
    cum = np.cumsum(weights_sorted)

    # VaR = smallest loss whose cumulative weight reaches alpha. ES uses
    # Acerbi-Tasche fractional weighting: the boundary (VaR) observation
    # counts only for the part of its weight lying in the tail
    # (cum[idx] - alpha), so ES is the exact weighted mean of the worst
    # (1 - alpha) probability mass — never anti-conservatively dragged down
    # by the boundary observation at full weight.
    idx = min(int(np.searchsorted(cum, alpha, side="left")), losses.size - 1)
    boundary_w = max(float(cum[idx]) - alpha, 0.0)
    tail = (boundary_w * float(losses_sorted[idx])
            + float(np.dot(weights_sorted[idx + 1:], losses_sorted[idx + 1:])))
    es = tail / (1.0 - alpha)
    return es * math.sqrt(horizon_days * periods_per_day)


# ---------------------------------------------------------------------------
# Per-strategy drawdown tracker (HWM)
# ---------------------------------------------------------------------------

class DrawdownTracker:
    """Maintains per-strategy HWM/drawdown state in the drawdown_tracker table.

    update() returns True when current drawdown breaches the
    'strategy_max_drawdown' risk_limits threshold (percent of HWM).
    """

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn

    def update(self, strategy_id: str, equity: float, now: str | None = None) -> bool:
        if equity <= 0:
            raise ValueError("DrawdownTracker.update: equity must be positive")
        now = now or _utcnow_iso()

        row = self._conn.execute(
            "SELECT hwm, current_dd, max_dd, dd_start FROM drawdown_tracker "
            "WHERE strategy_id = ?",
            (strategy_id,),
        ).fetchone()

        if row is None:
            hwm, max_dd, dd_start = equity, 0.0, None
        else:
            hwm, max_dd, dd_start = row["hwm"], row["max_dd"], row["dd_start"]

        if equity >= hwm:
            hwm = equity
            current_dd = 0.0
            dd_start = None
        else:
            current_dd = (hwm - equity) / hwm * 100.0
            if dd_start is None:
                dd_start = now  # drawdown episode begins
            max_dd = max(max_dd, current_dd)

        if row is None:
            self._conn.execute(
                "INSERT INTO drawdown_tracker "
                "(strategy_id, hwm, current_dd, max_dd, dd_start, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (strategy_id, hwm, current_dd, max_dd, dd_start, now),
            )
        else:
            self._conn.execute(
                "UPDATE drawdown_tracker SET hwm = ?, current_dd = ?, "
                "max_dd = ?, dd_start = ?, updated_at = ? WHERE strategy_id = ?",
                (hwm, current_dd, max_dd, dd_start, now, strategy_id),
            )

        limit = _limit(self._conn, DRAWDOWN_LIMIT_ID)
        if limit is None or not limit["enabled"]:
            return False
        return current_dd > limit["threshold"]


# ---------------------------------------------------------------------------
# Rolling Sharpe (30/60/90d) + pause signal
# ---------------------------------------------------------------------------

def rolling_sharpe(
    returns: pd.Series, windows: tuple[int, ...] = (30, 60, 90)
) -> dict[int, float | None]:
    """Annualized Sharpe over the trailing N days, per window.

    `returns` is a DatetimeIndex-ed Series at any intraday frequency; it is
    resampled to daily sums first. A window with insufficient history or zero
    variance yields None (no signal — never a fake zero).
    """
    daily = returns.resample("1D").sum()
    out: dict[int, float | None] = {}
    for window in windows:
        if len(daily) < window:
            out[window] = None
            continue
        tail = daily.iloc[-window:]
        sd = float(tail.std(ddof=1))
        if not math.isfinite(sd) or sd == 0.0:
            out[window] = None
            continue
        out[window] = float(tail.mean()) / sd * math.sqrt(_DAYS_PER_YEAR)
    return out


def sharpe_pause(
    conn: sqlite3.Connection, sharpes: dict[int, float | None]
) -> bool:
    """Auto-pause signal: any computed window below the threshold.

    Threshold comes from the seeded 'rolling_sharpe_pause' risk_limits row;
    the in-code 0.0 (design: pause if any window < 0) is only an absent-row
    fallback. A disabled row turns the signal off.
    """
    limit = _limit(conn, SHARPE_LIMIT_ID)
    if limit is not None and not limit["enabled"]:
        return False
    threshold = limit["threshold"] if limit is not None else 0.0
    return any(s is not None and s < threshold for s in sharpes.values())


# ---------------------------------------------------------------------------
# Funding-rate exposure
# ---------------------------------------------------------------------------

def funding_exposure(
    funding_cashflows, nav: float, conn: sqlite3.Connection
) -> tuple[float, bool]:
    """Cumulative monthly funding PnL as % of NAV, plus breach flag.

    `funding_cashflows` are the hourly signed funding cash flows for the
    current month (positive = received). Breaches when the cumulative bleed
    exceeds the 'funding_bleed_monthly' risk_limits threshold (seeded 2.0 →
    pause at < -2% NAV/month).
    """
    if nav <= 0:
        raise ValueError("funding_exposure: nav must be positive")
    pct = float(np.sum(np.asarray(funding_cashflows, dtype=float))) / nav * 100.0

    limit = _limit(conn, FUNDING_LIMIT_ID)
    if limit is None or not limit["enabled"]:
        return pct, False
    return pct, pct < -limit["threshold"]


# ---------------------------------------------------------------------------
# Data staleness
# ---------------------------------------------------------------------------

def staleness(
    last_update_ts: float,
    interval_s: float,
    now: float | None = None,
    multiplier: float = 2.0,
) -> bool:
    """True if data age exceeds `multiplier` x the expected update interval.

    §2 Layer 2: "Auto-pause if stale > 2x interval". Timestamps are epoch
    seconds; `now` is injectable for deterministic tests.
    """
    if now is None:
        now = time.time()
    return (now - last_update_ts) > multiplier * interval_s


# ---------------------------------------------------------------------------
# Snapshot writer
# ---------------------------------------------------------------------------

def write_risk_snapshot(
    conn: sqlite3.Connection,
    *,
    portfolio_cvar: float,
    gross_exposure: float,
    net_exposure: float,
    total_funding: float,
    margin_util: float,
    strategy_count: int,
    usdc_peg: float,
    breaches: list,
    timestamp: str | None = None,
) -> str:
    """Insert one risk_snapshots row (§2 Risk Schema). Returns snapshot_id.

    `breaches` is a JSON-serializable list (e.g. dicts of limit_id / value /
    threshold) stored as a JSON array string.
    """
    snapshot_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO risk_snapshots (snapshot_id, timestamp, portfolio_cvar, "
        "gross_exposure, net_exposure, total_funding, margin_util, "
        "strategy_count, usdc_peg, breaches) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            snapshot_id,
            timestamp or _utcnow_iso(),
            portfolio_cvar,
            gross_exposure,
            net_exposure,
            total_funding,
            margin_util,
            strategy_count,
            usdc_peg,
            json.dumps(breaches),
        ),
    )
    return snapshot_id
