function render() {
  if (document.getElementById('cmd-palette')) return;
  const m = document.createElement('div');
  m.id = 'cmd-palette';
  m.className = 'modal';
  m.innerHTML = `
    <div class="modal__content">
      <div class="label">COMMAND</div>
      <input id="cmd-input" autocomplete="off" spellcheck="false"
             placeholder="approve <strategy_id> | kill <session_id> | halt | resume-firm | force-tick">
      <div class="muted" id="cmd-result" style="margin-top:8px"></div>
    </div>`;
  document.body.appendChild(m);
}

async function run(raw) {
  const [action, target] = raw.trim().split(/\s+/, 2);
  const body = { action: action, target: target, reason: 'palette' };
  const r = await fetch('/api/command', { method: 'POST',
      headers: {'content-type': 'application/json'},
      body: JSON.stringify(body) });
  const j = await r.json();
  const el = document.getElementById('cmd-result');
  el.textContent = j.ok ? '\u2713 ok' : `\u2717 ${j.error || r.status}`;
  el.style.color = j.ok ? 'var(--phosphor)' : 'var(--loss)';
  if (j.ok && action === 'approve') setTimeout(() => location.href = '/live', 500);
}

addEventListener('keydown', (e) => {
  if (['INPUT','TEXTAREA'].includes(e.target.tagName)) return;
  if (e.key === ':') {
    e.preventDefault();
    render();
    const modal = document.getElementById('cmd-palette');
    modal.dataset.open = 'true';
    setTimeout(() => document.getElementById('cmd-input').focus(), 10);
  } else if (e.key === 'Escape') {
    const modal = document.getElementById('cmd-palette');
    if (modal) modal.dataset.open = 'false';
  }
});

addEventListener('keydown', (e) => {
  if (e.target.id === 'cmd-input' && e.key === 'Enter') {
    e.preventDefault();
    run(e.target.value);
  }
});
