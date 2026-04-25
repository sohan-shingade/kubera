"""htmx fragments — each returns a small HTML snippet, no layout chrome."""
import sys
import importlib
from flask import Blueprint, render_template, abort, request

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


_PARTIALS: dict = {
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


@bp.route("/partials/status_strip")
def status_strip():
    v = _vitals()
    return render_template("partials/status_strip.html",
        paper_equity=v["paper_equity"],
        live_capital=v["live_capital"],
        live_capital_active=(v["live_capital"] != "— · idle" and v["live_capital"] != "— idle"),
        sessions_hr=v["sessions_hr"],
        pending_signoff=v["pending_signoff"],
        halted=v["halted"],
    )


def _parse_signal_payload(raw):
    """Return a dict pulled from a signal.payload JSON column. Tolerates
    None / invalid JSON / nested-string-in-string from older rows."""
    import json as _json
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        d = _json.loads(raw)
        # Some legacy rows nested a JSON string inside the JSON column.
        if isinstance(d, str):
            try: d = _json.loads(d)
            except Exception: pass
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


@bp.route("/partials/strategy/<strategy_id>")
def strategy_drawer(strategy_id: str):
    with L.ledger() as conn:
        row = conn.execute(
            "SELECT * FROM strategies WHERE strategy_id=?", (strategy_id,)
        ).fetchone()
        if not row:
            abort(404)
        s = dict(row)
        # Parent signal — gives us hypothesis + signal_construction +
        # universe specification so the drawer can describe the strategy.
        sig_row = conn.execute(
            "SELECT signal_id, researcher_id, payload, direct_code FROM signals "
            "WHERE signal_id=?", (s.get("parent_signal_id"),)
        ).fetchone()
        sig = dict(sig_row) if sig_row else {}
        sig_payload = _parse_signal_payload(sig.get("payload")) if sig else {}
        transitions = [dict(r) for r in conn.execute(
            "SELECT from_status AS from_stage, to_status AS to_stage, occurred_at AS at, actor "
            "FROM transitions "
            "WHERE entity_id=? AND entity_type='strategy' ORDER BY occurred_at ASC",
            (strategy_id,))]
        equity = [dict(r) for r in conn.execute(
            "SELECT t, equity FROM strategy_equity_history WHERE strategy_id=? "
            "ORDER BY t ASC", (strategy_id,))]
    return render_template("partials/strategy_drawer.html",
        s=s, transitions=transitions, equity=equity,
        sig=sig, sig_payload=sig_payload)


@bp.route("/partials/agent/<agent_id>")
def agent_drawer(agent_id: str):
    with L.ledger() as conn:
        agent = conn.execute("SELECT * FROM agents WHERE agent_id=?", (agent_id,)).fetchone()
        if not agent:
            abort(404)
        recent = [dict(r) for r in conn.execute(
            "SELECT session_id, started_at, ended_at, role, kill_reason "
            "FROM sessions WHERE agent_id=? ORDER BY started_at DESC LIMIT 30", (agent_id,))]
        rejs = [dict(r) for r in conn.execute(
            "SELECT category, COUNT(*) c FROM rejections WHERE rejected_by=? GROUP BY category",
            (agent_id,))]
    return render_template("partials/agent_drawer.html",
        a=dict(agent), sessions=recent, rejections=rejs)


@bp.route("/partials/signal/<signal_id>")
def signal_drawer(signal_id: str):
    with L.ledger() as conn:
        row = conn.execute(
            "SELECT signal_id, researcher_id, status, created_at, payload, direct_code "
            "FROM signals WHERE signal_id=?", (signal_id,)).fetchone()
        if not row:
            abort(404)
        s = dict(row)
        rejs = [dict(r) for r in conn.execute(
            "SELECT category, reasoning AS reason, rejected_at AS at "
            "FROM rejections WHERE target_id=?", (signal_id,))]
    payload = _parse_signal_payload(s.get("payload"))
    return render_template("partials/signal_drawer.html",
        s=s, rejections=rejs, payload=payload)


@bp.route("/partials/home_signals")
def home_signals():
    with L.ledger() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT signal_id, researcher_id, status, created_at "
            "FROM signals ORDER BY created_at DESC LIMIT 12")]
    return render_template("partials/home_signals.html", signals=rows)


_HOME_STAGES = ["backtested", "paper_trading", "live_simulated",
                "live_pending_signoff", "live_real", "paused", "killed"]


_AGENT_DIAGRAM_ROLES = ["researcher", "qsd", "tech", "qt"]


def _agents_grouped_by_role():
    """Returns [(role, [agent dicts]), ...] in pipeline order.
    Each agent dict has: agent_id, active (bool), in_flight (bool)."""
    with L.ledger() as conn:
        agents = [dict(r) for r in conn.execute(
            "SELECT agent_id, role, active FROM agents "
            "WHERE role IN ('researcher','qsd','tech','qt') "
            "ORDER BY role, agent_id"
        )]
        in_flight = {r["agent_id"]: r["c"] for r in conn.execute(
            "SELECT agent_id, COUNT(*) c FROM sessions "
            "WHERE ended_at IS NULL AND agent_id IS NOT NULL GROUP BY agent_id"
        )}
    grouped = {r: [] for r in _AGENT_DIAGRAM_ROLES}
    for a in agents:
        if a["role"] not in grouped:
            continue
        grouped[a["role"]].append({
            "agent_id": a["agent_id"],
            "active":   bool(a["active"]),
            "in_flight": in_flight.get(a["agent_id"], 0) > 0,
        })
    return [(role, grouped[role]) for role in _AGENT_DIAGRAM_ROLES]


def _in_flight_by_role():
    """Thin wrapper kept for any callers that still expect role→count dict."""
    with L.ledger() as conn:
        rows = conn.execute(
            "SELECT role, COUNT(*) as cnt "
            "FROM sessions "
            "WHERE ended_at IS NULL "
            "GROUP BY role"
        ).fetchall()
    return {r["role"]: r["cnt"] for r in rows}


@bp.route("/partials/agent_diagram")
def agent_diagram_partial():
    return render_template("partials/agent_diagram.html",
                           groups=_agents_grouped_by_role())


@bp.route("/partials/home_strategies")
def home_strategies():
    stage = request.args.get("stage") or None
    with L.ledger() as conn:
        if stage:
            rows = [dict(r) for r in conn.execute(
                "SELECT strategy_id, strategy_name, stage, oos_sharpe, paper_sharpe, "
                "       paper_pnl_usd, paper_days_completed FROM strategies "
                "WHERE stage=? ORDER BY stage_entered_at DESC LIMIT 30", (stage,))]
        else:
            rows = [dict(r) for r in conn.execute(
                "SELECT strategy_id, strategy_name, stage, oos_sharpe, paper_sharpe, "
                "       paper_pnl_usd, paper_days_completed FROM strategies "
                "ORDER BY stage_entered_at DESC LIMIT 30")]
    return render_template("partials/home_strategies.html",
                           strategies=rows, stage=stage, stages=_HOME_STAGES)


# ---------------------------------------------------------------------------
# HOME extended panels — re-use sibling route helpers, no SQL duplication
# ---------------------------------------------------------------------------

# ---------- Flint as source of truth for paper trading ----------
# Architectural decision (2026-04-25): Flint owns paper-trading
# lifecycle. Kubera reads paper state at request time via HTTP.

import os
import urllib.request
import urllib.error
import json as _json

_FLINT_API_BASE = os.environ.get("FLINT_API_BASE", "http://127.0.0.1:8000")
_FLINT_TIMEOUT_S = 1.5


def _flint_get(path: str):
    """GET <FLINT_API_BASE><path>; return parsed JSON or None on any failure.
    Bounded timeout so the dashboard renders even if Flint is unreachable."""
    try:
        with urllib.request.urlopen(_FLINT_API_BASE + path, timeout=_FLINT_TIMEOUT_S) as r:
            return _json.loads(r.read().decode())
    except (urllib.error.URLError, urllib.error.HTTPError, _json.JSONDecodeError, TimeoutError, OSError):
        return None


def _kubera_strategies_by_venue():
    """Map venue_paper_id → kubera strategy row dict, for joining with Flint."""
    with L.ledger() as conn:
        rows = conn.execute(
            "SELECT strategy_id, strategy_name, parent_signal_id, stage, "
            "       venue_paper_id, initial_capital_usd "
            "FROM strategies WHERE venue_paper_id IS NOT NULL"
        )
        return {r["venue_paper_id"]: dict(r) for r in rows}


def _flint_paper_state():
    """Returns (portfolio_dict, [session_dict, ...]) keyed off Flint as
    source of truth, joined with Kubera strategies via venue_paper_id.

    Falls back to a sensible empty shape when Flint is unreachable so the
    rest of the dashboard still renders.
    """
    sessions_resp = _flint_get("/api/v1/paper/sessions")
    portfolio_resp = _flint_get("/api/v1/paper/portfolio")
    if not sessions_resp or not portfolio_resp:
        return {"active": 0, "equity": 0.0, "pnl": 0.0, "pnl_pct": 0.0}, []

    by_venue = _kubera_strategies_by_venue()
    sessions = sessions_resp.get("sessions", []) or []
    merged = []
    for s in sessions:
        sid = s.get("session_id") or s.get("id")
        kub = by_venue.get(sid, {})
        merged.append({
            "strategy_id":  kub.get("strategy_id", f"flint:{sid[:10] if sid else '?'}"),
            "strategy_name": kub.get("strategy_name") or s.get("strategy_name") or "—",
            "stage":        kub.get("stage", "paper_trading"),
            "venue_paper_id": sid,
            "market":       s.get("market") or "—",
            "venue":        s.get("venue") or "—",
            "status":       s.get("status") or "?",
            "initial_capital_usd": s.get("initial_capital") or kub.get("initial_capital_usd") or 0,
            "paper_pnl_usd":    s.get("pnl") or s.get("realized_pnl") or 0,
            "paper_sharpe":     s.get("sharpe"),
            "paper_days_completed": s.get("days_running") or s.get("days_completed") or 0,
            "started_at":   s.get("started_at"),
        })
    portfolio = {
        "active":   int(portfolio_resp.get("active_sessions", 0)),
        "equity":   float(portfolio_resp.get("total_equity", 0)),
        "pnl":      float(portfolio_resp.get("total_pnl", 0)),
        "pnl_pct":  float(portfolio_resp.get("total_pnl_pct", 0)),
        "_initial": float(portfolio_resp.get("total_initial_capital", 0)),
    }
    if portfolio.get("_initial") and not portfolio["pnl_pct"]:
        portfolio["pnl_pct"] = (portfolio["pnl"] / portfolio["_initial"]) * 100.0
    return portfolio, merged


def _paper_summary():
    """HOME's PAPER · BOOK SUMMARY panel. Reads Flint."""
    portfolio, sessions = _flint_paper_state()
    # Top 5 by paper PnL desc
    top5 = sorted(sessions, key=lambda r: (r.get("paper_pnl_usd") or 0), reverse=True)[:5]
    return portfolio, top5


def _live_summary():
    from orchestrator.routes import live as _live
    live_real = _live._live_real()
    if live_real:
        return {"populated": True, "live_real": live_real, "pending": [], "closest": []}
    return {
        "populated": False,
        "live_real": [],
        "pending":   _live._pending_signoff(),
        "closest":   _live._closest_in_livesim(2),
    }


def _agents_roster_compact():
    from orchestrator.routes import agents as _agents
    return _agents._roster()


def _audit_recent(limit: int = 15):
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT at, actor, type, target FROM events_log "
            "ORDER BY at DESC LIMIT ?", (limit,))]


@bp.route("/partials/home_paper")
def home_paper():
    portfolio, top5 = _paper_summary()
    return render_template("partials/home_paper.html",
                           paper_portfolio=portfolio, paper_top5=top5)


@bp.route("/partials/home_live")
def home_live():
    return render_template("partials/home_live.html", live=_live_summary())


@bp.route("/partials/home_agents")
def home_agents():
    return render_template("partials/home_agents.html",
                           agents_roster=_agents_roster_compact())


@bp.route("/partials/home_audit")
def home_audit():
    return render_template("partials/home_audit.html",
                           audit_events=_audit_recent(15))


def _recent_rejections(limit: int = 12):
    """Latest rejections from the rejections table — what the QSD has refused.
    Empty after a ledger wipe (rejections only exist on the Kubera side; no
    backup in Flint)."""
    with L.ledger() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT rejection_id, target_id, target_type, rejected_by, rejected_at, "
            "       stage, category, reasoning "
            "FROM rejections ORDER BY rejected_at DESC LIMIT ?", (limit,))]
    counts = {}
    with L.ledger() as conn:
        for r in conn.execute(
            "SELECT category, COUNT(*) c FROM rejections GROUP BY category ORDER BY c DESC LIMIT 8"
        ):
            counts[r["category"]] = r["c"]
    return rows, counts


@bp.route("/partials/home_rejections")
def home_rejections():
    rows, counts = _recent_rejections(12)
    return render_template("partials/home_rejections.html",
                           rejections=rows, counts=counts)


# ---- Phase 2: command-palette target pickers ----

@bp.route("/partials/promotable_strategies")
def promotable_strategies():
    """Strategies eligible for `:approve` — currently in live_pending_signoff."""
    with L.ledger() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT strategy_id, strategy_name FROM strategies "
            "WHERE stage='live_pending_signoff' "
            "ORDER BY stage_entered_at DESC")]
    return render_template("partials/palette_strategies.html", rows=rows)


@bp.route("/partials/running_sessions")
def running_sessions():
    """Sessions targetable by `:kill`/`:pause`/`:resume` — currently active."""
    with L.ledger() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT COALESCE(session_key, CAST(session_id AS TEXT)) AS sid, "
            "       agent_id, role "
            "FROM sessions WHERE ended_at IS NULL "
            "ORDER BY started_at DESC")]
    return render_template("partials/palette_sessions.html", rows=rows)
