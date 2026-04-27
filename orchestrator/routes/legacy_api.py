"""Preserved /api/* endpoints from dashboard_legacy.py.

These are served as a Flask blueprint so external tooling (the `kub`
CLI, any scripts) keeps working. Route handlers were originally in
dashboard_legacy.py; they have been inlined here so that module can be
removed (Phase 1 exit).

Three routes not present in the original monolith are implemented inline
and were never in dashboard_legacy.py:
  /api/killed-sessions      — strategies in the 'killed' stage
  /api/kill-session         — POST to kill a strategy
  /api/strategy/<id>/equity-history — placeholder (no equity table yet)
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from flask import Blueprint, jsonify, request

from orchestrator.ledger import ledger

bp = Blueprint("legacy_api", __name__)


# ---------------------------------------------------------------------------
# Inlined handlers from dashboard_legacy.py
# ---------------------------------------------------------------------------

def api_state():
    with ledger() as conn:
        signals_by_status = {
            r["status"]: r["count"]
            for r in conn.execute("SELECT status, COUNT(*) as count FROM signals GROUP BY status")
        }
        strategies_by_stage = {
            r["stage"]: r["count"]
            for r in conn.execute("SELECT stage, COUNT(*) as count FROM strategies GROUP BY stage")
        }
        rejections_by_category = {
            r["category"]: r["count"]
            for r in conn.execute(
                "SELECT category, COUNT(*) as count FROM rejections GROUP BY category ORDER BY count DESC"
            )
        }
        today_iso = datetime.utcnow().date().isoformat() + "T00:00:00Z"
        agents = [
            dict(r) for r in conn.execute(
                "SELECT a.agent_id, a.role, a.active, a.daily_token_budget, a.daily_signal_quota, "
                "       COALESCE(COUNT(s.signal_id), 0) as submitted_today "
                "FROM agents a "
                "LEFT JOIN signals s ON s.researcher_id = a.agent_id "
                "                    AND s.created_at >= ? "
                "GROUP BY a.agent_id "
                "ORDER BY a.role, a.agent_id",
                (today_iso,),
            )
        ]
        in_flight_by_agent = {
            r["agent_id"]: r["c"]
            for r in conn.execute(
                "SELECT agent_id, COUNT(*) as c FROM sessions "
                "WHERE ended_at IS NULL AND agent_id IS NOT NULL "
                "GROUP BY agent_id"
            )
        }
        for a in agents:
            a["in_flight"] = 1 if in_flight_by_agent.get(a["agent_id"], 0) > 0 else 0
        strategies = [
            dict(r)
            for r in conn.execute(
                """SELECT strategy_id, parent_signal_id, stage, oos_sharpe, walk_forward_sharpe,
                          correlation_to_book, paper_pnl_usd, paper_sharpe, paper_days_completed,
                          stage_entered_at, human_signed_off_by, strategy_name, venue_paper_id
                   FROM strategies ORDER BY
                   CASE stage
                     WHEN 'live_real' THEN 1
                     WHEN 'live_pending_signoff' THEN 2
                     WHEN 'live_simulated' THEN 3
                     WHEN 'paper_trading' THEN 4
                     WHEN 'backtested' THEN 5
                     WHEN 'paused' THEN 6
                     WHEN 'killed' THEN 7
                   END, created_at DESC"""
            )
        ]
        signals_list = [
            dict(r)
            for r in conn.execute(
                """SELECT signal_id, researcher_id, asset_class, status, created_at,
                          strategy_py_path, prelim_backtest_path
                   FROM signals
                   ORDER BY
                     CASE status
                       WHEN 'under_review' THEN 1
                       WHEN 'approved'     THEN 2
                       WHEN 'in_implementation' THEN 3
                       WHEN 'submitted'    THEN 4
                       WHEN 'rejected'     THEN 5
                     END,
                     created_at DESC
                   LIMIT 50"""
            )
        ]
        pending_signoff = [s for s in strategies if s["stage"] == "live_pending_signoff"]
        cutoff = (datetime.utcnow() - timedelta(hours=1)).isoformat() + "Z"
        recent_sessions = conn.execute(
            "SELECT role, COUNT(*) as c, SUM(tokens_used) as tok FROM sessions WHERE started_at > ? GROUP BY role",
            (cutoff,),
        ).fetchall()
        throughput = {r["role"]: {"count": r["c"], "tokens": r["tok"] or 0} for r in recent_sessions}

    return jsonify({
        "signals_by_status": signals_by_status,
        "strategies_by_stage": strategies_by_stage,
        "rejections_by_category": rejections_by_category,
        "agents": agents,
        "strategies": strategies,
        "signals": signals_list,
        "pending_signoff": pending_signoff,
        "throughput_1h": throughput,
        "now": datetime.utcnow().isoformat() + "Z",
    })


def api_transitions():
    since = request.args.get("since")
    limit = int(request.args.get("limit", "100"))
    with ledger() as conn:
        if since:
            rows = conn.execute(
                """SELECT entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning
                   FROM transitions WHERE occurred_at > ? ORDER BY transition_id DESC LIMIT ?""",
                (since, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning
                   FROM transitions ORDER BY transition_id DESC LIMIT ?""",
                (limit,),
            ).fetchall()
    return jsonify([dict(r) for r in rows])


def api_sessions():
    limit = int(request.args.get("limit", "50"))
    with ledger() as conn:
        rows = conn.execute(
            """SELECT session_id, role, started_at, ended_at, exit_code, tokens_used, artifacts_produced, notes
               FROM sessions ORDER BY session_id DESC LIMIT ?""",
            (limit,),
        ).fetchall()
    return jsonify([dict(r) for r in rows])


def api_rejections():
    limit = int(request.args.get("limit", "30"))
    with ledger() as conn:
        rows = conn.execute(
            """SELECT target_id, rejected_by, rejected_at, category, reasoning
               FROM rejections ORDER BY rejected_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()
    return jsonify([dict(r) for r in rows])


def api_paper_pnl():
    """Aggregate paper fills into a time series for the chart."""
    with ledger() as conn:
        rows = conn.execute(
            """SELECT strategy_id, filled_at, pnl_contribution_usd
               FROM paper_fills ORDER BY filled_at"""
        ).fetchall()
    return jsonify([dict(r) for r in rows])


def api_paper_portfolio():
    """Paper portfolio view: per-strategy live equity from flint serve +
    aggregated portfolio stats. Powers the Paper tab in the dashboard."""
    import urllib.request
    import urllib.error

    with ledger() as conn:
        rows = conn.execute(
            """SELECT strategy_id, strategy_name, parent_signal_id, stage,
                      venue_paper_id, oos_sharpe, walk_forward_sharpe,
                      paper_pnl_usd, paper_sharpe, paper_days_completed,
                      stage_entered_at
               FROM strategies
               WHERE stage IN ('paper_trading','live_simulated','live_real')
                 AND venue_paper_id IS NOT NULL
               ORDER BY stage_entered_at DESC"""
        ).fetchall()
    strategies = [dict(r) for r in rows]

    flint_sessions: dict = {}
    flint_serve_reachable = False
    try:
        req = urllib.request.Request(
            "http://127.0.0.1:8000/api/v1/paper/sessions",
            headers={"Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            for s in payload.get("sessions", []):
                sid = s.get("session_id")
                if sid:
                    flint_sessions[sid] = s
            flint_serve_reachable = True
    except Exception:
        pass

    portfolio_equity = 0.0
    portfolio_initial = 0.0
    portfolio_pnl = 0.0
    matched = 0
    for s in strategies:
        live = flint_sessions.get(s["venue_paper_id"]) or {}
        s["live_equity"] = live.get("equity")
        s["live_cash"] = live.get("cash")
        s["live_initial"] = live.get("initial_capital")
        s["live_status"] = live.get("status")
        s["live_market"] = live.get("market")
        s["live_positions_count"] = len(live.get("positions") or [])
        s["live_pending_orders"] = live.get("pending_orders")
        if s["live_equity"] is not None:
            matched += 1
            portfolio_equity += float(s["live_equity"])
            portfolio_initial += float(s.get("live_initial") or 0)
            portfolio_pnl += float(s["live_equity"]) - float(s.get("live_initial") or 0)

    return jsonify({
        "strategies": strategies,
        "portfolio": {
            "total_equity": portfolio_equity,
            "total_initial": portfolio_initial,
            "total_pnl": portfolio_pnl,
            "total_pnl_pct": (portfolio_pnl / portfolio_initial * 100.0) if portfolio_initial else 0.0,
            "active_count": len(strategies),
            "live_matched_count": matched,
            "flint_serve_reachable": flint_serve_reachable,
            "now": datetime.utcnow().isoformat() + "Z",
        },
    })


def api_force_tick():
    """Manually fire a scheduler tick in a background daemon thread."""
    import threading
    from orchestrator.scheduler import tick

    def _run():
        try:
            tick(mock=False)
        except Exception:
            pass  # logged inside tick; don't crash the dashboard

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return jsonify({"ok": True, "message": "Tick dispatched in background"})


def api_strategy_detail(strategy_id):
    """Return strategy row + parent signal artifact + strategy.py + prelim backtest."""
    from pathlib import Path as _P

    with ledger() as conn:
        strat_row = conn.execute(
            "SELECT * FROM strategies WHERE strategy_id = ?", (strategy_id,)
        ).fetchone()
        if not strat_row:
            return jsonify({"error": "strategy not found"}), 404
        strategy = dict(strat_row)
        sig_row = conn.execute(
            "SELECT * FROM signals WHERE signal_id = ?", (strategy["parent_signal_id"],)
        ).fetchone()
        signal = dict(sig_row) if sig_row else None

    result = {"strategy": strategy, "signal": signal,
              "signal_json": None, "strategy_py": None,
              "prelim_backtest": None, "filed_strategy_py": None}

    if signal:
        sig_json_path = _P(signal["artifact_path"]) if signal.get("artifact_path") else None
        if sig_json_path and sig_json_path.exists():
            try:
                result["signal_json"] = json.loads(sig_json_path.read_text())
            except Exception as e:
                result["signal_json_error"] = str(e)
        if signal.get("strategy_py_path") and _P(signal["strategy_py_path"]).exists():
            result["strategy_py"] = _P(signal["strategy_py_path"]).read_text()
        if signal.get("prelim_backtest_path") and _P(signal["prelim_backtest_path"]).exists():
            try:
                result["prelim_backtest"] = json.loads(_P(signal["prelim_backtest_path"]).read_text())
            except Exception as e:
                result["prelim_backtest_error"] = str(e)

    filed = _P("firm/strategies") / strategy_id / "strategy.py"
    if filed.exists():
        result["filed_strategy_py"] = filed.read_text()

    parent_sig = strategy.get("parent_signal_id")
    with ledger() as conn:
        if parent_sig:
            tr_rows = conn.execute(
                "SELECT entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning "
                "FROM transitions WHERE entity_id IN (?, ?) ORDER BY occurred_at",
                (strategy_id, parent_sig),
            ).fetchall()
            rej_rows = conn.execute(
                "SELECT target_id, target_type, rejected_by, rejected_at, stage, category, reasoning "
                "FROM rejections WHERE target_id IN (?, ?) ORDER BY rejected_at",
                (strategy_id, parent_sig),
            ).fetchall()
        else:
            tr_rows = conn.execute(
                "SELECT entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning "
                "FROM transitions WHERE entity_id = ? ORDER BY occurred_at",
                (strategy_id,),
            ).fetchall()
            rej_rows = conn.execute(
                "SELECT target_id, target_type, rejected_by, rejected_at, stage, category, reasoning "
                "FROM rejections WHERE target_id = ? ORDER BY rejected_at",
                (strategy_id,),
            ).fetchall()
    result["transitions"] = [dict(r) for r in tr_rows]
    result["rejections"] = [dict(r) for r in rej_rows]

    return jsonify(result)


def api_signal_detail(signal_id):
    """Per-signal breakdown — researcher hypothesis, prelim, transitions, rejections."""
    from pathlib import Path as _P

    with ledger() as conn:
        sig_row = conn.execute(
            "SELECT * FROM signals WHERE signal_id = ?", (signal_id,)
        ).fetchone()
        if not sig_row:
            return jsonify({"error": "signal not found"}), 404
        signal = dict(sig_row)
        strat_rows = conn.execute(
            "SELECT strategy_id, stage, oos_sharpe, strategy_name, created_at "
            "FROM strategies WHERE parent_signal_id = ? ORDER BY created_at",
            (signal_id,),
        ).fetchall()
        tr_rows = conn.execute(
            "SELECT entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning "
            "FROM transitions WHERE entity_id = ? ORDER BY occurred_at",
            (signal_id,),
        ).fetchall()
        rej_rows = conn.execute(
            "SELECT target_id, target_type, rejected_by, rejected_at, stage, category, reasoning "
            "FROM rejections WHERE target_id = ? ORDER BY rejected_at",
            (signal_id,),
        ).fetchall()

    result = {
        "signal": signal,
        "signal_json": None, "strategy_py": None, "prelim_backtest": None,
        "strategies": [dict(r) for r in strat_rows],
        "transitions": [dict(r) for r in tr_rows],
        "rejections": [dict(r) for r in rej_rows],
    }
    sig_json_path = _P(signal["artifact_path"]) if signal.get("artifact_path") else None
    if sig_json_path and sig_json_path.exists():
        try:
            result["signal_json"] = json.loads(sig_json_path.read_text())
        except Exception as e:
            result["signal_json_error"] = str(e)
    if signal.get("strategy_py_path") and _P(signal["strategy_py_path"]).exists():
        result["strategy_py"] = _P(signal["strategy_py_path"]).read_text()
    if signal.get("prelim_backtest_path") and _P(signal["prelim_backtest_path"]).exists():
        try:
            result["prelim_backtest"] = json.loads(_P(signal["prelim_backtest_path"]).read_text())
        except Exception as e:
            result["prelim_backtest_error"] = str(e)
    return jsonify(result)


def api_human_approve():
    """The one mutation: promote a live_pending_signoff strategy to live_real."""
    data = request.json
    strategy_id = data.get("strategy_id")
    name = data.get("name")
    notes = data.get("notes", "")
    if not strategy_id or not name:
        return jsonify({"error": "strategy_id and name required"}), 400
    try:
        from orchestrator import _now
        from orchestrator.ledger import _emit

        with ledger() as conn:
            cur = conn.execute(
                "SELECT stage FROM strategies WHERE strategy_id = ?", (strategy_id,)
            ).fetchone()
            if not cur:
                return jsonify({"error": "strategy not found"}), 404
            if cur["stage"] != "live_pending_signoff":
                return jsonify({"error": f"strategy in stage '{cur['stage']}', not 'live_pending_signoff'"}), 400
            conn.execute(
                """UPDATE strategies SET stage = 'live_real',
                   human_signed_off_by = ?, human_signed_off_at = ?, stage_entered_at = ?
                   WHERE strategy_id = ?""",
                (name, _now(), _now(), strategy_id),
            )
            conn.execute(
                """INSERT INTO transitions (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning)
                   VALUES ('strategy', ?, 'live_pending_signoff', 'live_real', ?, ?, ?)""",
                (strategy_id, f"human:{name}", _now(), notes),
            )
        _emit("human.signoff", name, strategy_id, {"reason": notes})
        _emit("transition.stage_changed", "human", strategy_id,
              {"old_stage": "live_pending_signoff", "new_stage": "live_real"})
        return jsonify({"ok": True, "strategy_id": strategy_id, "stage": "live_real"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ---------------------------------------------------------------------------
# Route registration — _ROUTES maps paths to the inlined functions above.
# ---------------------------------------------------------------------------

_ROUTES: list[tuple[str, str, tuple[str, ...]]] = [
    ("/api/state",              "api_state",       ("GET",)),
    ("/api/transitions",        "api_transitions", ("GET",)),
    ("/api/sessions",           "api_sessions",    ("GET",)),
    ("/api/rejections",         "api_rejections",  ("GET",)),
    ("/api/paper-pnl",          "api_paper_pnl",   ("GET",)),
    ("/api/paper-portfolio",    "api_paper_portfolio", ("GET",)),
    ("/api/force-tick",         "api_force_tick",  ("POST",)),
    ("/api/human-approve-live", "api_human_approve", ("POST",)),
    ("/api/strategy/<strategy_id>", "api_strategy_detail", ("GET",)),
    ("/api/signal/<signal_id>",     "api_signal_detail",   ("GET",)),
]

# Local function lookup avoids importing the now-removed dashboard_legacy module.
_LOCAL = {
    "api_state": api_state,
    "api_transitions": api_transitions,
    "api_sessions": api_sessions,
    "api_rejections": api_rejections,
    "api_paper_pnl": api_paper_pnl,
    "api_paper_portfolio": api_paper_portfolio,
    "api_force_tick": api_force_tick,
    "api_human_approve": api_human_approve,
    "api_strategy_detail": api_strategy_detail,
    "api_signal_detail": api_signal_detail,
}


def _register(bp: Blueprint) -> None:
    for path, fn_name, methods in _ROUTES:
        fn = _LOCAL[fn_name]
        bp.add_url_rule(
            path,
            endpoint=fn_name,
            view_func=fn,
            methods=list(methods),
        )


_register(bp)


# ---------------------------------------------------------------------------
# Routes not present in dashboard_legacy; implemented inline to keep the
# blueprint surface complete and the legacy clients unbroken.
# ---------------------------------------------------------------------------

@bp.route("/api/killed-sessions")
def api_killed_sessions():
    """Strategies in the 'killed' stage, most-recently-killed first."""
    with ledger() as conn:
        rows = conn.execute(
            """SELECT strategy_id, strategy_name, parent_signal_id, stage,
                      stage_entered_at, oos_sharpe, paper_pnl_usd
               FROM strategies
               WHERE stage = 'killed'
               ORDER BY stage_entered_at DESC"""
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@bp.route("/api/kill-session", methods=["POST"])
def api_kill_session():
    """Move a strategy to the 'killed' stage. Body: {strategy_id}."""
    from orchestrator import _now
    data = request.get_json(force=True, silent=True) or {}
    strategy_id = data.get("strategy_id")
    if not strategy_id:
        return jsonify({"error": "strategy_id required"}), 400
    with ledger() as conn:
        row = conn.execute(
            "SELECT stage FROM strategies WHERE strategy_id = ?", (strategy_id,)
        ).fetchone()
        if not row:
            return jsonify({"error": "strategy not found"}), 404
        conn.execute(
            "UPDATE strategies SET stage = 'killed', stage_entered_at = ? WHERE strategy_id = ?",
            (_now(), strategy_id),
        )
        conn.execute(
            """INSERT INTO transitions
               (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning)
               VALUES ('strategy', ?, ?, 'killed', 'human:dashboard', ?, 'Killed via dashboard')""",
            (strategy_id, row["stage"], _now()),
        )
    return jsonify({"ok": True, "strategy_id": strategy_id, "stage": "killed"})


@bp.route("/api/strategy/<strategy_id>/equity-history")
def api_strategy_equity_history(strategy_id):
    """Paper fill history for a strategy (equity curve data)."""
    with ledger() as conn:
        row = conn.execute(
            "SELECT strategy_id FROM strategies WHERE strategy_id = ?", (strategy_id,)
        ).fetchone()
        if not row:
            return jsonify({"error": "strategy not found"}), 404
        fills = conn.execute(
            """SELECT filled_at, pnl_contribution_usd
               FROM paper_fills
               WHERE strategy_id = ?
               ORDER BY filled_at""",
            (strategy_id,),
        ).fetchall()
    return jsonify({"strategy_id": strategy_id, "fills": [dict(r) for r in fills]})
