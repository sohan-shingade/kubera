// Cockpit keybindings + button wiring.
//
// f / h / s map to the three hero buttons. Tick has a 5s debounce so a
// demo audience mashing the button can't spam the scheduler. Buttons hit
// the existing /api/command endpoint via fetch; visible feedback is a
// label flip ('TICKING…' or 'HALTING…') for the inflight window.

const FORCE_TICK_DEBOUNCE_MS = 5000;

let _tickInFlight = false;

function postCommand(command) {
  return fetch('/api/command', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ command }),
  });
}

function wireButtons() {
  const tickBtn = document.getElementById('btn-force-tick');
  if (tickBtn) {
    tickBtn.addEventListener('click', async () => {
      if (_tickInFlight || tickBtn.disabled) return;
      _tickInFlight = true;
      const original = tickBtn.textContent;
      tickBtn.textContent = '[ TICKING… ]';
      try { await postCommand('tick'); } catch (_) {}
      setTimeout(() => {
        tickBtn.textContent = original;
        _tickInFlight = false;
      }, FORCE_TICK_DEBOUNCE_MS);
    });
  }
  const haltBtn = document.getElementById('btn-halt-toggle');
  if (haltBtn) {
    haltBtn.addEventListener('click', async () => {
      const isHalt = haltBtn.textContent.includes('HALT');
      const cmd = isHalt ? 'halt' : 'resume';
      const original = haltBtn.textContent;
      haltBtn.textContent = isHalt ? '[ HALTING… ]' : '[ RESUMING… ]';
      try { await postCommand(cmd); } catch (_) {}
      // The hero will refresh on its next htmx tick (5s) and update label.
      setTimeout(() => { haltBtn.textContent = original; }, 1500);
    });
  }
}

function wireKeybinds() {
  document.addEventListener('keydown', (ev) => {
    // Ignore typing in inputs / textareas / contenteditable
    const t = ev.target;
    if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return;
    // Don't fire when modifier keys are held (those belong to the OS/browser)
    if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
    const key = ev.key.toLowerCase();
    const btn = document.querySelector(`[data-key="${key}"]`);
    if (btn) { ev.preventDefault(); btn.click(); }
  });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => { wireButtons(); wireKeybinds(); });
} else {
  wireButtons(); wireKeybinds();
}

// Re-wire after every htmx swap (hero re-renders every 5s).
document.body.addEventListener('htmx:afterSwap', () => { wireButtons(); });
