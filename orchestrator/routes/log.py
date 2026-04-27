from flask import Blueprint, render_template, request
import sys
import importlib

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("log", __name__)

FILTER_GROUPS = {
    "all":         [],
    "transitions": ["transition.stage_changed"],
    "sessions":    ["session.started","session.ended","session.killed"],
    "signoff":     ["human.signoff"],
    "rejections":  ["rejection.recorded","signal.reviewed"],
    "halt":        ["firm.halt","firm.resume"],
}

@bp.route("/log")
def log_view():
    group = request.args.get("group","all")
    type_q = request.args.get("type")
    types = [type_q] if type_q else FILTER_GROUPS.get(group, [])
    with L.ledger() as conn:
        if types:
            placeholders = ",".join(["?"]*len(types))
            rows = conn.execute(
                f"SELECT at, actor, type, target, payload FROM events_log "
                f"WHERE type IN ({placeholders}) ORDER BY at DESC LIMIT 500", types)
        else:
            rows = conn.execute(
                "SELECT at, actor, type, target, payload FROM events_log "
                "ORDER BY at DESC LIMIT 500")
        events = [dict(r) for r in rows]
    return render_template("log.html", active_page="log",
        events=events, group=group, groups=list(FILTER_GROUPS))
