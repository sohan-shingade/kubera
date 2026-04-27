"""Cockpit zones — fragment-rendered partials for the redesigned home page.

Each zone is its own htmx-polled fragment. Pure-logic helpers (cycle state,
token cost) are kept in this module so they can be unit-tested without
hitting Flask. Spec: docs/superpowers/specs/2026-04-26-home-redesign-cockpit.md.
"""
from __future__ import annotations

import importlib
import sqlite3
from orchestrator import db
import sys
from pathlib import Path

from flask import Blueprint, render_template, request

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("cockpit", __name__)


@bp.route("/partials/cockpit/_ping")
def _ping():
    return "pong"


# Repo firm directory; tests monkeypatch this when needed.
FIRM_ROOT = Path(__file__).resolve().parent.parent.parent / "firm"


_ROLE_TO_STATE = {
    "researcher": "RESEARCHING",
    "qsd":        "REVIEWING",
    "reviewer":   "REVIEWING",
    "tech":       "IMPLEMENTING",
    "qt":         "IMPLEMENTING",
}

# Precedence order (highest first). Used to pick a single state when
# multiple roles have in-flight sessions simultaneously.
_STATE_ORDER = ["RESEARCHING", "REVIEWING", "IMPLEMENTING"]


def derive_cycle_state(ledger_path: str) -> str:
    """Return one of: HALTED, AWAITING SIGNOFF, RESEARCHING, REVIEWING,
    IMPLEMENTING, TRADING, IDLE.

    Precedence: HALTED > AWAITING SIGNOFF > role-derived activity > IDLE.
    """
    if (FIRM_ROOT / "HALT").exists():
        return "HALTED"

    con = db.connect(ledger_path)
    try:
        # Pending signoff overrides any activity below.
        n_pending = con.execute(
            "SELECT COUNT(*) FROM strategies WHERE stage='live_pending_signoff'"
        ).fetchone()[0]
        if n_pending > 0:
            return "AWAITING SIGNOFF"

        # In-flight sessions, by role.
        roles_in_flight = {
            r[0] for r in con.execute(
                "SELECT DISTINCT role FROM sessions WHERE ended_at IS NULL "
                "AND datetime(started_at) >= datetime('now','-1 hour')"
            ).fetchall()
        }
        states = {_ROLE_TO_STATE.get(r) for r in roles_in_flight}
        states.discard(None)
        for s in _STATE_ORDER:
            if s in states:
                return s

        # No agent in flight — but maybe trading.
        # TRADING: at least one paper strategy ticked recently. Use
        # `last_paper_poll_ts` (updated each tick on /paper) as a proxy.
        n_recent = con.execute(
            "SELECT COUNT(*) FROM strategies "
            "WHERE last_paper_poll_ts IS NOT NULL "
            "  AND datetime(last_paper_poll_ts) >= datetime('now','-2 minute')"
        ).fetchone()[0]
        if n_recent > 0:
            return "TRADING"

        return "IDLE"
    finally:
        con.close()


# USD per token. Order-of-magnitude estimate (Sonnet 4.5 input/output
# blended). Tune in this single constant — every ratio downstream uses it.
TOKEN_COST_USD = 0.000003


def token_cost_summary(ledger_path: str) -> dict:
    """{today,week,inception}_{tokens,cost_usd} + per-accepted-signal +
    per-promoted-strat USD ratios."""
    con = db.connect(ledger_path)
    try:
        def sum_tokens(window_hours: int | None) -> int:
            if window_hours is None:
                row = con.execute(
                    "SELECT COALESCE(SUM(tokens_used),0) FROM sessions"
                ).fetchone()
            else:
                row = con.execute(
                    "SELECT COALESCE(SUM(tokens_used),0) FROM sessions "
                    "WHERE datetime(started_at) >= datetime('now', ?)",
                    (f"-{window_hours} hour",),
                ).fetchone()
            return int(row[0] or 0)

        today = sum_tokens(24)
        week = sum_tokens(24 * 7)
        inception = sum_tokens(None)
        n_approved = con.execute(
            "SELECT COUNT(*) FROM signals WHERE status='approved'"
        ).fetchone()[0]
        n_promoted = con.execute(
            "SELECT COUNT(*) FROM strategies WHERE stage IN "
            "('paper_trading','live_simulated','live_pending_signoff','live_real')"
        ).fetchone()[0]

        def usd(t: int) -> float:
            return round(t * TOKEN_COST_USD, 2)

        per_acc = round((inception * TOKEN_COST_USD) / n_approved, 2) if n_approved else None
        per_prm = round((inception * TOKEN_COST_USD) / n_promoted, 2) if n_promoted else None

        return {
            "today_tokens": today,
            "today_cost_usd": usd(today),
            "week_tokens": week,
            "week_cost_usd": usd(week),
            "inception_tokens": inception,
            "inception_cost_usd": usd(inception),
            "per_accepted_signal_usd": per_acc,
            "per_promoted_strat_usd": per_prm,
        }
    finally:
        con.close()


def _format_tokens(n: int) -> str:
    """427000 → '427K'; 1_500_000 → '1.5M'; small numbers shown raw."""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{round(n / 1_000)}K"
    return str(n)


def _hero_context(ledger_path):
    """Bundle everything the hero template needs."""
    from orchestrator.routes.partials import _flint_paper_state
    from datetime import datetime, timezone

    portfolio, _ = _flint_paper_state()
    paper_equity = float(portfolio.get("equity", 0.0))
    paper_pnl_pct = float(portfolio.get("pnl_pct", 0.0))

    con = db.connect(ledger_path)
    try:
        n_signals_24h = con.execute(
            "SELECT COUNT(*) FROM signals "
            "WHERE datetime(created_at) >= datetime('now','-24 hour')"
        ).fetchone()[0]
        n_strategies = con.execute("SELECT COUNT(*) FROM strategies").fetchone()[0]
        n_pending = con.execute(
            "SELECT COUNT(*) FROM strategies WHERE stage='live_pending_signoff'"
        ).fetchone()[0]
        n_live_real = con.execute(
            "SELECT COUNT(*) FROM strategies WHERE stage='live_real'"
        ).fetchone()[0]
        live_equity = con.execute(
            "SELECT COALESCE(SUM(live_capital_usd),0) + COALESCE(SUM(live_pnl_usd),0) "
            "FROM strategies WHERE stage='live_real'"
        ).fetchone()[0] or 0.0
    finally:
        con.close()

    cost = token_cost_summary(ledger_path)
    cycle = derive_cycle_state(ledger_path)

    halted = cycle == "HALTED"
    pending_state = n_pending > 0

    # Top performer in paper book — used as hero callout for the
    # first-time viewer. Pull from the same Flint-backed source so PnL
    # matches what TRADING BOOK shows.
    top_strategy = None
    try:
        _, sessions = _flint_paper_state()
        if sessions:
            top = max(sessions, key=lambda s: float(s.get("paper_pnl_usd") or 0))
            if float(top.get("paper_pnl_usd") or 0) > 0:
                top_strategy = {
                    "strategy_id": top.get("strategy_id"),
                    "strategy_name": top.get("strategy_name") or "—",
                    "paper_pnl_usd": float(top.get("paper_pnl_usd") or 0),
                    "market": top.get("market"),
                }
    except Exception:
        pass

    return {
        "cycle": cycle,
        "now_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "paper_equity": paper_equity,
        "paper_pnl_pct": paper_pnl_pct,
        "live_equity": live_equity,
        "live_count": n_live_real,
        "tokens_24h_str": _format_tokens(int(cost["today_tokens"])),
        "cost_24h_usd": cost["today_cost_usd"],
        "n_signals_24h": n_signals_24h,
        "n_strategies": n_strategies,
        "n_pending": n_pending,
        "halted": halted,
        "pending_state": pending_state,
        "top_strategy": top_strategy,
    }


@bp.route("/partials/cockpit/hero")
def hero_partial():
    ctx = _hero_context(L.LEDGER_PATH)
    return render_template("partials/cockpit/hero.html", **ctx)


def pipeline_counts_full(ledger_path) -> dict:
    """Cumulative counts: each stage = total entities that EVER reached
    this stage (still here OR moved past it). Reads left→right as a
    funnel narrowing — matches the funnel summary directly below.
    Excludes rejected/archived dropouts."""
    con = db.connect(ledger_path)
    try:
        sig_total = con.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
        sig_passed_qsd = con.execute(
            "SELECT COUNT(*) FROM signals WHERE status IN "
            "('approved','in_implementation','live','archived')"
        ).fetchone()[0]
        # under_review = ever entered review (anything not still 'submitted')
        sig_reviewed = con.execute(
            "SELECT COUNT(*) FROM signals WHERE status != 'submitted'"
        ).fetchone()[0]
        n_strats = con.execute("SELECT COUNT(*) FROM strategies").fetchone()[0]
        n_paper = con.execute(
            "SELECT COUNT(*) FROM strategies WHERE stage IN "
            "('paper_trading','live_simulated','live_pending_signoff','live_real')"
        ).fetchone()[0]
        n_livesim = con.execute(
            "SELECT COUNT(*) FROM strategies WHERE stage IN "
            "('live_simulated','live_pending_signoff','live_real')"
        ).fetchone()[0]
        n_pending = con.execute(
            "SELECT COUNT(*) FROM strategies WHERE stage IN "
            "('live_pending_signoff','live_real')"
        ).fetchone()[0]
        n_real = con.execute(
            "SELECT COUNT(*) FROM strategies WHERE stage='live_real'"
        ).fetchone()[0]
    finally:
        con.close()
    return {
        "submit":               sig_total,
        "review":               sig_reviewed,
        "approved":             sig_passed_qsd,
        "backtested":           n_strats,
        "paper_trading":        n_paper,
        "live_simulated":       n_livesim,
        "live_pending_signoff": n_pending,
        "live_real":            n_real,
    }


def _last_transition(ledger_path):
    """Newest transition row, or None."""
    con = db.connect(ledger_path)
    try:
        r = con.execute(
            "SELECT entity_id, to_status, actor, occurred_at "
            "FROM transitions ORDER BY transition_id DESC LIMIT 1"
        ).fetchone()
        return None if r is None else {
            "entity_id": r[0], "to_status": r[1],
            "actor": r[2], "occurred_at": r[3],
        }
    finally:
        con.close()


def _funnel_conversions(ledger_path) -> dict:
    """Cumulative + step-by-step conversion rates for the firm's funnel.

    Quant first-time viewer reads this and immediately grasps where the
    pipeline narrows. e.g. "27 submitted → 12 approved (44%) → 12
    backtested (100%) → 9 paper (75%) → 0 livesim (0%)".
    """
    import sqlite3
    con = db.connect(ledger_path)
    try:
        sig_total = con.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
        sig_rejected = con.execute(
            "SELECT COUNT(*) FROM signals WHERE status='rejected'"
        ).fetchone()[0]
        # Approved-or-past (anything that cleared QSD).
        sig_passed = con.execute(
            "SELECT COUNT(*) FROM signals WHERE status IN "
            "('approved','in_implementation','live','archived')"
        ).fetchone()[0]
        n_strats = con.execute("SELECT COUNT(*) FROM strategies").fetchone()[0]
        n_paper = con.execute(
            "SELECT COUNT(*) FROM strategies WHERE stage IN "
            "('paper_trading','live_simulated','live_pending_signoff','live_real')"
        ).fetchone()[0]
        n_livesim = con.execute(
            "SELECT COUNT(*) FROM strategies WHERE stage IN "
            "('live_simulated','live_pending_signoff','live_real')"
        ).fetchone()[0]
        n_real = con.execute(
            "SELECT COUNT(*) FROM strategies WHERE stage='live_real'"
        ).fetchone()[0]
    finally:
        con.close()
    def pct(num, denom):
        return round(100.0 * num / denom, 1) if denom else None
    return {
        "submitted":     sig_total,
        "passed_qsd":    sig_passed,
        "rejected":      sig_rejected,
        "strategies":    n_strats,
        "paper":         n_paper,
        "livesim":       n_livesim,
        "live_real":     n_real,
        "qsd_pass_rate":     pct(sig_passed, sig_total),
        "tech_yield":        pct(n_strats, sig_passed),
        "paper_promote":     pct(n_paper, n_strats),
        "livesim_promote":   pct(n_livesim, n_paper),
        "real_promote":      pct(n_real, n_livesim),
    }


@bp.route("/partials/cockpit/pipeline_spine")
def pipeline_spine_partial():
    counts = pipeline_counts_full(L.LEDGER_PATH)
    last = _last_transition(L.LEDGER_PATH)
    funnel = _funnel_conversions(L.LEDGER_PATH)
    return render_template("partials/cockpit/pipeline_spine.html",
                           counts=counts, last=last, funnel=funnel)


def _format_elapsed(started_at: str) -> str:
    """ISO-8601 timestamp → 'M:SS' or 'H:MM:SS' elapsed string."""
    from datetime import datetime, timezone
    ts = started_at.replace("Z", "+00:00")
    started = datetime.fromisoformat(ts)
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    secs = int((datetime.now(timezone.utc) - started).total_seconds())
    if secs < 0:
        secs = 0
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def _now_playing_context(ledger_path):
    """Most recent in-flight session, or last completed if none in flight."""
    con = db.connect(ledger_path)
    try:
        in_flight = con.execute(
            "SELECT session_id, role, agent_id, started_at "
            "FROM sessions WHERE ended_at IS NULL "
            "ORDER BY datetime(started_at) DESC LIMIT 1"
        ).fetchone()
        if in_flight:
            return {"in_flight": True, "row": {
                "sid": in_flight[0], "role": in_flight[1],
                "agent_id": in_flight[2], "started_at": in_flight[3],
                "elapsed": _format_elapsed(in_flight[3]),
            }}
        last = con.execute(
            "SELECT session_id, role, agent_id, started_at, ended_at "
            "FROM sessions WHERE ended_at IS NOT NULL "
            "ORDER BY datetime(ended_at) DESC LIMIT 1"
        ).fetchone()
        if last:
            return {"in_flight": False, "row": {
                "sid": last[0], "role": last[1], "agent_id": last[2],
                "started_at": last[3], "ended_at": last[4],
            }}
        return {"in_flight": False, "row": None}
    finally:
        con.close()


def _agents_live_context(ledger_path):
    """List of {agent_id, role, state} — one per agent."""
    con = db.connect(ledger_path)
    try:
        agents = con.execute(
            "SELECT agent_id, role FROM agents WHERE active=1 "
            "ORDER BY role, agent_id"
        ).fetchall()
        in_flight = {
            r[0] for r in con.execute(
                "SELECT DISTINCT agent_id FROM sessions WHERE ended_at IS NULL"
            ).fetchall()
        }
        return [{
            "agent_id": a[0],
            "role": a[1],
            "state": "active" if a[0] in in_flight else "idle",
        } for a in agents]
    finally:
        con.close()


@bp.route("/partials/cockpit/now_playing")
def now_playing_partial():
    ctx = _now_playing_context(L.LEDGER_PATH)
    return render_template("partials/cockpit/now_playing.html", **ctx)


@bp.route("/partials/cockpit/agents_live")
def agents_live_partial():
    agents = _agents_live_context(L.LEDGER_PATH)
    return render_template("partials/cockpit/agents_live.html", agents=agents)


def _live_strategies(ledger_path):
    con = db.connect(ledger_path)
    try:
        rows = [dict(zip(["strategy_id","strategy_name","stage",
                           "live_capital_usd","live_pnl_usd","live_sharpe",
                           "live_drawdown_pct","live_venue"], r))
                for r in con.execute(
            "SELECT strategy_id, strategy_name, stage, "
            "       COALESCE(live_capital_usd,0), COALESCE(live_pnl_usd,0), "
            "       live_sharpe, COALESCE(live_drawdown_pct,0), live_venue "
            "FROM strategies WHERE stage='live_real' "
            "ORDER BY created_at DESC")]
        return rows
    finally:
        con.close()


@bp.route("/partials/cockpit/trading_book")
def trading_book_partial():
    from orchestrator.routes.partials import _flint_paper_state
    paper_portfolio, paper_sessions = _flint_paper_state()
    paper_sessions = sorted(paper_sessions,
        key=lambda s: float(s.get("paper_pnl_usd") or 0), reverse=True)
    live = _live_strategies(L.LEDGER_PATH)
    live_total_capital = sum(float(r["live_capital_usd"] or 0) for r in live)
    live_total_pnl = sum(float(r["live_pnl_usd"] or 0) for r in live)
    return render_template(
        "partials/cockpit/trading_book.html",
        paper_portfolio=paper_portfolio,
        paper_sessions=paper_sessions,
        live=live,
        live_total_capital=live_total_capital,
        live_total_pnl=live_total_pnl,
    )


SIGNAL_STATUSES = ["all", "submitted", "under_review", "approved",
                   "rejected", "in_implementation", "live", "archived"]

STRATEGY_STAGES = ["all", "backtested", "paper_trading", "live_simulated",
                   "live_pending_signoff", "live_real", "paused", "killed"]


@bp.route("/partials/cockpit/signals_all")
def signals_all_partial():
    status = request.args.get("status") or None
    con = db.connect(L.LEDGER_PATH)
    try:
        if status and status != "all":
            rows = [dict(zip(["signal_id","researcher_id","status","created_at"], r))
                    for r in con.execute(
                "SELECT signal_id, researcher_id, status, created_at "
                "FROM signals WHERE status=? "
                "ORDER BY datetime(created_at) DESC", (status,))]
        else:
            rows = [dict(zip(["signal_id","researcher_id","status","created_at"], r))
                    for r in con.execute(
                "SELECT signal_id, researcher_id, status, created_at "
                "FROM signals ORDER BY datetime(created_at) DESC")]
    finally:
        con.close()
    return render_template("partials/cockpit/signals_all.html",
        signals=rows, status=status, statuses=SIGNAL_STATUSES)


@bp.route("/partials/cockpit/strategies_all")
def strategies_all_partial():
    stage = request.args.get("stage") or None
    from orchestrator.routes.partials import _flint_paper_state
    con = db.connect(L.LEDGER_PATH)
    try:
        if stage and stage != "all":
            rows = [dict(zip(["strategy_id","strategy_name","stage",
                              "oos_sharpe","paper_sharpe","paper_pnl_usd",
                              "paper_days_completed","venue_paper_id"], r))
                    for r in con.execute(
                "SELECT strategy_id, strategy_name, stage, oos_sharpe, "
                "       paper_sharpe, paper_pnl_usd, paper_days_completed, "
                "       venue_paper_id "
                "FROM strategies WHERE stage=? "
                "ORDER BY datetime(stage_entered_at) DESC", (stage,))]
        else:
            rows = [dict(zip(["strategy_id","strategy_name","stage",
                              "oos_sharpe","paper_sharpe","paper_pnl_usd",
                              "paper_days_completed","venue_paper_id"], r))
                    for r in con.execute(
                "SELECT strategy_id, strategy_name, stage, oos_sharpe, "
                "       paper_sharpe, paper_pnl_usd, paper_days_completed, "
                "       venue_paper_id "
                "FROM strategies ORDER BY datetime(stage_entered_at) DESC")]
    finally:
        con.close()
    # Overlay Flint PnL like home_strategies does.
    try:
        _, sessions = _flint_paper_state()
        by_venue = {s.get("venue_paper_id"): s for s in sessions
                    if s.get("venue_paper_id")}
    except Exception:
        by_venue = {}
    for r in rows:
        v = r.get("venue_paper_id")
        if v and v in by_venue:
            fs = by_venue[v]
            r["paper_pnl_usd"] = fs.get("paper_pnl_usd")
            if fs.get("paper_sharpe") is not None:
                r["paper_sharpe"] = fs.get("paper_sharpe")
            if fs.get("paper_days_completed") is not None:
                r["paper_days_completed"] = fs.get("paper_days_completed")

    return render_template("partials/cockpit/strategies_all.html",
        strategies=rows, stage=stage, stages=STRATEGY_STAGES)


@bp.route("/partials/cockpit/recent_activity")
def recent_activity_partial():
    """Last 15 transitions — read directly from `transitions` table.
    Distinct from `_audit_recent` (which reads `events_log`); the cockpit
    surfaces transitions because that's where the firm's pipeline-progression
    signal lives."""
    con = db.connect(L.LEDGER_PATH)
    try:
        events = [dict(zip(
            ["entity_id", "to_status", "actor", "occurred_at", "from_status"], r))
            for r in con.execute(
            "SELECT entity_id, to_status, actor, occurred_at, from_status "
            "FROM transitions ORDER BY transition_id DESC LIMIT 15")]
    finally:
        con.close()
    return render_template("partials/cockpit/recent_activity.html",
                           events=events)


@bp.route("/partials/cockpit/rejections")
def rejections_partial():
    from orchestrator.routes.partials import _recent_rejections
    rows, counts = _recent_rejections(12)
    return render_template("partials/cockpit/rejections.html",
                           rows=rows, category_counts=counts)


@bp.route("/partials/cockpit/cost_ledger")
def cost_ledger_partial():
    cost = token_cost_summary(L.LEDGER_PATH)
    cost["today_str"] = _format_tokens(int(cost["today_tokens"]))
    cost["week_str"] = _format_tokens(int(cost["week_tokens"]))
    cost["inception_str"] = _format_tokens(int(cost["inception_tokens"]))
    return render_template("partials/cockpit/cost_ledger.html", **cost)
