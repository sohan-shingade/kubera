"""Near-miss auto-variation + combination pipeline (KUBERA_V2_DESIGN.md §3 +
§3b Fix 6, exit box E9).

This module turns gauntlet near-misses into targeted *variation* tasks and
builds *combination* (Mode-C) tasks from uncorrelated factors. It is the
producer side of the variation queue that ``research.mode_select`` consumes:
the queue is ``experience_store`` rows with ``entry_type='near_miss'`` and
``variation_count < VARIATION_BUDGET`` (mode_select's contract), so a variation
is enqueued by writing such a row linked to its parent via ``source_factor_id``.

§3b Fix 6 — Near-Miss Auto-Variation:
    classify the failing test -> a targeted variation kind:
        cost sensitivity -> reduce turnover / widen entry
        regime           -> add a regime filter / adaptive params
        stationarity     -> use returns instead of levels
        profit factor    -> tighten stop-loss / improve entry
    then emit a task carrying the SPECIFIC failed test (value/threshold/margin),
    the root cause, and the targeted approaches — the Fix 6 prompt shape.

§3 Mutation Budget:
    Max ``VARIATION_BUDGET`` (5) variations per source factor -> "fully
    explored". ``source_factor_id`` links variations to the parent;
    ``variation_count`` on the parent tracks how many have been emitted.
    Parameter-only changes are NOT an LLM task (note -> Optuna; out of scope —
    we only route/flag).

Mode-C — Combination:
    Pick 2+ factors whose pairwise correlation is < ``CORR_MAX`` (0.3) from
    ``factor_correlations`` and build the combination task.

Everything is table-driven and deterministic. No thresholds are hardcoded as
gauntlet limits — the routing tokens come from the gauntlet's own
``nearest_miss`` vocabulary (``gauntlet.gates``); the budget is the same
constant mode_select uses (re-exported here so they cannot drift).
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

# Single source of truth for the mutation budget — mode_select owns it.
from research.mode_select import VARIATION_BUDGET

# Combination eligibility: pairwise corr strictly below this (design §3 Mode C).
CORR_MAX = 0.3


class BudgetExhausted(Exception):
    """Raised when a source factor has already used its full mutation budget.

    The message includes "fully explored" — the §3 terminal state.
    """


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get(gauntlet_result, key, default=None):
    """Read a column from a sqlite3.Row or a plain dict uniformly."""
    if isinstance(gauntlet_result, sqlite3.Row):
        return gauntlet_result[key] if key in gauntlet_result.keys() else default
    return gauntlet_result.get(key, default)


# ---------------------------------------------------------------------------
# Fix 6 routing: failed test -> targeted variation kind + approaches
# ---------------------------------------------------------------------------

# nearest_miss tokens (gauntlet.gates margins keys) -> variation kind.
_FAILURE_KIND = {
    "cost_sensitivity": "cost",
    "regime": "regime",
    "stationarity": "stationarity",
    "profit_factor": "profit_factor",
}

# Per-kind targeted instruction + approaches, exactly the §3b Fix 6 mapping.
_VARIATION_PLAYBOOK = {
    "cost": {
        "failed_test": "cost_sensitivity",
        "instructions": (
            "Modify this strategy to REDUCE TURNOVER while preserving the core "
            "signal. Do NOT change the fundamental hypothesis — only modify "
            "execution to reduce cost drag."
        ),
        "approaches": [
            "Widen entry/exit thresholds",
            "Add a holding-period minimum",
            "Smooth the signal with an EMA",
            "Reduce rebalance frequency",
        ],
    },
    "regime": {
        "failed_test": "regime",
        "instructions": (
            "Add a regime filter or adaptive parameters so the signal is robust "
            "across vol-percentile terciles. Do NOT change the core hypothesis."
        ),
        "approaches": [
            "Add a volatility-regime filter (trade only in eligible regimes)",
            "Make parameters adaptive to the prevailing regime",
            "Gate entries on a trend/range classifier",
        ],
    },
    "stationarity": {
        "failed_test": "stationarity",
        "instructions": (
            "Make the signal stationary: use returns instead of levels. Do NOT "
            "change the core hypothesis."
        ),
        "approaches": [
            "Transform levels into returns / log-returns",
            "Difference the series before forming the signal",
            "Normalize by a rolling z-score instead of raw level",
        ],
    },
    "profit_factor": {
        "failed_test": "profit_factor",
        "instructions": (
            "Improve the profit factor by tightening the stop-loss or improving "
            "entry timing. Do NOT change the core hypothesis."
        ),
        "approaches": [
            "Tighten the stop-loss",
            "Improve entry timing to cut losing trades",
            "Add a confirmation filter before entry",
        ],
    },
}


def classify_failure(gauntlet_result) -> str:
    """Route a gauntlet near-miss to a targeted variation kind (§3b Fix 6).

    Prefers the recorded ``nearest_miss`` (the test closest to its threshold).
    Falls back to the first failing test among the varyable set if nearest_miss
    is absent or not varyable. Returns one of the ``_FAILURE_KIND`` values; if
    nothing maps, raises ``ValueError`` (caller has no targeted variation).
    """
    nearest = _get(gauntlet_result, "nearest_miss")
    if nearest in _FAILURE_KIND:
        return _FAILURE_KIND[nearest]

    # Fall back to a failing varyable test, in the Fix 6 diagram order.
    for token, pass_col in (
        ("cost_sensitivity", "cost_sens_pass"),
        ("regime", "regime_pass"),
        ("stationarity", "stationarity_pass"),
        ("profit_factor", "pf_pass"),
    ):
        passed = _get(gauntlet_result, pass_col)
        if passed is not None and not passed:
            return _FAILURE_KIND[token]

    raise ValueError(
        "no varyable failure on this gauntlet result "
        f"(nearest_miss={nearest!r}) — not a near-miss the variation pipeline "
        "can target"
    )


# ---------------------------------------------------------------------------
# Mutation budget helpers
# ---------------------------------------------------------------------------

def register_source_factor(conn: sqlite3.Connection, strategy_id: str) -> None:
    """Record the parent near-miss in experience_store (idempotent).

    Creates the ``entry_type='near_miss'`` row that both anchors the mutation
    budget (``variation_count``) and is itself an eligible queue entry. Pulls
    the failure reason / lesson context from the strategy's gauntlet result so
    the parent row carries why it was a near-miss.
    """
    existing = conn.execute(
        "SELECT 1 FROM experience_store WHERE entry_id = ?", (strategy_id,)
    ).fetchone()
    if existing is not None:
        return

    gr = _latest_gauntlet(conn, strategy_id)
    failure_reason = None
    if gr is not None:
        failure_reason = (
            f"near_miss: {_get(gr, 'nearest_miss')} "
            f"margin {_get(gr, 'nearest_margin')}"
        )
    conn.execute(
        "INSERT INTO experience_store "
        "(entry_id, entry_type, failure_reason, variation_count, created_at) "
        "VALUES (?, 'near_miss', ?, 0, ?)",
        (strategy_id, failure_reason, _now()),
    )
    conn.commit()


def remaining_variations(conn: sqlite3.Connection, strategy_id: str) -> int:
    """How many variations remain for this source factor (>= 0)."""
    row = conn.execute(
        "SELECT COALESCE(variation_count, 0) FROM experience_store WHERE entry_id = ?",
        (strategy_id,),
    ).fetchone()
    used = row[0] if row is not None else 0
    return max(0, VARIATION_BUDGET - used)


def _latest_gauntlet(conn: sqlite3.Connection, strategy_id: str):
    return conn.execute(
        "SELECT * FROM gauntlet_results WHERE strategy_id = ? "
        "ORDER BY created_at DESC LIMIT 1",
        (strategy_id,),
    ).fetchone()


# ---------------------------------------------------------------------------
# Variation task + enqueue
# ---------------------------------------------------------------------------

def build_variation_task(conn: sqlite3.Connection, strategy_id: str) -> dict:
    """Build a Mode-B variation task for a near-miss strategy (§3b Fix 6 shape).

    Refuses with ``BudgetExhausted`` once the source factor is fully explored.
    The returned dict carries the SPECIFIC failed test, its value / threshold /
    margin, the root-cause-targeted instructions + approaches, the parent link,
    and the remaining budget.
    """
    remaining = remaining_variations(conn, strategy_id)
    if remaining <= 0:
        raise BudgetExhausted(
            f"source factor {strategy_id!r} is fully explored "
            f"({VARIATION_BUDGET}/{VARIATION_BUDGET} variations used)"
        )

    gr = _latest_gauntlet(conn, strategy_id)
    if gr is None:
        raise ValueError(f"no gauntlet result for strategy {strategy_id!r}")

    kind = classify_failure(gr)
    play = _VARIATION_PLAYBOOK[kind]

    return {
        "mode": "variation",
        "source_factor_id": strategy_id,
        "failure_kind": kind,
        "failed_test": play["failed_test"],
        "classification": _get(gr, "classification"),
        "value": _failed_value(gr, kind),
        "margin": _get(gr, "nearest_margin"),
        "instructions": play["instructions"],
        "approaches": list(play["approaches"]),
        "remaining_variations": remaining,
    }


def _failed_value(gr, kind: str):
    """The actual measured value of the failed test (for the root-cause line)."""
    return {
        "cost": _get(gr, "cost_sens_sharpe"),
        "regime": _get(gr, "regime_score"),
        "stationarity": _get(gr, "stationarity_p"),
        "profit_factor": _get(gr, "profit_factor"),
    }.get(kind)


def enqueue_variation(conn: sqlite3.Connection, strategy_id: str) -> str:
    """Push one variation of ``strategy_id`` onto the variation queue.

    Increments the parent's ``variation_count`` and writes a child near-miss
    queue row linked back via ``source_factor_id`` — the row
    ``research.mode_select.variation_queue_depth`` counts. Refuses with
    ``BudgetExhausted`` on the 6th call (budget already at VARIATION_BUDGET).

    Returns the child entry_id.
    """
    if remaining_variations(conn, strategy_id) <= 0:
        raise BudgetExhausted(
            f"source factor {strategy_id!r} is fully explored "
            f"({VARIATION_BUDGET}/{VARIATION_BUDGET} variations used) — "
            "no more variations"
        )

    used_row = conn.execute(
        "SELECT COALESCE(variation_count, 0) FROM experience_store WHERE entry_id = ?",
        (strategy_id,),
    ).fetchone()
    used = used_row[0] if used_row is not None else 0
    n = used + 1
    child_id = f"{strategy_id}::v{n}"

    conn.execute(
        "UPDATE experience_store SET variation_count = ? WHERE entry_id = ?",
        (n, strategy_id),
    )
    conn.execute(
        "INSERT INTO experience_store "
        "(entry_id, entry_type, source_factor_id, variation_count, created_at) "
        "VALUES (?, 'near_miss', ?, 0, ?)",
        (child_id, strategy_id, _now()),
    )
    conn.commit()
    return child_id


# ---------------------------------------------------------------------------
# Parameter-only changes -> Optuna (NOT an LLM task)
# ---------------------------------------------------------------------------

def is_parameter_only(change_type: str) -> bool:
    """True iff a change is parameter-only (a number tweak), not structural.

    Parameter-only changes are NOT LLM variation tasks — they go to Optuna.
    """
    return change_type == "threshold" or change_type == "parameter"


def route_parameter_change(strategy_id: str) -> dict:
    """Flag a parameter-only change for Optuna instead of an LLM session (§3).

    Out of scope here: we only route/flag. ``llm_task`` is False so the
    scheduler never spends LLM tokens on a number sweep.
    """
    return {
        "target": "optuna",
        "llm_task": False,
        "source_factor_id": strategy_id,
        "note": "parameter-only change — route to Flint Optuna optimizer, not an LLM task",
    }


# ---------------------------------------------------------------------------
# Mode-C: combination from uncorrelated factors
# ---------------------------------------------------------------------------

def build_combination_task(conn: sqlite3.Connection) -> dict | None:
    """Build a Mode-C combination task from the least-correlated factor pair.

    Picks the active factor pair with the lowest pairwise correlation that is
    strictly below ``CORR_MAX`` (0.3, §3 Mode C). Returns ``None`` when no such
    pair exists (nothing to combine). Correlations come from
    ``factor_correlations``; only ``status='active'`` factors are eligible.
    """
    rows = conn.execute(
        """
        SELECT fc.factor_a, fc.factor_b, fc.correlation
        FROM factor_correlations fc
        JOIN factor_registry ra ON ra.factor_id = fc.factor_a AND ra.status = 'active'
        JOIN factor_registry rb ON rb.factor_id = fc.factor_b AND rb.status = 'active'
        WHERE ABS(fc.correlation) < ?
        ORDER BY ABS(fc.correlation) ASC
        """,
        (CORR_MAX,),
    ).fetchall()
    if not rows:
        return None

    best = rows[0]
    a, b, corr = best["factor_a"], best["factor_b"], float(best["correlation"])
    return {
        "mode": "combination",
        "factor_ids": [a, b],
        "correlation": corr,
        "instructions": (
            "Build a strategy that uses BOTH signals. Approaches: signal "
            "averaging, conditional (factor1 for entry, factor2 for exit), or "
            "regime-switching (factor1 in trending, factor2 in ranging)."
        ),
        "factor_summaries": [
            _factor_summary(conn, a),
            _factor_summary(conn, b),
        ],
    }


def _factor_summary(conn: sqlite3.Connection, factor_id: str) -> dict:
    row = conn.execute(
        "SELECT factor_id, name, category, sharpe_oos, ic_oos "
        "FROM factor_registry WHERE factor_id = ?",
        (factor_id,),
    ).fetchone()
    if row is None:
        return {"factor_id": factor_id}
    return {
        "factor_id": row["factor_id"],
        "name": row["name"],
        "category": row["category"],
        "sharpe_oos": row["sharpe_oos"],
        "ic_oos": row["ic_oos"],
    }
