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

_GALEA_ENDPOINT = os.environ.get("GALEA_ENDPOINT", "http://localhost:4582")
_GALEA_PROJECT = os.environ.get("GALEA_PROJECT", "kubera-quant")
_GALEA_ENABLED = os.environ.get("GALEA_ENABLED", "1") != "0"
_GALEA_AUTO_INVESTIGATE = os.environ.get("GALEA_AUTO_INVESTIGATE", "1") != "0"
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
    signal_meta: dict[str, Any] = {
        "service": f"Tick #{tick_number}" + (" [mock]" if mock else ""),
        "title": f"Scheduler Tick #{tick_number}",
        "tick_number": tick_number,
        "mock": mock,
    }
    try:
        from orchestrator.ledger import ledger
        with ledger() as conn:
            paper_row = conn.execute(
                "SELECT COUNT(*) as n, SUM(paper_pnl_usd) as pnl "
                "FROM strategies WHERE stage='paper_trading'"
            ).fetchone()
            signal_meta["paper_strategies"] = paper_row["n"] if paper_row else 0
            signal_meta["paper_pnl_usd"] = round(float(paper_row["pnl"] or 0), 2) if paper_row else 0
            queue_row = conn.execute(
                "SELECT COUNT(*) FROM signals WHERE status='approved'"
            ).fetchone()
            signal_meta["approved_queue_depth"] = queue_row[0] if queue_row else 0
    except Exception:
        pass
    _safe_emit({
        "traceId": trace_id,
        "runId": trace_id,
        "type": "signal_received",
        "agentId": "scheduler",
        "framework": "kubera",
        "metadata": signal_meta,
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
    meta: dict[str, Any] = {
        "actions": action_types,
        "action_count": len(summary.get("actions", [])),
        "completed_at": _now_iso(),
    }
    try:
        from orchestrator.ledger import ledger
        with ledger() as conn:
            pipeline = {}
            for r in conn.execute(
                "SELECT stage, COUNT(*) as n FROM strategies GROUP BY stage"
            ).fetchall():
                pipeline[r["stage"]] = r["n"]
            meta["pipeline"] = pipeline
            pending = conn.execute(
                "SELECT COUNT(*) FROM signals WHERE status IN ('submitted','approved','under_review')"
            ).fetchone()
            meta["pending_signals"] = pending[0] if pending else 0
            cost_row = conn.execute(
                "SELECT SUM(tokens_used) as tokens FROM sessions "
                "WHERE started_at > datetime('now', '-24 hours')"
            ).fetchone()
            meta["tokens_24h"] = int(cost_row["tokens"] or 0) if cost_row else 0
    except Exception:
        pass
    _safe_emit({
        "traceId": tick.trace_id,
        "runId": tick.trace_id,
        "parentId": tick.parent_event_id,
        "type": "run_completed",
        "agentId": "scheduler",
        "framework": "kubera",
        "metadata": meta,
    })

    # Auto-trigger Galea investigation for this tick's trace.
    if _GALEA_AUTO_INVESTIGATE:
        _trigger_investigation(tick.trace_id)


def _trigger_investigation(trace_id: str) -> None:
    """POST to /v1/traces/{trace_id}/summarize to auto-trigger a Galea
    investigation. Runs in a background thread so the scheduler tick
    is never blocked by investigator latency (claude -p can take 60s+).
    Soft-fail: never crashes, never blocks the scheduler."""
    if not _GALEA_ENABLED:
        return
    import threading

    def _fire():
        try:
            import urllib.request
            body = json.dumps({"projectId": _GALEA_PROJECT}).encode()
            req = urllib.request.Request(
                f"{_GALEA_ENDPOINT}/v1/traces/{trace_id}/summarize",
                data=body,
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=180):
                pass
        except Exception:
            pass

    threading.Thread(target=_fire, daemon=True).start()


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
    reason: str = "",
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
            "reason": reason,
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
            "reason": reason,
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
    cost_usd: float = 0.0,
    duration_ms: int = 0,
    num_turns: int = 0,
    stop_reason: str = "",
    model_usage: Optional[dict] = None,
) -> None:
    if not session:
        return
    event_type = "agent_completed" if exit_code == 0 else "run_failed"
    meta: dict[str, Any] = {
        "exit_code": exit_code,
        "tokens_used": tokens_used,
        "artifacts": artifacts or [],
        "notes": notes[:800],
    }
    if cost_usd:
        meta["cost_usd"] = round(cost_usd, 4)
    if duration_ms:
        meta["duration_ms"] = duration_ms
    if num_turns:
        meta["num_turns"] = num_turns
    if stop_reason:
        meta["stop_reason"] = stop_reason
    if model_usage:
        meta["model_usage"] = {
            k: {
                "input_tokens": v.get("inputTokens", 0),
                "output_tokens": v.get("outputTokens", 0),
                "cache_read_tokens": v.get("cacheReadInputTokens", 0),
                "cost_usd": round(v.get("costUSD", 0), 4),
            }
            for k, v in model_usage.items()
        }
    _safe_emit({
        "traceId": session.trace_id,
        "runId": session.run_id,
        "parentId": session.event_id,
        "type": event_type,
        "agentId": f"{role}/{agent_id}",
        "framework": "kubera",
        "metadata": meta,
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
    total = len(produced) + len(failed)
    try:
        from orchestrator.ledger import ledger
        for i, strat_id in enumerate(produced):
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
                        "intent": f"backtest approved signal ({i+1}/{total})",
                        "action": "succeeded",
                        "strategy_id": row["strategy_id"],
                        "strategy_name": row["strategy_name"],
                        "signal_id": row["parent_signal_id"],
                        "oos_sharpe": row["oos_sharpe"],
                        "walk_forward_sharpe": row["walk_forward_sharpe"],
                        "paper_started": row["venue_paper_id"] is not None,
                    },
                })
        for i, f in enumerate(failed):
            _safe_emit({
                "traceId": session.trace_id,
                "runId": session.run_id,
                "parentId": session.event_id,
                "type": "tool_called",
                "toolId": "flint.backtest",
                "agentId": "tech/bridge",
                "framework": "kubera",
                "metadata": {
                    "intent": f"backtest approved signal ({len(produced)+i+1}/{total})",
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


# ---------------------------------------------------------------------------
# Live signoff approval flow via Galea policy engine
# ---------------------------------------------------------------------------

def request_live_signoff(
    strategy_id: str,
    strategy_name: str,
    paper_pnl: float,
    paper_sharpe: float,
    paper_days: int,
    *,
    trace_id: str | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Ask Galea whether a strategy can be promoted to live_real.

    Calls galea.evaluate_policy() with subject=auto_promoter,
    action=promote, resource=strategy_id. The policy engine returns a
    decision:

      - "allow"            -> caller may proceed with promotion
      - "require_approval" -> Galea creates an approval request; the
                              returned dict carries approval_id and
                              status for the caller to poll or display
      - "deny"             -> promotion is blocked by policy

    Soft-fail: if Galea is unreachable, returns {"decision": "allow",
    "fallback": True} so the caller can fall through to the existing
    human-signoff gate.

    This maps to the live_pending_signoff -> live_real gate in Kubera's
    pipeline.
    """
    trace = trace_id or f"signoff_{uuid4().hex[:12]}"
    run = run_id or trace

    client = _get_client()
    if not client:
        return {"decision": "allow", "fallback": True}

    try:
        result = client.evaluate_policy(
            trace_id=trace,
            run_id=run,
            subject="auto_promoter",
            action="promote",
            resource=strategy_id,
            context={
                "strategy_name": strategy_name,
                "paper_pnl_usd": round(paper_pnl, 2),
                "paper_sharpe": round(paper_sharpe, 3),
                "paper_days": paper_days,
                "target_stage": "live_real",
                "project": _GALEA_PROJECT,
            },
        )
    except Exception:
        return {"decision": "allow", "fallback": True}

    decision = result.get("decision", "allow")

    if decision == "require_approval":
        # Galea policy says human approval is needed. Create an
        # approval request so the Galea UI surfaces it.
        approval_id = result.get("approvalId")
        if not approval_id:
            # If the policy engine didn't mint one, create an
            # explicit approval request via the SDK.
            try:
                import urllib.request as _urlreq
                body = json.dumps({
                    "traceId": trace,
                    "runId": run,
                    "agentId": "auto_promoter",
                    "toolId": "promote_to_live_real",
                    "projectId": _GALEA_PROJECT,
                    "metadata": {
                        "strategy_id": strategy_id,
                        "strategy_name": strategy_name,
                        "paper_pnl_usd": round(paper_pnl, 2),
                        "paper_sharpe": round(paper_sharpe, 3),
                        "paper_days": paper_days,
                    },
                }).encode()
                req = _urlreq.Request(
                    f"{_GALEA_ENDPOINT}/v1/approvals",
                    data=body,
                    method="POST",
                    headers={"Content-Type": "application/json"},
                )
                with _urlreq.urlopen(req, timeout=5) as resp:
                    approval_resp = json.loads(resp.read().decode())
                    approval_id = approval_resp.get("id") or approval_resp.get("approvalId")
            except Exception:
                pass

        return {
            "decision": "require_approval",
            "approval_id": approval_id,
            "status": "pending",
            "fallback": False,
        }

    # Emit a tool event recording the policy evaluation
    _safe_emit({
        "traceId": trace,
        "runId": run,
        "type": "tool_called",
        "toolId": "galea.evaluate_policy",
        "agentId": "auto_promoter",
        "framework": "kubera",
        "metadata": {
            "strategy_id": strategy_id,
            "strategy_name": strategy_name,
            "decision": decision,
            "paper_pnl_usd": round(paper_pnl, 2),
            "paper_sharpe": round(paper_sharpe, 3),
            "paper_days": paper_days,
        },
    })

    return {
        "decision": decision,
        "fallback": False,
        "details": result,
    }
