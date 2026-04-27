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
        live_real = [dict(r) for r in conn.execute(
            "SELECT strategy_id, strategy_name, "
            "       COALESCE(live_capital_usd, 0) AS live_capital_usd, "
            "       COALESCE(live_pnl_usd, 0)     AS live_pnl_usd, "
            "       live_venue, live_drawdown_pct "
            "FROM strategies WHERE stage='live_real' "
            "ORDER BY live_capital_usd DESC LIMIT 5")]
        has_live_real = bool(live_real)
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
        pnl=[], live_real=live_real, has_live_real=has_live_real)
