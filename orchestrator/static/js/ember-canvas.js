// Pure logic — node-testable.
export function computeEmissionRate({ recentCount, mode }) {
  if (mode === 'idle') return 0.5;
  if (mode === 'hot')  return Math.max(10, recentCount * 1.5);
  // active: 1–8/sec depending on recent count
  return Math.min(8, 1 + recentCount);
}

export function blendEmberColor({ phosphorShare, lossShare }) {
  // Cyan-primary palette: phosphor share leans cyan, loss share leans magenta-dim,
  // default is the standard cyan tone.
  if (phosphorShare > 0.5 && phosphorShare > lossShare) return 'rgb(95,255,215)';   // --cyan
  if (lossShare > 0.5)     return 'rgb(255,95,135)';                                 // --magenta
  return 'rgb(95,255,215)';                                                          // --cyan default
}

if (typeof document !== "undefined") {
  const cv = document.getElementById("ember");
  if (cv && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
    const ctx = cv.getContext("2d");
    function resize() { cv.width = innerWidth; cv.height = innerHeight; }
    addEventListener("resize", resize); resize();
    const chars = ["·", ".", "'", "∙", "°"];

    let particles = [];
    let recentCount = 0;
    let phosphorEvents = 0;
    let lossEvents = 0;
    let mode = 'active';

    addEventListener('kubera:transition.stage_changed', (e) => {
      recentCount += 1;
      if (e.detail?.tone === 'phosphor') phosphorEvents += 1;
      if (e.detail?.tone === 'loss')     lossEvents += 1;
    });
    addEventListener('kubera:human.signoff',      () => { recentCount += 1; phosphorEvents += 1; });
    addEventListener('kubera:session.killed',     () => { recentCount += 1; lossEvents += 1; });
    addEventListener('kubera:rejection.recorded', () => { recentCount += 1; lossEvents += 1; });
    for (const t of ['signal.submitted', 'signal.reviewed', 'strategy.backtested',
                     'session.started', 'session.ended', 'firm.halt', 'firm.resume']) {
      addEventListener(`kubera:${t}`, () => { recentCount += 1; });
    }

    // Decay rolling counts every second.
    setInterval(() => {
      recentCount    = Math.max(0, Math.floor(recentCount    * 0.6));
      phosphorEvents = Math.max(0, Math.floor(phosphorEvents * 0.6));
      lossEvents     = Math.max(0, Math.floor(lossEvents     * 0.6));
      if (document.body.classList.contains('hot'))       mode = 'hot';
      else if (document.body.classList.contains('idle')) mode = 'idle';
      else                                                mode = 'active';
    }, 1000);

    function spawn(n, color) {
      for (let i = 0; i < n; i++) {
        particles.push({
          x: Math.random() * cv.width,
          y: cv.height - 10,
          vy: -(0.2 + Math.random() * 0.6),
          ch: chars[(Math.random() * chars.length) | 0],
          life: 120 + Math.random() * 180,
          color,
        });
      }
    }

    let last = performance.now();
    function frame() {
      const tNow = performance.now();
      const dt = (tNow - last) / 1000;
      last = tNow;

      const rate = computeEmissionRate({ recentCount, mode });
      const total = recentCount || 1;
      const color = blendEmberColor({
        phosphorShare: phosphorEvents / total,
        lossShare:     lossEvents     / total,
      });
      const expected = rate * dt;
      const spawnCount = Math.floor(expected) + (Math.random() < (expected % 1) ? 1 : 0);
      spawn(spawnCount, color);

      ctx.clearRect(0, 0, cv.width, cv.height);
      ctx.font = "10px 'JetBrains Mono', monospace";
      for (const p of particles) {
        p.y += p.vy; p.life -= 1;
        const a = Math.max(0, p.life / 300);
        ctx.fillStyle = p.color.replace('rgb(', 'rgba(').replace(')', `,${a})`);
        ctx.fillText(p.ch, p.x, p.y);
      }
      particles = particles.filter(p => p.life > 0 && p.y > -10);
      setTimeout(frame, 80);   // ~12 fps
    }
    frame();
  }
}
