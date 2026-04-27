"""htmx fragments — each returns a small HTML snippet, no layout chrome."""
import sys
import importlib
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from flask import Blueprint, render_template, abort, request

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

# Repo root, used by drawers to fall back to firm/signals/<id>/signal.json
# when the payload column is empty (legacy/pre-2026-04-25 rows).
FIRM_ROOT = Path(__file__).resolve().parent.parent.parent / "firm"

# Flint API base — env-overridable for tests / non-default deployments.
FLINT_BASE = os.environ.get("FLINT_BASE_URL", "http://127.0.0.1:8000")

bp = Blueprint("partials", __name__)


def _fetch_price_sources():
    """Fetch /api/v1/system/price-sources from flint v1.4.1+. Returns the
    parsed JSON dict or raises ConnectionError-flavored exception. The
    partial route mocks this in tests."""
    import json as _json
    url = f"{FLINT_BASE}/api/v1/system/price-sources"
    with urllib.request.urlopen(url, timeout=2) as r:
        return _json.loads(r.read().decode())


def _fetch_replay_summary(session_id: str):
    """Fetch flint v1.4.0's replay summary for a session.
    Returns {session_id, event_count, latest_seq, snapshot_count} or raises."""
    import json as _json
    url = f"{FLINT_BASE}/api/v1/replay/{session_id}/summary"
    with urllib.request.urlopen(url, timeout=2) as r:
        return _json.loads(r.read().decode())


def _fetch_replay_events(session_id: str, limit: int = 10):
    """Fetch the most recent N replay events for a session.
    Returns {events: [...], has_more} or raises."""
    import json as _json
    url = f"{FLINT_BASE}/api/v1/replay/{session_id}/events?limit={int(limit)}"
    with urllib.request.urlopen(url, timeout=2) as r:
        return _json.loads(r.read().decode())


def _pipeline_counts():
    with L.ledger() as conn:
        rows = conn.execute("SELECT stage, COUNT(*) c FROM strategies GROUP BY stage")
        return {r["stage"]: r["c"] for r in rows}


def _vitals():
    with L.ledger() as conn:
        # Wrap started_at in datetime() so SQLite parses the ISO-T+Z
        # timestamp into the same canonical form as `datetime('now',...)`
        # (space-separated, no Z). Without this the comparison is
        # lexical and every row stamped today (regardless of hour)
        # passes >= because 'T' (84) > ' ' (32) at char 11.
        sess_hr = conn.execute(
            "SELECT COUNT(*) c FROM sessions "
            "WHERE datetime(started_at) >= datetime('now','-1 hour')"
        ).fetchone()["c"]
        paper_eq = conn.execute(
            "SELECT COALESCE(SUM(paper_pnl_usd),0) + COALESCE(SUM(initial_capital_usd),0) eq "
            "FROM strategies WHERE stage IN ('paper_trading','live_simulated')"
        ).fetchone()["eq"]
        live_real_count = conn.execute(
            "SELECT COUNT(*) c FROM strategies WHERE stage='live_real'"
        ).fetchone()["c"]
        pending = conn.execute(
            "SELECT COUNT(*) c FROM strategies WHERE stage='live_pending_signoff'"
        ).fetchone()["c"]
    from pathlib import Path
    halted = Path("firm/HALT").exists()
    return {
        "sessions_hr": sess_hr,
        "paper_equity": f"${paper_eq:,.0f}" if paper_eq else "$0",
        "live_capital": "— · idle" if live_real_count == 0 else f"{live_real_count} live",
        "pending_signoff": pending,
        "halted": halted,
    }


def _ticker(limit: int = 20):
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT at, actor, type, target, payload FROM events_log "
            "ORDER BY at DESC LIMIT ?", (limit,),
        )]


def _sessions_in_flight():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT COALESCE(session_key, CAST(session_id AS TEXT)) session_id, "
            "       agent_id, role, started_at "
            "FROM sessions WHERE ended_at IS NULL ORDER BY started_at DESC"
        )]


def _agents_heartbeat():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT a.agent_id, a.role, a.active, "
            "       CASE WHEN EXISTS (SELECT 1 FROM sessions s WHERE s.agent_id=a.agent_id AND s.ended_at IS NULL) THEN 1 ELSE 0 END in_flight "
            "FROM agents a ORDER BY a.role, a.agent_id"
        )]


_PARTIALS: dict = {
    "pipeline":           ("partials/pipeline.html",           lambda: {"counts": _pipeline_counts()}),
    "vitals":             ("partials/vitals.html",             lambda: {"v": _vitals()}),
    "ticker":             ("partials/ticker.html",             lambda: {"rows": _ticker()}),
    "sessions_in_flight": ("partials/sessions_in_flight.html", lambda: {"sessions": _sessions_in_flight()}),
    "agents_heartbeat":   ("partials/agents_heartbeat.html",   lambda: {"agents": _agents_heartbeat()}),
}


@bp.route("/partials/<name>")
def partial(name: str):
    spec = _PARTIALS.get(name)
    if not spec:
        abort(404)
    template, ctx = spec
    return render_template(template, **ctx())


@bp.route("/partials/status_strip")
def status_strip():
    v = _vitals()
    return render_template("partials/status_strip.html",
        paper_equity=v["paper_equity"],
        live_capital=v["live_capital"],
        live_capital_active=(v["live_capital"] != "— · idle" and v["live_capital"] != "— idle"),
        sessions_hr=v["sessions_hr"],
        pending_signoff=v["pending_signoff"],
        halted=v["halted"],
    )


def _parse_signal_payload(raw):
    """Return a dict pulled from a signal.payload JSON column. Tolerates
    None / invalid JSON / nested-string-in-string from older rows."""
    import json as _json
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        d = _json.loads(raw)
        # Some legacy rows nested a JSON string inside the JSON column.
        if isinstance(d, str):
            try: d = _json.loads(d)
            except Exception: pass
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _strategy_py_text(strategy_id: str):
    """Return the on-disk strategy.py file content, or '' if missing."""
    from pathlib import Path
    p = Path(__file__).resolve().parent.parent.parent / "firm" / "strategies" / strategy_id / "strategy.py"
    try:
        return p.read_text()
    except Exception:
        return ""


def _extract_strategy_docstrings(source: str) -> dict:
    """Pull module + class-level docstrings out of strategy.py source.
    Returns {'module': str, 'class': str}. Tolerates malformed input."""
    import re
    out = {"module": "", "class": ""}
    if not source:
        return out
    # Module docstring: triple-quoted block at top of file
    m = re.match(r'\s*"""(.*?)"""', source, re.S)
    if m: out["module"] = m.group(1).strip()
    # Class docstring: first triple-quoted block after `class X(...):`
    m = re.search(r'class\s+\w+[^:]*:\s*"""(.*?)"""', source, re.S)
    if m: out["class"] = m.group(1).strip()
    return out


def _load_latest_backtest_raw(strategy_id: str):
    """Read the most recent raw backtest JSON from disk.

    Layout: firm/strategies/<id>/{raw_rerun,raw}/backtest_raw_*.json. Used
    by the strategy drawer to surface OOS PnL / trade count / OOS span for
    `backtested`-stage strats that never reached paper. Returns None when
    no artifact exists (recovered or not-yet-bridged strats).
    """
    import json as _json
    from pathlib import Path as _Path
    base = _Path(FIRM_ROOT) / "strategies" / strategy_id
    candidates: list[_Path] = []
    for sub in ("raw_rerun", "raw"):
        d = base / sub
        if d.exists():
            candidates.extend(d.glob("backtest_raw_*.json"))
    if not candidates:
        return None
    # Newest mtime wins.
    latest = max(candidates, key=lambda p: p.stat().st_mtime)
    try:
        return _json.loads(latest.read_text())
    except Exception:
        return None


def _load_strategy_meta(strategy_id: str):
    """Read firm/strategies/<id>/strategy.json — has OOS period + WF folds."""
    import json as _json
    from pathlib import Path as _Path
    p = _Path(FIRM_ROOT) / "strategies" / strategy_id / "strategy.json"
    if not p.exists():
        return None
    try:
        return _json.loads(p.read_text())
    except Exception:
        return None


def _oos_days(meta):
    """Days between strategy.json's backtest.oos_period.start and end."""
    if not meta:
        return None
    bt = meta.get("backtest") or {}
    period = bt.get("oos_period") or {}
    start, end = period.get("start"), period.get("end")
    if not start or not end:
        return None
    try:
        from datetime import date
        d0 = date.fromisoformat(start)
        d1 = date.fromisoformat(end)
        return (d1 - d0).days
    except Exception:
        return None


@bp.route("/partials/strategy/<strategy_id>")
def strategy_drawer(strategy_id: str):
    with L.ledger() as conn:
        row = conn.execute(
            "SELECT * FROM strategies WHERE strategy_id=?", (strategy_id,)
        ).fetchone()
        if not row:
            abort(404)
        s = dict(row)
        sig_row = conn.execute(
            "SELECT signal_id, researcher_id, payload, direct_code FROM signals "
            "WHERE signal_id=?", (s.get("parent_signal_id"),)
        ).fetchone()
        sig = dict(sig_row) if sig_row else {}
        sig_payload = _parse_signal_payload(sig.get("payload")) if sig else {}
        transitions = [dict(r) for r in conn.execute(
            "SELECT from_status AS from_stage, to_status AS to_stage, occurred_at AS at, actor "
            "FROM transitions "
            "WHERE entity_id=? AND entity_type='strategy' ORDER BY occurred_at ASC",
            (strategy_id,))]
    venue = s.get("venue_paper_id")
    equity_curve = _flint_equity_history(venue)
    trades = _flint_trades(venue)
    metrics = _compute_paper_metrics(equity_curve, trades)
    equity = [{"t": pt.get("ts"), "equity": pt.get("equity")} for pt in equity_curve]

    # OOS-stage stats from disk artifacts. For strategies that haven't yet
    # reached paper, paper_pnl_usd / paper_days_completed are 0 and the
    # drawer would read as "no data" even though the backtest produced
    # real numbers. Pull total_pnl + trades_count from raw_*/backtest_raw_*.json
    # and oos_period from strategy.json so the drawer shows OOS PNL / OOS DAYS
    # instead. Existence is best-effort — recovered or not-yet-bridged
    # strats render '—' as before.
    # Prefer the ledger columns (synced to Turso for cloud reads); fall
    # back to disk artifacts on the laptop if columns are NULL (e.g. for
    # not-yet-backfilled strats).
    oos_stats = {
        "pnl_usd": s.get("oos_pnl_usd"),
        "trades":  s.get("oos_trades"),
        "days":    s.get("oos_days"),
    }
    if oos_stats["pnl_usd"] is None or oos_stats["trades"] is None:
        oos_raw = _load_latest_backtest_raw(strategy_id)
        if oos_raw:
            oos_stats["pnl_usd"] = oos_stats["pnl_usd"] if oos_stats["pnl_usd"] is not None else oos_raw.get("total_pnl")
            oos_stats["trades"]  = oos_stats["trades"]  if oos_stats["trades"]  is not None else oos_raw.get("total_trades")
    if oos_stats["days"] is None:
        oos_stats["days"] = _oos_days(_load_strategy_meta(strategy_id))
    # Pull the actual strategy code + its docstrings from disk so the drawer
    # has real description text even when the recovered signal payload is
    # the post-wipe placeholder.
    strategy_py = _strategy_py_text(strategy_id)
    docstrings = _extract_strategy_docstrings(strategy_py)

    # flint v1.4.0 replay surface: read the event log when this strategy is
    # paper-trading. Degrades silently when flint is unreachable so the rest
    # of the drawer keeps rendering.
    replay = None
    if venue:
        try:
            summary = _fetch_replay_summary(venue)
            ev = _fetch_replay_events(venue, limit=10)
            replay = {"summary": summary, "events": ev.get("events", []),
                      "has_more": ev.get("has_more", False)}
        except Exception:
            replay = {"unreachable": True}

    # Lifetime aggregates: synced from Flint into the strategies row by
    # the launchd job. Single source of truth; matches the paper list.
    # Falls back to per-current-session `metrics` only if the columns
    # aren't populated yet (e.g. brand-new strategy that hasn't been
    # snapshotted).
    has_lifetime = s.get("paper_n_trades") is not None
    lifetime = {
        "trades_n":         s.get("paper_n_trades")         or metrics.get("trades_n", 0),
        "return_pct":       s.get("paper_total_return_pct") if has_lifetime else metrics.get("return_pct", 0),
        "max_drawdown_pct": s.get("paper_max_dd_pct")       if has_lifetime else metrics.get("max_drawdown_pct", 0),
        "win_rate":         s.get("paper_win_rate")         if has_lifetime else metrics.get("win_rate", 0),
        "avg_win":          s.get("paper_avg_win")          if has_lifetime else metrics.get("avg_win", 0),
        "avg_loss":         s.get("paper_avg_loss")         if has_lifetime else metrics.get("avg_loss", 0),
        "total_fees":       s.get("paper_total_fees")       if has_lifetime else metrics.get("total_fees", 0),
        "wins":             metrics.get("wins"),
        "losses":           metrics.get("losses"),
    }
    # Lifetime days from first-seen ts
    if s.get("paper_first_seen_ts"):
        from datetime import datetime, timezone
        first = datetime.fromtimestamp(int(s["paper_first_seen_ts"]), tz=timezone.utc)
        lifetime["days"] = round((datetime.now(timezone.utc) - first).total_seconds() / 86400, 1)
    else:
        lifetime["days"] = metrics.get("days", 0)

    return render_template("partials/strategy_drawer.html",
        s=s, transitions=transitions, equity=equity,
        trades=trades, metrics=metrics, lifetime=lifetime,
        sig=sig, sig_payload=sig_payload,
        strategy_py=strategy_py, docstrings=docstrings,
        oos_stats=oos_stats,
        replay=replay)


@bp.route("/partials/agent/<agent_id>")
def agent_drawer(agent_id: str):
    with L.ledger() as conn:
        agent = conn.execute("SELECT * FROM agents WHERE agent_id=?", (agent_id,)).fetchone()
        if not agent:
            abort(404)
        recent = [dict(r) for r in conn.execute(
            "SELECT session_id, started_at, ended_at, role, kill_reason "
            "FROM sessions WHERE agent_id=? ORDER BY started_at DESC LIMIT 30", (agent_id,))]
        rejs = [dict(r) for r in conn.execute(
            "SELECT category, COUNT(*) c FROM rejections WHERE rejected_by=? GROUP BY category",
            (agent_id,))]
    return render_template("partials/agent_drawer.html",
        a=dict(agent), sessions=recent, rejections=rejs)


@bp.route("/partials/signal/<signal_id>")
def signal_drawer(signal_id: str):
    with L.ledger() as conn:
        row = conn.execute(
            "SELECT signal_id, researcher_id, status, created_at, payload, direct_code "
            "FROM signals WHERE signal_id=?", (signal_id,)).fetchone()
        if not row:
            abort(404)
        s = dict(row)
        rejs = [dict(r) for r in conn.execute(
            "SELECT category, reasoning AS reason, rejected_at AS at "
            "FROM rejections WHERE target_id=?", (signal_id,))]
        # If a strategy was spawned from this signal, the strategy.py
        # class docstring is the best-available description.
        strat_row = conn.execute(
            "SELECT strategy_id FROM strategies WHERE parent_signal_id=? LIMIT 1",
            (signal_id,)).fetchone()
    payload = _parse_signal_payload(s.get("payload"))
    if not payload:
        # Fall back to on-disk signal.json. submit_signal began writing the
        # payload column on 2026-04-25; older rows + recovered rows are
        # populated from disk only.
        on_disk = FIRM_ROOT / "signals" / signal_id / "signal.json"
        if on_disk.exists():
            try:
                import json as _json
                payload = _json.loads(on_disk.read_text())
                if not isinstance(payload, dict):
                    payload = {}
            except Exception:
                payload = {}
    docstrings = {"module": "", "class": ""}
    strategy_py = ""
    strategy = None
    if strat_row:
        strategy_py = _strategy_py_text(strat_row["strategy_id"])
        docstrings = _extract_strategy_docstrings(strategy_py)
        with L.ledger() as conn2:
            sr = conn2.execute(
                "SELECT strategy_id, oos_sharpe, walk_forward_sharpe, paper_sharpe, "
                "       paper_pnl_usd, paper_days_completed, correlation_to_book "
                "FROM strategies WHERE strategy_id=?", (strat_row["strategy_id"],)
            ).fetchone()
            strategy = dict(sr) if sr else None
    return render_template("partials/signal_drawer.html",
        s=s, rejections=rejs, payload=payload,
        docstrings=docstrings, strategy_py=strategy_py,
        strategy=strategy)


@bp.route("/partials/home_signals")
def home_signals():
    with L.ledger() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT signal_id, researcher_id, status, created_at "
            "FROM signals ORDER BY created_at DESC LIMIT 12")]
    return render_template("partials/home_signals.html", signals=rows)


_HOME_STAGES = ["backtested", "paper_trading", "live_simulated",
                "live_pending_signoff", "live_real", "paused", "killed"]


_AGENT_DIAGRAM_ROLES = ["researcher", "qsd", "tech", "qt"]


def _agents_grouped_by_role():
    """Returns [(role, [agent dicts]), ...] in pipeline order.
    Each agent dict has: agent_id, active (bool), in_flight (bool)."""
    with L.ledger() as conn:
        agents = [dict(r) for r in conn.execute(
            "SELECT agent_id, role, active FROM agents "
            "WHERE role IN ('researcher','qsd','tech','qt') "
            "ORDER BY role, agent_id"
        )]
        in_flight = {r["agent_id"]: r["c"] for r in conn.execute(
            "SELECT agent_id, COUNT(*) c FROM sessions "
            "WHERE ended_at IS NULL AND agent_id IS NOT NULL GROUP BY agent_id"
        )}
    grouped = {r: [] for r in _AGENT_DIAGRAM_ROLES}
    for a in agents:
        if a["role"] not in grouped:
            continue
        grouped[a["role"]].append({
            "agent_id": a["agent_id"],
            "active":   bool(a["active"]),
            "in_flight": in_flight.get(a["agent_id"], 0) > 0,
        })
    return [(role, grouped[role]) for role in _AGENT_DIAGRAM_ROLES]


def _in_flight_by_role():
    """Thin wrapper kept for any callers that still expect role→count dict."""
    with L.ledger() as conn:
        rows = conn.execute(
            "SELECT role, COUNT(*) as cnt "
            "FROM sessions "
            "WHERE ended_at IS NULL "
            "GROUP BY role"
        ).fetchall()
    return {r["role"]: r["cnt"] for r in rows}


@bp.route("/partials/agent_diagram")
def agent_diagram_partial():
    return render_template("partials/agent_diagram.html",
                           groups=_agents_grouped_by_role())


@bp.route("/partials/home_strategies")
def home_strategies():
    stage = request.args.get("stage") or None
    with L.ledger() as conn:
        if stage:
            rows = [dict(r) for r in conn.execute(
                "SELECT strategy_id, strategy_name, stage, oos_sharpe, paper_sharpe, "
                "       paper_pnl_usd, paper_days_completed, venue_paper_id FROM strategies "
                "WHERE stage=? ORDER BY stage_entered_at DESC LIMIT 30", (stage,))]
        else:
            rows = [dict(r) for r in conn.execute(
                "SELECT strategy_id, strategy_name, stage, oos_sharpe, paper_sharpe, "
                "       paper_pnl_usd, paper_days_completed, venue_paper_id FROM strategies "
                "ORDER BY stage_entered_at DESC LIMIT 30")]

    # Overlay live PnL/Sharpe/days from flint for any strategy with a paper
    # session — the ledger columns lag (recovery doesn't backfill, ticks
    # may not have run). Falls back to the ledger column when flint is
    # unreachable or doesn't know the venue_paper_id.
    try:
        _, sessions = _flint_paper_state()
        by_venue = {s.get("venue_paper_id"): s for s in sessions if s.get("venue_paper_id")}
    except Exception:
        by_venue = {}
    for row in rows:
        v = row.get("venue_paper_id")
        if v and v in by_venue:
            fs = by_venue[v]
            row["paper_pnl_usd"] = fs.get("paper_pnl_usd")
            if fs.get("paper_sharpe") is not None:
                row["paper_sharpe"] = fs.get("paper_sharpe")
            if fs.get("paper_days_completed") is not None:
                row["paper_days_completed"] = fs.get("paper_days_completed")

    return render_template("partials/home_strategies.html",
                           strategies=rows, stage=stage, stages=_HOME_STAGES)


# ---------------------------------------------------------------------------
# HOME extended panels — re-use sibling route helpers, no SQL duplication
# ---------------------------------------------------------------------------

# ---------- Flint as source of truth for paper trading ----------
# Architectural decision (2026-04-25): Flint owns paper-trading
# lifecycle. Kubera reads paper state at request time via HTTP.

import os
import urllib.request
import urllib.error
import json as _json

_FLINT_API_BASE = os.environ.get("FLINT_API_BASE", "http://127.0.0.1:8000")
_FLINT_TIMEOUT_S = 1.5


def _flint_get(path: str):
    """GET <FLINT_API_BASE><path>; return parsed JSON or None on any failure.
    Bounded timeout so the dashboard renders even if Flint is unreachable."""
    try:
        with urllib.request.urlopen(_FLINT_API_BASE + path, timeout=_FLINT_TIMEOUT_S) as r:
            return _json.loads(r.read().decode())
    except (urllib.error.URLError, urllib.error.HTTPError, _json.JSONDecodeError, TimeoutError, OSError):
        return None


def _kubera_strategies_by_venue():
    """Map venue_paper_id → kubera strategy row dict, for joining with Flint."""
    with L.ledger() as conn:
        rows = conn.execute(
            "SELECT strategy_id, strategy_name, parent_signal_id, stage, "
            "       venue_paper_id, initial_capital_usd "
            "FROM strategies WHERE venue_paper_id IS NOT NULL"
        )
        return {r["venue_paper_id"]: dict(r) for r in rows}


def _kubera_strategies_by_venue_full():
    """Like _kubera_strategies_by_venue but also pulls market/venue/baseline.
    Used by the trading-book merge so Flint hex session IDs can be replaced
    with `venue · market` and lifetime PnL survives session restarts.
    """
    with L.ledger() as conn:
        rows = conn.execute(
            "SELECT strategy_id, strategy_name, parent_signal_id, stage, "
            "       venue_paper_id, initial_capital_usd, market, venue, "
            "       paper_pnl_baseline_usd, exposure_usd, unrealized_pnl_usd, "
            "       paper_position_size, paper_position_side "
            "FROM strategies WHERE venue_paper_id IS NOT NULL"
        )
        return {r["venue_paper_id"]: dict(r) for r in rows}


def _flint_paper_state():
    """Returns (portfolio_dict, [session_dict, ...]) keyed off Flint as
    source of truth, joined with Kubera strategies via venue_paper_id.

    Falls back to a sensible empty shape when Flint is unreachable so the
    rest of the dashboard still renders.
    """
    import os as _os
    no_flint = bool(_os.environ.get("KUBERA_NO_FLINT", "").strip())
    if no_flint:
        # Cloud / read-only deploy: skip the Flint HTTP probe (Flint is
        # not reachable from Vercel) but still synthesize the trading-book
        # zone from the kubera ledger's `strategies` table — every paper
        # strat that has a venue_paper_id is shown as "stopped" with its
        # last-known PnL/Sharpe/days. Better than an empty page.
        sessions_resp = None
        portfolio_resp = None
    else:
        sessions_resp = _flint_get("/api/v1/paper/sessions")
        portfolio_resp = _flint_get("/api/v1/paper/portfolio")
    if (sessions_resp is None or portfolio_resp is None) and not no_flint:
        return {"active": 0, "equity": 0.0, "pnl": 0.0, "pnl_pct": 0.0}, []

    by_venue = _kubera_strategies_by_venue_full()
    sessions = (sessions_resp or {}).get("sessions", []) or []
    seen_venues: set = set()
    merged = []
    for s in sessions:
        sid = s.get("session_id") or s.get("id")
        seen_venues.add(sid)
        kub = by_venue.get(sid, {})
        # paper_pnl_usd in the kubera ledger is now the lifetime PnL
        # (synced from Flint by the launchd job: sum of paper_trades.pnl
        # across every session matching this strategy_name). Use it
        # directly when set; only fall back to current-session pnl when
        # the column is NULL (brand-new strat not yet snapshotted).
        kub_pnl = kub.get("paper_pnl_usd")
        cur_pnl = float(kub_pnl) if kub_pnl is not None else float(s.get("pnl") or s.get("realized_pnl") or 0)
        baseline = 0.0  # subsumed into paper_pnl_usd
        merged.append({
            "strategy_id":  kub.get("strategy_id", f"flint:{sid[:10] if sid else '?'}"),
            "strategy_name": kub.get("strategy_name") or s.get("strategy_name") or "—",
            "stage":        kub.get("stage", "paper_trading"),
            "venue_paper_id": sid,
            "market":       s.get("market") or kub.get("market") or "—",
            "venue":        s.get("venue") or kub.get("venue") or "—",
            "status":       s.get("status") or "?",
            "initial_capital_usd": s.get("initial_capital") or kub.get("initial_capital_usd") or 0,
            "paper_pnl_usd":    cur_pnl + baseline,
            "paper_sharpe":     s.get("sharpe"),
            "paper_days_completed": s.get("days_running") or s.get("days_completed") or 0,
            "started_at":   s.get("started_at"),
            "exposure_usd": kub.get("exposure_usd") or 0,
            "unrealized_pnl_usd": kub.get("unrealized_pnl_usd") or 0,
            "paper_position_size": kub.get("paper_position_size"),
            "paper_position_side": kub.get("paper_position_side"),
        })
    # Backfill from kubera ledger for paper-stage strategies whose Flint
    # session has dropped out (e.g. risk_stopped sessions cleared on flint
    # restart, or NO_FLINT cloud mode). Without this, /paper silently
    # omits strats that DID trade — losing both the row and the PnL
    # contribution to the total. Lifetime PnL = baseline + last-known PnL.
    with L.ledger() as conn:
        for k in conn.execute(
            "SELECT strategy_id, strategy_name, stage, venue_paper_id, "
            "       initial_capital_usd, paper_pnl_usd, paper_sharpe, "
            "       paper_days_completed, market, venue, paper_pnl_baseline_usd, "
            "       exposure_usd, unrealized_pnl_usd, "
            "       paper_position_size, paper_position_side "
            "FROM strategies WHERE venue_paper_id IS NOT NULL "
            "  AND stage IN ('paper_trading','live_simulated','live_pending_signoff')"
        ).fetchall():
            v = k["venue_paper_id"]
            if v in seen_venues:
                continue
            # paper_pnl_usd is lifetime (synced from Flint); baseline
            # column is deprecated and zeroed during the same sync.
            cur = float(k["paper_pnl_usd"] or 0)
            merged.append({
                "strategy_id":  k["strategy_id"],
                "strategy_name": k["strategy_name"] or "—",
                "stage":        k["stage"],
                "venue_paper_id": v,
                "market":       k["market"] or "—",
                "venue":        k["venue"] or "—",
                "status":       "stopped",
                "initial_capital_usd": k["initial_capital_usd"] or 0,
                "paper_pnl_usd":    cur,
                "paper_sharpe":     k["paper_sharpe"],
                "paper_days_completed": k["paper_days_completed"] or 0,
                "started_at":   None,
                "exposure_usd": k["exposure_usd"] or 0,
                "unrealized_pnl_usd": k["unrealized_pnl_usd"] or 0,
                "paper_position_size": k["paper_position_size"],
                "paper_position_side": k["paper_position_side"],
            })
    if portfolio_resp:
        portfolio = {
            "active":   int(portfolio_resp.get("active_sessions", 0)),
            "equity":   float(portfolio_resp.get("total_equity", 0)),
            "pnl":      float(portfolio_resp.get("total_pnl", 0)),
            "pnl_pct":  float(portfolio_resp.get("total_pnl_pct", 0)),
            "_initial": float(portfolio_resp.get("total_initial_capital", 0)),
        }
    else:
        # No Flint — recompute portfolio from the merged ledger rows.
        n_active = sum(1 for r in merged if r["stage"] == "paper_trading")
        initial = sum(float(r.get("initial_capital_usd") or 0) for r in merged)
        pnl = sum(float(r.get("paper_pnl_usd") or 0) for r in merged)
        portfolio = {
            "active":   n_active,
            "equity":   initial + pnl,
            "pnl":      pnl,
            "pnl_pct":  (pnl / initial * 100.0) if initial else 0.0,
            "_initial": initial,
        }
    if portfolio.get("_initial") and not portfolio["pnl_pct"]:
        portfolio["pnl_pct"] = (portfolio["pnl"] / portfolio["_initial"]) * 100.0
    return portfolio, merged


def _paper_summary():
    """HOME's PAPER · BOOK SUMMARY panel. Reads Flint."""
    portfolio, sessions = _flint_paper_state()
    # Override the buggy total_pnl from /portfolio with our own sum.
    pnl = sum(float(s.get("paper_pnl_usd") or 0) for s in sessions)
    init = portfolio.get("_initial") or 0.0
    portfolio["pnl"] = pnl
    portfolio["equity"] = init + pnl if init else portfolio.get("equity", 0.0)
    portfolio["pnl_pct"] = (pnl / init * 100.0) if init else 0.0
    top5 = sorted(sessions, key=lambda r: (r.get("paper_pnl_usd") or 0), reverse=True)[:5]
    return portfolio, top5


def _flint_equity_history(venue_paper_id: str):
    """Returns Flint's equity_curve list for one paper session, or [] on failure."""
    if not venue_paper_id:
        return []
    data = _flint_get(f"/api/v1/paper/{venue_paper_id}/equity-history")
    return (data or {}).get("equity_curve", []) or []


def _flint_trades(venue_paper_id: str):
    """Returns Flint's trade list for one paper session, or [] on failure."""
    if not venue_paper_id:
        return []
    data = _flint_get(f"/api/v1/paper/trades/{venue_paper_id}")
    return (data or {}).get("trades", []) or []


def _compute_paper_metrics(equity_curve, trades):
    """Pure-logic summary metrics from Flint's equity_curve + trades.
    Returns: {trades_n, wins, losses, win_rate, avg_win, avg_loss,
              gross_pnl, total_fees, max_drawdown_pct, return_pct, days}"""
    out = {
        "trades_n": len(trades), "wins": 0, "losses": 0,
        "win_rate": 0.0, "avg_win": 0.0, "avg_loss": 0.0,
        "gross_pnl": 0.0, "total_fees": 0.0,
        "max_drawdown_pct": 0.0, "return_pct": 0.0, "days": 0,
    }
    if trades:
        wins  = [t.get("pnl", 0) for t in trades if (t.get("pnl") or 0) > 0]
        losses = [t.get("pnl", 0) for t in trades if (t.get("pnl") or 0) < 0]
        out["wins"], out["losses"] = len(wins), len(losses)
        out["win_rate"] = (len(wins) / len(trades)) * 100 if trades else 0.0
        out["avg_win"]  = sum(wins) / len(wins) if wins else 0.0
        out["avg_loss"] = sum(losses) / len(losses) if losses else 0.0
        out["gross_pnl"] = sum(t.get("pnl", 0) for t in trades)
        out["total_fees"] = sum(t.get("fees", 0) for t in trades)
    if equity_curve and len(equity_curve) > 1:
        eq0 = float(equity_curve[0].get("equity") or 0)
        eq_last = float(equity_curve[-1].get("equity") or 0)
        if eq0:
            out["return_pct"] = ((eq_last - eq0) / eq0) * 100.0
        # Max drawdown — running peak / trough on equity series
        peak = eq0
        max_dd = 0.0
        for pt in equity_curve:
            e = float(pt.get("equity") or 0)
            if e > peak: peak = e
            if peak > 0:
                dd = (peak - e) / peak
                if dd > max_dd: max_dd = dd
        out["max_drawdown_pct"] = max_dd * 100.0
        # Days = (last_ts - first_ts) / 86400
        first_ts = equity_curve[0].get("ts", 0)
        last_ts  = equity_curve[-1].get("ts", 0)
        if last_ts and first_ts:
            out["days"] = round((last_ts - first_ts) / 86400, 1)
    return out


def _flint_aggregate_equity_curve():
    """Sum of equity across all Flint sessions, time-aligned by ts.

    Forward-fills each session's last known equity through subsequent
    timestamps in the union timeline. Without forward-fill, sessions
    that stop reporting (risk_stopped, completed) silently drop out of
    the sum at later ts, producing a spurious cliff in the aggregate
    PnL chart equal to (sum of stopped-session equities). Stopped
    sessions are still on the book — their last equity must continue
    contributing to the total until the operator removes them.
    """
    import os as _os
    if _os.environ.get("KUBERA_NO_FLINT", "").strip():
        # Cloud / read-only: Flint HTTP isn't reachable. The sync script
        # snapshots the aggregate curve into kubera's
        # `paper_equity_snapshots` table every 2hrs, so we can serve a
        # slightly stale chart from the ledger instead of an empty panel.
        try:
            with L.ledger() as conn:
                rows = conn.execute(
                    "SELECT ts, equity FROM paper_equity_snapshots "
                    "ORDER BY ts ASC"
                ).fetchall()
            return [{"t": int(r[0]), "equity": float(r[1])} for r in rows]
        except Exception:
            return []
        # Unreachable; legacy fallback below for callers monkeypatching.
        # No Flint reachable — equity curve is per-session via Flint HTTP,
        # not derivable from kubera ledger alone. Return empty so the
        # chart panel renders as flat instead of erroring.
        return []
    _, sessions = _flint_paper_state()
    # Per-session: list of (ts, equity), sorted.
    histories: list[list[tuple[int, float]]] = []
    all_ts: set[int] = set()
    for s in sessions:
        venue = s.get("venue_paper_id")
        if not venue: continue
        pts = []
        for pt in _flint_equity_history(venue):
            ts = pt.get("ts")
            if ts is None: continue
            pts.append((int(ts), float(pt.get("equity") or 0)))
        pts.sort()
        histories.append(pts)
        all_ts.update(t for t, _ in pts)

    if not all_ts:
        return []

    timeline = sorted(all_ts)
    out: list[dict] = []
    # Pointer per session into its sorted history; carry last known equity.
    cursors = [0] * len(histories)
    last_eq = [0.0] * len(histories)
    for ts in timeline:
        total = 0.0
        for i, h in enumerate(histories):
            # Advance cursor while next point's ts <= current ts.
            while cursors[i] < len(h) and h[cursors[i]][0] <= ts:
                last_eq[i] = h[cursors[i]][1]
                cursors[i] += 1
            total += last_eq[i]
        out.append({"t": ts, "equity": total})
    return out


def _live_summary():
    from orchestrator.routes import live as _live
    live_real = _live._live_real()
    if live_real:
        return {"populated": True, "live_real": live_real, "pending": [], "closest": []}
    return {
        "populated": False,
        "live_real": [],
        "pending":   _live._pending_signoff(),
        "closest":   _live._closest_in_livesim(2),
    }


def _agents_roster_compact():
    from orchestrator.routes import agents as _agents
    return _agents._roster()


def _audit_recent(limit: int = 15):
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT at, actor, type, target FROM events_log "
            "ORDER BY at DESC LIMIT ?", (limit,))]


@bp.route("/partials/home_paper")
def home_paper():
    portfolio, top5 = _paper_summary()
    return render_template("partials/home_paper.html",
                           paper_portfolio=portfolio, paper_top5=top5)


@bp.route("/partials/home_live")
def home_live():
    return render_template("partials/home_live.html", live=_live_summary())


@bp.route("/partials/home_agents")
def home_agents():
    return render_template("partials/home_agents.html",
                           agents_roster=_agents_roster_compact())


@bp.route("/partials/home_audit")
def home_audit():
    return render_template("partials/home_audit.html",
                           audit_events=_audit_recent(15))


def _recent_rejections(limit: int = 12):
    """Latest rejections from the rejections table — what the QSD has refused.
    Empty after a ledger wipe (rejections only exist on the Kubera side; no
    backup in Flint)."""
    with L.ledger() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT rejection_id, target_id, target_type, rejected_by, rejected_at, "
            "       stage, category, reasoning "
            "FROM rejections ORDER BY rejected_at DESC LIMIT ?", (limit,))]
    counts = {}
    with L.ledger() as conn:
        for r in conn.execute(
            "SELECT category, COUNT(*) c FROM rejections GROUP BY category ORDER BY c DESC LIMIT 8"
        ):
            counts[r["category"]] = r["c"]
    return rows, counts


@bp.route("/partials/home_rejections")
def home_rejections():
    rows, counts = _recent_rejections(12)
    return render_template("partials/home_rejections.html",
                           rejections=rows, counts=counts)


# ---- Phase 2: command-palette target pickers ----

@bp.route("/partials/promotable_strategies")
def promotable_strategies():
    """Strategies eligible for `:approve` — currently in live_pending_signoff."""
    with L.ledger() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT strategy_id, strategy_name FROM strategies "
            "WHERE stage='live_pending_signoff' "
            "ORDER BY stage_entered_at DESC")]
    return render_template("partials/palette_strategies.html", rows=rows)


@bp.route("/partials/running_sessions")
def running_sessions():
    """Sessions targetable by `:kill`/`:pause`/`:resume` — currently active."""
    with L.ledger() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT COALESCE(session_key, CAST(session_id AS TEXT)) AS sid, "
            "       agent_id, role "
            "FROM sessions WHERE ended_at IS NULL "
            "ORDER BY started_at DESC")]
    return render_template("partials/palette_sessions.html", rows=rows)


def _classify_source(s: dict) -> tuple[str, str]:
    """(state, age_label) for a price source row. State maps to status_dot.

    - active: succeeded recently (< 5 min)
    - stale:  succeeded once but not in 5+ min
    - error:  recent error and no recent success
    - idle:   never tried (chain hasn't fallen through to it yet)
    """
    last = s.get("last_success_ts")
    last_err = s.get("last_error")
    err_count = s.get("error_count") or 0
    now = time.time()
    if last:
        age_s = max(0, int(now - float(last)))
        age_label = (f"{age_s}s ago" if age_s < 60
                     else f"{age_s // 60}m ago")
        return ("active" if age_s < 300 else "stale", age_label)
    if last_err and err_count > 0:
        return ("error", f"err: {str(last_err)[:30]}")
    return ("idle", "—")


@bp.route("/partials/price_sources")
def price_sources():
    """Render flint v1.4.1's PriceTicker chain health on the dashboard.
    Each source gets a status dot + age-since-last-success. Degrades cleanly
    when flint is unreachable (returns 200 with an offline indicator, not 500)."""
    try:
        payload = _fetch_price_sources()
        sources = payload.get("sources", [])
        markets = payload.get("tracked_markets", [])
        running = payload.get("running", False)
        rows = [{**s, "_state": st, "_age": age}
                for s in sources
                for (st, age) in [_classify_source(s)]]
        return render_template("partials/price_sources.html",
                               rows=rows, markets=markets, running=running,
                               offline=False)
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
        return render_template("partials/price_sources.html",
                               rows=[], markets=[], running=False,
                               offline=True, error=str(e)[:80])
