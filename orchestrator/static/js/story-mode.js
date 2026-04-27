// Explainer story mode — 90-second guided replay of a signal's lifecycle.
// Scripted; never writes to the ledger. Pure-logic state machine + DOM
// renderer; both layers are exported so the state machine is node-testable.

export function nextSceneState(state, action) {
  // state: { sceneIdx, playing, scenes }; action: 'play'|'pause'|'next'|'prev'|'reset'|'tick'
  const { sceneIdx, playing, scenes } = state;
  switch (action) {
    case 'play':  return { ...state, playing: true };
    case 'pause': return { ...state, playing: false };
    case 'next':  return { ...state, sceneIdx: Math.min(sceneIdx + 1, scenes.length - 1) };
    case 'prev':  return { ...state, sceneIdx: Math.max(sceneIdx - 1, 0) };
    case 'reset': return { ...state, sceneIdx: 0, playing: false };
    case 'tick':
      // Auto-advance when playing and we're not at the last scene.
      if (!playing) return state;
      if (sceneIdx >= scenes.length - 1) return { ...state, playing: false };
      return { ...state, sceneIdx: sceneIdx + 1 };
    default: return state;
  }
}

export function progressFraction(sceneIdx, scenes) {
  if (!scenes.length) return 0;
  return Math.min(1, (sceneIdx + 1) / scenes.length);
}

if (typeof document !== 'undefined' && document.body?.dataset?.page === 'explainer') {
  let state = { sceneIdx: 0, playing: false, scenes: [] };
  let tickTimer = null;

  function $(sel) { return document.querySelector(sel); }

  function renderScene() {
    const s = state.scenes[state.sceneIdx];
    if (!s) return;
    const headline = $('#story-headline');
    const body = $('#story-body');
    const stage = $('#story-stage');
    const actor = $('#story-actor');
    const progress = $('#story-progress');
    const playBtn = $('#story-play');
    if (headline) headline.textContent = s.headline;
    if (body)     body.textContent     = s.body;
    if (stage)    stage.textContent    = s.stage_after || '—';
    if (actor)    actor.textContent    = s.actor || '—';
    if (progress) progress.style.setProperty('--story-progress',
      `${(progressFraction(state.sceneIdx, state.scenes) * 100).toFixed(1)}%`);
    if (playBtn) playBtn.textContent = state.playing ? '⏸ PAUSE' : '▶ PLAY';
  }

  function dispatch(action) {
    state = nextSceneState(state, action);
    renderScene();
    if (state.playing && !tickTimer) startTimer();
    if (!state.playing && tickTimer) stopTimer();
  }

  function startTimer() {
    if (tickTimer) return;
    const cur = state.scenes[state.sceneIdx];
    const dur = cur?.duration_ms ?? 12000;
    tickTimer = setTimeout(() => {
      tickTimer = null;
      dispatch('tick');
    }, dur);
  }
  function stopTimer() {
    if (tickTimer) { clearTimeout(tickTimer); tickTimer = null; }
  }

  function loadInlineScenes() {
    // Server inlines the story JSON in <script type="application/json"
    // id="story-data"> to avoid the async fetch race that left clicks
    // on ▶ PLAY firing before scenes had loaded.
    const el = document.getElementById('story-data');
    if (!el) return [];
    try { return JSON.parse(el.textContent).scenes || []; }
    catch { return []; }
  }

  function wire() {
    state.scenes = loadInlineScenes();
    renderScene();
    document.querySelector('#story-play')?.addEventListener('click',
      () => dispatch(state.playing ? 'pause' : 'play'));
    document.querySelector('#story-prev')?.addEventListener('click',
      () => dispatch('prev'));
    document.querySelector('#story-next')?.addEventListener('click',
      () => dispatch('next'));
    document.querySelector('#story-reset')?.addEventListener('click',
      () => dispatch('reset'));
    addEventListener('keydown', (e) => {
      if (['INPUT', 'TEXTAREA'].includes(e.target.tagName)) return;
      if (e.key === ' ')        { e.preventDefault(); dispatch(state.playing ? 'pause' : 'play'); }
      else if (e.key === 'ArrowRight') dispatch('next');
      else if (e.key === 'ArrowLeft')  dispatch('prev');
      else if (e.key === 'Escape')     dispatch('reset');
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', wire);
  } else {
    wire();
  }
}
