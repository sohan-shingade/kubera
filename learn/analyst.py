"""Analyst (learn mode): extract structured lessons from an outcome (§6, E10).

This module runs the ONE LLM call in the Learn loop, then stores what comes back
through ``learn.lessons``. The call goes through ``orchestrator.agent_runtime.
run_agent_session`` (hermetic Agent SDK; ``setting_sources=[]``, ``tools=[]``) —
NEVER the raw anthropic SDK. In tests the boundary is mocked, so no real claude
call ever runs.

Flow (extract -> store -> retrieve closes the loop; contrastive ExpeL +
consolidation + yield review are Phase 4 and deliberately NOT built here):

  1. record the outcome in ``strategy_outcomes``
  2. assemble the analyst user message from the outcome
  3. call run_agent_session with ``prompts/analyst_<ver>.md`` as system prompt
     and ``schemas`` enforcing the {lessons, forbidden_directions} shape
  4. persist each candidate lesson via ``lessons.insert_lesson`` (half-life
     derived from type) and each forbidden direction via
     ``lessons.populate_forbidden_directions``
  5. mark the outcome ``lessons_extracted``

Returns the structured candidate dict the LLM produced.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Optional

from orchestrator.agent_runtime import MODELS, run_agent_session

from learn import lessons as _lessons

ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DIR = ROOT / "prompts"

# Default active analyst prompt version when launch_config has no row. The
# active version is operator-tunable via launch_config('analyst_prompt_version').
_DEFAULT_PROMPT_VERSION = "v1"
_PROMPT_VERSION_KEY = "analyst_prompt_version"

# Map our outcome_type -> the strategy_outcomes.outcome_stage enum (§6 schema).
_STAGE_BY_TYPE = {
    "gauntlet_rejection": "gauntlet_rejected",
    "code_review_failure": "code_review_rejected",
    "paper_failure": "paper_failed",
}

# Per-extraction budget cap (USD). Analyst runs on sonnet (MODELS["analyst"]).
_MAX_BUDGET_USD = 0.50

# Structured-output schema: the analyst returns lessons + forbidden_directions.
LESSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "lessons": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "lesson_type": {"type": "string"},
                    "title": {"type": "string"},
                    "observation": {"type": "string"},
                    "hypothesis": {"type": "string"},
                    "prescription": {"type": "string"},
                    "conditions": {"type": "string"},
                    "failure_margin": {"type": "string"},
                    "causal_check": {"type": "string"},
                    "importance": {"type": "number"},
                },
                "required": ["lesson_type", "observation", "prescription"],
            },
        },
        "forbidden_directions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "theme": {"type": "string"},
                    "market": {"type": "string"},
                    "keywords": {"type": "array", "items": {"type": "string"}},
                    "reason": {"type": "string"},
                },
            },
        },
    },
    "required": ["lessons", "forbidden_directions"],
}


def _resolve_prompt_version(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        "SELECT value FROM launch_config WHERE config_key = ?",
        (_PROMPT_VERSION_KEY,),
    ).fetchone()
    if row is None or row[0] is None:
        return _DEFAULT_PROMPT_VERSION
    return str(row[0])


def _load_system_prompt(conn: sqlite3.Connection) -> str:
    version = _resolve_prompt_version(conn)
    path = PROMPTS_DIR / f"analyst_{version}.md"
    return path.read_text(encoding="utf-8")


def _build_user_message(outcome: dict) -> str:
    """Render the per-outcome user message (deterministic; no LLM)."""
    lines = [
        "# Outcome to analyze",
        f"strategy_id: {outcome.get('strategy_id', 'unknown')}",
        f"outcome_type: {outcome.get('outcome_type', 'unknown')}",
        f"classification: {outcome.get('classification', 'n/a')}",
        f"strategy_family: {outcome.get('strategy_family', 'n/a')}",
        "",
        "## Hypothesis",
        str(outcome.get("hypothesis", "")),
        "",
        "## Failure detail",
        str(outcome.get("failure_detail", "")),
        "",
        "## Strategy code",
        "```python",
        str(outcome.get("code", "")),
        "```",
    ]
    similar = outcome.get("similar")
    if similar:
        lines += ["", "## Similar prior strategies (contrastive)", json.dumps(similar)]
    return "\n".join(lines)


def _store_candidates(
    conn: sqlite3.Connection, outcome: dict, candidates: dict
) -> None:
    source_type = outcome.get("outcome_type", "gauntlet_rejection")
    sid = outcome.get("strategy_id", "unknown")
    for les in candidates.get("lessons") or []:
        ltype = les.get("lesson_type")
        if ltype not in _lessons.HALF_LIVES:
            # An undefined type has no half-life; skip rather than guess (§6).
            continue
        _lessons.insert_lesson(
            conn,
            lesson_type=ltype,
            title=les.get("title", ""),
            observation=les.get("observation", ""),
            hypothesis=les.get("hypothesis", ""),
            prescription=les.get("prescription", ""),
            conditions=les.get("conditions", "{}"),
            source_type=source_type,
            source_ids=[sid],
            importance=float(les.get("importance", _lessons.DEFAULT_IMPORTANCE)),
        )
    for fd in candidates.get("forbidden_directions") or []:
        _lessons.populate_forbidden_directions(
            conn,
            {
                "classification": "garbage",
                "strategy_id": sid,
                "theme": fd.get("theme"),
                "market": fd.get("market"),
                "keywords": fd.get("keywords") or [],
                "reason": fd.get("reason"),
            },
        )


def extract_lessons(
    conn: sqlite3.Connection,
    outcome: dict,
    *,
    model: Optional[str] = None,
) -> dict:
    """Extract + store structured lessons from one outcome (the §6 loop).

    Records the outcome, runs the analyst LLM session (mocked at the SDK
    boundary in tests), stores the returned lessons + forbidden directions, and
    marks the outcome extracted. Returns the structured candidate dict.
    """
    stage = _STAGE_BY_TYPE.get(
        outcome.get("outcome_type", ""), outcome.get("outcome_type", "unknown")
    )
    outcome_id = _lessons.record_outcome(
        conn,
        strategy_id=outcome.get("strategy_id", "unknown"),
        outcome_stage=stage,
        hypothesis=outcome.get("hypothesis"),
        strategy_family=outcome.get("strategy_family"),
        metrics=outcome.get("metrics"),
        failure_reasons=outcome.get("failure_reasons"),
        market_regime=outcome.get("market_regime"),
    )

    system_prompt = _load_system_prompt(conn)
    user_message = _build_user_message(outcome)

    result = run_agent_session(
        role="analyst",
        prompt=user_message,
        model=model or MODELS["analyst"],
        system_prompt=system_prompt,
        output_schema=LESSON_SCHEMA,
        max_budget_usd=_MAX_BUDGET_USD,
    )

    candidates: dict = {"lessons": [], "forbidden_directions": []}
    if not getattr(result, "is_error", False):
        out = getattr(result, "structured_output", None)
        if isinstance(out, dict):
            candidates = {
                "lessons": out.get("lessons") or [],
                "forbidden_directions": out.get("forbidden_directions") or [],
            }

    _store_candidates(conn, outcome, candidates)
    _lessons.mark_outcome_extracted(conn, outcome_id)
    return candidates
