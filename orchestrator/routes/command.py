import sys
import importlib

from flask import Blueprint, jsonify, request

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("command", __name__)


@bp.route("/api/command", methods=["POST"])
def command():
    body = request.get_json(silent=True) or {}
    action = body.get("action")
    target = body.get("target")
    reason = body.get("reason") or ""

    if action == "approve":
        if not target:
            return jsonify(ok=False, error="target required"), 400
        with L.ledger() as conn:
            row = conn.execute(
                "SELECT stage FROM strategies WHERE strategy_id=?", (target,)
            ).fetchone()
        if not row:
            return jsonify(ok=False, error="unknown strategy"), 404
        if row["stage"] != "live_pending_signoff":
            return jsonify(ok=False, error=f"not eligible: stage={row['stage']}"), 409
        L.human_approve_live(None, target, operator="human", reason=reason)
        return jsonify(ok=True, action="approve", target=target)

    if action == "kill":
        if not target:
            return jsonify(ok=False, error="target required"), 400
        L.kill_session(None, target, reason=reason or "manual", by="human")
        return jsonify(ok=True, action="kill", target=target)

    if action == "pause":
        if not target:
            return jsonify(ok=False, error="target required"), 400
        with L.ledger() as conn:
            row = conn.execute(
                "SELECT stage FROM strategies WHERE strategy_id=?", (target,)
            ).fetchone()
        if not row:
            return jsonify(ok=False, error="unknown strategy"), 404
        current_stage = row["stage"]
        L.promote_strategy_stage(L.LEDGER_PATH, target, current_stage, "paused", "human")
        return jsonify(ok=True)

    if action == "resume":
        if not target:
            return jsonify(ok=False, error="target required"), 400
        L.promote_strategy_stage(L.LEDGER_PATH, target, "paused", "paper_trading", "human")
        return jsonify(ok=True)

    if action == "halt":
        importlib.import_module("orchestrator.scheduler")
        SCH = sys.modules["orchestrator.scheduler"]
        SCH.FIRM_ROOT.mkdir(parents=True, exist_ok=True)
        SCH.halt_firm()
        return jsonify(ok=True)

    if action == "resume-firm":
        importlib.import_module("orchestrator.scheduler")
        SCH = sys.modules["orchestrator.scheduler"]
        SCH.resume_firm()
        return jsonify(ok=True)

    if action == "force-tick":
        try:
            importlib.import_module("orchestrator.scheduler")
            SCH = sys.modules["orchestrator.scheduler"]
            SCH.force_tick()
            return jsonify(ok=True)
        except Exception as e:
            return jsonify(ok=False, error=str(e)), 503

    return jsonify(ok=False, error="unknown action"), 400
