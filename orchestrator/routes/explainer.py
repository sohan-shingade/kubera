from flask import Blueprint, render_template
import sys
import importlib
import json
from pathlib import Path

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("explainer", __name__)

_STORY_JSON_PATH = Path(__file__).resolve().parent.parent / "static" / "explainer" / "story.json"


def _load_story_json() -> str:
    try:
        return _STORY_JSON_PATH.read_text()
    except FileNotFoundError:
        return '{"scenes": []}'


@bp.route("/explainer")
def explainer():
    from orchestrator.routes.cockpit import (
        pipeline_counts_full, _funnel_conversions, token_cost_summary,
    )
    with L.ledger() as conn:
        rules = [dict(r) for r in conn.execute(
            "SELECT rule_id, min_oos_sharpe, min_paper_sharpe, min_paper_days AS min_days "
            "FROM promotion_rules")]
        agent_rows = [dict(r) for r in conn.execute(
            "SELECT agent_id, role, active FROM agents WHERE active=1 "
            "ORDER BY role, agent_id")]
    # Live snapshot — turns the explainer into something concrete instead
    # of an abstract diagram. Quants compare numbers to the chrome above.
    live_counts = pipeline_counts_full(L.LEDGER_PATH)
    funnel = _funnel_conversions(L.LEDGER_PATH)
    cost = token_cost_summary(L.LEDGER_PATH)
    sample_counts = {s: 0 for s in
        ["backtested","paper_trading","live_simulated","live_pending_signoff",
         "live_real","paused","killed"]}
    return render_template("explainer.html", active_page="explainer",
        rules=rules, sample_counts=sample_counts,
        live_counts=live_counts, funnel=funnel, cost=cost,
        agent_rows=agent_rows,
        story_json=_load_story_json())
