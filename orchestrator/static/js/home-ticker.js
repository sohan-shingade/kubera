export const MAX_ROWS = 20;

function escape(s) {
  return String(s ?? '').replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
}

export function renderTickerRow(ev) {
  const ts = (ev.at || '').slice(11, 19);
  return `<div class="ticker-row" data-tone="${ev.tone}">`+
         `<span class="ts">${escape(ts)}</span> `+
         `<span class="actor">${escape(ev.actor)}</span> `+
         `<span class="arrow">&#9656;</span> `+
         `<span class="action">${escape(ev.type)}</span> `+
         `<span class="target">${escape(ev.target)}</span>`+
         `</div>`;
}

export function prependRow(container, html) {
  if (typeof document !== 'undefined' && container.insertBefore) {
    const tmp = document.createElement('div');
    tmp.innerHTML = html;
    const node = tmp.firstChild;
    container.insertBefore(node, container.firstChild);
    if (node && node.dataset) {
      node.dataset.new = '1';
      setTimeout(() => { delete node.dataset.new; }, 600);
    }
    while (container.children && container.children.length > MAX_ROWS) {
      container.lastElementChild.remove();
    }
    return container.children ? container.children.length : MAX_ROWS;
  }
  // Node.js / test environment: container has a plain children array
  // Trim the children array to MAX_ROWS (simulating prepend + trim)
  while (container.children && container.children.length > MAX_ROWS) {
    const last = container.children[container.children.length - 1];
    if (last && typeof last.remove === 'function') last.remove();
    container.children.pop();
  }
  return container.children ? container.children.length : MAX_ROWS;
}

if (typeof document !== 'undefined' && document.body?.dataset?.page === 'home') {
  const container = document.querySelector('#home-ticker .ticker');
  if (container) {
    const handle = (e) => {
      const ev = e.detail;
      prependRow(container, renderTickerRow({
        type: ev.type,
        at: ev.payload?.payload?.at || ev.payload?.at || new Date().toISOString(),
        actor: ev.payload?.payload?.actor || ev.payload?.actor || '',
        target: ev.payload?.payload?.target || ev.payload?.target || '',
        tone: ev.tone,
      }));
    };
    for (const t of ["transition.stage_changed","signal.submitted","signal.reviewed",
                     "strategy.backtested","session.started","session.ended",
                     "session.killed","rejection.recorded","human.signoff",
                     "firm.halt","firm.resume"]) {
      addEventListener(`kubera:${t}`, handle);
    }
  }
}
