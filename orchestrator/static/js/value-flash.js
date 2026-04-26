// Pure logic.
export function detectDirection(prev, next) {
  const a = parseFloat(prev), b = parseFloat(next);
  if (isNaN(a) || isNaN(b)) return null;
  if (b > a) return 'up';
  if (b < a) return 'down';
  return null;
}

// CRT artifacts — every value update triggers phosphor decay; ~5% of
// updates also glitch the parent row for the "tube reset" effect.
const CRT_GLITCH_PROBABILITY = 0.05;

if (typeof document !== 'undefined' && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
  const prev = new WeakMap();
  const observer = new MutationObserver(records => {
    for (const r of records) {
      const el = r.target.nodeType === 3 ? r.target.parentElement : r.target;
      if (!el || !el.matches?.('[data-value]')) continue;
      const before = prev.get(el);
      const after = el.textContent.trim();
      if (before !== undefined && before !== after) {
        const dir = detectDirection(before, after);
        if (dir) {
          el.dataset.flash = dir;
          setTimeout(() => { delete el.dataset.flash; }, 320);
        }
        // phosphor-decay on every change (numeric or not)
        el.classList.remove('phosphor-decay');
        void el.offsetWidth;          // force reflow → re-trigger
        el.classList.add('phosphor-decay');
        setTimeout(() => el.classList.remove('phosphor-decay'), 600);
        // rare CRT glitch on the enclosing row
        if (Math.random() < CRT_GLITCH_PROBABILITY) {
          const row = el.closest('tr') || el.closest('.ticker-row') || el;
          row.classList.remove('crt-glitch');
          void row.offsetWidth;
          row.classList.add('crt-glitch');
          setTimeout(() => row.classList.remove('crt-glitch'), 100);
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
