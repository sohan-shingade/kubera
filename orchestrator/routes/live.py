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
    """Top N strategies closest to a promotion event.

    Ranks union of paper_trading + live_simulated by a readiness score:
    `min(paper_sharpe / target_sharpe, 1) * 0.5 +
     min(paper_days_completed / target_days, 1) * 0.5`.

    Targets are pulled from the active promotion_rules so this stays
    in sync with the SQL knobs the operator tunes. paper_trading rows
    target the paper→livesim gate; live_simulated rows target the
    livesim→pending gate.

    The /live "CLOSEST IN PAPER" panel was previously empty whenever
    no strategy had advanced to live_simulated yet — which is the POC's
    starting state. Showing paper_trading rows ranked by readiness
    gives the operator a real "next to promote" list.
    """
    with L.ledger() as conn:
        rules = {r["rule_id"]: dict(r) for r in conn.execute(
            "SELECT rule_id, min_paper_sharpe, min_paper_days "
            "FROM promotion_rules WHERE active=1")}
        rows = [dict(r) for r in conn.execute(
            "SELECT strategy_id, strategy_name, stage, paper_sharpe, "
            "       oos_sharpe, paper_pnl_usd, paper_days_completed "
            "FROM strategies WHERE stage IN ('paper_trading','live_simulated')"
        )]
    p2l = rules.get("paper_to_livesim", {})
    l2p = rules.get("livesim_to_pending", {})
    target_sharpe_p2l = float(p2l.get("min_paper_sharpe") or 1.0)
    target_days_p2l = float(p2l.get("min_paper_days") or 7)
    target_sharpe_l2p = float(l2p.get("min_paper_sharpe") or 1.0)
    target_days_l2p = float(l2p.get("min_paper_days") or 14)

    def score(r):
        if r["stage"] == "paper_trading":
            ts, td = target_sharpe_p2l, target_days_p2l
        else:
            ts, td = target_sharpe_l2p, target_days_l2p
        s = min((r.get("paper_sharpe") or 0) / ts, 1.0) if ts else 0.0
        d = min((r.get("paper_days_completed") or 0) / td, 1.0) if td else 0.0
        return 0.5 * s + 0.5 * d

    for r in rows:
        r["readiness"] = round(score(r), 3)
        r["next_gate"] = "livesim" if r["stage"] == "paper_trading" else "pending"
    rows.sort(key=lambda r: r["readiness"], reverse=True)
    return rows[:limit]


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
