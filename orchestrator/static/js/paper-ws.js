// paper-ws.js — flint v1.4.0 WebSocket subscriber.
//
// Reads data-ws-targets (JSON array of flint paper session_ids) from the
// #paper-ws element on /paper, opens one /ws/paper/<id> per session, and
// dispatches a `flint-ws-poke` custom event on body whenever any session
// reports a tick or trade. The htmx panels listen for this event and
// trigger an immediate hx-get refresh, so the UI feels live without
// abandoning the polled-snapshot fallback.
//
// Status indicator (#paper-ws-status data-state) cycles
// "connecting" → "live" once any socket opens, "offline" if all sockets
// drop. Reconnect uses exponential backoff (1→2→5→10→30s) with a 30s
// heartbeat-stale detector — same shape flint's UI uses.

const RECONNECT_BACKOFF_S = [1, 2, 5, 10, 30];
const HEARTBEAT_STALE_MS = 30_000;

function setStatus(state) {
  const el = document.getElementById('paper-ws-status');
  if (!el) return;
  el.setAttribute('data-state', state);
  el.textContent = state === 'live'
    ? '● ws live'
    : state === 'offline'
      ? '× ws offline'
      : '○ ws connecting';
}

function pokeHtmx() {
  document.body.dispatchEvent(new CustomEvent('flint-ws-poke', { bubbles: true }));
}

class SessionSubscriber {
  constructor(flintBase, sessionId) {
    this.flintBase = flintBase.replace(/^http/, 'ws');
    this.sessionId = sessionId;
    this.attempt = 0;
    this.lastSeq = null;
    this.lastEventAt = Date.now();
    this.ws = null;
    this.alive = false;
    this.connect();
    setInterval(() => this.heartbeatCheck(), 5_000);
  }

  connect() {
    const since = this.lastSeq != null ? `?since=${this.lastSeq}` : '';
    const url = `${this.flintBase}/ws/paper/${this.sessionId}${since}`;
    try {
      this.ws = new WebSocket(url);
    } catch (e) {
      this.scheduleReconnect();
      return;
    }
    this.ws.addEventListener('open', () => {
      this.attempt = 0;
      this.alive = true;
      this.lastEventAt = Date.now();
      paperWsRegistry.markLive();
    });
    this.ws.addEventListener('message', (ev) => {
      this.lastEventAt = Date.now();
      try {
        const msg = JSON.parse(ev.data);
        if (typeof msg.seq === 'number') this.lastSeq = msg.seq;
        if (msg.type === 'tick' || msg.type === 'trade' || msg.type === 'fill') {
          pokeHtmx();
        }
      } catch (_) { /* ignore unparseable */ }
    });
    this.ws.addEventListener('close', () => {
      this.alive = false;
      paperWsRegistry.checkAllDown();
      this.scheduleReconnect();
    });
    this.ws.addEventListener('error', () => {
      this.alive = false;
    });
  }

  scheduleReconnect() {
    const delay = RECONNECT_BACKOFF_S[Math.min(this.attempt, RECONNECT_BACKOFF_S.length - 1)];
    this.attempt += 1;
    setTimeout(() => this.connect(), delay * 1000);
  }

  heartbeatCheck() {
    if (this.alive && (Date.now() - this.lastEventAt) > HEARTBEAT_STALE_MS) {
      this.alive = false;
      try { this.ws.close(); } catch (_) {}
    }
  }
}

const paperWsRegistry = {
  subscribers: [],
  markLive() { setStatus('live'); },
  checkAllDown() {
    if (this.subscribers.every((s) => !s.alive)) setStatus('offline');
  },
};

function init() {
  const root = document.getElementById('paper-ws');
  if (!root) return;
  let targets = [];
  try { targets = JSON.parse(root.getAttribute('data-ws-targets') || '[]'); }
  catch (_) { targets = []; }
  if (!targets.length) {
    setStatus('offline');
    return;
  }
  const flintBase = root.getAttribute('data-flint-base') || 'http://127.0.0.1:8000';
  setStatus('connecting');
  paperWsRegistry.subscribers = targets.map(
    (sid) => new SessionSubscriber(flintBase, sid)
  );
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', init);
} else {
  init();
}
