// Pure logic — node-testable.

export const ACTIONS = ['approve', 'kill', 'pause', 'resume', 'halt', 'resume-firm', 'force-tick'];

const ACTIONS_NEEDING_TARGET = new Set(['approve', 'kill', 'pause', 'resume']);


export function parseInput(raw) {
  const trimmed = raw.trim();
  if (!trimmed) return { action: '', target: '', needsTarget: false, complete: false };

  const hasTrailingSpace = /\s$/.test(raw);
  const parts = trimmed.split(/\s+/);
  const action = parts[0];
  const target = parts.slice(1).join(' ');

  const isKnownAction = ACTIONS.includes(action);
  if (!isKnownAction) {
    return { action, target: '', needsTarget: false, complete: false };
  }

  if (ACTIONS_NEEDING_TARGET.has(action)) {
    if (!target) {
      return { action, target: '', needsTarget: hasTrailingSpace, complete: false };
    }
    return { action, target, needsTarget: false, complete: true };
  }
  // Action that doesn't need a target — complete as soon as recognized.
  return { action, target: '', needsTarget: false, complete: true };
}


export function fuzzyScore(candidate, query) {
  if (!query) return 0;
  const c = candidate.toLowerCase();
  const q = query.toLowerCase();
  if (c === q) return 1000;
  const idx = c.indexOf(q);
  if (idx >= 0) return 500 - idx;       // earlier = better
  // Out-of-order: walk through c, charge tiny score per matched char
  let ci = 0, score = 0;
  for (const ch of q) {
    const found = c.indexOf(ch, ci);
    if (found < 0) return -1;
    score += Math.max(1, 10 - (found - ci));
    ci = found + 1;
  }
  return score;
}


export function fuzzyRank(candidates, query, max = 10) {
  return candidates
    .map(c => [c, fuzzyScore(c, query)])
    .filter(([, s]) => s >= 0)
    .sort((a, b) => b[1] - a[1])
    .slice(0, max)
    .map(([c]) => c);
}
