from flask import Blueprint, render_template
from datetime import datetime, timedelta, timezone
import sys
import importlib

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("agents", __name__)


def _roster():
    """Roster with 24h activity counts. Window is last 24h (rolling), not
    "today UTC" — at 03 UTC the calendar-day filter shows 0 for everyone
    even when there's been recent activity. 24h is the more meaningful
    window for an autonomous firm."""
    with L.ledger() as conn:
        rows = conn.execute(
            "SELECT a.agent_id, a.role, a.active, a.daily_token_budget, "
            "       a.daily_signal_quota, "
            "       COALESCE((SELECT COUNT(*) FROM signals s "
            "                 WHERE s.researcher_id=a.agent_id "
            "                   AND datetime(s.created_at) >= datetime('now','-24 hour')),0) submitted_24h, "
            "       COALESCE((SELECT COUNT(*) FROM rejections rj "
            "                 WHERE rj.rejected_by=a.agent_id "
            "                   AND datetime(rj.rejected_at) >= datetime('now','-24 hour')),0) reviewed_24h, "
            "       COALESCE((SELECT COUNT(*) FROM rejections rj "
            "                 WHERE rj.target_id IN (SELECT signal_id FROM signals WHERE researcher_id=a.agent_id) "
            "                   AND datetime(rj.rejected_at) >= datetime('now','-24 hour')),0) own_rejected_24h, "
            "       COALESCE((SELECT SUM(tokens_used) FROM sessions se "
            "                 WHERE se.agent_id=a.agent_id "
            "                   AND datetime(se.started_at) >= datetime('now','-24 hour')),0) tokens_24h, "
            "       COALESCE((SELECT COUNT(*) FROM sessions se "
            "                 WHERE se.agent_id=a.agent_id AND se.ended_at IS NULL),0) in_flight "
            "FROM agents a "
            "WHERE a.active=1 "
            "ORDER BY a.role, a.agent_id"
        )
        agents = [dict(r) for r in rows]
        since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        for a in agents:
            bars = conn.execute(
                "SELECT CAST(strftime('%H', started_at) AS INTEGER) h, COUNT(*) c "
                "FROM sessions WHERE agent_id=? AND datetime(started_at) >= datetime('now','-24 hour') "
                "GROUP BY h",
                (a["agent_id"],)).fetchall()
            series = [0]*24
            for b in bars:
                series[b["h"]] = b["c"]
            a["sparkline_series"] = series
    return agents


@bp.route("/agents")
def agents():
    return render_template("agents.html", active_page="agents", agents=_roster())
