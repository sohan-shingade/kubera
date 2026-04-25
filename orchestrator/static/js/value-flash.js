// Pure logic.
export function detectDirection(prev, next) {
  const a = parseFloat(prev), b = parseFloat(next);
  if (isNaN(a) || isNaN(b)) return null;
  if (b > a) return 'up';
  if (b < a) return 'down';
  return null;
}

if (typeof document !== 'undefined' && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
  const prev = new WeakMap();
  const observer = new MutationObserver(records => {
    for (const r of records) {
      const el = r.target.nodeType === 3 ? r.target.parentElement : r.target;
      if (!el || !el.matches?.('[data-value]')) continue;
      const before = prev.get(el);
      const after = el.textContent.trim();
      if (before !== undefined) {
        const dir = detectDirection(before, after);
        if (dir) {
          el.dataset.flash = dir;
          setTimeout(() => { delete el.dataset.flash; }, 220);
        }
      }
      prev.set(el, after);
    }
  });
  document.addEventListener('DOMContentLoaded', () => {
    for (const el of document.querySelectorAll('[data-value]')) {
      prev.set(el, el.textContent.trim());
    }
    observer.observe(document.body, {
      subtree: true, childList: true, characterData: true,
    });
  });
}
