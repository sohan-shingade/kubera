// j/k cycle focus through log rows; enter expands (future). Phase 1: focus only.
const rows = () => [...document.querySelectorAll('.log-row')];
addEventListener('keydown', (e) => {
  if (['INPUT','TEXTAREA'].includes(e.target.tagName)) return;
  const r = rows(); if (!r.length) return;
  const idx = r.indexOf(document.activeElement);
  if (e.key === 'j') { r[Math.min(idx+1, r.length-1) || 0]?.focus(); e.preventDefault(); }
  else if (e.key === 'k') { r[Math.max(idx-1, 0)]?.focus(); e.preventDefault(); }
});
