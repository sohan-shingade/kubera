"""Lesson store, temporal decay, and K=5 x 3-layer retrieval (§6, E10).

This is the deterministic half of the Learn module: insert/score/retrieve
lessons plus the forbidden-direction and outcome bookkeeping. The LLM-driven
extraction lives in ``learn.analyst``; everything here is plain SQL + arithmetic.

Key invariants (KUBERA_V2_DESIGN.md §6 "Lesson Types and Decay" / "Quality
Scoring" / "Retrieval"):

* ``half_life_days`` is derived FROM ``lesson_type`` via ``HALF_LIVES`` — there
  is **no default 90**; an unknown type is rejected (the schema column is
  ``NOT NULL`` and undefined types matched no decay row).
* ``importance`` starts at 2.0 (live-outcome lessons pass ``importance=5.0``).
* ``temporal_score = exp(-ln2 * days_since(last_validated) / half_life_days)``.
* Retrieval groups the seven types into three conceptual layers, filters/ranks
  by ``importance DESC, temporal_score DESC`` in **plain SQL**, caps at K=5 per
  layer, and is keyed by the layer names ``research.context`` iterates over.
"""
from __future__ import annotations

import json
import math
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

# §6 decay table. The half-life is a function of the lesson type — NOT a
# configurable default. Unknown types are rejected at insert.
HALF_LIVES: dict[str, int] = {
    "structural_pattern": 180,
    "forbidden_region": 120,
    "implementation_hazard": 365,
    "regime_condition": 30,
    "execution_reality": 60,
    "meta_insight": 365,
    "alpha_lifecycle": 180,
}

# §6 "Retrieval: K=5 Per Layer". Three conceptual layers, each backed by a set
# of lesson types; keyed by a representative type name so research.context can
# iterate ("structural_pattern", "implementation_hazard", "regime_condition").
LAYERS: dict[str, tuple[str, ...]] = {
    # Layer 1 — what to build / avoid (direct factor-design guidance).
    "structural_pattern": ("structural_pattern", "forbidden_region"),
    # Layer 2 — strategic guidance (high-level direction).
    "implementation_hazard": ("meta_insight", "alpha_lifecycle"),
    # Layer 3 — when / where it applies (conditional context).
    "regime_condition": (
        "regime_condition",
        "execution_reality",
        "implementation_hazard",
    ),
}

K = 5  # FinMem risk-optimal: 5 lessons per layer.

DEFAULT_IMPORTANCE = 2.0


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Decay
# ---------------------------------------------------------------------------

def _parse_iso(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def temporal_score(
    half_life_days: int,
    last_validated: str,
    now: Optional[datetime] = None,
) -> float:
    """``exp(-ln2 * days_since(last_validated) / half_life_days)``.

    Fresh -> 1.0; one half-life -> 0.5. ``now`` is injectable for tests.
    """
    if not half_life_days or half_life_days <= 0:
        raise ValueError(f"half_life_days must be positive, got {half_life_days!r}")
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    validated = _parse_iso(last_validated)
    days = (ref - validated).total_seconds() / 86400.0
    if days < 0:
        days = 0.0
    return math.exp(-math.log(2) * days / half_life_days)


# ---------------------------------------------------------------------------
# Insert / score
# ---------------------------------------------------------------------------

def insert_lesson(
    conn: sqlite3.Connection,
    *,
    lesson_type: str,
    title: str,
    observation: str,
    hypothesis: str,
    prescription: str,
    conditions: str,
    source_type: str,
    source_ids: Iterable[str],
    importance: float = DEFAULT_IMPORTANCE,
    confidence: float = 0.5,
    failure_margin: Optional[float] = None,
    causal_verified: bool = False,
    created_at: Optional[str] = None,
    last_validated: Optional[str] = None,
) -> str:
    """Insert a lesson; ``half_life_days`` is derived FROM ``lesson_type``.

    Rejects an unknown ``lesson_type`` (no default 90-day fallback).
    Returns the generated ``lesson_id``.
    """
    if lesson_type not in HALF_LIVES:
        raise ValueError(
            f"unknown lesson_type {lesson_type!r}; must be one of "
            f"{sorted(HALF_LIVES)} (no default half-life exists)"
        )
    half_life_days = HALF_LIVES[lesson_type]
    lesson_id = f"LP-{uuid.uuid4().hex[:12]}"
    ts = created_at or _now_iso()
    validated = last_validated or ts
    conn.execute(
        """
        INSERT INTO lessons (
            lesson_id, created_at, lesson_type, title, observation, hypothesis,
            prescription, conditions, source_type, source_ids, evidence_count,
            importance, confidence, half_life_days, failure_margin,
            causal_verified, last_validated, superseded_by
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
        """,
        (
            lesson_id,
            ts,
            lesson_type,
            title,
            observation,
            hypothesis,
            prescription,
            conditions,
            source_type,
            json.dumps(list(source_ids)),
            1,
            float(importance),
            float(confidence),
            half_life_days,
            failure_margin,
            1 if causal_verified else 0,
            validated,
        ),
    )
    conn.commit()
    return lesson_id


def adjust_importance(
    conn: sqlite3.Connection, lesson_id: str, delta: float
) -> None:
    """Up/down-vote a lesson's importance (§6 Quality Scoring).

    Confirmation ``+1``, contradiction ``-1``; also bumps ``evidence_count`` and
    refreshes ``last_validated`` so a re-confirmed lesson decays from now.
    """
    conn.execute(
        """
        UPDATE lessons
        SET importance = importance + ?,
            evidence_count = evidence_count + 1,
            last_validated = ?
        WHERE lesson_id = ?
        """,
        (float(delta), _now_iso(), lesson_id),
    )
    conn.commit()


def purge_dead_lessons(conn: sqlite3.Connection) -> int:
    """Delete lessons at ``importance <= 0`` (§6 purge). Returns count removed."""
    cur = conn.execute("DELETE FROM lessons WHERE importance <= 0")
    conn.commit()
    return cur.rowcount


# ---------------------------------------------------------------------------
# Retrieval — K=5 x 3 layers, plain SQL
# ---------------------------------------------------------------------------

def _row_to_dict(row: sqlite3.Row, score: float) -> dict[str, Any]:
    d = dict(row)
    d["temporal_score"] = score
    return d


def get_lessons_for_prompt(
    conn: sqlite3.Connection, now: Optional[datetime] = None
) -> dict[str, list[dict]]:
    """K=5 x 3-layer retrieval, ranked ``importance DESC, temporal_score DESC``.

    Per layer: filter rows whose ``lesson_type`` is in the layer's type set,
    rank by importance then decay, cap at K=5. ``temporal_score`` is computed
    in Python from ``half_life_days`` + ``last_validated`` so the closed form is
    the single source of truth (and ``now`` is injectable for tests).

    Returns ``{layer_name: [lesson_dict, ...]}`` with the keys
    research.context iterates over. Each dict carries at least lesson_id,
    confidence, evidence_count, observation, prescription (+ temporal_score).
    """
    out: dict[str, list[dict]] = {}
    for layer, types in LAYERS.items():
        placeholders = ",".join("?" for _ in types)
        rows = conn.execute(
            f"""
            SELECT * FROM lessons
            WHERE lesson_type IN ({placeholders})
              AND importance > 0
            ORDER BY importance DESC, last_validated DESC
            """,
            tuple(types),
        ).fetchall()
        scored = [
            (_row_to_dict(r, temporal_score(r["half_life_days"], r["last_validated"], now)))
            for r in rows
        ]
        # Final rank: importance DESC, then temporal_score DESC. SQL already
        # sorts by importance; re-sort here to break ties on the computed decay.
        scored.sort(
            key=lambda d: (d["importance"], d["temporal_score"]), reverse=True
        )
        out[layer] = scored[:K]
    return out


# ---------------------------------------------------------------------------
# Forbidden directions (from garbage outcomes)
# ---------------------------------------------------------------------------

def _direction_description(outcome: dict) -> str:
    theme = outcome.get("theme") or outcome.get("strategy_family") or "unknown"
    market = outcome.get("market") or "any-market"
    keywords = outcome.get("keywords") or []
    kw = ", ".join(keywords) if keywords else ""
    base = f"{theme} on {market}"
    return f"{base} [{kw}]" if kw else base


def populate_forbidden_directions(conn: sqlite3.Connection, outcome: dict) -> Optional[str]:
    """Seed/upvote a forbidden direction from a GARBAGE gauntlet outcome (§3b Fix 7).

    Non-garbage outcomes are ignored. A repeat of the same direction (matched by
    its description) increments ``failure_count`` rather than duplicating.
    Returns the ``direction_id`` (existing or new), or ``None`` if skipped.
    """
    if outcome.get("classification") != "garbage":
        return None
    description = _direction_description(outcome)
    reason = outcome.get("reason") or "produced garbage (mandatory < 3/5)"
    now = _now_iso()
    existing = conn.execute(
        "SELECT direction_id, failure_count FROM forbidden_directions WHERE description = ?",
        (description,),
    ).fetchone()
    if existing is not None:
        conn.execute(
            """
            UPDATE forbidden_directions
            SET failure_count = failure_count + 1,
                last_attempt = ?,
                reason = ?,
                status = 'active'
            WHERE direction_id = ?
            """,
            (now, reason, existing["direction_id"]),
        )
        conn.commit()
        return existing["direction_id"]
    direction_id = f"FD-{uuid.uuid4().hex[:12]}"
    conn.execute(
        """
        INSERT INTO forbidden_directions (
            direction_id, description, reason, failure_count, last_attempt, status
        ) VALUES (?, ?, ?, 1, ?, 'active')
        """,
        (direction_id, description, reason, now),
    )
    conn.commit()
    return direction_id


# ---------------------------------------------------------------------------
# Outcome record
# ---------------------------------------------------------------------------

def record_outcome(
    conn: sqlite3.Connection,
    *,
    strategy_id: str,
    outcome_stage: str,
    hypothesis: Optional[str] = None,
    strategy_family: Optional[str] = None,
    metrics: Optional[dict] = None,
    failure_reasons: Optional[list] = None,
    market_regime: Optional[dict] = None,
    created_at: Optional[str] = None,
) -> str:
    """Insert a ``strategy_outcomes`` row. Returns the ``outcome_id``."""
    outcome_id = f"OUT-{uuid.uuid4().hex[:12]}"
    conn.execute(
        """
        INSERT INTO strategy_outcomes (
            outcome_id, strategy_id, outcome_stage, hypothesis, strategy_family,
            metrics, failure_reasons, market_regime, lessons_extracted, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
        """,
        (
            outcome_id,
            strategy_id,
            outcome_stage,
            hypothesis,
            strategy_family,
            json.dumps(metrics) if metrics is not None else None,
            json.dumps(failure_reasons) if failure_reasons is not None else None,
            json.dumps(market_regime) if market_regime is not None else None,
            created_at or _now_iso(),
        ),
    )
    conn.commit()
    return outcome_id


def mark_outcome_extracted(conn: sqlite3.Connection, outcome_id: str) -> None:
    conn.execute(
        "UPDATE strategy_outcomes SET lessons_extracted = 1 WHERE outcome_id = ?",
        (outcome_id,),
    )
    conn.commit()
