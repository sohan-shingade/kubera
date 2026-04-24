"""Preserved /api/* endpoints from dashboard_legacy.py.

These are re-exported as a Flask blueprint so external tooling (the `kub`
CLI, any scripts) keeps working. Route handlers are the exact functions
from dashboard_legacy; we register them on a new blueprint instead of a
Flask app instance.

Three routes not present in dashboard_legacy are implemented directly here
because they did not exist in the original monolith:
  /api/killed-sessions      — strategies in the 'killed' stage
  /api/kill-session         — POST to kill a strategy
  /api/strategy/<id>/equity-history — placeholder (no equity table yet)
"""
from __future__ import annotations

from flask import Blueprint, jsonify, request

from orchestrator import dashboard_legacy as legacy
from orchestrator.ledger import ledger

bp = Blueprint("legacy_api", __name__)

_ROUTES: list[tuple[str, str, tuple[str, ...]]] = [
    ("/api/state",              "api_state",       ("GET",)),
    ("/api/transitions",        "api_transitions", ("GET",)),
    ("/api/sessions",           "api_sessions",    ("GET",)),
    ("/api/rejections",         "api_rejections",  ("GET",)),
    ("/api/paper-pnl",          "api_paper_pnl",   ("GET",)),
    ("/api/paper-portfolio",    "api_paper_portfolio", ("GET",)),
    ("/api/force-tick",         "api_force_tick",  ("POST",)),
    ("/api/human-approve-live", "api_human_approve", ("POST",)),
    ("/api/strategy/<strategy_id>",               "api_strategy_detail",        ("GET",)),
    ("/api/signal/<signal_id>",                   "api_signal_detail",          ("GET",)),
]


def _register(bp: Blueprint) -> None:
    for path, fn_name, methods in _ROUTES:
        fn = getattr(legacy, fn_name)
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
