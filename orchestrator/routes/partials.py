"""htmx fragments — each returns a small HTML snippet, no layout chrome."""
import sys
import importlib
from flask import Blueprint, render_template, abort

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("partials", __name__)


def _pipeline_counts():
    with L.ledger() as conn:
        rows = conn.execute("SELECT stage, COUNT(*) c FROM strategies GROUP BY stage")
        return {r["stage"]: r["c"] for r in rows}


def _vitals():
    with L.ledger() as conn:
        sess_hr = conn.execute(
            "SELECT COUNT(*) c FROM sessions WHERE started_at >= datetime('now','-1 hour')"
        ).fetchone()["c"]
        paper_eq = conn.execute(
            "SELECT COALESCE(SUM(paper_pnl_usd),0) + COALESCE(SUM(initial_capital_usd),0) eq "
            "FROM strategies WHERE stage IN ('paper_trading','live_simulated')"
        ).fetchone()["eq"]
        live_real_count = conn.execute(
            "SELECT COUNT(*) c FROM strategies WHERE stage='live_real'"
        ).fetchone()["c"]
        pending = conn.execute(
            "SELECT COUNT(*) c FROM strategies WHERE stage='live_pending_signoff'"
        ).fetchone()["c"]
    from pathlib import Path
    halted = Path("firm/HALT").exists()
    return {
        "sessions_hr": sess_hr,
        "paper_equity": f"${paper_eq:,.0f}" if paper_eq else "$0",
        "live_capital": "— · idle" if live_real_count == 0 else f"{live_real_count} live",
        "pending_signoff": pending,
        "halted": halted,
    }


def _ticker(limit: int = 20):
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT at, actor, type, target, payload FROM events_log "
            "ORDER BY at DESC LIMIT ?", (limit,),
        )]


def _sessions_in_flight():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT COALESCE(session_key, CAST(session_id AS TEXT)) session_id, "
            "       agent_id, role, started_at "
            "FROM sessions WHERE ended_at IS NULL ORDER BY started_at DESC"
        )]


def _agents_heartbeat():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT a.agent_id, a.role, a.active, "
            "       CASE WHEN EXISTS (SELECT 1 FROM sessions s WHERE s.agent_id=a.agent_id AND s.ended_at IS NULL) THEN 1 ELSE 0 END in_flight "
            "FROM agents a ORDER BY a.role, a.agent_id"
        )]


_PARTIALS = {
    "pipeline":           ("partials/pipeline.html",           lambda: {"counts": _pipeline_counts()}),
    "vitals":             ("partials/vitals.html",             lambda: {"v": _vitals()}),
    "ticker":             ("partials/ticker.html",             lambda: {"rows": _ticker()}),
    "sessions_in_flight": ("partials/sessions_in_flight.html", lambda: {"sessions": _sessions_in_flight()}),
    "agents_heartbeat":   ("partials/agents_heartbeat.html",   lambda: {"agents": _agents_heartbeat()}),
}


@bp.route("/partials/<name>")
def partial(name: str):
    spec = _PARTIALS.get(name)
    if not spec:
        abort(404)
    template, ctx = spec
    return render_template(template, **ctx())
