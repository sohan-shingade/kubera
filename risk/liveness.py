"""risk.liveness — economic-liveness alerts (P3-ELA, KUBERA_V2_IMPL_PLAN.md D-8).

"Running bot != trading bot": process-health monitoring (is the scheduler
alive) misses an entire failure class. Three checks, meant to ride the
existing 5-min risk/ops cron alongside risk/monitors.py + risk/breakers.py:

  (a) check_fill_silence   — zero fills in N hours for any strategy whose
      stage says it should be trading (a live_* stage). N is the seeded
      econ_liveness_silence_hours threshold (default 6h); escalates from a
      'warning' to a 'critical' (paging) alert at 2xN hours of silence.
  (b) check_position_drift — reuses P3-REC's reconciliation_log output
      (delta_usd already computed by the position reconciler) — this module
      does NOT recompute the ledger-vs-exchange diff itself, only decides
      whether an unresolved drift is large enough to alert.
  (c) check_fee_drift      — observed effective fee rate (fees_paid / filled
      notional) from live fill history (orders table) diverges from the
      fee_schedule taker-fee assumption by more than the seeded
      econ_liveness_fee_drift_pct threshold.

All thresholds are seeded risk_limits rows (orchestrator/seeds.py) — never
hardcoded (house rule: "no 'configurable' without a value"). Alerts route
through orchestrator.alerts.alert into the existing morning-review channel;
severity='critical' additionally fail-pings Healthchecks.io (pages the
operator).
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from orchestrator.alerts import alert

SILENCE_LIMIT_ID = "econ_liveness_silence_hours"
DRIFT_LIMIT_ID = "econ_liveness_drift_usd"
FEE_DRIFT_LIMIT_ID = "econ_liveness_fee_drift_pct"

# Strategy stages that "should be trading" — i.e. the executor is expected to
# be placing/filling orders for them (KUBERA_V2_DESIGN.md §3 strategy states).
_LIVE_STAGES = ("live_simulated", "live_pending_signoff", "live_real")

# Order states counted as "a fill happened" / "fill history" for (a) and (c).
_FILLED_STATES = ("filled", "partial")


def _limit(conn: sqlite3.Connection, limit_id: str) -> sqlite3.Row | None:
    """Fetch one risk_limits row (threshold/action/enabled) by limit_id."""
    return conn.execute(
        "SELECT threshold, action, enabled FROM risk_limits WHERE limit_id = ?",
        (limit_id,),
    ).fetchone()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


# ---------------------------------------------------------------------------
# (a) fill silence
# ---------------------------------------------------------------------------

def check_fill_silence(
    conn: sqlite3.Connection, *, now: datetime | None = None
) -> list[dict]:
    """Flag any live-stage strategy with zero fills in the seeded silence
    window. Escalates to a 'critical' (paging) alert at 2x the window."""
    limit = _limit(conn, SILENCE_LIMIT_ID)
    if limit is None or not limit["enabled"]:
        return []
    hours = limit["threshold"]
    now = now or _utcnow()

    placeholders = ", ".join("?" for _ in _LIVE_STAGES)
    strategies = conn.execute(
        f"SELECT strategy_id, stage FROM strategies WHERE stage IN ({placeholders})",
        _LIVE_STAGES,
    ).fetchall()

    fill_placeholders = ", ".join("?" for _ in _FILLED_STATES)
    breaches = []
    for row in strategies:
        sid = row["strategy_id"]
        last = conn.execute(
            f"SELECT MAX(updated_at) AS ts FROM orders WHERE strategy_id = ? "
            f"AND state IN ({fill_placeholders})",
            (sid, *_FILLED_STATES),
        ).fetchone()
        last_ts = last["ts"] if last else None
        if last_ts is None:
            silent_hours = float("inf")
        else:
            silent_hours = (now - _parse_iso(last_ts)).total_seconds() / 3600.0

        if silent_hours <= hours:
            continue

        severity = "critical" if silent_hours > 2 * hours else "warning"
        breach = {
            "strategy_id": sid,
            "stage": row["stage"],
            "silent_hours": silent_hours,
            "threshold_hours": hours,
            "severity": severity,
        }
        breaches.append(breach)
        hours_desc = "no fills ever" if silent_hours == float("inf") else \
            f"{silent_hours:.1f}h since last fill"
        alert(
            severity,
            f"economic-liveness: fill silence on {sid}",
            f"{sid} (stage={row['stage']}) — {hours_desc} "
            f"(threshold {hours}h)",
        )
    return breaches


# ---------------------------------------------------------------------------
# (b) position drift — reuses P3-REC's reconciliation_log, no recompute
# ---------------------------------------------------------------------------

def check_position_drift(conn: sqlite3.Connection) -> list[dict]:
    """Flag unresolved reconciliation_log rows whose |delta_usd| exceeds the
    seeded econ_liveness_drift_usd threshold. Reads the reconciler's own
    diff output — does not recompute ledger-vs-exchange state itself."""
    limit = _limit(conn, DRIFT_LIMIT_ID)
    if limit is None or not limit["enabled"]:
        return []
    threshold = limit["threshold"]

    rows = conn.execute(
        "SELECT recon_id, market, delta_usd, action FROM reconciliation_log "
        "WHERE resolved_at IS NULL"
    ).fetchall()

    breaches = []
    for row in rows:
        delta = row["delta_usd"]
        if delta is None or abs(delta) <= threshold:
            continue
        breach = {
            "recon_id": row["recon_id"],
            "market": row["market"],
            "delta_usd": delta,
            "threshold_usd": threshold,
        }
        breaches.append(breach)
        alert(
            "warning",
            f"economic-liveness: position drift on {row['market']}",
            f"reconciler delta ${delta:.2f} on {row['market']} exceeds "
            f"${threshold:.2f} threshold (recon_id={row['recon_id']}, "
            f"reconciler action={row['action']})",
        )
    return breaches


# ---------------------------------------------------------------------------
# (c) fee-rate drift
# ---------------------------------------------------------------------------

def check_fee_drift(conn: sqlite3.Connection) -> list[dict]:
    """Flag when the observed effective fee rate (fees_paid / filled notional
    over the orders fill history) diverges from the current fee_schedule
    taker-fee assumption by more than the seeded econ_liveness_fee_drift_pct
    threshold."""
    limit = _limit(conn, FEE_DRIFT_LIMIT_ID)
    if limit is None or not limit["enabled"]:
        return []
    pct_threshold = limit["threshold"]

    fee_row = conn.execute(
        "SELECT taker_bps FROM fee_schedule WHERE venue = 'hyperliquid' "
        "ORDER BY effective_from DESC LIMIT 1"
    ).fetchone()
    if fee_row is None:
        return []
    assumed_bps = fee_row["taker_bps"]

    fill_placeholders = ", ".join("?" for _ in _FILLED_STATES)
    agg = conn.execute(
        f"SELECT SUM(fees_paid) AS total_fees, "
        f"SUM(filled_size * avg_fill_px) AS total_notional FROM orders "
        f"WHERE state IN ({fill_placeholders}) AND filled_size > 0",
        _FILLED_STATES,
    ).fetchone()
    total_fees = agg["total_fees"] or 0.0
    total_notional = agg["total_notional"] or 0.0
    if total_notional <= 0:
        return []

    observed_bps = (total_fees / total_notional) * 10000.0
    drift_pct = abs(observed_bps - assumed_bps) / assumed_bps * 100.0
    if drift_pct <= pct_threshold:
        return []

    breach = {
        "observed_bps": observed_bps,
        "assumed_bps": assumed_bps,
        "drift_pct": drift_pct,
        "threshold_pct": pct_threshold,
    }
    alert(
        "warning",
        "economic-liveness: fee-rate drift",
        f"observed fee rate {observed_bps:.2f}bps diverges "
        f"{drift_pct:.1f}% from fee_schedule assumption {assumed_bps:.2f}bps "
        f"(threshold {pct_threshold:.0f}%)",
    )
    return [breach]


# ---------------------------------------------------------------------------
# Combined entrypoint — the 5-min risk/ops cron calls this
# ---------------------------------------------------------------------------

def run_liveness_checks(
    conn: sqlite3.Connection, *, now: datetime | None = None
) -> dict[str, list[dict]]:
    """Run all three D-8 checks and return their breaches keyed by check
    name. Intended to be called each risk/ops cron tick."""
    return {
        "fill_silence": check_fill_silence(conn, now=now),
        "position_drift": check_position_drift(conn),
        "fee_drift": check_fee_drift(conn),
    }
