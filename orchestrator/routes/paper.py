import sys
import importlib
from flask import Blueprint, render_template

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("paper", __name__)


def _portfolio():
    with L.ledger() as conn:
        r = conn.execute(
            "SELECT COUNT(*) active, COALESCE(SUM(initial_capital_usd),0) init, "
            "       COALESCE(SUM(paper_pnl_usd),0) pnl "
            "FROM strategies WHERE stage IN ('paper_trading','live_simulated')"
        ).fetchone()
    d = dict(r)
    d["equity"] = d["init"] + d["pnl"]
    d["pnl_pct"] = (d["pnl"] / d["init"] * 100.0) if d["init"] else 0.0
    return d


def _paper_strategies():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT strategy_id, strategy_name, stage, initial_capital_usd, "
            "       paper_pnl_usd, paper_sharpe, paper_days_completed, venue_paper_id "
            "FROM strategies WHERE stage IN ('paper_trading','live_simulated') "
            "ORDER BY COALESCE(paper_pnl_usd, -999999) DESC"
        )]


def _killed_sessions():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT killed_at, COALESCE(session_key, CAST(session_id AS TEXT)) session_id, "
            "       agent_id, reason, killed_by "
            "FROM sessions WHERE ended_at IS NOT NULL AND kill_reason IS NOT NULL "
            "ORDER BY killed_at DESC LIMIT 50"
        )]


def _pnl_series():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT t, pnl FROM paper_pnl_aggregate ORDER BY t ASC"
        )]


@bp.route("/paper")
def paper():
    return render_template("paper.html", active_page="paper",
        portfolio=_portfolio(),
        strategies=_paper_strategies(),
        killed=_killed_sessions(),
        pnl_series=_pnl_series(),
    )
