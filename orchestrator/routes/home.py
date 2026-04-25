# orchestrator/routes/home.py
from flask import Blueprint, render_template
from orchestrator.routes.partials import (
    _pipeline_counts, _vitals, _ticker, _sessions_in_flight, _agents_heartbeat,
    _HOME_STAGES, _agents_grouped_by_role,
    _paper_summary, _live_summary, _agents_roster_compact, _audit_recent,
    _recent_rejections,
)
import sys
import importlib

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("home", __name__)


@bp.route("/")
def home():
    with L.ledger() as conn:
        signals = [dict(r) for r in conn.execute(
            "SELECT signal_id, researcher_id, status, created_at "
            "FROM signals ORDER BY created_at DESC LIMIT 12")]
        strategies = [dict(r) for r in conn.execute(
            "SELECT strategy_id, strategy_name, stage, oos_sharpe, paper_sharpe, "
            "       paper_pnl_usd, paper_days_completed FROM strategies "
            "ORDER BY stage_entered_at DESC LIMIT 30")]
    paper_portfolio, paper_top5 = _paper_summary()
    rejections, rejection_counts = _recent_rejections(12)
    return render_template("home.html",
        active_page="home",
        counts=_pipeline_counts(),
        v=_vitals(),
        rows=_ticker(),
        sessions=_sessions_in_flight(),
        agents=_agents_heartbeat(),
        signals=signals,
        strategies=strategies,
        stage=None,
        stages=_HOME_STAGES,
        agent_groups=_agents_grouped_by_role(),
        paper_portfolio=paper_portfolio,
        paper_top5=paper_top5,
        live=_live_summary(),
        agents_roster=_agents_roster_compact(),
        audit_events=_audit_recent(15),
        rejections=rejections,
        rejection_counts=rejection_counts,
    )
