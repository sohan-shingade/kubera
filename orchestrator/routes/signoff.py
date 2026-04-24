from flask import Blueprint, render_template, request, redirect, abort
import sys
import importlib

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("signoff", __name__)


@bp.route("/signoff/<strategy_id>", methods=["GET","POST"])
def signoff(strategy_id: str):
    with L.ledger() as conn:
        row = conn.execute(
            "SELECT * FROM strategies WHERE strategy_id=?", (strategy_id,)
        ).fetchone()
        if not row:
            abort(404)
        s = dict(row)
    if s["stage"] != "live_pending_signoff":
        return render_template("signoff.html", s=s, error="not eligible: "+s["stage"],
                               disclosures=_disclosures()), 409

    if request.method == "POST":
        confirm = (request.form.get("confirm_name") or "").strip()
        reason  = (request.form.get("reason") or "").strip()
        if confirm != strategy_id:
            return render_template("signoff.html", s=s, error="name does not match",
                                   disclosures=_disclosures()), 400
        if not reason:
            return render_template("signoff.html", s=s, error="reason required",
                                   disclosures=_disclosures()), 400
        L.human_approve_live(None, strategy_id, operator="human", reason=reason)
        return redirect("/live", code=302)

    return render_template("signoff.html", s=s, error=None, disclosures=_disclosures())


def _disclosures():
    return [
        "This action deploys real capital on a live venue.",
        "The kill switch (HALT file) still applies after signoff.",
        "Drawdown limits and risk guards are configured per-strategy; verify before confirming.",
        "A log entry is written to the ledger with your reason and timestamp.",
    ]
