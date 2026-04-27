# orchestrator/routes/home.py
from flask import Blueprint, render_template
import sys
import importlib

from orchestrator import db

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("home", __name__)


@bp.route("/")
def home():
    from orchestrator.routes.cockpit import (
        _hero_context, pipeline_counts_full, _last_transition,
        _funnel_conversions,
        _now_playing_context, _agents_live_context,
        _live_strategies, token_cost_summary,
        SIGNAL_STATUSES, STRATEGY_STAGES, _format_tokens,
    )
    from orchestrator.routes.partials import (
        _flint_paper_state, _recent_rejections,
    )

    ledger_path = L.LEDGER_PATH
    hero = _hero_context(ledger_path)
    pipeline_counts = pipeline_counts_full(ledger_path)
    last_transition = _last_transition(ledger_path)
    funnel = _funnel_conversions(ledger_path)
    now_playing = _now_playing_context(ledger_path)
    agents = _agents_live_context(ledger_path)
    portfolio, sessions = _flint_paper_state()
    paper_sessions = sorted(sessions,
        key=lambda s: float(s.get("paper_pnl_usd") or 0), reverse=True)
    live = _live_strategies(ledger_path)
    live_total_capital = sum(float(r["live_capital_usd"] or 0) for r in live)
    live_total_pnl = sum(float(r["live_pnl_usd"] or 0) for r in live)
    con = db.connect(ledger_path)
    try:
        signals_all = [dict(zip(["signal_id", "researcher_id", "status", "created_at"], r))
                       for r in con.execute(
            "SELECT signal_id, researcher_id, status, created_at "
            "FROM signals ORDER BY datetime(created_at) DESC")]
        strategies_all = [dict(zip(["strategy_id", "strategy_name", "stage",
                                    "oos_sharpe", "paper_sharpe", "paper_pnl_usd",
                                    "paper_days_completed", "venue_paper_id"], r))
                          for r in con.execute(
            "SELECT strategy_id, strategy_name, stage, oos_sharpe, "
            "       paper_sharpe, paper_pnl_usd, paper_days_completed, "
            "       venue_paper_id "
            "FROM strategies ORDER BY datetime(stage_entered_at) DESC")]
        recent_transitions = [dict(zip(
            ["entity_id", "to_status", "actor", "occurred_at", "from_status"], r))
            for r in con.execute(
            "SELECT entity_id, to_status, actor, occurred_at, from_status "
            "FROM transitions ORDER BY transition_id DESC LIMIT 15")]
    finally:
        con.close()
    by_venue = {s.get("venue_paper_id"): s for s in sessions if s.get("venue_paper_id")}
    for r in strategies_all:
        v = r.get("venue_paper_id")
        if v and v in by_venue:
            fs = by_venue[v]
            r["paper_pnl_usd"] = fs.get("paper_pnl_usd")
            if fs.get("paper_sharpe") is not None:
                r["paper_sharpe"] = fs.get("paper_sharpe")
            if fs.get("paper_days_completed") is not None:
                r["paper_days_completed"] = fs.get("paper_days_completed")

    rejection_rows, rejection_counts = _recent_rejections(12)
    cost = token_cost_summary(ledger_path)
    cost["today_str"] = _format_tokens(int(cost["today_tokens"]))
    cost["week_str"] = _format_tokens(int(cost["week_tokens"]))
    cost["inception_str"] = _format_tokens(int(cost["inception_tokens"]))

    return render_template("home.html",
        active_page="home",
        # Hero
        **hero,
        # Pipeline
        counts=pipeline_counts,
        last=last_transition,
        funnel=funnel,
        # Now Playing
        in_flight=now_playing.get("in_flight"),
        row=now_playing.get("row"),
        # Agents Live
        agents=agents,
        # Trading book
        paper_portfolio=portfolio,
        paper_sessions=paper_sessions,
        live=live,
        live_total_capital=live_total_capital,
        live_total_pnl=live_total_pnl,
        # Signals · All / Strategies · All
        signals=signals_all,
        status=None,
        statuses=SIGNAL_STATUSES,
        strategies=strategies_all,
        stage=None,
        stages=STRATEGY_STAGES,
        # Recent / Rejections
        events=recent_transitions,
        rows=rejection_rows,
        category_counts=rejection_counts,
        # Cost ledger
        **cost,
    )
