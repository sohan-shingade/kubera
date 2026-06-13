"""Research scheduler — mode selection (KUBERA_V2_DESIGN.md §3, exit box E3).

Weighted round-robin over `research_allocation` (audit note OE-2: replaced MAB /
Thompson sampling — at 5-10 submissions/week Thompson is essentially random for
months, while weighted round-robin works from day one). Deterministic given a
seeded rng.

Mode weights live in the `research_allocation` table (seed: new_hypothesis 0.5 /
variation 0.35 / combination 0.15). A 0.1 floor per mode guarantees no mode
starves. `variation` mode is only eligible when its queue is non-empty.

**Variation queue definition (§3 Variation Mode / Mutation Budget).** The
simplest table that already carries both signals the §3 budget rule needs is
`experience_store`: a near-miss is an `entry_type='near_miss'` row, and the
mutation budget (max 5 variations per source factor → "fully explored") is the
`variation_count` column. So the queue is:

    experience_store rows WHERE entry_type='near_miss' AND variation_count < 5

**Weight recompute (§3 weight update rule, resolves audit M17).** Weights are
recomputed by the OPERATOR monthly, never automatically. `recompute_weights` is
operator-callable, applies `weight_m ∝ max(0.1, yield_30d_m)` renormalized, and
emits an `allocation_updated` event. It is NEVER called on a dispatch path —
`select_mode` only reads weights.
"""
from __future__ import annotations

import json
import random
import sqlite3
from datetime import datetime, timezone


# Per the §3 mutation budget: max 5 variations per source factor.
VARIATION_BUDGET = 5
# 0.1 floor per mode so none starves (§3 weight update rule).
WEIGHT_FLOOR = 0.1


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def variation_queue_depth(conn: sqlite3.Connection) -> int:
    """Number of eligible near-miss entries available for variation.

    A near-miss is eligible while it is still under the mutation budget
    (variation_count < VARIATION_BUDGET).
    """
    return conn.execute(
        "SELECT COUNT(*) FROM experience_store "
        "WHERE entry_type = 'near_miss' AND COALESCE(variation_count, 0) < ?",
        (VARIATION_BUDGET,),
    ).fetchone()[0]


def _eligible_weights(conn: sqlite3.Connection) -> dict[str, float]:
    """Weights for currently-eligible modes, floor-applied and renormalized.

    `variation` is dropped when its queue is empty. The 0.1 floor is applied to
    every surviving mode before renormalization so no eligible mode starves.
    """
    rows = conn.execute(
        "SELECT mode, weight FROM research_allocation"
    ).fetchall()
    variation_ok = variation_queue_depth(conn) > 0

    floored: dict[str, float] = {}
    for mode, weight in rows:
        if mode == "variation" and not variation_ok:
            continue
        floored[mode] = max(WEIGHT_FLOOR, float(weight or 0.0))

    total = sum(floored.values())
    if total <= 0:
        # Degenerate: nothing eligible (shouldn't happen — new_hypothesis is
        # always eligible). Fall back to a uniform split.
        n = len(floored) or 1
        return {m: 1.0 / n for m in floored}
    return {m: w / total for m, w in floored.items()}


def select_mode(conn: sqlite3.Connection, rng: random.Random) -> str:
    """Pick a research mode by weighted round-robin. Deterministic given `rng`.

    Reads `research_allocation` weights; applies the 0.1 floor; drops
    `variation` when its queue is empty; draws one mode. NEVER recomputes
    weights (operator-only — see `recompute_weights`).
    """
    weights = _eligible_weights(conn)
    # Stable ordering so a given rng state always maps to the same mode.
    modes = sorted(weights)
    r = rng.random()
    cumulative = 0.0
    for mode in modes:
        cumulative += weights[mode]
        if r < cumulative:
            return mode
    return modes[-1]  # float rounding guard


def recompute_weights(conn: sqlite3.Connection) -> dict[str, float]:
    """Operator-only monthly weight recompute (§3 rule, audit M17).

    `weight_m ∝ max(0.1, yield_30d_m)`, renormalized to sum to 1.0. Writes the
    new weights and emits one `allocation_updated` event. NEVER call this on a
    dispatch path — `select_mode` must stay read-only.
    """
    rows = conn.execute(
        "SELECT mode, yield_30d FROM research_allocation"
    ).fetchall()
    raw = {mode: max(WEIGHT_FLOOR, float(y or 0.0)) for mode, y in rows}
    total = sum(raw.values())
    weights = {mode: w / total for mode, w in raw.items()}

    now = _now()
    for mode, w in weights.items():
        conn.execute(
            "UPDATE research_allocation SET weight = ?, updated_at = ? WHERE mode = ?",
            (w, now, mode),
        )
    conn.execute(
        "INSERT INTO events_log (at, actor, type, target, payload) "
        "VALUES (?, ?, ?, ?, ?)",
        (now, "operator", "allocation_updated", "research_allocation",
         json.dumps({"weights": weights})),
    )
    conn.commit()
    return weights
