"""research.submit — submit_strategy pre-flight loop (KUBERA_V2_DESIGN.md §3b
Fix 1 / audit M13).

Pre-flight runs SYNCHRONOUSLY inside the submit_strategy tool turn. A failure
returns a structured result so the researcher fixes and resubmits within the
same agent session. Bound: MAX_RESUBMITS additional attempts after the first;
once the budget is exhausted the session ends and the failure is logged.

  attempt 1  -> failure returned, researcher fixes
  attempt 2  -> failure returned, researcher fixes        (resubmit 1)
  attempt 3  -> failure returned + session_ended=True      (resubmit 2 = last)

`preflight_failures` is counted per session and written to system_metrics on
finalize. This module performs NO LLM call — pre-flight is purely deterministic
(research.preflight). The hermetic agent invariant lives in the orchestrator
agent_runtime; the tool surface here never reaches the network.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from research import preflight as _preflight

# Max RESUBMITS after the first attempt (§3b Fix 1: "max 2 resubmits/session").
# So up to 3 failed pre-flights total, then the session ends.
MAX_RESUBMITS = 2


@dataclass
class SubmitSession:
    """Per-session pre-flight state. Lives for the duration of one agent
    session (one SDK call); the resubmit loop happens across its tool turns."""

    session_id: int | None = None
    preflight_failures: int = 0
    ended: bool = False
    last_check: str | None = None


def submit_strategy(
    conn: sqlite3.Connection,
    strategy_code: str,
    declared_meta: dict,
    session: SubmitSession,
) -> dict:
    """Run pre-flight synchronously. On failure return the structured result
    and bump the session's failure count; on the (MAX_RESUBMITS+1)-th failure
    mark the session ended. On a pass, return the pre-flight pass result."""
    # If the session is already exhausted, refuse further submissions but keep
    # the structured shape so the tool surface stays uniform.
    if session.ended:
        return {
            "preflight": "failed",
            "check": session.last_check or "session_ended",
            "detail": "resubmit budget exhausted; session ended",
            "session_ended": True,
        }

    result = _preflight.run_preflight(conn, strategy_code, declared_meta)

    if result.get("preflight") == "passed":
        return result

    # Failure path.
    session.preflight_failures += 1
    session.last_check = result.get("check")
    # First attempt + MAX_RESUBMITS allowed; the attempt that reaches the cap
    # ends the session.
    if session.preflight_failures >= MAX_RESUBMITS + 1:
        session.ended = True
        result = {**result, "session_ended": True}
    return result


def finalize_session(conn: sqlite3.Connection, session: SubmitSession) -> None:
    """Record the session's preflight_failures count into system_metrics. Called
    once when the session closes (whether it passed, exhausted, or just ended)."""
    from orchestrator import _now

    conn.execute(
        "INSERT INTO system_metrics (metric, value, recorded_at, context) "
        "VALUES (?, ?, ?, ?)",
        (
            "preflight_failures",
            float(session.preflight_failures),
            _now(),
            f"session_id={session.session_id}",
        ),
    )
    conn.commit()
