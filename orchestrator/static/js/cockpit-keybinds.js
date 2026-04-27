// Cockpit keybindings + button wiring (event-delegation form).
//
// f / h / s map to the three hero buttons. Tick has a 5s debounce so a
// demo audience mashing the button can't spam the scheduler.
//
// Uses event delegation: a single click listener on `document.body`
// dispatches by event.target.id. This avoids the listener leak that
// per-button `addEventListener` calls would create — htmx swaps fire
// many times per minute on `/`, and re-attaching handlers on every
// swap was over-attaching to the hero buttons (one click → N POSTs).

const FORCE_TICK_DEBOUNCE_MS = 5000;

let _tickInFlight = false;

function postCommand(command) {
  return fetch('/api/command', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ command }),
  });
}

async function handleForceTick(btn) {
  if (_tickInFlight || btn.disabled) return;
  _tickInFlight = true;
  const original = btn.textContent;
  btn.textContent = '[ TICKING… ]';
  try { await postCommand('tick'); } catch (_) {}
  setTimeout(() => {
    // Find current button (htmx may have re-rendered the hero by now).
    const cur = document.getElementById('btn-force-tick');
    if (cur) cur.textContent = original;
    _tickInFlight = false;
  }, FORCE_TICK_DEBOUNCE_MS);
}

async function handleHaltToggle(btn) {
  const isHalt = btn.textContent.includes('HALT');
  const cmd = isHalt ? 'halt' : 'resume';
  const original = btn.textContent;
  btn.textContent = isHalt ? '[ HALTING… ]' : '[ RESUMING… ]';
  try { await postCommand(cmd); } catch (_) {}
  setTimeout(() => {
    const cur = document.getElementById('btn-halt-toggle');
    if (cur) cur.textContent = original;
  }, 1500);
}

document.addEventListener('click', (ev) => {
  const t = ev.target.closest('[id]');
  if (!t) return;
  if (t.id === 'btn-force-tick') { handleForceTick(t); }
  else if (t.id === 'btn-halt-toggle') { handleHaltToggle(t); }
  // btn-signoff is an <a href="/kiosk"> — let the browser navigate.
});

document.addEventListener('keydown', (ev) => {
  // Skip when typing in an input-like surface.
  const inputLike = ev.target.closest(
    'input, textarea, select, [contenteditable=""], [contenteditable="true"]');
  if (inputLike) return;
  if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
  const key = ev.key.toLowerCase();
  const btn = document.querySelector(`[data-key="${key}"]`);
  if (btn) { ev.preventDefault(); btn.click(); }
});
