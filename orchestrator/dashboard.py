"""
Dashboard: live observability of the firm.

Reads directly from the SQLite ledger. Serves:
- /              HTML dashboard
- /api/state     JSON snapshot of current firm state
- /api/transitions?since=ISO  JSON timeline of recent transitions
- /api/sessions  JSON recent sessions

Run:
    pip install flask
    python -m orchestrator.dashboard
    open http://localhost:5000

Design: read-mostly. Only mutation is `POST /api/human-approve-live` which
calls the existing human_approve_live function.
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

from flask import Flask, jsonify, render_template_string, request

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from orchestrator.ledger import ledger
from orchestrator import human_approve_live


app = Flask(__name__)


# ---------- API endpoints ----------
@app.route("/api/state")
def api_state():
    with ledger() as conn:
        signals_by_status = {
            r["status"]: r["count"]
            for r in conn.execute("SELECT status, COUNT(*) as count FROM signals GROUP BY status")
        }
        strategies_by_stage = {
            r["stage"]: r["count"]
            for r in conn.execute("SELECT stage, COUNT(*) as count FROM strategies GROUP BY stage")
        }
        rejections_by_category = {
            r["category"]: r["count"]
            for r in conn.execute(
                "SELECT category, COUNT(*) as count FROM rejections GROUP BY category ORDER BY count DESC"
            )
        }
        # Agents with today's submissions count joined in (researchers only get a
        # meaningful number; non-researcher rows show 0). Used by the agents pane.
        today_iso = datetime.utcnow().date().isoformat() + "T00:00:00Z"
        agents = [
            dict(r) for r in conn.execute(
                "SELECT a.agent_id, a.role, a.active, a.daily_token_budget, a.daily_signal_quota, "
                "       COALESCE(COUNT(s.signal_id), 0) as submitted_today "
                "FROM agents a "
                "LEFT JOIN signals s ON s.researcher_id = a.agent_id "
                "                    AND s.created_at >= ? "
                "GROUP BY a.agent_id "
                "ORDER BY a.role, a.agent_id",
                (today_iso,),
            )
        ]
        # In-flight sessions by agent_id — fixes the 2026-04-22 bug where the
        # agents pane marked ALL researchers busy whenever ANY researcher
        # session was in flight (the join was by role). With sessions.agent_id
        # populated by start_session (post-A migration), we can count per agent.
        in_flight_by_agent = {
            r["agent_id"]: r["c"]
            for r in conn.execute(
                "SELECT agent_id, COUNT(*) as c FROM sessions "
                "WHERE ended_at IS NULL AND agent_id IS NOT NULL "
                "GROUP BY agent_id"
            )
        }
        for a in agents:
            a["in_flight"] = 1 if in_flight_by_agent.get(a["agent_id"], 0) > 0 else 0
        strategies = [
            dict(r)
            for r in conn.execute(
                """SELECT strategy_id, parent_signal_id, stage, oos_sharpe, walk_forward_sharpe,
                          correlation_to_book, paper_pnl_usd, paper_sharpe, paper_days_completed,
                          stage_entered_at, human_signed_off_by, strategy_name, venue_paper_id
                   FROM strategies ORDER BY
                   CASE stage
                     WHEN 'live_real' THEN 1
                     WHEN 'live_pending_signoff' THEN 2
                     WHEN 'live_simulated' THEN 3
                     WHEN 'paper_trading' THEN 4
                     WHEN 'backtested' THEN 5
                     WHEN 'paused' THEN 6
                     WHEN 'killed' THEN 7
                   END, created_at DESC"""
            )
        ]
        # Phase A polish (2026-04-22): all signals (not just by status counts).
        # Powers the new Signals pane in the dashboard.
        signals_list = [
            dict(r)
            for r in conn.execute(
                """SELECT signal_id, researcher_id, asset_class, status, created_at,
                          strategy_py_path, prelim_backtest_path
                   FROM signals
                   ORDER BY
                     CASE status
                       WHEN 'under_review' THEN 1
                       WHEN 'approved'     THEN 2
                       WHEN 'in_implementation' THEN 3
                       WHEN 'submitted'    THEN 4
                       WHEN 'rejected'     THEN 5
                     END,
                     created_at DESC
                   LIMIT 50"""
            )
        ]
        pending_signoff = [s for s in strategies if s["stage"] == "live_pending_signoff"]
        # Pipeline throughput: sessions in last hour
        cutoff = (datetime.utcnow() - timedelta(hours=1)).isoformat() + "Z"
        recent_sessions = conn.execute(
            "SELECT role, COUNT(*) as c, SUM(tokens_used) as tok FROM sessions WHERE started_at > ? GROUP BY role",
            (cutoff,),
        ).fetchall()
        throughput = {r["role"]: {"count": r["c"], "tokens": r["tok"] or 0} for r in recent_sessions}

    return jsonify({
        "signals_by_status": signals_by_status,
        "strategies_by_stage": strategies_by_stage,
        "rejections_by_category": rejections_by_category,
        "agents": agents,
        "strategies": strategies,
        "signals": signals_list,
        "pending_signoff": pending_signoff,
        "throughput_1h": throughput,
        "now": datetime.utcnow().isoformat() + "Z",
    })


@app.route("/api/transitions")
def api_transitions():
    since = request.args.get("since")
    limit = int(request.args.get("limit", "100"))
    with ledger() as conn:
        if since:
            rows = conn.execute(
                """SELECT entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning
                   FROM transitions WHERE occurred_at > ? ORDER BY transition_id DESC LIMIT ?""",
                (since, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning
                   FROM transitions ORDER BY transition_id DESC LIMIT ?""",
                (limit,),
            ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/sessions")
def api_sessions():
    limit = int(request.args.get("limit", "50"))
    with ledger() as conn:
        rows = conn.execute(
            """SELECT session_id, role, started_at, ended_at, exit_code, tokens_used, artifacts_produced, notes
               FROM sessions ORDER BY session_id DESC LIMIT ?""",
            (limit,),
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/rejections")
def api_rejections():
    limit = int(request.args.get("limit", "30"))
    with ledger() as conn:
        rows = conn.execute(
            """SELECT target_id, rejected_by, rejected_at, category, reasoning
               FROM rejections ORDER BY rejected_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/paper-pnl")
def api_paper_pnl():
    """Aggregate paper fills into a time series for the chart."""
    with ledger() as conn:
        rows = conn.execute(
            """SELECT strategy_id, filled_at, pnl_contribution_usd
               FROM paper_fills ORDER BY filled_at"""
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/paper-portfolio")
def api_paper_portfolio():
    """Paper portfolio view: per-strategy live equity from flint serve +
    aggregated portfolio stats. Powers the Paper tab in the dashboard.

    Every entry carries a `tracking` field:
      - "tracked"  → ledger strategy + live flint session
      - "zombie"   → ledger says paper_trading but flint has no live session
                      (symptom of auto-promoter skipping start_paper; see B-2)
      - "orphan"   → live flint session with no matching ledger row
                      (manually-started or pre-Kubera session)
    """
    import urllib.request
    import urllib.error

    with ledger() as conn:
        rows = conn.execute(
            """SELECT strategy_id, strategy_name, parent_signal_id, stage,
                      venue_paper_id, oos_sharpe, walk_forward_sharpe,
                      paper_pnl_usd, paper_sharpe, paper_days_completed,
                      stage_entered_at
               FROM strategies
               WHERE stage IN ('paper_trading','live_simulated','live_real')
                 AND venue_paper_id IS NOT NULL
               ORDER BY stage_entered_at DESC"""
        ).fetchall()
    tracked = [dict(r) for r in rows]

    flint_sessions: dict = {}
    flint_serve_reachable = False
    try:
        req = urllib.request.Request(
            "http://127.0.0.1:8000/api/v1/paper/sessions",
            headers={"Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            for s in payload.get("sessions", []):
                sid = s.get("session_id")
                if sid and s.get("status") == "live":
                    flint_sessions[sid] = s
            flint_serve_reachable = True
    except Exception:
        pass

    strategies: list[dict] = []
    portfolio_equity = 0.0
    portfolio_initial = 0.0
    portfolio_pnl = 0.0
    matched = 0
    claimed_sessions: set[str] = set()

    for s in tracked:
        live = flint_sessions.get(s["venue_paper_id"]) or {}
        if live:
            claimed_sessions.add(s["venue_paper_id"])
            s["tracking"] = "tracked"
        else:
            s["tracking"] = "zombie"
        # 2026-04-24: flint's `initial_capital` field reports the *post-replay*
        # cash — so for a session that ran 7 days of replay and ended up +$508,
        # flint returns initial_capital=$10,508 and equity=$10,508, making our
        # old equity-minus-initial PnL compute to $0. Use flint's `pnl` field
        # (realized + unrealized) and back out the TRUE initial as equity - pnl.
        live_equity = live.get("equity")
        live_pnl = live.get("pnl")
        s["live_pnl"] = live_pnl
        s["live_equity"] = live_equity
        s["live_cash"] = live.get("cash")
        s["live_initial"] = (
            float(live_equity) - float(live_pnl)
            if (live_equity is not None and live_pnl is not None)
            else live.get("initial_capital")
        )
        s["live_status"] = live.get("status")
        s["live_market"] = live.get("market")
        s["live_strategy"] = live.get("strategy")
        s["live_positions_count"] = len(live.get("positions") or [])
        s["live_pending_orders"] = live.get("pending_orders")
        s["live_total_trades"] = live.get("total_trades")
        if live_equity is not None:
            matched += 1
            portfolio_equity += float(live_equity)
            portfolio_initial += float(s["live_initial"] or 0)
            portfolio_pnl += float(live_pnl or 0)
        strategies.append(s)

    orphan_count = 0
    for sid, live in flint_sessions.items():
        if sid in claimed_sessions:
            continue
        orphan_count += 1
        live_eq = live.get("equity")
        live_pnl = live.get("pnl")
        live_init = (
            float(live_eq) - float(live_pnl)
            if (live_eq is not None and live_pnl is not None)
            else live.get("initial_capital")
        )
        orphan = {
            "strategy_id": None,
            "strategy_name": live.get("strategy"),
            "parent_signal_id": None,
            "stage": None,
            "venue_paper_id": sid,
            "oos_sharpe": None,
            "walk_forward_sharpe": None,
            "paper_pnl_usd": None,
            "paper_sharpe": None,
            "paper_days_completed": None,
            "stage_entered_at": None,
            "tracking": "orphan",
            "live_equity": live_eq,
            "live_pnl": live_pnl,
            "live_cash": live.get("cash"),
            "live_initial": live_init,
            "live_status": live.get("status"),
            "live_market": live.get("market"),
            "live_strategy": live.get("strategy"),
            "live_positions_count": len(live.get("positions") or []),
            "live_pending_orders": live.get("pending_orders"),
            "live_total_trades": live.get("total_trades"),
        }
        if live_eq is not None:
            matched += 1
            portfolio_equity += float(live_eq)
            portfolio_initial += float(live_init or 0)
            portfolio_pnl += float(live_pnl or 0)
        strategies.append(orphan)

    return jsonify({
        "strategies": strategies,
        "portfolio": {
            "total_equity": portfolio_equity,
            "total_initial": portfolio_initial,
            "total_pnl": portfolio_pnl,
            "total_pnl_pct": (portfolio_pnl / portfolio_initial * 100.0) if portfolio_initial else 0.0,
            "active_count": len(strategies),
            "live_matched_count": matched,
            "tracked_count": sum(1 for s in strategies if s.get("tracking") == "tracked"),
            "zombie_count": sum(1 for s in strategies if s.get("tracking") == "zombie"),
            "orphan_count": orphan_count,
            "flint_serve_reachable": flint_serve_reachable,
            "now": datetime.utcnow().isoformat() + "Z",
        },
    })


@app.route("/api/strategy/<strategy_id>/equity-history")
def api_strategy_equity_history(strategy_id):
    """Proxy flint's /api/v1/paper/<session_id>/equity-history for a strategy,
    resolved via strategies.venue_paper_id. Powers the equity chart in the
    strategy detail modal."""
    import urllib.request
    with ledger() as conn:
        row = conn.execute(
            "SELECT strategy_id, strategy_name, venue_paper_id FROM strategies "
            "WHERE strategy_id = ?", (strategy_id,)
        ).fetchone()
    if not row:
        return jsonify({"error": "strategy not found"}), 404
    strategy = dict(row)
    sid = strategy.get("venue_paper_id")
    if not sid:
        return jsonify({"error": "no paper session for this strategy",
                        "strategy_id": strategy_id, "equity_curve": []}), 200
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:8000/api/v1/paper/{sid}/equity-history",
            headers={"Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return jsonify({"error": f"flint unreachable: {e}", "equity_curve": []}), 200
    return jsonify({
        "strategy_id": strategy_id,
        "strategy_name": strategy.get("strategy_name"),
        "session_id": sid,
        "equity_curve": payload.get("equity_curve") or [],
    })


@app.route("/api/killed-sessions")
def api_killed_sessions():
    """Recent paper sessions that were killed (orphan cleanup, manual,
    kill-switch, etc). Powers the 'Killed log' panel in the Paper tab."""
    with ledger() as conn:
        rows = conn.execute(
            """SELECT session_id, strategy_id, strategy_name, market, venue,
                      initial_capital, final_equity, final_pnl, total_trades,
                      killed_at, killed_by, reason
               FROM killed_sessions
               ORDER BY killed_at DESC
               LIMIT 100"""
        ).fetchall()
    return jsonify({"killed": [dict(r) for r in rows]})


@app.route("/api/kill-session", methods=["POST"])
def api_kill_session():
    """Kill a live paper session via flint serve + record it in
    killed_sessions. Body: {session_id, reason (optional)}. The caller (UI)
    is expected to confirm before sending — this endpoint will just do it."""
    import urllib.request
    import urllib.error
    from orchestrator.ledger import LEDGER_PATH, record_killed_session

    payload = request.get_json(silent=True) or {}
    session_id = payload.get("session_id")
    reason = payload.get("reason") or "manual kill from dashboard"
    if not session_id:
        return jsonify({"error": "session_id required"}), 400

    # Snapshot session state BEFORE killing so we record final equity/PnL.
    snapshot = {}
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:8000/api/v1/paper/status/{session_id}",
            headers={"Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            snapshot = json.loads(resp.read().decode("utf-8"))
    except Exception:
        pass

    try:
        kreq = urllib.request.Request(
            "http://127.0.0.1:8000/api/v1/paper/kill",
            data=json.dumps({"session_id": session_id}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(kreq, timeout=5) as resp:
            kresp = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return jsonify({"error": f"kill request failed: {e}"}), 502

    if not kresp.get("killed"):
        return jsonify({"error": "flint refused kill", "flint_response": kresp}), 502

    strategy_id = None
    with ledger() as conn:
        r = conn.execute(
            "SELECT strategy_id FROM strategies WHERE venue_paper_id = ?",
            (session_id,),
        ).fetchone()
        if r:
            strategy_id = r[0]

    record_killed_session(
        LEDGER_PATH,
        session_id=session_id,
        strategy_id=strategy_id,
        strategy_name=snapshot.get("strategy"),
        market=snapshot.get("market"),
        venue=snapshot.get("venue"),
        initial_capital=snapshot.get("initial_capital"),
        final_equity=snapshot.get("equity"),
        final_pnl=snapshot.get("pnl"),
        total_trades=snapshot.get("total_trades"),
        killed_by="manual",
        reason=reason,
    )
    return jsonify({"ok": True, "session_id": session_id, "strategy_id": strategy_id})


@app.route("/api/force-tick", methods=["POST"])
def api_force_tick():
    """Manually fire a scheduler tick. Returns immediately; tick runs async
    in a daemon thread. Used by the dashboard's 'Force tick' button.

    Note: a tick can take 5-30 minutes to complete (researcher subprocesses
    are slow). Multiple force-ticks are allowed; each spawns its own thread
    and they run in parallel. The scheduler's existing rotation rule
    prevents the same researcher from being dispatched twice in parallel
    (each tick picks the agent with fewest signals today)."""
    import threading
    from orchestrator.scheduler import tick
    def _run():
        try:
            tick(mock=False)
        except Exception:
            pass  # logged inside tick; don't crash the dashboard
    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return jsonify({"ok": True, "message": "Tick dispatched in background"})


@app.route("/api/strategy/<strategy_id>")
def api_strategy_detail(strategy_id):
    """Return strategy row + parent signal artifact + strategy.py + prelim
    backtest. Powers the per-strategy 'breakdown' modal in the dashboard.

    The interesting fields the researcher wrote are inside signal.json:
    economic_hypothesis (claim, mechanism, why_persists, capacity, half-life),
    signal_construction (formula, lookback, rebalance, transformations),
    preliminary_stats, prior_art_check, data_requirements."""
    from pathlib import Path as _P
    with ledger() as conn:
        strat_row = conn.execute(
            "SELECT * FROM strategies WHERE strategy_id = ?", (strategy_id,)
        ).fetchone()
        if not strat_row:
            return jsonify({"error": "strategy not found"}), 404
        strategy = dict(strat_row)
        sig_row = conn.execute(
            "SELECT * FROM signals WHERE signal_id = ?", (strategy["parent_signal_id"],)
        ).fetchone()
        signal = dict(sig_row) if sig_row else None

    result = {"strategy": strategy, "signal": signal,
              "signal_json": None, "strategy_py": None,
              "prelim_backtest": None, "filed_strategy_py": None}

    if signal:
        # signal.json — the researcher's full hypothesis artifact
        sig_json_path = _P(signal["artifact_path"]) if signal.get("artifact_path") else None
        if sig_json_path and sig_json_path.exists():
            try:
                result["signal_json"] = json.loads(sig_json_path.read_text())
            except Exception as e:
                result["signal_json_error"] = str(e)
        # strategy.py — the researcher's submitted code (Phase A direct-code path)
        if signal.get("strategy_py_path") and _P(signal["strategy_py_path"]).exists():
            result["strategy_py"] = _P(signal["strategy_py_path"]).read_text()
        # prelim_backtest.json — the researcher's own bridge run
        if signal.get("prelim_backtest_path") and _P(signal["prelim_backtest_path"]).exists():
            try:
                result["prelim_backtest"] = json.loads(_P(signal["prelim_backtest_path"]).read_text())
            except Exception as e:
                result["prelim_backtest_error"] = str(e)

    # filed strategy.py — what Tech actually backtested (may differ from
    # the signal's strategy.py if the researcher resubmitted; immutable post-A-2)
    filed = _P("firm/strategies") / strategy_id / "strategy.py"
    if filed.exists():
        result["filed_strategy_py"] = filed.read_text()

    # Lifecycle: transitions for both the strategy and its parent signal,
    # chronologically. This is what the user calls "current status, created,
    # under review, etc" — the full lineage.
    parent_sig = strategy.get("parent_signal_id")
    with ledger() as conn:
        if parent_sig:
            tr_rows = conn.execute(
                "SELECT entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning "
                "FROM transitions WHERE entity_id IN (?, ?) ORDER BY occurred_at",
                (strategy_id, parent_sig),
            ).fetchall()
            rej_rows = conn.execute(
                "SELECT target_id, target_type, rejected_by, rejected_at, stage, category, reasoning "
                "FROM rejections WHERE target_id IN (?, ?) ORDER BY rejected_at",
                (strategy_id, parent_sig),
            ).fetchall()
        else:
            tr_rows = conn.execute(
                "SELECT entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning "
                "FROM transitions WHERE entity_id = ? ORDER BY occurred_at",
                (strategy_id,),
            ).fetchall()
            rej_rows = conn.execute(
                "SELECT target_id, target_type, rejected_by, rejected_at, stage, category, reasoning "
                "FROM rejections WHERE target_id = ? ORDER BY rejected_at",
                (strategy_id,),
            ).fetchall()
    result["transitions"] = [dict(r) for r in tr_rows]
    result["rejections"] = [dict(r) for r in rej_rows]

    return jsonify(result)


@app.route("/api/signal/<signal_id>")
def api_signal_detail(signal_id):
    """Per-signal breakdown — mirror of /api/strategy/<id> but for the
    signal side (researcher's full hypothesis, prelim, all transitions,
    and any rejection reasons). Used by the Signals panel's Detail button.

    Note: a signal may NOT have a strategies row (rejected signals don't,
    nor do under_review or approved signals before Tech runs). We surface
    whatever exists."""
    from pathlib import Path as _P
    with ledger() as conn:
        sig_row = conn.execute(
            "SELECT * FROM signals WHERE signal_id = ?", (signal_id,)
        ).fetchone()
        if not sig_row:
            return jsonify({"error": "signal not found"}), 404
        signal = dict(sig_row)
        # Any strategies derived from this signal (could be 0 or more)
        strat_rows = conn.execute(
            "SELECT strategy_id, stage, oos_sharpe, strategy_name, created_at "
            "FROM strategies WHERE parent_signal_id = ? ORDER BY created_at",
            (signal_id,),
        ).fetchall()
        tr_rows = conn.execute(
            "SELECT entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning "
            "FROM transitions WHERE entity_id = ? ORDER BY occurred_at",
            (signal_id,),
        ).fetchall()
        rej_rows = conn.execute(
            "SELECT target_id, target_type, rejected_by, rejected_at, stage, category, reasoning "
            "FROM rejections WHERE target_id = ? ORDER BY rejected_at",
            (signal_id,),
        ).fetchall()

    result = {
        "signal": signal,
        "signal_json": None, "strategy_py": None, "prelim_backtest": None,
        "strategies": [dict(r) for r in strat_rows],
        "transitions": [dict(r) for r in tr_rows],
        "rejections": [dict(r) for r in rej_rows],
    }
    sig_json_path = _P(signal["artifact_path"]) if signal.get("artifact_path") else None
    if sig_json_path and sig_json_path.exists():
        try:
            result["signal_json"] = json.loads(sig_json_path.read_text())
        except Exception as e:
            result["signal_json_error"] = str(e)
    if signal.get("strategy_py_path") and _P(signal["strategy_py_path"]).exists():
        result["strategy_py"] = _P(signal["strategy_py_path"]).read_text()
    if signal.get("prelim_backtest_path") and _P(signal["prelim_backtest_path"]).exists():
        try:
            result["prelim_backtest"] = json.loads(_P(signal["prelim_backtest_path"]).read_text())
        except Exception as e:
            result["prelim_backtest_error"] = str(e)
    return jsonify(result)


@app.route("/api/human-approve-live", methods=["POST"])
def api_human_approve():
    """The one mutation: promote a live_pending_signoff strategy to live_real."""
    data = request.json
    strategy_id = data.get("strategy_id")
    name = data.get("name")
    notes = data.get("notes", "")
    if not strategy_id or not name:
        return jsonify({"error": "strategy_id and name required"}), 400
    try:
        # Adapt: our human_approve_live expects 'live_pending_signoff' -> 'live'
        # but our schema now uses 'live_real'. Update in place:
        from orchestrator import _now
        with ledger() as conn:
            cur = conn.execute("SELECT stage FROM strategies WHERE strategy_id = ?", (strategy_id,)).fetchone()
            if not cur:
                return jsonify({"error": "strategy not found"}), 404
            if cur["stage"] != "live_pending_signoff":
                return jsonify({"error": f"strategy in stage '{cur['stage']}', not 'live_pending_signoff'"}), 400
            conn.execute(
                """UPDATE strategies SET stage = 'live_real',
                   human_signed_off_by = ?, human_signed_off_at = ?, stage_entered_at = ?
                   WHERE strategy_id = ?""",
                (name, _now(), _now(), strategy_id),
            )
            conn.execute(
                """INSERT INTO transitions (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning)
                   VALUES ('strategy', ?, 'live_pending_signoff', 'live_real', ?, ?, ?)""",
                (strategy_id, f"human:{name}", _now(), notes),
            )
        return jsonify({"ok": True, "strategy_id": strategy_id, "stage": "live_real"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ---------- HTML ----------
DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Kubera</title>
<style>
  * { box-sizing: border-box; }
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
         margin: 0; padding: 0; background: #0d0d0d; color: #e8e8e8; font-size: 13px; }
  header { padding: 16px 24px; border-bottom: 1px solid #222; display: flex;
           justify-content: space-between; align-items: center; }
  h1 { margin: 0; font-size: 18px; font-weight: 500; letter-spacing: -0.01em; }
  .muted { color: #888; font-size: 12px; }
  .tick { color: #4ade80; }
  main { padding: 20px 24px; display: grid; grid-template-columns: 1.2fr 1fr 1fr; gap: 20px; }
  .panel { background: #141414; border: 1px solid #222; border-radius: 8px; padding: 16px; }
  .panel h2 { margin: 0 0 12px; font-size: 13px; font-weight: 500; color: #b0b0b0;
              text-transform: uppercase; letter-spacing: 0.04em; }
  .pipeline-row { display: grid; grid-template-columns: repeat(7, 1fr); gap: 6px; margin-bottom: 12px; }
  .stage { padding: 10px 8px; border-radius: 6px; text-align: center; border: 1px solid transparent; }
  .stage-label { font-size: 10px; color: #888; text-transform: uppercase; margin-bottom: 4px; letter-spacing: 0.04em; }
  .stage-count { font-size: 22px; font-weight: 500; }
  .stage-bt { background: #1a1a2e; border-color: #2a2a4a; }
  .stage-paper { background: #1a2a1a; border-color: #2a4a2a; }
  .stage-livesim { background: #2a2a0d; border-color: #4a4a1a; }
  .stage-pending { background: #3a2a0a; border-color: #6a4a1a; color: #fbbf24; }
  .stage-livereal { background: #0a3a1a; border-color: #1a6a3a; color: #4ade80; }
  .stage-paused { background: #2a1a1a; border-color: #4a2a2a; }
  .stage-killed { background: #3a0a0a; border-color: #6a1a1a; color: #f87171; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  th { text-align: left; padding: 6px 8px; border-bottom: 1px solid #333; color: #888;
       font-weight: 500; text-transform: uppercase; font-size: 10px; letter-spacing: 0.04em; }
  td { padding: 6px 8px; border-bottom: 1px solid #1a1a1a; }
  tr:hover { background: #1a1a1a; }
  .mono { font-family: "SF Mono", Menlo, monospace; font-size: 11px; }
  .pill { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 10px;
          text-transform: uppercase; letter-spacing: 0.04em; font-weight: 500; }
  .pill-bt { background: #1a1a2e; color: #a0a0c0; }
  .pill-paper { background: #1a2a1a; color: #8fc08f; }
  .pill-livesim { background: #2a2a0d; color: #d4c057; }
  .pill-pending { background: #3a2a0a; color: #fbbf24; }
  .pill-livereal { background: #0a3a1a; color: #4ade80; }
  .pill-paused { background: #2a1a1a; color: #c08f8f; }
  .pill-killed { background: #3a0a0a; color: #f87171; }
  button { background: #1f6f3f; color: white; border: none; padding: 6px 14px;
           border-radius: 6px; font-size: 12px; cursor: pointer; font-family: inherit; }
  button:hover { background: #2a8050; }
  button:disabled { opacity: 0.5; cursor: not-allowed; }
  .timeline-entry { padding: 8px 0; border-bottom: 1px solid #1a1a1a; font-size: 12px; }
  .timeline-entry:last-child { border: none; }
  .reject { color: #f87171; }
  .approve { color: #4ade80; }
  .promote { color: #60a5fa; }
  .session { color: #c084fc; }
  .chart-canvas { width: 100%; height: 180px; }
  .reasoning { color: #888; font-size: 11px; margin-top: 2px; line-height: 1.4; }
  .modal { display: none; position: fixed; top: 0; left: 0; right: 0; bottom: 0;
           background: rgba(0,0,0,0.8); z-index: 100; align-items: center; justify-content: center; }
  .modal.open { display: flex; }
  .modal-content { background: #141414; border: 1px solid #333; border-radius: 8px;
                   padding: 24px; max-width: 520px; width: 90%; }
  .modal input, .modal textarea { width: 100%; background: #0d0d0d; border: 1px solid #333;
                                   color: white; padding: 8px 12px; border-radius: 6px;
                                   font-family: inherit; font-size: 13px; margin-top: 6px; }
  .modal textarea { resize: vertical; min-height: 80px; }
  .modal label { font-size: 11px; color: #888; text-transform: uppercase;
                 letter-spacing: 0.04em; margin-top: 12px; display: block; }
  .modal-buttons { display: flex; gap: 10px; margin-top: 20px; justify-content: flex-end; }
  .btn-cancel { background: #333; }
  .btn-cancel:hover { background: #444; }
  .kbd { font-family: monospace; font-size: 11px; background: #222; padding: 2px 6px;
         border-radius: 3px; border: 1px solid #333; }
  .btn-secondary { background: #1f3f6f; }
  .btn-secondary:hover { background: #2a508a; }
  .btn-detail { background: #2a2a2a; color: #b0b0b0; padding: 3px 10px; font-size: 11px; }
  .btn-detail:hover { background: #3a3a3a; }
  .agent-row { display: grid; grid-template-columns: 1fr 80px 80px 60px;
               gap: 8px; padding: 6px 0; border-bottom: 1px solid #1a1a1a;
               font-size: 12px; align-items: center; }
  .agent-row:last-child { border: none; }
  .agent-status { width: 8px; height: 8px; border-radius: 50%; display: inline-block; margin-right: 6px; }
  .agent-status.active { background: #4ade80; }
  .agent-status.inactive { background: #555; }
  .agent-status.in-flight { background: #fbbf24; box-shadow: 0 0 6px #fbbf24; animation: pulse 1.5s infinite; }
  @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.5; } }
  .modal-content.wide { max-width: 900px; max-height: 85vh; overflow-y: auto; }
  .detail-section { margin-bottom: 16px; padding-bottom: 12px; border-bottom: 1px solid #2a2a2a; }
  .detail-section:last-child { border: none; }
  .detail-section h3 { margin: 0 0 6px; font-size: 12px; font-weight: 600;
                       color: #b0b0b0; text-transform: uppercase; letter-spacing: 0.04em; }
  .detail-section p { margin: 4px 0; font-size: 12px; color: #d8d8d8; line-height: 1.5; }
  .detail-section .stat { display: inline-block; margin-right: 16px; font-size: 11px; color: #888; }
  .detail-section .stat strong { color: #e8e8e8; font-family: "SF Mono", Menlo, monospace; }
  .code-block { background: #0a0a0a; border: 1px solid #222; border-radius: 4px;
                padding: 10px; font-family: "SF Mono", Menlo, monospace; font-size: 11px;
                color: #d0d0d0; overflow-x: auto; max-height: 280px; overflow-y: auto;
                white-space: pre; }
  .header-actions { display: flex; gap: 12px; align-items: center; }
  .tabs { display: flex; gap: 4px; margin-left: 24px; }
  .tab { background: transparent; color: #888; border: 1px solid transparent;
         padding: 6px 14px; cursor: pointer; font-size: 12px; border-radius: 6px 6px 0 0;
         border-bottom: 1px solid #222; }
  .tab:hover { color: #b0b0b0; background: #1a1a1a; }
  .tab.active { color: #e8e8e8; background: #141414; border-color: #2a2a2a;
                border-bottom-color: #141414; }
  .portfolio-stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
  .portfolio-stat { background: #0a0a0a; border: 1px solid #222; border-radius: 6px; padding: 14px; }
  .portfolio-stat .label { font-size: 10px; color: #888; text-transform: uppercase; letter-spacing: 0.04em; }
  .portfolio-stat .value { font-size: 22px; font-weight: 500; margin-top: 4px; font-family: "SF Mono", Menlo, monospace; }
  .pnl-positive { color: #4ade80; }
  .pnl-negative { color: #f87171; }
  .pnl-neutral { color: #b0b0b0; }
  .infra-pill { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 10px;
                text-transform: uppercase; letter-spacing: 0.04em; }
  .infra-pill.up { background: #0a3a1a; color: #4ade80; }
  .infra-pill.down { background: #3a0a0a; color: #f87171; }
  .track-pill { display: inline-block; padding: 1px 7px; border-radius: 8px; font-size: 9px;
                text-transform: uppercase; letter-spacing: 0.05em; margin-left: 6px; vertical-align: middle; }
  .track-tracked { background: #0a2a2a; color: #7dd3fc; }
  .track-orphan  { background: #3a2a0a; color: #fbbf24; }
  .track-zombie  { background: #3a0a0a; color: #f87171; }
  .btn-kill { background: #2a0a0a; color: #f87171; border: 1px solid #5a2020;
              font-size: 11px; padding: 3px 9px; border-radius: 4px; cursor: pointer; }
  .btn-kill:hover { background: #3a0a0a; }
  .equity-chart-wrap { position: relative; height: 240px; background: #0a0a0a;
                       border: 1px solid #222; border-radius: 6px; padding: 8px; }
  .equity-chart-legend { font-size: 11px; color: #888; margin-top: 6px; display: flex; gap: 16px; }
  .equity-chart-legend .sw { display: inline-block; width: 10px; height: 10px; border-radius: 2px;
                             margin-right: 4px; vertical-align: middle; }
</style>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/chartjs-adapter-date-fns@3.0.0/dist/chartjs-adapter-date-fns.bundle.min.js"></script>
</head>
<body>
<header>
  <div>
    <h1>Kubera</h1>
    <div class="muted">Autonomous quant pipeline · <span id="last-update">loading...</span></div>
  </div>
  <div class="tabs">
    <button class="tab active" id="tab-overview-btn" onclick="showTab('overview')">Overview</button>
    <button class="tab" id="tab-paper-btn" onclick="showTab('paper')">Paper</button>
  </div>
  <div class="header-actions">
    <button class="btn-secondary" id="force-tick-btn" onclick="forceTick()" title="Manually fire a scheduler tick (parallel researchers + qsd + tech in one shot)">Force tick</button>
    <span class="muted"><span id="throughput">—</span> sessions / hr</span>
  </div>
</header>

<main id="paper-tab" style="display: none; grid-template-columns: 1fr;">
  <div class="panel" style="grid-column: 1 / -1;">
    <h2>Paper portfolio</h2>
    <div class="portfolio-stats" id="paper-portfolio-stats">
      <div class="portfolio-stat"><div class="label">Active strategies</div><div class="value">—</div></div>
      <div class="portfolio-stat"><div class="label">Total equity</div><div class="value">—</div></div>
      <div class="portfolio-stat"><div class="label">Total PnL</div><div class="value">—</div></div>
      <div class="portfolio-stat"><div class="label">Total PnL %</div><div class="value">—</div></div>
    </div>
    <div class="muted" style="margin-top: 10px; font-size: 11px;">
      flint serve: <span id="flint-serve-status" class="infra-pill up">checking…</span>
    </div>
  </div>

  <div class="panel" style="grid-column: 1 / -1;">
    <h2>Strategies in paper / live</h2>
    <table id="paper-strategies-table">
      <thead><tr>
        <th>Name</th>
        <th>Stage</th>
        <th>Market</th>
        <th>Initial</th>
        <th>Equity</th>
        <th>PnL ($)</th>
        <th>PnL (%)</th>
        <th>Trades</th>
        <th>Positions</th>
        <th>WF Sharpe</th>
        <th>Status</th>
        <th>Days</th>
        <th></th>
      </tr></thead>
      <tbody></tbody>
    </table>
  </div>

  <div class="panel" style="grid-column: 1 / -1;">
    <h2>Killed sessions</h2>
    <div class="muted" style="font-size: 11px; margin-bottom: 8px;">
      Recent paper sessions that were killed (orphan cleanup, manual, kill-switch).
    </div>
    <table id="killed-sessions-table">
      <thead><tr>
        <th>Killed at (UTC)</th>
        <th>Name</th>
        <th>Strategy ID</th>
        <th>Market</th>
        <th>Trades</th>
        <th>Final PnL</th>
        <th>Reason</th>
        <th>By</th>
      </tr></thead>
      <tbody></tbody>
    </table>
  </div>
</main>

<main id="overview-tab">
  <div class="panel" style="grid-column: 1 / -1;">
    <h2>Strategy pipeline</h2>
    <div class="pipeline-row" id="pipeline"></div>
    <div class="muted" style="font-size: 11px; margin-top: 8px;">
      Auto-promotion between stages. Human signoff required only for <span class="pill pill-livereal">live_real</span>.
    </div>
  </div>

  <div class="panel">
    <h2>Strategies</h2>
    <table id="strategies-table">
      <thead><tr>
        <th>Name</th>
        <th>Stage</th>
        <th>Status</th>
        <th>OOS</th>
        <th>Paper Sharpe</th>
        <th>PnL</th>
        <th>Days</th>
        <th></th>
        <th></th>
      </tr></thead>
      <tbody></tbody>
    </table>
  </div>

  <div class="panel">
    <h2>Signals</h2>
    <table id="signals-table">
      <thead><tr>
        <th>ID</th>
        <th>Researcher</th>
        <th>Status</th>
        <th>Direct-code</th>
        <th>Created</th>
        <th></th>
      </tr></thead>
      <tbody></tbody>
    </table>
  </div>

  <div class="panel">
    <h2>Live timeline</h2>
    <div id="timeline"></div>
  </div>

  <div class="panel">
    <h2>Rejection breakdown</h2>
    <canvas id="rejection-chart" class="chart-canvas"></canvas>
    <table style="margin-top: 12px;">
      <thead><tr><th>Category</th><th style="text-align: right;">Count</th></tr></thead>
      <tbody id="rejection-table"></tbody>
    </table>
  </div>

  <div class="panel">
    <h2>Paper PnL (aggregate)</h2>
    <canvas id="pnl-chart" class="chart-canvas"></canvas>
  </div>

  <div class="panel">
    <h2>Agents</h2>
    <div style="font-size: 11px; color: #666; margin-bottom: 8px;
                display: grid; grid-template-columns: 1fr 80px 80px 60px;
                gap: 8px; padding: 0 0 4px; border-bottom: 1px solid #2a2a2a;
                text-transform: uppercase; letter-spacing: 0.04em;">
      <div>Agent · Role</div>
      <div style="text-align:right;">Today</div>
      <div style="text-align:right;">Quota</div>
      <div style="text-align:right;">State</div>
    </div>
    <div id="agents-list"></div>
    <div class="muted" style="font-size: 10px; margin-top: 8px;">
      <span class="agent-status active"></span> idle &nbsp;
      <span class="agent-status in-flight"></span> in flight &nbsp;
      <span class="agent-status inactive"></span> deactivated
    </div>
  </div>

  <div class="panel" style="grid-column: 2 / -1;">
    <h2>Recent sessions</h2>
    <table>
      <thead><tr><th>#</th><th>Role</th><th>Started</th><th>Tokens</th><th>Notes</th></tr></thead>
      <tbody id="sessions-table"></tbody>
    </table>
  </div>
</main>

<div class="modal" id="strategy-detail-modal">
  <div class="modal-content wide">
    <div style="display: flex; justify-content: space-between; align-items: center;">
      <h2 style="margin: 0;">Strategy breakdown</h2>
      <button class="btn-cancel" onclick="closeStrategyDetail()">Close</button>
    </div>
    <div id="strategy-detail-body" style="margin-top: 16px;">
      <div class="muted">Loading…</div>
    </div>
  </div>
</div>

<div class="modal" id="signal-detail-modal">
  <div class="modal-content wide">
    <div style="display: flex; justify-content: space-between; align-items: center;">
      <h2 style="margin: 0;">Signal breakdown</h2>
      <button class="btn-cancel" onclick="closeSignalDetail()">Close</button>
    </div>
    <div id="signal-detail-body" style="margin-top: 16px;">
      <div class="muted">Loading…</div>
    </div>
  </div>
</div>

<div class="modal" id="signoff-modal">
  <div class="modal-content">
    <h2 style="margin-top: 0;">Approve strategy for live_real</h2>
    <div class="muted" style="margin-bottom: 16px;">
      This promotes <span class="mono" id="modal-strategy-id"></span> to live trading with real capital.
      This is the one action the autonomous pipeline cannot take.
    </div>
    <label>Your name (for audit log)</label>
    <input id="modal-name" placeholder="e.g. So">
    <label>Notes</label>
    <textarea id="modal-notes" placeholder="e.g. Approving with 1% NAV cap"></textarea>
    <div class="modal-buttons">
      <button class="btn-cancel" onclick="closeModal()">Cancel</button>
      <button onclick="submitSignoff()">Promote to live_real</button>
    </div>
  </div>
</div>

<script>
const STAGES = [
  ['backtested', 'stage-bt', 'pill-bt'],
  ['paper_trading', 'stage-paper', 'pill-paper'],
  ['live_simulated', 'stage-livesim', 'pill-livesim'],
  ['live_pending_signoff', 'stage-pending', 'pill-pending'],
  ['live_real', 'stage-livereal', 'pill-livereal'],
  ['paused', 'stage-paused', 'pill-paused'],
  ['killed', 'stage-killed', 'pill-killed'],
];

let modalStrategyId = null;

async function refresh() {
  const [state, transitions, sessions, rejections, pnl] = await Promise.all([
    fetch('/api/state').then(r => r.json()),
    fetch('/api/transitions?limit=30').then(r => r.json()),
    fetch('/api/sessions?limit=20').then(r => r.json()),
    fetch('/api/rejections?limit=50').then(r => r.json()),
    fetch('/api/paper-pnl').then(r => r.json()),
  ]);

  document.getElementById('last-update').innerHTML =
    '<span class="tick">●</span> live · ' + new Date(state.now).toLocaleTimeString();

  const totalThroughput = Object.values(state.throughput_1h).reduce((a, b) => a + b.count, 0);
  document.getElementById('throughput').textContent = totalThroughput;

  // Pipeline
  const pipeline = document.getElementById('pipeline');
  pipeline.innerHTML = '';
  for (const [stage, stageClass] of STAGES) {
    const count = state.strategies_by_stage[stage] || 0;
    const div = document.createElement('div');
    div.className = 'stage ' + stageClass;
    div.innerHTML = `<div class="stage-label">${stage.replace(/_/g, ' ')}</div>
                     <div class="stage-count">${count}</div>`;
    pipeline.appendChild(div);
  }

  // Strategies table
  const stratsBody = document.querySelector('#strategies-table tbody');
  stratsBody.innerHTML = '';
  for (const s of state.strategies) {
    const stageClass = STAGES.find(x => x[0] === s.stage)?.[2] || 'pill-bt';
    const actionCol = s.stage === 'live_pending_signoff'
      ? `<button onclick="openModal('${s.strategy_id}')">Approve live</button>`
      : '';
    const oos = s.oos_sharpe != null ? s.oos_sharpe.toFixed(2) : '—';
    const paperSharpe = s.paper_sharpe != null ? s.paper_sharpe.toFixed(2) : '—';
    const pnl = s.paper_pnl_usd != null ? `$${s.paper_pnl_usd.toFixed(0)}` : '—';
    const days = s.paper_days_completed || 0;
    // Display name: prefer the Strategy class's .name (post 2026-04-22),
    // fall back to id-prefix for legacy rows where strategy_name is NULL.
    const displayName = s.strategy_name
      ? `<span title="${_esc(s.strategy_id)}">${_esc(s.strategy_name)}</span>`
      : `<span class="mono muted">${_esc(s.strategy_id.slice(0, 14))}</span>`;
    // Derived status — more descriptive than the stage label alone
    const statusText = _strategyStatusText(s);
    stratsBody.insertAdjacentHTML('beforeend', `
      <tr>
        <td>${displayName}</td>
        <td><span class="pill ${stageClass}">${s.stage.replace(/_/g, ' ')}</span></td>
        <td class="muted" style="font-size: 11px;">${_esc(statusText)}</td>
        <td>${oos}</td>
        <td>${paperSharpe}</td>
        <td>${pnl}</td>
        <td>${days}</td>
        <td><button class="btn-detail" onclick="openStrategyDetail('${s.strategy_id}')">Detail</button></td>
        <td>${actionCol}</td>
      </tr>
    `);
  }

  // Signals table
  const sigsBody = document.querySelector('#signals-table tbody');
  sigsBody.innerHTML = '';
  for (const sig of (state.signals || [])) {
    const created = sig.created_at ? new Date(sig.created_at).toLocaleString() : '—';
    const directCode = sig.strategy_py_path ? '<span class="approve">✓</span>' : '<span class="muted">—</span>';
    let statusPillClass = 'pill-bt';
    if (sig.status === 'approved' || sig.status === 'in_implementation') statusPillClass = 'pill-paper';
    else if (sig.status === 'rejected') statusPillClass = 'pill-killed';
    else if (sig.status === 'under_review') statusPillClass = 'pill-livesim';
    sigsBody.insertAdjacentHTML('beforeend', `
      <tr>
        <td class="mono">${_esc(sig.signal_id.slice(0, 14))}</td>
        <td class="muted">${_esc(sig.researcher_id || '')}</td>
        <td><span class="pill ${statusPillClass}">${_esc(sig.status.replace(/_/g, ' '))}</span></td>
        <td style="text-align: center;">${directCode}</td>
        <td class="muted" style="font-size: 11px;">${_esc(created)}</td>
        <td><button class="btn-detail" onclick="openSignalDetail('${sig.signal_id}')">Detail</button></td>
      </tr>
    `);
  }

  // Agents pane
  const agentsList = document.getElementById('agents-list');
  agentsList.innerHTML = '';
  for (const a of state.agents) {
    let stateLabel, statusClass;
    if (!a.active) {
      stateLabel = 'off'; statusClass = 'inactive';
    } else if (a.in_flight) {
      stateLabel = 'busy'; statusClass = 'in-flight';
    } else {
      stateLabel = 'idle'; statusClass = 'active';
    }
    const quota = a.daily_signal_quota || '—';
    const today = a.submitted_today || 0;
    agentsList.insertAdjacentHTML('beforeend', `
      <div class="agent-row">
        <div>
          <span class="agent-status ${statusClass}"></span>
          <span class="mono">${a.agent_id}</span>
          <span class="muted" style="margin-left: 6px; font-size: 10px;">${a.role}</span>
        </div>
        <div style="text-align: right;" class="mono">${today}</div>
        <div style="text-align: right;" class="mono muted">${quota}</div>
        <div style="text-align: right; font-size: 10px; color: #888;">${stateLabel}</div>
      </div>
    `);
  }

  // Timeline
  const tl = document.getElementById('timeline');
  tl.innerHTML = '';
  for (const t of transitions.slice(0, 15)) {
    const time = new Date(t.occurred_at).toLocaleTimeString();
    let color = '';
    if (t.to_status === 'rejected') color = 'reject';
    else if (t.to_status === 'approved') color = 'approve';
    else if (t.to_status === 'live_real' || t.to_status?.startsWith('live')) color = 'promote';
    else if (t.actor?.startsWith('auto_promoter')) color = 'promote';
    tl.insertAdjacentHTML('beforeend', `
      <div class="timeline-entry">
        <div>
          <span class="muted">${time}</span>
          <span class="mono">${t.entity_id?.slice(0, 14) || ''}</span>
          <span class="${color}">${t.from_status || '∅'} → ${t.to_status}</span>
          <span class="muted">by ${t.actor}</span>
        </div>
        ${t.reasoning ? `<div class="reasoning">${t.reasoning.slice(0, 120)}${t.reasoning.length > 120 ? '…' : ''}</div>` : ''}
      </div>
    `);
  }

  // Rejection breakdown
  const rejBody = document.getElementById('rejection-table');
  rejBody.innerHTML = '';
  const rejEntries = Object.entries(state.rejections_by_category).sort((a, b) => b[1] - a[1]);
  for (const [cat, count] of rejEntries) {
    rejBody.insertAdjacentHTML('beforeend', `
      <tr><td>${cat.replace(/_/g, ' ')}</td><td style="text-align: right;" class="mono">${count}</td></tr>
    `);
  }
  drawRejectionChart(rejEntries);

  // Paper PnL chart
  drawPnlChart(pnl);

  // Sessions
  const sessBody = document.getElementById('sessions-table');
  sessBody.innerHTML = '';
  for (const s of sessions.slice(0, 12)) {
    sessBody.insertAdjacentHTML('beforeend', `
      <tr>
        <td class="mono">${s.session_id}</td>
        <td>${s.role}</td>
        <td>${new Date(s.started_at).toLocaleTimeString()}</td>
        <td class="mono">${(s.tokens_used || 0).toLocaleString()}</td>
        <td class="muted">${(s.notes || '').slice(0, 60)}</td>
      </tr>
    `);
  }
}

function drawRejectionChart(entries) {
  const canvas = document.getElementById('rejection-chart');
  const ctx = canvas.getContext('2d');
  const w = canvas.width = canvas.offsetWidth;
  const h = canvas.height = 180;
  ctx.clearRect(0, 0, w, h);
  if (!entries.length) return;
  const maxCount = Math.max(...entries.map(e => e[1]));
  const barW = w / Math.max(entries.length, 1);
  const padding = 10;
  entries.forEach(([cat, count], i) => {
    const barH = (count / maxCount) * (h - 40);
    ctx.fillStyle = '#4ade80';
    ctx.fillRect(i * barW + padding, h - barH - 20, barW - padding * 2, barH);
    ctx.fillStyle = '#888';
    ctx.font = '10px monospace';
    ctx.textAlign = 'center';
    ctx.fillText(count, i * barW + barW / 2, h - barH - 24);
  });
}

function drawPnlChart(fills) {
  const canvas = document.getElementById('pnl-chart');
  const ctx = canvas.getContext('2d');
  const w = canvas.width = canvas.offsetWidth;
  const h = canvas.height = 180;
  ctx.clearRect(0, 0, w, h);
  if (!fills.length) {
    ctx.fillStyle = '#555';
    ctx.font = '12px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('No paper fills yet', w / 2, h / 2);
    return;
  }
  // Cumulative PnL over time
  let cum = 0;
  const points = fills.map(f => {
    cum += (f.pnl_contribution_usd || 0);
    return { t: new Date(f.filled_at).getTime(), v: cum };
  });
  const tMin = points[0].t, tMax = points[points.length - 1].t;
  const vs = points.map(p => p.v);
  const vMin = Math.min(...vs, 0), vMax = Math.max(...vs, 0);
  const vRange = vMax - vMin || 1;
  const pad = 20;
  // Zero line
  const zeroY = h - pad - ((0 - vMin) / vRange) * (h - pad * 2);
  ctx.strokeStyle = '#333';
  ctx.beginPath();
  ctx.moveTo(0, zeroY); ctx.lineTo(w, zeroY); ctx.stroke();
  // Line
  ctx.strokeStyle = '#4ade80';
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  points.forEach((p, i) => {
    const x = (p.t - tMin) / Math.max(tMax - tMin, 1) * w;
    const y = h - pad - ((p.v - vMin) / vRange) * (h - pad * 2);
    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  });
  ctx.stroke();
  // Current value
  ctx.fillStyle = '#4ade80';
  ctx.font = '11px monospace';
  ctx.textAlign = 'right';
  ctx.fillText(`$${cum.toFixed(0)}`, w - 6, 14);
}

function openModal(strategyId) {
  modalStrategyId = strategyId;
  document.getElementById('modal-strategy-id').textContent = strategyId;
  document.getElementById('modal-name').value = '';
  document.getElementById('modal-notes').value = '';
  document.getElementById('signoff-modal').classList.add('open');
}

function closeModal() {
  document.getElementById('signoff-modal').classList.remove('open');
  modalStrategyId = null;
}

async function submitSignoff() {
  const name = document.getElementById('modal-name').value.trim();
  const notes = document.getElementById('modal-notes').value.trim();
  if (!name) { alert('Name required'); return; }
  const res = await fetch('/api/human-approve-live', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({strategy_id: modalStrategyId, name, notes}),
  });
  const data = await res.json();
  if (data.ok) {
    closeModal();
    refresh();
  } else {
    alert('Error: ' + data.error);
  }
}

async function forceTick() {
  const btn = document.getElementById('force-tick-btn');
  btn.disabled = true;
  const original = btn.textContent;
  btn.textContent = 'Dispatching…';
  try {
    const res = await fetch('/api/force-tick', {method: 'POST'});
    const data = await res.json();
    if (data.ok) {
      btn.textContent = 'Tick fired';
      setTimeout(() => { btn.textContent = original; btn.disabled = false; }, 4000);
      refresh();
    } else {
      btn.textContent = 'Failed';
      alert('Force tick failed: ' + (data.error || 'unknown'));
      setTimeout(() => { btn.textContent = original; btn.disabled = false; }, 2000);
    }
  } catch (e) {
    btn.textContent = original; btn.disabled = false;
    alert('Force tick error: ' + e.message);
  }
}

function _esc(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

// Derived status text — more descriptive than the stage label alone.
// Reflects WHY the strategy is in its current stage, not just where it is.
function _strategyStatusText(s) {
  const stage = s.stage;
  const oos = s.oos_sharpe;
  const PAPER_GATE = 0.8;  // mirrors promotion_rules.bt_to_paper.min_oos_sharpe default
  if (stage === 'backtested') {
    if (oos == null) return 'no metrics yet';
    if (oos < PAPER_GATE) return `below paper gate (oos ${oos.toFixed(2)} < ${PAPER_GATE})`;
    if (s.venue_paper_id) return 'paper session started; awaiting promoter';
    return 'awaiting paper start';
  }
  if (stage === 'paper_trading') return `paper running (${s.paper_days_completed || 0}d)`;
  if (stage === 'live_simulated') return `live-sim running (${s.paper_days_completed || 0}d)`;
  if (stage === 'live_pending_signoff') return 'awaiting CIO signoff';
  if (stage === 'live_real') return s.human_signed_off_by ? `live, approved by ${s.human_signed_off_by}` : 'live';
  if (stage === 'paused') return 'paused (operator or decay rule)';
  if (stage === 'killed') return 'killed (kill switch tripped)';
  return stage;
}

async function openStrategyDetail(strategyId) {
  const modal = document.getElementById('strategy-detail-modal');
  const body = document.getElementById('strategy-detail-body');
  body.innerHTML = '<div class="muted">Loading…</div>';
  modal.classList.add('open');

  try {
    const data = await fetch(`/api/strategy/${strategyId}`).then(r => r.json());
    if (data.error) {
      body.innerHTML = `<div class="reject">Error: ${_esc(data.error)}</div>`;
      return;
    }

    const s = data.strategy || {};
    const sj = data.signal_json || {};
    const eh = sj.economic_hypothesis || {};
    const sc = sj.signal_construction || {};
    const ps = sj.preliminary_stats || {};
    const pa = sj.prior_art_check || {};
    const dr = sj.data_requirements || {};
    const u = sj.universe || {};
    const pb = data.prelim_backtest || {};

    let html = '';

    // Header — strategy id, stage, parent signal, researcher, parent signal status
    const sigStatus = data.signal ? data.signal.status : null;
    html += `<div class="detail-section">
      <div class="mono" style="font-size: 14px;">${_esc(strategyId)}</div>
      <div class="muted" style="margin-top: 4px;">
        Parent signal <span class="mono">${_esc(s.parent_signal_id)}</span>${sigStatus ? ` (status <span class="mono">${_esc(sigStatus)}</span>)` : ''}
        ${data.signal && data.signal.researcher_id ? ` · researcher <span class="mono">${_esc(data.signal.researcher_id)}</span>` : ''}
        · strategy stage <span class="mono">${_esc(s.stage)}</span>
      </div>
    </div>`;

    // Equity chart (paper session) — injected only if strategy has a paper session.
    if (s.venue_paper_id) {
      html += `<div class="detail-section">
        <h3>Paper equity curve</h3>
        <div class="equity-chart-wrap">
          <canvas id="equity-chart-${_esc(strategyId)}"></canvas>
        </div>
        <div class="equity-chart-legend">
          <span><span class="sw" style="background:#64748b;"></span>replay</span>
          <span><span class="sw" style="background:#7dd3fc;"></span>live</span>
          <span class="muted" id="equity-chart-summary-${_esc(strategyId)}"></span>
        </div>
      </div>`;
    }

    // Lifecycle — chronological transitions from signal-creation through current state.
    // Each row: timestamp, what changed, who changed it, reasoning if any.
    const transitions = data.transitions || [];
    if (transitions.length) {
      html += `<div class="detail-section">
        <h3>Lifecycle (${transitions.length} step${transitions.length === 1 ? '' : 's'})</h3>
        <table style="width: 100%; font-size: 11px;">
          <thead><tr>
            <th style="text-align:left; padding: 4px 6px; color: #888;">When</th>
            <th style="text-align:left; padding: 4px 6px; color: #888;">Entity</th>
            <th style="text-align:left; padding: 4px 6px; color: #888;">Transition</th>
            <th style="text-align:left; padding: 4px 6px; color: #888;">By</th>
          </tr></thead>
          <tbody>`;
      for (const t of transitions) {
        const when = new Date(t.occurred_at).toLocaleString();
        const ent = t.entity_type === 'signal' ? 'sig' : 'strat';
        let arrowClass = '';
        if (t.to_status === 'rejected') arrowClass = 'reject';
        else if (t.to_status === 'approved' || t.to_status === 'live_real') arrowClass = 'approve';
        else if (String(t.to_status || '').startsWith('live')) arrowClass = 'promote';
        else if (String(t.actor || '').includes('auto_promot')) arrowClass = 'promote';
        const fromStatus = t.from_status || '∅';
        let row = `<tr>
          <td style="padding: 4px 6px; color: #aaa; white-space: nowrap;" class="mono">${_esc(when)}</td>
          <td style="padding: 4px 6px;" class="muted">${_esc(ent)}</td>
          <td style="padding: 4px 6px;"><span class="${arrowClass}">${_esc(fromStatus)} → ${_esc(t.to_status)}</span></td>
          <td style="padding: 4px 6px;" class="muted mono">${_esc(t.actor)}</td>
        </tr>`;
        if (t.reasoning) {
          row += `<tr><td colspan="4" style="padding: 0 6px 6px; color: #888; font-size: 11px; line-height: 1.4;">↳ ${_esc(t.reasoning).slice(0, 600)}${(t.reasoning || '').length > 600 ? '…' : ''}</td></tr>`;
        }
        html += row;
      }
      html += `</tbody></table></div>`;
    }

    // Rejections — only render if any. Most strategies that exist have an
    // approved parent signal (so 0 rejections); but if a researcher
    // resubmitted a similar idea and the parent signal had history, it
    // shows up here.
    const rejections = data.rejections || [];
    if (rejections.length) {
      html += `<div class="detail-section">
        <h3>Rejections (${rejections.length})</h3>`;
      for (const r of rejections) {
        const when = new Date(r.rejected_at).toLocaleString();
        html += `<div style="padding: 8px 0; border-bottom: 1px solid #2a2a2a;">
          <div>
            <span class="pill" style="background: #3a0a0a; color: #f87171;">${_esc(r.category)}</span>
            <span class="muted mono" style="margin-left: 8px; font-size: 11px;">${_esc(when)}</span>
            <span class="muted" style="margin-left: 8px; font-size: 11px;">by ${_esc(r.rejected_by)}</span>
            ${r.target_id !== strategyId ? `<span class="muted" style="margin-left: 8px; font-size: 10px;">(target: <span class="mono">${_esc(r.target_id)}</span>)</span>` : ''}
          </div>
          <p style="margin: 6px 0 0; font-size: 11px; color: #d0d0d0; line-height: 1.5;">${_esc(r.reasoning)}</p>
        </div>`;
      }
      html += `</div>`;
    }

    // Researcher's claim + mechanism + why-persists
    if (eh.claim || eh.mechanism) {
      html += `<div class="detail-section">
        <h3>The hypothesis</h3>`;
      if (eh.claim) html += `<p><strong>Claim.</strong> ${_esc(eh.claim)}</p>`;
      if (eh.mechanism) html += `<p><strong>Mechanism.</strong> ${_esc(eh.mechanism)}</p>`;
      if (eh.why_persists) html += `<p><strong>Why it persists.</strong> ${_esc(eh.why_persists)}</p>`;
      if (eh.expected_capacity_usd) {
        html += `<p>
          <span class="stat">Capacity <strong>$${(eh.expected_capacity_usd / 1e6).toFixed(2)}M</strong></span>
          ${eh.expected_half_life_days ? `<span class="stat">Half-life <strong>${eh.expected_half_life_days}d</strong></span>` : ''}
        </p>`;
      }
      html += `</div>`;
    }

    // Universe
    if (u.specification) {
      html += `<div class="detail-section">
        <h3>Universe</h3>
        <p>${_esc(u.specification)}</p>
      </div>`;
    }

    // Formula + signal construction
    if (sc.formula || sc.lookback_window || sc.rebalance_frequency) {
      html += `<div class="detail-section">
        <h3>Signal construction</h3>`;
      if (sc.formula) html += `<div class="code-block">${_esc(sc.formula)}</div>`;
      const meta = [];
      if (sc.lookback_window) meta.push(`<span class="stat">Lookback <strong>${_esc(sc.lookback_window)}</strong></span>`);
      if (sc.rebalance_frequency) meta.push(`<span class="stat">Rebalance <strong>${_esc(sc.rebalance_frequency)}</strong></span>`);
      if (sc.signal_direction) meta.push(`<span class="stat">Direction <strong>${_esc(sc.signal_direction)}</strong></span>`);
      if (meta.length) html += `<p>${meta.join('')}</p>`;
      html += `</div>`;
    }

    // Bridge metrics (filed strategy row + researcher prelim)
    html += `<div class="detail-section"><h3>Metrics</h3><p>`;
    html += `<span class="stat">Filed OOS Sharpe <strong>${s.oos_sharpe != null ? s.oos_sharpe.toFixed(3) : '—'}</strong></span>`;
    if (s.walk_forward_sharpe != null) html += `<span class="stat">WF (proxy) <strong>${s.walk_forward_sharpe.toFixed(3)}</strong></span>`;
    if (pb.oos_sharpe != null) html += `<span class="stat">Prelim OOS <strong>${pb.oos_sharpe.toFixed(3)}</strong></span>`;
    if (pb.oos_sharpe_gross != null) html += `<span class="stat">Prelim IR (rf=0) <strong>${pb.oos_sharpe_gross.toFixed(3)}</strong></span>`;
    if (pb.trades_count != null) html += `<span class="stat">Trades <strong>${pb.trades_count}</strong></span>`;
    if (pb.turnover_annualized != null) html += `<span class="stat">Turnover/yr <strong>${pb.turnover_annualized.toFixed(1)}×</strong></span>`;
    if (pb.max_drawdown_pct != null) html += `<span class="stat">Max DD <strong>${pb.max_drawdown_pct.toFixed(1)}%</strong></span>`;
    if (s.paper_pnl_usd != null) html += `<span class="stat">Paper PnL <strong>$${s.paper_pnl_usd.toFixed(0)}</strong></span>`;
    html += `</p>`;
    if (ps.regime_stability_notes) {
      html += `<p style="font-size: 11px; color: #888; line-height: 1.5;">
        <em>Researcher's regime notes:</em> ${_esc(ps.regime_stability_notes)}</p>`;
    }
    html += `</div>`;

    // Prior art / multiple-testing honesty
    if (pa.related_signals_tried != null || (pa.academic_references && pa.academic_references.length)) {
      html += `<div class="detail-section">
        <h3>Prior art</h3>
        <p>
          <span class="stat">Variants tried <strong>${pa.related_signals_tried ?? '—'}</strong></span>
          ${pa.correlation_to_existing_book_estimate != null ? `<span class="stat">Corr to live book <strong>${pa.correlation_to_existing_book_estimate.toFixed(2)}</strong></span>` : ''}
        </p>`;
      if (pa.academic_references && pa.academic_references.length) {
        html += `<ul style="margin: 4px 0 0 16px; font-size: 11px; color: #aaa;">`;
        for (const ref of pa.academic_references) html += `<li>${_esc(ref)}</li>`;
        html += `</ul>`;
      }
      html += `</div>`;
    }

    // Data sources
    if (dr.sources && dr.sources.length) {
      html += `<div class="detail-section">
        <h3>Data sources</h3>
        <p style="font-size: 11px; color: #aaa;">${dr.sources.map(_esc).join(' · ')}</p>
      </div>`;
    }

    // Strategy code (the actual file Tech ran)
    const py = data.filed_strategy_py || data.strategy_py;
    if (py) {
      html += `<div class="detail-section">
        <h3>strategy.py ${data.filed_strategy_py ? '(as filed by Tech)' : '(as submitted)'}</h3>
        <div class="code-block">${_esc(py)}</div>
      </div>`;
    }

    body.innerHTML = html;

    // After DOM settles, fetch + render the equity chart (if we injected one).
    if (s.venue_paper_id) {
      renderEquityChart(strategyId);
    }
  } catch (e) {
    body.innerHTML = `<div class="reject">Error loading detail: ${_esc(e.message)}</div>`;
  }
}

// Per-strategy Chart.js instances so re-opening the modal doesn't leak.
const _equityCharts = {};

async function renderEquityChart(strategyId) {
  try {
    const data = await fetch(`/api/strategy/${strategyId}/equity-history`).then(r => r.json());
    const curve = data.equity_curve || [];
    const canvas = document.getElementById(`equity-chart-${strategyId}`);
    if (!canvas || !window.Chart) return;

    if (_equityCharts[strategyId]) {
      _equityCharts[strategyId].destroy();
      delete _equityCharts[strategyId];
    }

    if (!curve.length) {
      canvas.parentElement.innerHTML = '<div class="muted" style="padding: 80px 0; text-align: center;">No equity history yet</div>';
      return;
    }

    const labels = curve.map(p => new Date(p.ts * 1000));
    const equity = curve.map(p => p.equity);
    // Separate series for replay vs live so we can color them differently.
    const replayPts = curve.map(p => p.is_replay ? p.equity : null);
    const livePts   = curve.map(p => p.is_replay ? null : p.equity);

    _equityCharts[strategyId] = new Chart(canvas.getContext('2d'), {
      type: 'line',
      data: {
        labels: labels,
        datasets: [
          { label: 'replay', data: replayPts, borderColor: '#64748b', backgroundColor: 'rgba(100,116,139,0.1)',
            pointRadius: 0, borderWidth: 1.5, tension: 0, spanGaps: false },
          { label: 'live',   data: livePts,   borderColor: '#7dd3fc', backgroundColor: 'rgba(125,211,252,0.12)',
            pointRadius: 0, borderWidth: 1.8, tension: 0, spanGaps: false, fill: true },
        ],
      },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        interaction: { intersect: false, mode: 'index' },
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: (ctx) => `$${Number(ctx.parsed.y).toFixed(2)}`,
              title: (items) => items.length ? new Date(items[0].parsed.x).toLocaleString() : '',
            },
          },
        },
        scales: {
          x: { type: 'time', grid: { color: '#1a1a1a' }, ticks: { color: '#888', font: { size: 10 }, maxTicksLimit: 6 } },
          y: { grid: { color: '#1a1a1a' }, ticks: { color: '#888', font: { size: 10 },
               callback: (v) => '$' + Number(v).toFixed(0) } },
        },
      },
    });

    const summary = document.getElementById(`equity-chart-summary-${strategyId}`);
    if (summary) {
      const first = curve[0].equity;
      const last  = curve[curve.length - 1].equity;
      const pnl   = last - first;
      const pct   = first ? (pnl / first * 100) : 0;
      const pnlClass = pnl > 0 ? 'pnl-positive' : (pnl < 0 ? 'pnl-negative' : '');
      summary.innerHTML = `  · ${curve.length} snapshots · start $${first.toFixed(0)} → now $${last.toFixed(0)} · <span class="${pnlClass}">$${pnl.toFixed(0)} (${pct.toFixed(2)}%)</span>`;
    }
  } catch (e) {
    console.error('renderEquityChart failed:', e);
  }
}

function closeStrategyDetail() {
  document.getElementById('strategy-detail-modal').classList.remove('open');
  for (const k in _equityCharts) {
    try { _equityCharts[k].destroy(); } catch (e) {}
    delete _equityCharts[k];
  }
}

// Click on backdrop closes the strategy modal
document.getElementById('strategy-detail-modal').addEventListener('click', (e) => {
  if (e.target.id === 'strategy-detail-modal') closeStrategyDetail();
});

async function openSignalDetail(signalId) {
  const modal = document.getElementById('signal-detail-modal');
  const body = document.getElementById('signal-detail-body');
  body.innerHTML = '<div class="muted">Loading…</div>';
  modal.classList.add('open');
  try {
    const data = await fetch(`/api/signal/${signalId}`).then(r => r.json());
    if (data.error) {
      body.innerHTML = `<div class="reject">Error: ${_esc(data.error)}</div>`;
      return;
    }
    const sig = data.signal || {};
    const sj = data.signal_json || {};
    const eh = sj.economic_hypothesis || {};
    const sc = sj.signal_construction || {};
    const ps = sj.preliminary_stats || {};
    const pa = sj.prior_art_check || {};
    const dr = sj.data_requirements || {};
    const u = sj.universe || {};
    const pb = data.prelim_backtest || {};

    let html = '';

    // Header — signal id, status, researcher, derived strategy ids
    html += `<div class="detail-section">
      <div class="mono" style="font-size: 14px;">${_esc(signalId)}</div>
      <div class="muted" style="margin-top: 4px;">
        Status <span class="mono">${_esc(sig.status)}</span>
        ${sig.researcher_id ? ` · researcher <span class="mono">${_esc(sig.researcher_id)}</span>` : ''}
        ${sig.created_at ? ` · created ${_esc(new Date(sig.created_at).toLocaleString())}` : ''}
      </div>
      ${data.strategies && data.strategies.length ? `
        <div class="muted" style="margin-top: 4px;">
          Derived strategy(ies):
          ${data.strategies.map(st => `
            <span class="mono" style="margin-right: 8px;">
              ${_esc(st.strategy_name || st.strategy_id.slice(0, 14))}
              <span class="muted">(${_esc(st.stage)}, oos ${st.oos_sharpe != null ? st.oos_sharpe.toFixed(2) : '—'})</span>
            </span>`).join('')}
        </div>` : ''}
    </div>`;

    // Hypothesis sections (same as strategy detail)
    if (eh.claim || eh.mechanism) {
      html += `<div class="detail-section"><h3>The hypothesis</h3>`;
      if (eh.claim) html += `<p><strong>Claim.</strong> ${_esc(eh.claim)}</p>`;
      if (eh.mechanism) html += `<p><strong>Mechanism.</strong> ${_esc(eh.mechanism)}</p>`;
      if (eh.why_persists) html += `<p><strong>Why it persists.</strong> ${_esc(eh.why_persists)}</p>`;
      if (eh.expected_capacity_usd) {
        html += `<p>
          <span class="stat">Capacity <strong>$${(eh.expected_capacity_usd / 1e6).toFixed(2)}M</strong></span>
          ${eh.expected_half_life_days ? `<span class="stat">Half-life <strong>${eh.expected_half_life_days}d</strong></span>` : ''}
        </p>`;
      }
      html += `</div>`;
    }
    if (u.specification) {
      html += `<div class="detail-section"><h3>Universe</h3><p>${_esc(u.specification)}</p></div>`;
    }
    if (sc.formula) {
      html += `<div class="detail-section"><h3>Signal construction</h3>
        <div class="code-block">${_esc(sc.formula)}</div></div>`;
    }
    if (pb.oos_sharpe != null || ps.in_sample_sharpe != null) {
      html += `<div class="detail-section"><h3>Researcher's preliminary stats</h3><p>`;
      if (ps.in_sample_sharpe != null) html += `<span class="stat">IS Sharpe <strong>${ps.in_sample_sharpe.toFixed(3)}</strong></span>`;
      if (ps.out_of_sample_sharpe != null) html += `<span class="stat">Reported OOS <strong>${ps.out_of_sample_sharpe.toFixed(3)}</strong></span>`;
      if (pb.oos_sharpe != null) html += `<span class="stat">Bridge OOS (rf-adj) <strong>${pb.oos_sharpe.toFixed(3)}</strong></span>`;
      if (pb.oos_sharpe_gross != null) html += `<span class="stat">Bridge IR (rf=0) <strong>${pb.oos_sharpe_gross.toFixed(3)}</strong></span>`;
      if (pb.trades_count != null) html += `<span class="stat">Trades <strong>${pb.trades_count}</strong></span>`;
      if (pb.turnover_annualized != null) html += `<span class="stat">Turnover/yr <strong>${pb.turnover_annualized.toFixed(1)}×</strong></span>`;
      html += `</p></div>`;
    }
    if (pa.related_signals_tried != null) {
      html += `<div class="detail-section"><h3>Prior art</h3>
        <p><span class="stat">Variants tried <strong>${pa.related_signals_tried}</strong></span></p></div>`;
    }
    if (dr.sources && dr.sources.length) {
      html += `<div class="detail-section"><h3>Data sources</h3>
        <p style="font-size: 11px; color: #aaa;">${dr.sources.map(_esc).join(' · ')}</p></div>`;
    }

    // Lifecycle (signal-side transitions only — strategy detail covers the strategy ones)
    const transitions = data.transitions || [];
    if (transitions.length) {
      html += `<div class="detail-section"><h3>Lifecycle (${transitions.length} step${transitions.length === 1 ? '' : 's'})</h3>
        <table style="width: 100%; font-size: 11px;"><tbody>`;
      for (const t of transitions) {
        const when = new Date(t.occurred_at).toLocaleString();
        let arrowClass = '';
        if (t.to_status === 'rejected') arrowClass = 'reject';
        else if (t.to_status === 'approved') arrowClass = 'approve';
        const fromStatus = t.from_status || '∅';
        html += `<tr>
          <td style="padding: 4px 6px; color: #aaa; white-space: nowrap;" class="mono">${_esc(when)}</td>
          <td style="padding: 4px 6px;"><span class="${arrowClass}">${_esc(fromStatus)} → ${_esc(t.to_status)}</span></td>
          <td style="padding: 4px 6px;" class="muted mono">${_esc(t.actor)}</td>
        </tr>`;
        if (t.reasoning) {
          html += `<tr><td colspan="3" style="padding: 0 6px 6px; color: #888; font-size: 11px; line-height: 1.4;">↳ ${_esc(t.reasoning).slice(0, 600)}${(t.reasoning || '').length > 600 ? '…' : ''}</td></tr>`;
        }
      }
      html += `</tbody></table></div>`;
    }

    const rejections = data.rejections || [];
    if (rejections.length) {
      html += `<div class="detail-section"><h3>Rejections (${rejections.length})</h3>`;
      for (const r of rejections) {
        const when = new Date(r.rejected_at).toLocaleString();
        html += `<div style="padding: 8px 0; border-bottom: 1px solid #2a2a2a;">
          <div>
            <span class="pill" style="background: #3a0a0a; color: #f87171;">${_esc(r.category)}</span>
            <span class="muted mono" style="margin-left: 8px; font-size: 11px;">${_esc(when)}</span>
            <span class="muted" style="margin-left: 8px; font-size: 11px;">by ${_esc(r.rejected_by)}</span>
          </div>
          <p style="margin: 6px 0 0; font-size: 11px; color: #d0d0d0; line-height: 1.5;">${_esc(r.reasoning)}</p>
        </div>`;
      }
      html += `</div>`;
    }

    if (data.strategy_py) {
      html += `<div class="detail-section"><h3>strategy.py (researcher's submission)</h3>
        <div class="code-block">${_esc(data.strategy_py)}</div></div>`;
    }

    body.innerHTML = html;
  } catch (e) {
    body.innerHTML = `<div class="reject">Error loading detail: ${_esc(e.message)}</div>`;
  }
}

function closeSignalDetail() {
  document.getElementById('signal-detail-modal').classList.remove('open');
}
document.getElementById('signal-detail-modal').addEventListener('click', (e) => {
  if (e.target.id === 'signal-detail-modal') closeSignalDetail();
});

// --- Tab navigation ---
let currentTab = 'overview';
function showTab(name) {
  currentTab = name;
  document.getElementById('overview-tab').style.display = name === 'overview' ? 'grid' : 'none';
  document.getElementById('paper-tab').style.display = name === 'paper' ? 'grid' : 'none';
  document.getElementById('tab-overview-btn').classList.toggle('active', name === 'overview');
  document.getElementById('tab-paper-btn').classList.toggle('active', name === 'paper');
  if (name === 'paper') refreshPaper();
}

async function refreshPaper() {
  try {
    const data = await fetch('/api/paper-portfolio').then(r => r.json());
    const port = data.portfolio || {};
    const stats = document.getElementById('paper-portfolio-stats');
    const pnlClass = port.total_pnl > 0 ? 'pnl-positive' : (port.total_pnl < 0 ? 'pnl-negative' : 'pnl-neutral');
    stats.innerHTML = `
      <div class="portfolio-stat">
        <div class="label">Active strategies</div>
        <div class="value">${port.active_count || 0}</div>
        <div class="muted" style="font-size: 10px; margin-top: 2px;">
          ${port.live_matched_count || 0} matched in flint serve
        </div>
      </div>
      <div class="portfolio-stat">
        <div class="label">Total equity</div>
        <div class="value">$${(port.total_equity || 0).toLocaleString(undefined, {maximumFractionDigits: 0})}</div>
        <div class="muted" style="font-size: 10px; margin-top: 2px;">
          initial $${(port.total_initial || 0).toLocaleString(undefined, {maximumFractionDigits: 0})}
        </div>
      </div>
      <div class="portfolio-stat">
        <div class="label">Total PnL</div>
        <div class="value ${pnlClass}">$${(port.total_pnl || 0).toLocaleString(undefined, {maximumFractionDigits: 0, signDisplay: 'always'})}</div>
      </div>
      <div class="portfolio-stat">
        <div class="label">Total PnL %</div>
        <div class="value ${pnlClass}">${(port.total_pnl_pct || 0).toFixed(2)}%</div>
      </div>
    `;

    const flintPill = document.getElementById('flint-serve-status');
    flintPill.className = 'infra-pill ' + (port.flint_serve_reachable ? 'up' : 'down');
    flintPill.textContent = port.flint_serve_reachable ? 'reachable' : 'down';

    const tbody = document.querySelector('#paper-strategies-table tbody');
    tbody.innerHTML = '';
    for (const s of (data.strategies || [])) {
      const eq = s.live_equity != null ? `$${s.live_equity.toFixed(0)}` : '—';
      const init = s.live_initial != null ? `$${s.live_initial.toFixed(0)}` : '—';
      // Use flint's `pnl` field (realized+unrealized) directly — their
      // `initial_capital` is post-replay and yields 0 when differenced from equity.
      const pnl = s.live_pnl != null
        ? s.live_pnl
        : (s.live_equity != null && s.live_initial != null ? s.live_equity - s.live_initial : null);
      const pnlPct = (pnl != null && s.live_initial)
        ? (pnl / s.live_initial * 100) : null;
      const pnlStr = pnl != null
        ? `<span class="${pnl > 0 ? 'pnl-positive' : (pnl < 0 ? 'pnl-negative' : '')}">$${pnl.toLocaleString(undefined, {maximumFractionDigits: 0, signDisplay: 'always'})}</span>`
        : '—';
      const pnlPctStr = pnlPct != null
        ? `<span class="${pnlPct > 0 ? 'pnl-positive' : (pnlPct < 0 ? 'pnl-negative' : '')}">${pnlPct.toFixed(2)}%</span>`
        : '—';
      const tracking = s.tracking || 'tracked';
      const trackPill = `<span class="track-pill track-${tracking}">${tracking}</span>`;
      const stageStr = s.stage ? s.stage.replace(/_/g, ' ') : '—';
      const stageClass = s.stage ? (STAGES.find(x => x[0] === s.stage)?.[2] || 'pill-bt') : 'pill-bt';
      const stagePill = s.stage
        ? `<span class="pill ${stageClass}">${stageStr}</span>`
        : `<span class="muted">—</span>`;
      const days = s.paper_days_completed || 0;
      const wf = s.walk_forward_sharpe != null ? s.walk_forward_sharpe.toFixed(2) : '—';
      const liveStatus = s.live_status || (s.live_equity != null ? 'running' : '—');
      const trades = s.live_total_trades != null ? s.live_total_trades : '—';
      let displayName;
      if (s.strategy_name) {
        const short = s.strategy_name.length > 38 ? s.strategy_name.slice(0, 38) + '…' : s.strategy_name;
        displayName = `<span title="${_esc(s.strategy_id || s.venue_paper_id || '')}">${_esc(short)}</span>`;
      } else if (s.strategy_id) {
        displayName = `<span class="mono muted">${_esc(s.strategy_id.slice(0, 14))}</span>`;
      } else {
        displayName = `<span class="mono muted">session ${_esc((s.venue_paper_id || '').slice(0, 8))}</span>`;
      }
      const actionBtn = (tracking === 'orphan' || (tracking === 'tracked' && s.live_status === 'live'))
        ? (s.strategy_id
            ? `<button class="btn-detail" onclick="openStrategyDetail('${s.strategy_id}')">Detail</button>
               <button class="btn-kill" onclick="killSession('${s.venue_paper_id}','${_esc(s.strategy_name || s.venue_paper_id)}')">Kill</button>`
            : `<button class="btn-kill" onclick="killSession('${s.venue_paper_id}','${_esc(s.strategy_name || s.venue_paper_id)}')">Kill</button>`)
        : (s.strategy_id ? `<button class="btn-detail" onclick="openStrategyDetail('${s.strategy_id}')">Detail</button>` : '');
      tbody.insertAdjacentHTML('beforeend', `
        <tr>
          <td>${displayName}${trackPill}</td>
          <td>${stagePill}</td>
          <td class="muted">${_esc(s.live_market || '—')}</td>
          <td class="mono">${init}</td>
          <td class="mono">${eq}</td>
          <td class="mono">${pnlStr}</td>
          <td class="mono">${pnlPctStr}</td>
          <td style="text-align: center;" class="mono">${trades}</td>
          <td style="text-align: center;">${s.live_positions_count != null ? s.live_positions_count : '—'}</td>
          <td>${wf}</td>
          <td class="muted" style="font-size: 11px;">${_esc(liveStatus)}</td>
          <td>${days}</td>
          <td>${actionBtn}</td>
        </tr>
      `);
    }
    if ((data.strategies || []).length === 0) {
      tbody.insertAdjacentHTML('beforeend', `
        <tr><td colspan="13" style="text-align: center; padding: 24px; color: #666;">
          No strategies in paper / live yet. Promote one via the auto-promoter.
        </td></tr>
      `);
    }
    refreshKilled();
  } catch (e) {
    console.error('refreshPaper failed:', e);
  }
}

async function refreshKilled() {
  try {
    const data = await fetch('/api/killed-sessions').then(r => r.json());
    const tbody = document.querySelector('#killed-sessions-table tbody');
    tbody.innerHTML = '';
    for (const k of (data.killed || [])) {
      const pnl = k.final_pnl;
      const pnlStr = pnl != null
        ? `<span class="${pnl > 0 ? 'pnl-positive' : (pnl < 0 ? 'pnl-negative' : '')}">$${pnl.toLocaleString(undefined, {maximumFractionDigits: 0, signDisplay: 'always'})}</span>`
        : '—';
      const when = k.killed_at ? k.killed_at.replace('T', ' ').split('+')[0] : '—';
      const name = k.strategy_name
        ? (k.strategy_name.length > 36 ? k.strategy_name.slice(0, 36) + '…' : k.strategy_name)
        : `<span class="muted">session ${(k.session_id || '').slice(0, 8)}</span>`;
      const stratId = k.strategy_id
        ? `<span class="mono">${_esc(k.strategy_id.slice(0, 14))}</span>`
        : `<span class="track-pill track-orphan">orphan</span>`;
      tbody.insertAdjacentHTML('beforeend', `
        <tr>
          <td class="mono" style="font-size: 11px;">${_esc(when)}</td>
          <td>${name}</td>
          <td>${stratId}</td>
          <td class="muted">${_esc(k.market || '—')}</td>
          <td class="mono" style="text-align: center;">${k.total_trades != null ? k.total_trades : '—'}</td>
          <td class="mono">${pnlStr}</td>
          <td class="muted" style="font-size: 11px;">${_esc(k.reason || '')}</td>
          <td class="muted" style="font-size: 11px;">${_esc(k.killed_by || '')}</td>
        </tr>
      `);
    }
    if ((data.killed || []).length === 0) {
      tbody.insertAdjacentHTML('beforeend', `
        <tr><td colspan="8" style="text-align: center; padding: 18px; color: #666;">
          No killed sessions yet.
        </td></tr>
      `);
    }
  } catch (e) {
    console.error('refreshKilled failed:', e);
  }
}

async function killSession(sessionId, displayName) {
  if (!confirm(`Kill paper session for "${displayName}"?\\n\\nThis closes all positions and stops the session. It will be recorded in the killed log.`)) {
    return;
  }
  const reason = prompt('Reason (optional):', '') || 'manual kill from dashboard';
  try {
    const resp = await fetch('/api/kill-session', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({session_id: sessionId, reason: reason}),
    });
    const data = await resp.json();
    if (!resp.ok) {
      alert(`Kill failed: ${data.error || 'unknown'}`);
      return;
    }
    refreshPaper();
  } catch (e) {
    alert(`Kill failed: ${e}`);
  }
}

refresh();
setInterval(refresh, 3000);
// When the paper tab is active, also poll its endpoint (independently of the
// main /api/state poll, since paper-portfolio also queries flint serve).
setInterval(() => { if (currentTab === 'paper') refreshPaper(); }, 5000);
</script>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(DASHBOARD_HTML)


def main():
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=5000)
    args = p.parse_args()
    app.run(host=args.host, port=args.port, debug=False)


if __name__ == "__main__":
    main()
