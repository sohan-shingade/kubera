from flask import Blueprint, render_template
import sys
import importlib

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("kiosk", __name__)


@bp.route("/kiosk")
def kiosk():
    from orchestrator.routes.partials import (_pipeline_counts, _sessions_in_flight,
                                              _agents_heartbeat)
    with L.ledger() as conn:
        has_live_real = conn.execute(
            "SELECT 1 FROM strategies WHERE stage='live_real' LIMIT 1").fetchone() is not None
        approvals = [dict(r) for r in conn.execute(
            "SELECT at, actor, target, payload FROM events_log "
            "WHERE type='human.signoff' ORDER BY at DESC LIMIT 5")]
        rejections = [dict(r) for r in conn.execute(
            "SELECT at, actor, target, payload FROM events_log "
            "WHERE type IN ('rejection.recorded','signal.reviewed') "
            "ORDER BY at DESC LIMIT 5")]
    return render_template("kiosk.html",
        counts=_pipeline_counts(),
        approvals=approvals,
        sessions=_sessions_in_flight(),
        heartbeat=_agents_heartbeat(),
        rejections=rejections,
        pnl=[], live_real=[], has_live_real=has_live_real)
