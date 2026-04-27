// Synthesized CRT/typewriter sounds. Off by default; toggle persists in
// localStorage. Pure-logic exports are node-testable; browser wiring uses
// Web Audio.
//
// Sound bank (all synthesized; no audio files shipped):
//   hum             50Hz sine, -40dB ambient — when sound on + tab visible
//   typewriterClick 60ms filtered noise burst, -30dB — ticker reveals
//   chimeUp         phosphor ping — approvals (cyan)
//   chimeDown       low loss note — kills, rejections (magenta)
//   whoosh          tape-head whoosh — kiosk scene transitions
//
// Rate-limit: 1 sound per second per class. Honors prefers-reduced-motion.

const STORAGE_KEY = 'kubera.sound.muted';

export const RATE_LIMIT_MS = 1000;

export function isMutedDefault() { return true; }

export function loadMutedState(getItem) {
  const raw = getItem ? getItem(STORAGE_KEY) : null;
  if (raw === '0' || raw === 'false') return false;
  if (raw === '1' || raw === 'true')  return true;
  return isMutedDefault();
}

export function saveMutedState(setItem, muted) {
  setItem(STORAGE_KEY, muted ? '1' : '0');
}

// Rate limiter: returns true if at least RATE_LIMIT_MS has elapsed since
// the last fire for `key`. Pure: caller threads the state object through.
export function shouldFire(state, key, nowMs) {
  const last = state[key] ?? -Infinity;
  if (nowMs - last >= RATE_LIMIT_MS) {
    state[key] = nowMs;
    return true;
  }
  return false;
}

if (typeof document !== 'undefined') {
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let muted = loadMutedState((k) => localStorage.getItem(k));
  let ctx = null;
  let humOsc = null;
  let humGain = null;
  const fired = {};

  function ensureContext() {
    if (ctx) {
      // Browser autoplay policy: ctx may be 'suspended' until a user gesture.
      // We always try to resume — no-op if already running.
      if (ctx.state === 'suspended') ctx.resume().catch(() => {});
      return ctx;
    }
    try { ctx = new (window.AudioContext || window.webkitAudioContext)(); }
    catch { return null; }
    if (ctx.state === 'suspended') ctx.resume().catch(() => {});
    return ctx;
  }

  function startHum() {
    if (!ctx || humOsc) return;
    humOsc = ctx.createOscillator();
    humOsc.type = 'sine';
    humOsc.frequency.value = 50;
    humGain = ctx.createGain();
    humGain.gain.value = 0.01;   // ~-40dB
    humOsc.connect(humGain).connect(ctx.destination);
    humOsc.start();
  }
  function stopHum() {
    if (!humOsc) return;
    try { humOsc.stop(); } catch {}
    humOsc.disconnect(); humOsc = null;
    if (humGain) { humGain.disconnect(); humGain = null; }
  }

  function noiseBurst(durationMs, gainPeak = 0.03) {
    if (!ensureContext()) return;
    const sr = ctx.sampleRate;
    const len = Math.floor(sr * durationMs / 1000);
    const buf = ctx.createBuffer(1, len, sr);
    const d = buf.getChannelData(0);
    for (let i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1);
    const src = ctx.createBufferSource();
    src.buffer = buf;
    const filter = ctx.createBiquadFilter();
    filter.type = 'highpass'; filter.frequency.value = 800;
    const g = ctx.createGain();
    g.gain.setValueAtTime(gainPeak, ctx.currentTime);
    g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + durationMs / 1000);
    src.connect(filter).connect(g).connect(ctx.destination);
    src.start();
    src.stop(ctx.currentTime + durationMs / 1000);
  }

  function chime(freqs, durationMs = 280) {
    if (!ensureContext()) return;
    const t0 = ctx.currentTime;
    for (const f of freqs) {
      const osc = ctx.createOscillator();
      osc.type = 'triangle';
      osc.frequency.value = f;
      const g = ctx.createGain();
      g.gain.setValueAtTime(0, t0);
      g.gain.linearRampToValueAtTime(0.06, t0 + 0.01);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + durationMs / 1000);
      osc.connect(g).connect(ctx.destination);
      osc.start(t0); osc.stop(t0 + durationMs / 1000);
    }
  }

  function whoosh() {
    if (!ensureContext()) return;
    const sr = ctx.sampleRate;
    const dur = 0.6;
    const len = Math.floor(sr * dur);
    const buf = ctx.createBuffer(1, len, sr);
    const d = buf.getChannelData(0);
    for (let i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / len);
    const src = ctx.createBufferSource();
    src.buffer = buf;
    const filter = ctx.createBiquadFilter();
    filter.type = 'bandpass'; filter.frequency.value = 600; filter.Q.value = 2;
    const g = ctx.createGain();
    g.gain.setValueAtTime(0.04, ctx.currentTime);
    g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + dur);
    src.connect(filter).connect(g).connect(ctx.destination);
    src.start(); src.stop(ctx.currentTime + dur);
  }

  function maybeFire(key, fn) {
    if (muted || reduced) return;
    if (!shouldFire(fired, key, Date.now())) return;
    if (!ensureContext()) return;
    fn();
  }

  // ---- Toggle UI ----
  function injectToggle() {
    if (document.getElementById('sound-toggle')) return;
    const right = document.querySelector('.topnav__right');
    if (!right) return;
    const btn = document.createElement('button');
    btn.id = 'sound-toggle';
    btn.className = 'topnav__sound';
    btn.title = 'toggle sound';
    btn.textContent = muted ? '♪ off' : '♪ on';
    btn.dataset.state = muted ? 'off' : 'on';
    btn.addEventListener('click', () => {
      muted = !muted;
      saveMutedState((k, v) => localStorage.setItem(k, v), muted);
      btn.textContent = muted ? '♪ off' : '♪ on';
      btn.dataset.state = muted ? 'off' : 'on';
      if (muted) {
        stopHum();
      } else {
        // The click itself is the user gesture — create + resume the context here.
        ensureContext();
        startHum();
        // Fire a tiny audible confirmation so the user knows sound is now on
        // (otherwise the hum is barely perceptible without other events).
        chime([523.25, 659.25], 200);
      }
    });
    right.insertBefore(btn, right.firstChild);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', injectToggle);
  } else {
    injectToggle();
  }

  // ---- Wire to kubera:* events ----
  addEventListener('kubera:human.signoff',     () => maybeFire('signoff',  () => chime([523.25, 783.99])));
  addEventListener('kubera:transition.stage_changed', (e) => {
    const tone = e.detail?.tone;
    if (tone === 'phosphor') maybeFire('promote', () => chime([392.00, 587.33]));
    else if (tone === 'loss')  maybeFire('demote',  () => chime([196.00, 246.94], 360));
  });
  addEventListener('kubera:session.killed',    () => maybeFire('kill',     () => chime([130.81, 164.81], 420)));
  addEventListener('kubera:rejection.recorded',() => maybeFire('reject',   () => chime([164.81], 200)));
  addEventListener('kubera:signal.submitted',  () => maybeFire('typewriter', () => noiseBurst(60, 0.02)));
  addEventListener('kubera:signal.reviewed',   () => maybeFire('typewriter', () => noiseBurst(60, 0.02)));

  // Visibility: stop hum when tab hidden, restart when visible.
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) stopHum();
    else if (!muted) { ensureContext(); startHum(); }
  });

  // Kiosk scene transitions — listen for any breaking-scene reveal
  if (document.body?.dataset?.page === 'kiosk') {
    const observer = new MutationObserver((records) => {
      for (const r of records) {
        if (r.attributeName !== 'hidden') continue;
        const el = r.target;
        if (!el.matches?.('.scene') || el.hidden) continue;
        maybeFire('scene', () => whoosh());
      }
    });
    document.querySelectorAll('.scene').forEach(s => observer.observe(s, { attributes: true }));
  }
}
