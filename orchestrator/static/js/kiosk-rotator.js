export const SCENE_INTERVAL_MS = 25000;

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

if (typeof document !== "undefined" && document.body?.dataset?.page === "kiosk") {
  const scenes = [...document.querySelectorAll('.scene')];
  let idx = 0;
  scenes.forEach((s, i) => s.hidden = (i !== 0));

  function advance(target) {
    const next = target ?? nextSceneIndex(idx, scenes.length);
    scenes[idx].hidden = true;
    scenes[next].hidden = false;
    idx = next;
  }
  setInterval(advance, SCENE_INTERVAL_MS);

  addEventListener("keydown", (e) => {
    if (e.key === "Escape") location.href = "/";
    else if (e.key === "ArrowRight") advance();
    else if (e.key === "ArrowLeft") advance((idx - 1 + scenes.length) % scenes.length);
  });
}
