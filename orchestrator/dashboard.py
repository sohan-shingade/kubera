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
        agents = [dict(r) for r in conn.execute("SELECT * FROM agents ORDER BY role, agent_id")]
        strategies = [
            dict(r)
            for r in conn.execute(
                """SELECT strategy_id, parent_signal_id, stage, oos_sharpe, walk_forward_sharpe,
                          correlation_to_book, paper_pnl_usd, paper_sharpe, paper_days_completed,
                          stage_entered_at, human_signed_off_by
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
</style>
</head>
<body>
<header>
  <div>
    <h1>Kubera</h1>
    <div class="muted">Autonomous quant pipeline · <span id="last-update">loading...</span></div>
  </div>
  <div class="muted">
    <span id="throughput">—</span> sessions / hr
  </div>
</header>

<main>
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
      <thead><tr><th>ID</th><th>Stage</th><th>OOS</th><th>Paper Sharpe</th><th>Paper PnL</th><th>Days</th><th></th></tr></thead>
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

  <div class="panel" style="grid-column: 2 / -1;">
    <h2>Recent sessions</h2>
    <table>
      <thead><tr><th>#</th><th>Role</th><th>Started</th><th>Tokens</th><th>Notes</th></tr></thead>
      <tbody id="sessions-table"></tbody>
    </table>
  </div>
</main>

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
    const oos = s.oos_sharpe ? s.oos_sharpe.toFixed(2) : '—';
    const paperSharpe = s.paper_sharpe ? s.paper_sharpe.toFixed(2) : '—';
    const pnl = s.paper_pnl_usd ? `$${s.paper_pnl_usd.toFixed(0)}` : '—';
    const days = s.paper_days_completed || 0;
    stratsBody.insertAdjacentHTML('beforeend', `
      <tr>
        <td class="mono">${s.strategy_id.slice(0, 14)}</td>
        <td><span class="pill ${stageClass}">${s.stage.replace(/_/g, ' ')}</span></td>
        <td>${oos}</td>
        <td>${paperSharpe}</td>
        <td>${pnl}</td>
        <td>${days}</td>
        <td>${actionCol}</td>
      </tr>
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

refresh();
setInterval(refresh, 3000);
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
