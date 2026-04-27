import sys
import importlib
from flask import Blueprint, render_template

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("paper", __name__)


def _portfolio():
    """Read paper portfolio from Flint as source of truth.
    Flint's /api/v1/paper/portfolio has a known total_pnl=0 bug; we
    compute pnl ourselves by summing per_strategy paper_pnl_usd."""
    from orchestrator.routes.partials import _flint_paper_state
    p, sessions = _flint_paper_state()
    init = p.get("_initial") or 0.0
    pnl = sum(float(s.get("paper_pnl_usd") or 0) for s in sessions)
    return {
        "active":  p.get("active", 0),
        "init":    init,
        "pnl":     pnl,
        "equity":  init + pnl if init else p.get("equity", 0.0),
        "pnl_pct": (pnl / init * 100.0) if init else 0.0,
    }


def _paper_strategies():
    """Per-session detail keyed off Flint sessions (not Kubera columns).
    Sums equity = initial + pnl per Flint, sorts by PnL desc."""
    from orchestrator.routes.partials import _flint_paper_state
    p, sessions = _flint_paper_state()
    # If Flint reports 0 in its portfolio sum but per-session pnl is non-zero,
    # patch the global-portfolio view too so the hero numbers don't lie.
    p["pnl"] = sum(float(s.get("paper_pnl_usd") or 0) for s in sessions) or p.get("pnl", 0.0)
    p["equity"] = p.get("_initial") + p["pnl"] if p.get("_initial") else p.get("equity", 0.0)
    if p.get("_initial"):
        p["pnl_pct"] = (p["pnl"] / p["_initial"]) * 100.0
    return sorted(sessions, key=lambda s: float(s.get("paper_pnl_usd") or 0), reverse=True)


def _killed_sessions():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT killed_at, COALESCE(session_key, CAST(session_id AS TEXT)) session_id, "
            "       agent_id, reason, killed_by "
            "FROM sessions WHERE ended_at IS NOT NULL AND kill_reason IS NOT NULL "
            "ORDER BY killed_at DESC LIMIT 50"
        )]


def _pnl_series():
    """Aggregate equity series for the PAPER PNL (AGGREGATE) chart.
    Computed from Flint per-session equity-history (sum at each ts)."""
    from orchestrator.routes.partials import _flint_aggregate_equity_curve
    series = _flint_aggregate_equity_curve()
    if not series:
        return []
    base = float(series[0]["equity"]) if series else 0.0
    return [{"t": pt["t"], "pnl": float(pt["equity"]) - base} for pt in series]


@bp.route("/paper")
def paper():
    """Paper page reads Flint as source of truth (Kubera mirrored
    columns are deprecated)."""
    from orchestrator.routes.partials import _flint_paper_state
    p, sessions = _flint_paper_state()
    pnl = sum(float(s.get("paper_pnl_usd") or 0) for s in sessions)
    init = p.get("_initial") or 0.0
    portfolio = {
        "active":  p.get("active", 0),
        "init":    init,
        "pnl":     pnl,
        "equity":  init + pnl if init else p.get("equity", 0.0),
        "pnl_pct": (pnl / init * 100.0) if init else 0.0,
    }
    strategies = sorted(sessions,
                        key=lambda s: float(s.get("paper_pnl_usd") or 0),
                        reverse=True)
    # flint v1.4.0 ws targets — JS will open one connection per session.
    ws_targets = [s.get("venue_paper_id") for s in strategies if s.get("venue_paper_id")]
    return render_template("paper.html", active_page="paper",
        portfolio=portfolio,
        strategies=strategies,
        killed=_killed_sessions(),
        pnl_series=_pnl_series(),
        ws_targets=ws_targets,
    )
