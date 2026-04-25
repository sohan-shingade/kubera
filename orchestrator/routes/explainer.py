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
    with L.ledger() as conn:
        rules = [dict(r) for r in conn.execute(
            "SELECT rule_id, min_oos_sharpe, min_paper_sharpe, min_paper_days AS min_days "
            "FROM promotion_rules")]
    sample_counts = {s: 0 for s in
        ["backtested","paper_trading","live_simulated","live_pending_signoff",
         "live_real","paused","killed"]}
    return render_template("explainer.html", active_page="explainer",
        rules=rules, sample_counts=sample_counts,
        story_json=_load_story_json())
