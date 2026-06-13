"""Researcher gauntlet calibration block (KUBERA_V2_DESIGN.md §3b Fix 3).

Renders the "## Gauntlet Calibration (last 30 days)" section injected into the
researcher's dynamic context: recent pass rates, the dominant failure modes, and
the near-misses worth studying. Pure and table-driven — every number comes from
``gauntlet_results`` (last 30 days) or the gauntlet thresholds in ``risk_limits``.
No hardcoded statistics.

This implements the three SQL queries shown in §3b Fix 3 verbatim in shape:
  1. recent classification counts (+ avg sharpe / avg tests passed)
  2. failure-mode sums over failing runs
  3. top near-misses by margin

Thresholds quoted in the block are read from the gauntlet-owned ``risk_limits``
rows (gauntlet.gates) so an operator threshold edit flows straight into the
prompt with no code change.
"""
from __future__ import annotations

import sqlite3


# limit_id -> human label, for the "Gauntlet thresholds" line. Values are read
# from risk_limits, never inlined here.
_THRESHOLD_LABELS = (
    ("gauntlet_oos_sharpe_min", "OOS Sharpe (net/fold)", ">"),
    ("gauntlet_mc_p_max", "Monte Carlo p", "<"),
    ("gauntlet_cost_multiplier", "Cost sensitivity (x costs)", ">="),
    ("gauntlet_dsr_p_max", "Deflated Sharpe p", "<"),
    ("gauntlet_pf_min", "Profit factor", ">"),
    ("gauntlet_regime_min_frac", "Regime terciles profitable", ">="),
    ("gauntlet_stationarity_p_max", "Stationarity (ADF/KPSS) p", "<"),
)

# failure-mode column -> label, in the order they should be ranked/printed.
_FAILURE_LABELS = (
    ("sharpe_fails", "OOS Sharpe"),
    ("cost_fails", "cost sensitivity"),
    ("regime_fails", "regime robustness"),
    ("stat_fails", "stationarity"),
)


def _pct(n: int, total: int) -> str:
    return f"{(100.0 * n / total):.0f}%" if total else "n/a"


def _load_threshold(conn: sqlite3.Connection, limit_id: str) -> float | None:
    row = conn.execute(
        "SELECT threshold FROM risk_limits WHERE limit_id = ?", (limit_id,)
    ).fetchone()
    return None if row is None else float(row[0])


def _fmt_threshold(value: float) -> str:
    # 2/3 -> 0.67; 0.8 -> 0.8; 3.0 -> 3
    if value == int(value):
        return str(int(value))
    return f"{value:g}"


def build_calibration_context(conn: sqlite3.Connection) -> str:
    """Build the gauntlet-awareness block from gauntlet_results (last 30 days).

    Deterministic and table-driven. Returns a non-empty string even when the
    window is empty (a clearly labeled "no recent runs" notice).
    """
    # --- Query 1: recent classification counts -----------------------------
    recent = conn.execute(
        """
        SELECT classification, COUNT(*) AS cnt,
               AVG(oos_sharpe) AS avg_sharpe,
               AVG(tests_passed) AS avg_tests
        FROM gauntlet_results
        WHERE created_at > datetime('now', '-30 days')
        GROUP BY classification
        """
    ).fetchall()

    counts = {r["classification"]: r["cnt"] for r in recent}
    total = sum(counts.values())
    avg_sharpe = None
    if total:
        avg_row = conn.execute(
            """
            SELECT AVG(oos_sharpe) AS s
            FROM gauntlet_results
            WHERE created_at > datetime('now', '-30 days')
            """
        ).fetchone()
        avg_sharpe = avg_row["s"]

    # --- Query 2: failure-mode sums over failing runs ----------------------
    fm = conn.execute(
        """
        SELECT
            SUM(CASE WHEN NOT oos_sharpe_pass THEN 1 ELSE 0 END) AS sharpe_fails,
            SUM(CASE WHEN NOT cost_sens_pass  THEN 1 ELSE 0 END) AS cost_fails,
            SUM(CASE WHEN NOT regime_pass     THEN 1 ELSE 0 END) AS regime_fails,
            SUM(CASE WHEN NOT stationarity_pass THEN 1 ELSE 0 END) AS stat_fails,
            COUNT(*) AS total
        FROM gauntlet_results
        WHERE created_at > datetime('now', '-30 days')
          AND NOT overall_pass
        """
    ).fetchone()

    # --- Query 3: top near-misses by margin --------------------------------
    near_misses = conn.execute(
        """
        SELECT strategy_id, oos_sharpe, nearest_miss, nearest_margin
        FROM gauntlet_results
        WHERE classification = 'near_miss'
          AND created_at > datetime('now', '-30 days')
        ORDER BY nearest_margin DESC
        LIMIT 3
        """
    ).fetchall()

    return _format_calibration(conn, total, counts, avg_sharpe, fm, near_misses)


def _format_calibration(
    conn: sqlite3.Connection,
    total: int,
    counts: dict[str, int],
    avg_sharpe: float | None,
    fm: sqlite3.Row,
    near_misses: list[sqlite3.Row],
) -> str:
    lines = ["## Gauntlet Calibration (last 30 days)"]

    if not total:
        lines.append(
            "No gauntlet runs in the last 30 days — no recent calibration data."
        )
    else:
        n_pass = counts.get("pass", 0)
        n_near = counts.get("near_miss", 0)
        n_garb = counts.get("garbage", 0)
        n_weak = counts.get("weak", 0)
        lines.append(
            f"- Submitted (scored): {total}  "
            f"(pass {n_pass} / near_miss {n_near} / weak {n_weak} / "
            f"garbage {n_garb})"
        )
        lines.append(f"- Pass rate: {_pct(n_pass, total)} ({n_pass}/{total})")
        lines.append(
            f"- Near-miss rate: {_pct(n_near, total)} ({n_near}/{total})"
        )
        if avg_sharpe is not None:
            thr = _load_threshold(conn, "gauntlet_oos_sharpe_min")
            thr_str = (
                f" (threshold: {_fmt_threshold(thr)})" if thr is not None else ""
            )
            lines.append(
                f"- Average OOS Sharpe of submissions: {avg_sharpe:.2f}{thr_str}"
            )

    # failure modes, ranked by count descending.
    fail_total = (fm["total"] if fm and fm["total"] else 0) or 0
    if fail_total:
        ranked = sorted(
            ((label, fm[col] or 0) for col, label in _FAILURE_LABELS),
            key=lambda kv: kv[1],
            reverse=True,
        )
        ranked = [(lbl, n) for lbl, n in ranked if n > 0]
        if ranked:
            lines.append("- Common failure modes (share of failing runs):")
            for label, n in ranked:
                lines.append(f"    - {label}: {_pct(n, fail_total)} ({n}/{fail_total})")

    # near-misses worth studying.
    if near_misses:
        lines.append("")
        lines.append("### Recent near-misses worth studying:")
        for r in near_misses:
            sharpe = r["oos_sharpe"]
            sharpe_str = f"{sharpe:.2f}" if sharpe is not None else "n/a"
            margin = r["nearest_margin"]
            margin_str = f"{margin:+.2f}" if margin is not None else "n/a"
            lines.append(
                f"- {r['strategy_id']}: Sharpe {sharpe_str}, "
                f"nearest miss {r['nearest_miss']} by margin {margin_str}"
            )

    # thresholds — read from risk_limits (data, not constants).
    thr_parts = []
    for limit_id, label, op in _THRESHOLD_LABELS:
        val = _load_threshold(conn, limit_id)
        if val is not None:
            thr_parts.append(f"{label} {op} {_fmt_threshold(val)}")
    if thr_parts:
        lines.append("")
        lines.append("### Gauntlet thresholds (from risk_limits):")
        lines.append("- " + "; ".join(thr_parts))

    return "\n".join(lines)
