"""
Galea-instrumented ledger wrappers.

Wraps key ledger WRITE operations so they emit Galea tool_called events,
giving the investigation layer visibility into every state-changing
mutation in the pipeline.

Usage:
    from orchestrator.galea_ledger import (
        submit_signal,
        update_signal_status,
        advance_strategy_stage,
        start_session,
        end_session,
        record_paper_fill,
    )

Soft-fail: if Galea is unreachable, every function falls through to the
underlying ledger operation without modification. Ledger writes are never
blocked by observability failures.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_trace_context() -> dict[str, str | None]:
    """Pull the current tick/session trace IDs from galea_bridge.

    Returns a dict with traceId, runId, parentId — all nullable.
    Lazy import to avoid circular deps at module load time.
    """
    try:
        from orchestrator import galea_bridge as _gb
        # galea_bridge stores the current TickTrace on the module; we read it
        # via the _safe_emit helper. If no tick is active, return empty context.
        client = _gb._get_client()
        if client is None:
            return {"traceId": None, "runId": None, "parentId": None}
        # Best-effort: there's no formal "current trace" global, so we
        # return an empty context. Callers can pass explicit trace IDs.
        return {"traceId": None, "runId": None, "parentId": None}
    except Exception:
        return {"traceId": None, "runId": None, "parentId": None}


def _emit_tool_event(
    tool_id: str,
    agent_id: str,
    metadata: dict[str, Any],
    *,
    trace_id: str | None = None,
    run_id: str | None = None,
    parent_id: str | None = None,
) -> None:
    """Emit a Galea tool_called event. Soft-fail: never raises."""
    try:
        from orchestrator import galea_bridge as _gb
        _gb._safe_emit({
            "traceId": trace_id or "ledger_ops",
            "runId": run_id or "ledger_ops",
            "parentId": parent_id,
            "type": "tool_called",
            "toolId": tool_id,
            "agentId": agent_id,
            "framework": "kubera",
            "metadata": metadata,
        })
    except Exception:
        pass


# ---------------------------------------------------------------------------
# submit_signal wrapper
# ---------------------------------------------------------------------------

def submit_signal(
    signal: dict,
    strategy_py_content: str | None = None,
    prelim_backtest_result: dict | None = None,
    *,
    trace_id: str | None = None,
    run_id: str | None = None,
    parent_id: str | None = None,
) -> tuple[bool, str, list]:
    """Drop-in wrapper around orchestrator.submit_signal that emits a
    Galea tool_called event with signal metadata on submission."""
    from orchestrator import submit_signal as _real_submit

    accepted, signal_id, failures = _real_submit(
        signal,
        strategy_py_content=strategy_py_content,
        prelim_backtest_result=prelim_backtest_result,
    )

    _emit_tool_event(
        tool_id="ledger.submit_signal",
        agent_id=f"researcher/{signal.get('researcher_id', 'unknown')}",
        metadata={
            "signal_id": signal_id,
            "researcher_id": signal.get("researcher_id"),
            "asset_class": signal.get("asset_class"),
            "accepted": accepted,
            "failure_count": len(failures),
            "has_direct_code": strategy_py_content is not None,
            "has_prelim_backtest": prelim_backtest_result is not None,
            "timestamp": _now_iso(),
        },
        trace_id=trace_id,
        run_id=run_id,
        parent_id=parent_id,
    )

    return accepted, signal_id, failures


# ---------------------------------------------------------------------------
# update_signal_status wrapper (approve / reject decisions)
# ---------------------------------------------------------------------------

def update_signal_status(
    signal_id: str,
    new_status: str,
    actor: str,
    reasoning: str = "",
    *,
    trace_id: str | None = None,
    run_id: str | None = None,
    parent_id: str | None = None,
) -> None:
    """Wrap the signal status transition so Galea sees approve/reject
    decisions.

    This calls orchestrator._transition_signal for approve-style
    transitions and orchestrator.reject_signal for rejections.
    Callers should use this instead of calling those directly when
    Galea instrumentation is desired.
    """
    from orchestrator.ledger import ledger

    # Read current status before the mutation
    with ledger() as conn:
        row = conn.execute(
            "SELECT status FROM signals WHERE signal_id = ?", (signal_id,)
        ).fetchone()
        old_status = row["status"] if row else "unknown"

    # Perform the actual transition
    from orchestrator import _transition_signal
    _transition_signal(signal_id, old_status, new_status, actor, reasoning)

    _emit_tool_event(
        tool_id="ledger.update_signal_status",
        agent_id=f"qsd/{actor}" if actor != "orchestrator" else "orchestrator",
        metadata={
            "signal_id": signal_id,
            "from_status": old_status,
            "to_status": new_status,
            "decision": "approve" if new_status == "approved" else (
                "reject" if new_status == "rejected" else new_status
            ),
            "actor": actor,
            "reasoning": reasoning[:400],
            "timestamp": _now_iso(),
        },
        trace_id=trace_id,
        run_id=run_id,
        parent_id=parent_id,
    )


# ---------------------------------------------------------------------------
# advance_strategy_stage wrapper (promotions)
# ---------------------------------------------------------------------------

def advance_strategy_stage(
    strategy_id: str,
    from_stage: str,
    to_stage: str,
    actor: str = "auto_promoter",
    rule_id: str | None = None,
    *,
    trace_id: str | None = None,
    run_id: str | None = None,
    parent_id: str | None = None,
) -> None:
    """Wrap a strategy stage promotion so Galea sees the transition.

    Performs the UPDATE + transition INSERT directly against the ledger
    (mirroring auto_promote's SQL) then emits a Galea tool_called event
    with the from/to stage info.
    """
    from orchestrator import _now
    from orchestrator.ledger import ledger

    with ledger() as conn:
        conn.execute(
            "UPDATE strategies SET stage = ?, stage_entered_at = ? WHERE strategy_id = ?",
            (to_stage, _now(), strategy_id),
        )
        conn.execute(
            """INSERT INTO transitions
               (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning)
               VALUES ('strategy', ?, ?, ?, ?, ?, ?)""",
            (strategy_id, from_stage, to_stage, actor, _now(),
             f"Promoted via {rule_id}" if rule_id else f"Promoted by {actor}"),
        )

    _emit_tool_event(
        tool_id="ledger.advance_strategy_stage",
        agent_id=f"scheduler/{actor}",
        metadata={
            "strategy_id": strategy_id,
            "from_stage": from_stage,
            "to_stage": to_stage,
            "rule_id": rule_id,
            "actor": actor,
            "transition": f"{from_stage} -> {to_stage}",
            "timestamp": _now_iso(),
        },
        trace_id=trace_id,
        run_id=run_id,
        parent_id=parent_id,
    )


# ---------------------------------------------------------------------------
# start_session / end_session wrappers
# ---------------------------------------------------------------------------

def start_session(
    role: str,
    prompt: str,
    agent_id: str | None = None,
    *,
    trace_id: str | None = None,
    run_id: str | None = None,
    parent_id: str | None = None,
) -> int:
    """Drop-in wrapper around scheduler.start_session that emits a
    Galea tool_called event."""
    from orchestrator.scheduler import start_session as _real_start

    session_id = _real_start(role, prompt, agent_id=agent_id)

    _emit_tool_event(
        tool_id="ledger.start_session",
        agent_id=f"{role}/{agent_id}" if agent_id else role,
        metadata={
            "session_id": session_id,
            "role": role,
            "agent_id": agent_id,
            "prompt_preview": prompt[:300],
            "timestamp": _now_iso(),
        },
        trace_id=trace_id,
        run_id=run_id,
        parent_id=parent_id,
    )

    return session_id


def end_session(
    session_id: int,
    exit_code: int,
    tokens_used: int = 0,
    artifacts: list | None = None,
    notes: str = "",
    *,
    trace_id: str | None = None,
    run_id: str | None = None,
    parent_id: str | None = None,
) -> None:
    """Drop-in wrapper around scheduler.end_session that emits a
    Galea tool_called event."""
    from orchestrator.scheduler import end_session as _real_end

    _real_end(session_id, exit_code, tokens_used=tokens_used,
              artifacts=artifacts, notes=notes)

    _emit_tool_event(
        tool_id="ledger.end_session",
        agent_id="scheduler",
        metadata={
            "session_id": session_id,
            "exit_code": exit_code,
            "tokens_used": tokens_used,
            "artifacts": artifacts or [],
            "notes": notes[:400],
            "outcome": "success" if exit_code == 0 else "failure",
            "timestamp": _now_iso(),
        },
        trace_id=trace_id,
        run_id=run_id,
        parent_id=parent_id,
    )


# ---------------------------------------------------------------------------
# record_paper_fill wrapper
# ---------------------------------------------------------------------------

def record_paper_fill(
    strategy_id: str,
    instrument: str,
    side: str,
    size: float,
    fill_price: float,
    filled_at: str,
    pnl_contribution_usd: float,
    is_mock: bool = True,
    *,
    trace_id: str | None = None,
    run_id: str | None = None,
    parent_id: str | None = None,
) -> None:
    """Insert a paper_fills row and emit a Galea tool_called event.

    Unlike the other wrappers, this one writes the row itself (the
    scheduler currently inlines INSERT INTO paper_fills rather than
    calling a function). Callers can use this as the single write point
    for paper fills when Galea instrumentation is desired.
    """
    from orchestrator.ledger import ledger

    with ledger() as conn:
        conn.execute(
            """INSERT INTO paper_fills
               (strategy_id, instrument, side, size, fill_price, filled_at,
                pnl_contribution_usd, is_mock)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (strategy_id, instrument, side, size, fill_price, filled_at,
             pnl_contribution_usd, int(is_mock)),
        )

    _emit_tool_event(
        tool_id="ledger.record_paper_fill",
        agent_id="scheduler",
        metadata={
            "strategy_id": strategy_id,
            "instrument": instrument,
            "side": side,
            "size": round(size, 4),
            "fill_price": round(fill_price, 4),
            "filled_at": filled_at,
            "pnl_contribution_usd": round(pnl_contribution_usd, 2),
            "is_mock": is_mock,
            "timestamp": _now_iso(),
        },
        trace_id=trace_id,
        run_id=run_id,
        parent_id=parent_id,
    )
