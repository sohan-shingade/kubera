// Full command palette — replaces command-palette-stub.js.
// Wires the pure parser + history ring into a `:`-triggered overlay.

import { parseInput, fuzzyRank } from '/static/js/command-palette-parser.js';
import { HistoryRing } from '/static/js/history-ring.js';

const HISTORY_KEY = 'kubera.palette.history';
const ring = HistoryRing.restore(localStorage.getItem(HISTORY_KEY) || '');

function render() {
  if (document.getElementById('cmd-palette')) return;
  const m = document.createElement('div');
  m.id = 'cmd-palette';
  m.className = 'modal';
  m.innerHTML = `
    <div class="modal__content palette">
      <div class="label">COMMAND</div>
      <input id="cmd-input" autocomplete="off" spellcheck="false"
             placeholder="approve <strategy_id> | kill <session_id> | halt | resume-firm | force-tick">
      <ul id="cmd-suggest" class="palette-suggest"></ul>
      <ul id="cmd-targets" class="palette-targets-host"></ul>
      <div class="muted" id="cmd-result"></div>
    </div>`;
  document.body.appendChild(m);
}

let targets = [];

async function loadTargets(action) {
  const path = action === 'approve' ? '/partials/promotable_strategies'
            : action === 'kill'    ? '/partials/running_sessions'
            : action === 'pause' || action === 'resume' ? '/partials/running_sessions'
            : null;
  const host = document.getElementById('cmd-targets');
  if (!host) return;
  if (!path) { host.innerHTML = ''; targets = []; return; }
  host.innerHTML = await (await fetch(path)).text();
  targets = [...host.querySelectorAll('li[data-id]')].map(el => el.dataset.id);
}

function renderSuggest(query) {
  const sug = document.getElementById('cmd-suggest');
  if (!sug) return;
  if (!query) { sug.innerHTML = ''; return; }
  const ranked = fuzzyRank(targets, query, 10);
  sug.innerHTML = ranked.map(t => `<li data-id="${t}">${t}</li>`).join('');
}

async function run(raw) {
  ring.push(raw);
  localStorage.setItem(HISTORY_KEY, ring.serialize());
  const p = parseInput(raw);
  if (!p.complete) {
    const el = document.getElementById('cmd-result');
    if (el) { el.textContent = 'incomplete command'; el.style.color = 'var(--lemon)'; }
    return;
  }
  if (p.action === 'approve') {
    location.href = `/signoff/${p.target}`;
    return;
  }
  const r = await fetch('/api/command', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ action: p.action, target: p.target, reason: 'palette' }),
  });
  const j = await r.json();
  const el = document.getElementById('cmd-result');
  if (el) {
    el.textContent = j.ok ? '✓ ok' : `✗ ${j.error || r.status}`;
    el.style.color = j.ok ? 'var(--cyan)' : 'var(--magenta)';
  }
}

addEventListener('keydown', (e) => {
  if (['INPUT', 'TEXTAREA'].includes(e.target.tagName)) return;
  if (e.key === ':') {
    e.preventDefault();
    render();
    document.getElementById('cmd-palette').dataset.open = 'true';
    setTimeout(() => document.getElementById('cmd-input').focus(), 10);
  } else if (e.key === 'Escape') {
    const m = document.getElementById('cmd-palette');
    if (m) m.dataset.open = 'false';
  }
});

addEventListener('input', async (e) => {
  if (e.target.id !== 'cmd-input') return;
  const p = parseInput(e.target.value);
  if (p.needsTarget && !targets.length) await loadTargets(p.action);
  renderSuggest(p.target);
});

addEventListener('keydown', (e) => {
  if (e.target.id !== 'cmd-input') return;
  if (e.key === 'Enter')      { e.preventDefault(); run(e.target.value); }
  else if (e.key === 'ArrowUp')   { e.preventDefault(); e.target.value = ring.back();    e.target.dispatchEvent(new Event('input')); }
  else if (e.key === 'ArrowDown') { e.preventDefault(); e.target.value = ring.forward(); e.target.dispatchEvent(new Event('input')); }
  else if (e.key === 'Tab' && targets.length) {
    e.preventDefault();
    const sug = document.getElementById('cmd-suggest');
    const first = sug?.querySelector('li');
    if (first) {
      const action = parseInput(e.target.value).action;
      e.target.value = `${action} ${first.dataset.id}`;
      e.target.dispatchEvent(new Event('input'));
    }
  }
});
