import sys
import importlib
from flask import Blueprint, render_template, request

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("strategies", __name__)

STAGES = ["backtested", "paper_trading", "live_simulated",
          "live_pending_signoff", "live_real", "paused", "killed"]


def _signals():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT signal_id, researcher_id, status, created_at FROM signals "
            "ORDER BY created_at DESC LIMIT 200"
        )]


def _strategies(stage=None):
    with L.ledger() as conn:
        if stage:
            rows = conn.execute(
                "SELECT strategy_id, strategy_name, stage, oos_sharpe, walk_forward_sharpe, "
                "       paper_pnl_usd, paper_sharpe, paper_days_completed "
                "FROM strategies WHERE stage=? ORDER BY stage_entered_at DESC", (stage,)
            )
        else:
            rows = conn.execute(
                "SELECT strategy_id, strategy_name, stage, oos_sharpe, walk_forward_sharpe, "
                "       paper_pnl_usd, paper_sharpe, paper_days_completed "
                "FROM strategies ORDER BY stage_entered_at DESC"
            )
        return [dict(r) for r in rows]


def _rejections():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT category, COUNT(*) c FROM rejections GROUP BY category ORDER BY c DESC"
        )]


@bp.route("/strategies")
def strategies():
    stage = request.args.get("stage") or None
    return render_template("strategies.html",
        active_page="strategies",
        stage=stage, stages=STAGES,
        signals=_signals(),
        strategies=_strategies(stage),
        rejections=_rejections(),
    )
