export const SCENE_INTERVAL_MS = 25000;
export const INTERRUPT_HOLD_MS = 20000;

export function nextSceneIndex(current, total) {
  return (current + 1) % total;
}

export function isHighWeightEvent(ev) {
  if (["human.signoff","session.killed","firm.halt","firm.resume"].includes(ev.type)) return true;
  if (ev.type === "transition.stage_changed") {
    const ns = ev.payload?.payload?.new_stage ?? ev.payload?.new_stage;
    return ns === "live_real";
  }
  return false;
}

export function sceneForEvent(ev) {
  if (ev.type === 'human.signoff')  return 'breaking-signoff';
  if (ev.type === 'session.killed') return 'breaking-kill';
  if (ev.type === 'firm.halt')      return 'breaking-halt';
  if (ev.type === 'firm.resume')    return 'breaking-resume';
  if (ev.type === 'transition.stage_changed') {
    const ns = ev.payload?.payload?.new_stage ?? ev.payload?.new_stage;
    if (ns === 'live_real') return 'breaking-livereal';
  }
  return null;
}

if (typeof document !== "undefined" && document.body?.dataset?.page === "kiosk") {
  const scenes = [...document.querySelectorAll('.scene')];
  let idx = 0;
  scenes.forEach((s, i) => s.hidden = (i !== 0));

  function showScene(name) {
    const target = scenes.find(s => s.dataset.scene === name);
    if (!target) return;
    for (const s of scenes) s.hidden = (s !== target);
    idx = scenes.indexOf(target);
  }

  function advance(target) {
    const next = target ?? nextSceneIndex(idx, scenes.length);
    // Skip breaking scenes during normal rotation
    let safe = next;
    let guard = 0;
    while (scenes[safe]?.classList.contains('scene--breaking') && guard < scenes.length) {
      safe = nextSceneIndex(safe, scenes.length);
      guard++;
    }
    scenes[idx].hidden = true;
    scenes[safe].hidden = false;
    idx = safe;
  }
  const rotationTimer = setInterval(advance, SCENE_INTERVAL_MS);

  // Interrupt rule — high-weight events hard-cut to a breaking scene
  // for INTERRUPT_HOLD_MS, then resume rotation.
  let interruptTimer = null;
  function handleHighWeight(ev) {
    const target = sceneForEvent(ev);
    if (!target) return;
    if (!scenes.find(s => s.dataset.scene === target)) return;
    if (interruptTimer) clearTimeout(interruptTimer);
    showScene(target);
    interruptTimer = setTimeout(() => {
      interruptTimer = null;
      advance();
    }, INTERRUPT_HOLD_MS);
  }
  for (const t of ["human.signoff","session.killed","firm.halt","firm.resume",
                   "transition.stage_changed"]) {
    addEventListener(`kubera:${t}`, (e) => {
      if (isHighWeightEvent(e.detail)) handleHighWeight(e.detail);
    });
  }

  addEventListener("keydown", (e) => {
    if (e.key === "Escape") location.href = "/";
    else if (e.key === "ArrowRight") advance();
    else if (e.key === "ArrowLeft") advance((idx - 1 + scenes.length) % scenes.length);
  });
}
