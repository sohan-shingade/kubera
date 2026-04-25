// Pure logic — safe to import in node --test.
export function parseSSEMessage(raw) {
  if (!raw || raw.startsWith(":")) return null;
  let eventType = null, dataLines = [];
  for (const line of raw.split("\n")) {
    if (line.startsWith("event: ")) eventType = line.slice(7).trim();
    else if (line.startsWith("data: ")) dataLines.push(line.slice(6));
  }
  if (!dataLines.length) return null;
  let payload; try { payload = JSON.parse(dataLines.join("")); }
  catch { return null; }
  return { type: eventType || payload.type, payload };
}

export function nextBackoffMs(step) {
  return Math.min(1000 * Math.pow(2, step), 10000);
}

export function classifyTone(ev) {
  if (ev.type === "human.signoff") return "phosphor";
  if (ev.type === "session.killed") return "loss";
  if (ev.type === "transition.stage_changed") {
    const ns = ev.payload?.payload?.new_stage ?? ev.payload?.new_stage;
    if (ns === "live_real" || ns === "paper_trading") return "phosphor";
    if (ns === "killed" || ns === "paused")          return "loss";
    return "amber";
  }
  if (ev.type === "signal.reviewed") {
    const v = ev.payload?.payload?.verdict ?? ev.payload?.verdict;
    return v === "approved" ? "phosphor" : v === "rejected" ? "loss" : "amber";
  }
  if (ev.type === "rejection.recorded") return "loss";
  return "amber";
}

// ---- Phase 2: rate tracking for body.idle / body.active / body.hot ----
export const HOT_THRESHOLD = 3;          // > this many events in the window → hot
export const HOT_WINDOW_MS = 10000;
export const IDLE_AFTER_MS = 30000;

export function classifyMode({ lastEventMsAgo, recentCount }) {
  if (lastEventMsAgo > IDLE_AFTER_MS) return 'idle';
  if (recentCount > HOT_THRESHOLD) return 'hot';
  return 'active';
}

export class RateTracker {
  constructor({ windowMs = HOT_WINDOW_MS, now = () => Date.now() } = {}) {
    this.windowMs = windowMs;
    this._now = now;
    this._stamps = [];
  }
  record({ now = this._now } = {}) {
    this._stamps.push(now());
  }
  _prune({ now }) {
    const cutoff = now() - this.windowMs;
    while (this._stamps.length && this._stamps[0] < cutoff) this._stamps.shift();
  }
  recentCount({ now = this._now } = {}) {
    this._prune({ now });
    return this._stamps.length;
  }
  lastEventMsAgo({ now = this._now } = {}) {
    if (this._stamps.length === 0) return Infinity;
    return now() - this._stamps[this._stamps.length - 1];
  }
}

// Browser wiring — only runs when there's a document to touch.
if (typeof document !== "undefined") {
  const stateEl = () => document.getElementById("sse-state");
  let step = 0;
  let es = null;

  function setState(s) {
    const el = stateEl();
    if (!el) return;
    el.dataset.state = s;
    el.textContent = (s === "open" ? "● live" : s === "connecting" ? "○ connecting" : "○ reconnecting");
  }

  function connect() {
    setState(step === 0 ? "connecting" : "reconnecting");
    es = new EventSource("/stream/events");
    es.onopen = () => { step = 0; setState("open"); };
    es.onerror = () => {
      try { es.close(); } catch {}
      setTimeout(connect, nextBackoffMs(step++));
    };
    es.onmessage = (e) => {
      const msg = parseSSEMessage(`data: ${e.data}`);
      if (msg) dispatch(msg);
    };
    // Named events (what our server sends)
    for (const t of ["snapshot","transition.stage_changed","signal.submitted",
                     "signal.reviewed","strategy.backtested","session.started",
                     "session.ended","session.killed","rejection.recorded",
                     "human.signoff","firm.halt","firm.resume"]) {
      es.addEventListener(t, (e) => {
        const msg = parseSSEMessage(`event: ${t}\ndata: ${e.data}`);
        if (msg) dispatch(msg);
      });
    }
  }

  function dispatch(msg) {
    const tone = classifyTone(msg);
    window.dispatchEvent(new CustomEvent(`kubera:${msg.type}`, { detail: { ...msg, tone } }));
  }

  addEventListener('kubera:signal.submitted',    () => lightLink('researcher', 'qsd'));
  addEventListener('kubera:signal.reviewed',     () => lightLink('qsd', 'tech'));
  addEventListener('kubera:strategy.backtested', () => lightLink('tech', 'qt'));

  function lightLink(from, to) {
    const link = document.querySelector(`.agent-link[data-from="${from}"][data-to="${to}"]`);
    if (!link) return;
    link.dataset.active = '1';
    setTimeout(() => { delete link.dataset.active; }, 1200);
  }

  function lightAgentNode(agentId) {
    if (!agentId) return;
    const node = document.querySelector(`.agent-node[data-agent-id="${agentId}"]`);
    if (!node) return;
    const prev = node.dataset.state;
    node.dataset.state = 'active';
    // Restore previous state after a short pulse (the next htmx refresh will
    // canonicalize this anyway, but we don't want to leave it pinned active).
    setTimeout(() => { if (node.dataset.state === 'active' && prev) node.dataset.state = prev; }, 1500);
  }

  addEventListener('kubera:session.started', (e) => {
    // Event payload: e.detail.payload.actor === agent_id (per Event dataclass).
    const agentId = e.detail?.payload?.actor;
    lightAgentNode(agentId);
  });
  addEventListener('kubera:session.ended', (e) => {
    const agentId = e.detail?.payload?.actor;
    if (agentId) {
      const node = document.querySelector(`.agent-node[data-agent-id="${agentId}"]`);
      if (node) node.dataset.state = 'idle';
    }
  });
  addEventListener('kubera:session.killed', (e) => {
    const agentId = e.detail?.payload?.actor;
    if (agentId) {
      const node = document.querySelector(`.agent-node[data-agent-id="${agentId}"]`);
      if (node) node.dataset.state = 'idle';
    }
  });

  addEventListener('kubera:transition.stage_changed', (e) => pulsePanel('home-pipeline', e.detail.tone));
  addEventListener('kubera:signal.submitted',         () => pulsePanel('home-signals', 'phosphor'));
  addEventListener('kubera:signal.reviewed',          (e) => pulsePanel('home-signals', e.detail.tone));
  addEventListener('kubera:session.started',          () => pulsePanel('home-sessions', 'amber'));
  addEventListener('kubera:session.ended',            () => pulsePanel('home-sessions', 'amber'));
  addEventListener('kubera:session.killed',           () => pulsePanel('home-sessions', 'loss'));
  addEventListener('kubera:human.signoff',            () => pulsePanel('home-vitals', 'phosphor'));
  addEventListener('kubera:firm.halt',                () => pulsePanel('home-vitals', 'loss'));

  function pulsePanel(id, tone) {
    const el = document.getElementById(id);
    if (!el) return;
    el.dataset.pulse = tone || 'amber';
    setTimeout(() => { delete el.dataset.pulse; }, 220);
  }

  connect();

  // ---- Phase 2: event-rate tracker + body mode toggling ----
  const tracker = new RateTracker();
  let currentMode = '';

  function recomputeMode() {
    const mode = classifyMode({
      lastEventMsAgo: tracker.lastEventMsAgo(),
      recentCount: tracker.recentCount(),
    });
    if (mode === currentMode) return;
    document.body.classList.remove('idle', 'active', 'hot');
    document.body.classList.add(mode);
    currentMode = mode;
  }

  // Record every kubera:* event
  for (const t of ["transition.stage_changed","signal.submitted","signal.reviewed",
                   "strategy.backtested","session.started","session.ended",
                   "session.killed","rejection.recorded","human.signoff",
                   "firm.halt","firm.resume"]) {
    addEventListener(`kubera:${t}`, () => { tracker.record(); recomputeMode(); });
  }
  setInterval(recomputeMode, 1000);  // re-check idle transition each second
  recomputeMode();
}
