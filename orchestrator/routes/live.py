import sys
import importlib
from flask import Blueprint, render_template

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("live", __name__)


def _live_real():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT strategy_id, strategy_name, live_capital_usd, live_pnl_usd, "
            "       live_venue, live_positions_json, live_drawdown_pct "
            "FROM strategies WHERE stage='live_real'"
        )]


def _pending_signoff():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT strategy_id, strategy_name, paper_sharpe, oos_sharpe, paper_days_completed "
            "FROM strategies WHERE stage='live_pending_signoff' "
            "ORDER BY COALESCE(paper_sharpe, 0) DESC"
        )]


def _closest_in_livesim(limit=5):
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT strategy_id, strategy_name, paper_sharpe, oos_sharpe, paper_days_completed "
            "FROM strategies WHERE stage='live_simulated' "
            "ORDER BY COALESCE(paper_sharpe, 0) DESC LIMIT ?", (limit,)
        )]


def _thresholds():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT rule_id, min_oos_sharpe, min_paper_sharpe, min_paper_days AS min_days "
            "FROM promotion_rules"
        )]


@bp.route("/live")
def live():
    live_real = _live_real()
    if live_real:
        return render_template("live_populated.html", active_page="live",
            live_real=live_real)
    return render_template("live_empty.html", active_page="live",
        pending=_pending_signoff(),
        livesim=_closest_in_livesim(5),
        thresholds=_thresholds(),
    )
