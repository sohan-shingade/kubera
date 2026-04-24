from flask import Blueprint, render_template
from datetime import datetime, timedelta, timezone
import sys
import importlib

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("agents", __name__)


def _roster():
    today = datetime.now(timezone.utc).date().isoformat() + "T00:00:00Z"
    with L.ledger() as conn:
        rows = conn.execute(
            "SELECT a.agent_id, a.role, a.active, a.daily_token_budget, a.daily_signal_quota, "
            "       COALESCE(SUM(CASE WHEN s.created_at>=? THEN 1 ELSE 0 END),0) submitted_today, "
            "       COALESCE((SELECT COUNT(*) FROM sessions se WHERE se.agent_id=a.agent_id AND se.ended_at IS NULL),0) in_flight "
            "FROM agents a LEFT JOIN signals s ON s.researcher_id = a.agent_id "
            "GROUP BY a.agent_id ORDER BY a.role, a.agent_id",
            (today,),
        )
        agents = [dict(r) for r in rows]
        # 24h sparkline: sessions per hour for the last 24h
        since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        for a in agents:
            bars = conn.execute(
                "SELECT CAST(strftime('%H', started_at) AS INTEGER) h, COUNT(*) c "
                "FROM sessions WHERE agent_id=? AND started_at >= ? GROUP BY h",
                (a["agent_id"], since)).fetchall()
            series = [0]*24
            for b in bars:
                series[b["h"]] = b["c"]
            a["sparkline_series"] = series
    return agents


@bp.route("/agents")
def agents():
    return render_template("agents.html", active_page="agents", agents=_roster())
