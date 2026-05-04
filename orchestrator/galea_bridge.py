"""
Galea observability bridge for Kubera scheduler.

Uses Galea's event model correctly:
- handoff_created with metadata.targetAgentId for graph edges
- run_completed / run_failed for trace status
- signal_received with metadata.service for trace name

Soft-fail everywhere: if Galea is down, scheduler continues unaffected.
"""
import json
import os
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import uuid4

_GALEA_ENDPOINT = os.environ.get("GALEA_ENDPOINT", "http://localhost:4600")
_GALEA_PROJECT = os.environ.get("GALEA_PROJECT", "kubera-quant")
_GALEA_ENABLED = os.environ.get("GALEA_ENABLED", "1") != "0"
_GALEA_WORKFLOW = "kubera-scheduler"

_galea = None


def _get_client():
    global _galea
    if not _GALEA_ENABLED:
        return None
    if _galea is not None:
        return _galea
    try:
        from galea_sdk import Galea
        _galea = Galea(
            endpoint=_GALEA_ENDPOINT,
            project_id=_GALEA_PROJECT,
            workflow_id=_GALEA_WORKFLOW,
            auto_flush=True,
        )
        return _galea
    except Exception:
        return None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_emit(event: dict[str, Any]) -> Optional[dict]:
    client = _get_client()
    if not client:
        return None
    try:
        return client.emit_event(event)
    except Exception:
        return None


class TickTrace:
    def __init__(self, trace_id: str, parent_event_id: str):
        self.trace_id = trace_id
        self.parent_event_id = parent_event_id


def tick_started(tick_number: int, mock: bool) -> Optional[TickTrace]:
    trace_id = f"tick_{uuid4().hex[:12]}"
    _safe_emit({
        "traceId": trace_id,
        "runId": trace_id,
        "type": "signal_received",
        "agentId": "scheduler",
        "framework": "kubera",
        "metadata": {
            "service": f"Tick #{tick_number}" + (" [mock]" if mock else ""),
            "title": f"Scheduler Tick #{tick_number}",
            "tick_number": tick_number,
            "mock": mock,
        },
    })
    evt = _safe_emit({
        "traceId": trace_id,
        "runId": trace_id,
        "type": "agent_started",
        "agentId": "scheduler",
        "framework": "kubera",
        "metadata": {
            "tick_number": tick_number,
            "mock": mock,
            "started_at": _now_iso(),
        },
    })
    if evt and evt.get("id"):
        return TickTrace(trace_id, evt["id"])
    return TickTrace(trace_id, trace_id)


def tick_completed(tick: Optional[TickTrace], summary: dict[str, Any]) -> None:
    if not tick:
        return
    action_types = [a.get("type", "") for a in summary.get("actions", [])]
    _safe_emit({
        "traceId": tick.trace_id,
        "runId": tick.trace_id,
        "parentId": tick.parent_event_id,
        "type": "run_completed",
        "agentId": "scheduler",
        "framework": "kubera",
        "metadata": {
            "actions": action_types,
            "action_count": len(summary.get("actions", [])),
            "completed_at": _now_iso(),
        },
    })


class SessionTrace:
    def __init__(self, trace_id: str, run_id: str, event_id: str):
        self.trace_id = trace_id
        self.run_id = run_id
        self.event_id = event_id


def session_started(
    tick: Optional[TickTrace],
    role: str,
    agent_id: str,
    session_id: int,
    prompt_preview: str = "",
) -> Optional[SessionTrace]:
    if not tick:
        return None
    run_id = f"session_{session_id}"
    agent_full = f"{role}/{agent_id}"
    _safe_emit({
        "traceId": tick.trace_id,
        "runId": run_id,
        "type": "handoff_created",
        "agentId": "scheduler",
        "framework": "kubera",
        "metadata": {
            "targetAgentId": agent_full,
            "session_id": session_id,
            "role": role,
        },
    })
    evt = _safe_emit({
        "traceId": tick.trace_id,
        "runId": run_id,
        "parentId": tick.parent_event_id,
        "type": "agent_started",
        "agentId": agent_full,
        "framework": "kubera",
        "metadata": {
            "session_id": session_id,
            "role": role,
            "agent_id": agent_id,
            "prompt_preview": prompt_preview[:300],
        },
    })
    event_id = evt["id"] if evt and evt.get("id") else run_id
    return SessionTrace(tick.trace_id, run_id, event_id)


def session_completed(
    session: Optional[SessionTrace],
    role: str,
    agent_id: str,
    exit_code: int,
    tokens_used: int = 0,
    artifacts: Optional[list] = None,
    notes: str = "",
) -> None:
    if not session:
        return
    event_type = "agent_completed" if exit_code == 0 else "run_failed"
    _safe_emit({
        "traceId": session.trace_id,
        "runId": session.run_id,
        "parentId": session.event_id,
        "type": event_type,
        "agentId": f"{role}/{agent_id}",
        "framework": "kubera",
        "metadata": {
            "exit_code": exit_code,
            "tokens_used": tokens_used,
            "artifacts": artifacts or [],
            "notes": notes[:800],
        },
    })


def researcher_output(session: Optional[SessionTrace], agent_id: str) -> None:
    """Query ledger for signals this researcher just produced and emit tool events."""
    if not session:
        return
    try:
        from orchestrator.ledger import ledger
        with ledger() as conn:
            rows = conn.execute(
                "SELECT signal_id, status, "
                "  json_extract(payload, '$.economic_hypothesis.claim') as claim, "
                "  json_extract(payload, '$.preliminary_stats.out_of_sample_sharpe') as oos, "
                "  json_extract(payload, '$.preliminary_stats.in_sample_sharpe') as is_sharpe, "
                "  json_extract(payload, '$.asset_class') as asset_class, "
                "  json_extract(payload, '$.signal_construction.formula') as formula "
                "FROM signals WHERE researcher_id = ? "
                "ORDER BY created_at DESC LIMIT 3",
                (agent_id,),
            ).fetchall()
        for r in rows:
            claim = (r["claim"] or "")[:200]
            _safe_emit({
                "traceId": session.trace_id,
                "runId": session.run_id,
                "parentId": session.event_id,
                "type": "tool_called",
                "toolId": "signal_submit",
                "agentId": f"researcher/{agent_id}",
                "framework": "kubera",
                "metadata": {
                    "signal_id": r["signal_id"],
                    "status": r["status"],
                    "claim": claim,
                    "oos_sharpe": r["oos"],
                    "is_sharpe": r["is_sharpe"],
                    "asset_class": r["asset_class"],
                    "formula": (r["formula"] or "")[:150],
                },
            })
    except Exception:
        pass


def reviewer_output(session: Optional[SessionTrace], qsd_id: str) -> None:
    """Query ledger for signals this reviewer just processed and emit tool events."""
    if not session:
        return
    try:
        from orchestrator.ledger import ledger
        with ledger() as conn:
            approved = conn.execute(
                "SELECT s.signal_id, s.researcher_id, "
                "  json_extract(s.payload, '$.economic_hypothesis.claim') as claim, "
                "  json_extract(s.payload, '$.preliminary_stats.out_of_sample_sharpe') as oos "
                "FROM signals s JOIN transitions t ON t.entity_id = s.signal_id "
                "WHERE t.actor = ? AND t.to_status = 'approved' "
                "ORDER BY t.occurred_at DESC LIMIT 5",
                (qsd_id,),
            ).fetchall()
            rejected = conn.execute(
                "SELECT r.signal_id, r.category, r.reasoning "
                "FROM rejections r "
                "WHERE r.rejected_by = ? "
                "ORDER BY r.rejected_at DESC LIMIT 5",
                (qsd_id,),
            ).fetchall()
        for r in approved:
            _safe_emit({
                "traceId": session.trace_id,
                "runId": session.run_id,
                "parentId": session.event_id,
                "type": "tool_called",
                "toolId": "qsd_review",
                "agentId": f"qsd/{qsd_id}",
                "framework": "kubera",
                "metadata": {
                    "action": "approved",
                    "signal_id": r["signal_id"],
                    "researcher": r["researcher_id"],
                    "claim": (r["claim"] or "")[:200],
                    "oos_sharpe": r["oos"],
                },
            })
        for r in rejected:
            _safe_emit({
                "traceId": session.trace_id,
                "runId": session.run_id,
                "parentId": session.event_id,
                "type": "tool_called",
                "toolId": "qsd_review",
                "agentId": f"qsd/{qsd_id}",
                "framework": "kubera",
                "metadata": {
                    "action": "rejected",
                    "signal_id": r["signal_id"],
                    "category": r["category"],
                    "reasoning": (r["reasoning"] or "")[:300],
                },
            })
    except Exception:
        pass


def tech_output(session: Optional[SessionTrace], produced: list, failed: list) -> None:
    """Emit tool events for each strategy produced or failed by tech."""
    if not session:
        return
    try:
        from orchestrator.ledger import ledger
        for strat_id in produced:
            with ledger() as conn:
                row = conn.execute(
                    "SELECT strategy_id, parent_signal_id, oos_sharpe, "
                    "  walk_forward_sharpe, venue_paper_id, strategy_name "
                    "FROM strategies WHERE strategy_id = ?",
                    (strat_id,),
                ).fetchone()
            if row:
                _safe_emit({
                    "traceId": session.trace_id,
                    "runId": session.run_id,
                    "parentId": session.event_id,
                    "type": "tool_called",
                    "toolId": "flint.backtest",
                    "agentId": "tech/bridge",
                    "framework": "kubera",
                    "metadata": {
                        "strategy_id": row["strategy_id"],
                        "strategy_name": row["strategy_name"],
                        "signal_id": row["parent_signal_id"],
                        "oos_sharpe": row["oos_sharpe"],
                        "walk_forward_sharpe": row["walk_forward_sharpe"],
                        "paper_started": row["venue_paper_id"] is not None,
                    },
                })
        for f in failed:
            _safe_emit({
                "traceId": session.trace_id,
                "runId": session.run_id,
                "parentId": session.event_id,
                "type": "tool_called",
                "toolId": "flint.backtest",
                "agentId": "tech/bridge",
                "framework": "kubera",
                "metadata": {
                    "action": "failed",
                    "signal_id": f.get("signal_id", "?"),
                    "reason": f.get("reason", "unknown"),
                },
            })
    except Exception:
        pass


def backtest_completed(
    session: Optional[SessionTrace],
    strategy_id: str,
    signal_id: str,
    oos_sharpe: float,
    walk_forward_sharpe: float,
    max_drawdown_pct: float = 0.0,
    venue_paper_id: Optional[str] = None,
) -> None:
    if not session:
        return
    _safe_emit({
        "traceId": session.trace_id,
        "runId": session.run_id,
        "parentId": session.event_id,
        "type": "tool_called",
        "toolId": "flint.run_backtest",
        "agentId": "tech/bridge",
        "framework": "kubera",
        "metadata": {
            "strategy_id": strategy_id,
            "signal_id": signal_id,
            "oos_sharpe": round(oos_sharpe, 3),
            "walk_forward_sharpe": round(walk_forward_sharpe, 3),
            "max_drawdown_pct": round(max_drawdown_pct, 3),
            "venue_paper_id": venue_paper_id,
            "paper_started": venue_paper_id is not None,
        },
    })


def promotion(
    tick: Optional[TickTrace],
    strategy_id: str,
    from_stage: str,
    to_stage: str,
    rule_id: str,
) -> None:
    if not tick:
        return
    _safe_emit({
        "traceId": tick.trace_id,
        "runId": tick.trace_id,
        "parentId": tick.parent_event_id,
        "type": "tool_called",
        "toolId": "auto_promoter",
        "agentId": "scheduler",
        "framework": "kubera",
        "metadata": {
            "strategy_id": strategy_id,
            "transition": f"{from_stage} → {to_stage}",
            "rule_id": rule_id,
        },
    })


def signal_rejected(
    session: Optional[SessionTrace],
    signal_id: str,
    category: str,
    reasoning: str,
    rejected_by: str,
) -> None:
    if not session:
        return
    _safe_emit({
        "traceId": session.trace_id,
        "runId": session.run_id,
        "parentId": session.event_id,
        "type": "tool_called",
        "toolId": "qsd_review",
        "agentId": f"qsd/{rejected_by}",
        "framework": "kubera",
        "metadata": {
            "action": "rejected",
            "signal_id": signal_id,
            "category": category,
            "reasoning": reasoning[:400],
        },
    })


def signal_approved(
    session: Optional[SessionTrace],
    signal_id: str,
    approved_by: str,
) -> None:
    if not session:
        return
    _safe_emit({
        "traceId": session.trace_id,
        "runId": session.run_id,
        "parentId": session.event_id,
        "type": "tool_called",
        "toolId": "qsd_review",
        "agentId": f"qsd/{approved_by}",
        "framework": "kubera",
        "metadata": {
            "action": "approved",
            "signal_id": signal_id,
        },
    })


def paper_fills_polled(
    tick: Optional[TickTrace],
    strategy_id: str,
    fills_count: int,
    paper_pnl_usd: float,
) -> None:
    if not tick:
        return
    _safe_emit({
        "traceId": tick.trace_id,
        "runId": tick.trace_id,
        "parentId": tick.parent_event_id,
        "type": "tool_called",
        "toolId": "flint.poll_paper_fills",
        "agentId": "scheduler",
        "framework": "kubera",
        "metadata": {
            "strategy_id": strategy_id,
            "fills_count": fills_count,
            "paper_pnl_usd": round(paper_pnl_usd, 2),
        },
    })


def ensure_project() -> bool:
    if not _GALEA_ENABLED:
        return False
    try:
        import urllib.request
        import urllib.error
        url = f"{_GALEA_ENDPOINT}/v1/projects/{_GALEA_PROJECT}"
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                return True
        except urllib.error.HTTPError as e:
            if e.code != 404:
                return False

        body = json.dumps({
            "id": _GALEA_PROJECT,
            "name": "Kubera Quant Firm",
            "tagline": "Autonomous quant research firm observability",
            "kind": "live",
            "frameworks": ["kubera"],
            "description": (
                "Multi-agent quant firm: researchers generate signals, "
                "QSD/reviewers filter, Tech implements via Flint bridge, "
                "auto-promoter advances through paper→live stages."
            ),
        }).encode()
        req = urllib.request.Request(
            f"{_GALEA_ENDPOINT}/v1/projects",
            data=body, method="POST",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            return True
    except Exception:
        return False


def ensure_priorities() -> bool:
    if not _GALEA_ENABLED:
        return False
    try:
        import urllib.request
        body = json.dumps({
            "priorities": [
                "correctness",
                "cost",
                "audit",
                "tool_safety",
            ],
        }).encode()
        req = urllib.request.Request(
            f"{_GALEA_ENDPOINT}/v1/projects/{_GALEA_PROJECT}/priorities",
            data=body, method="PUT",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            return True
    except Exception:
        return False
