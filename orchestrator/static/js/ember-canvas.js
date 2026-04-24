// Minimal amber flicker on a full-viewport canvas. No event reactivity yet.
const cv = document.getElementById("ember");
if (cv && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
  const ctx = cv.getContext("2d");
  function resize() { cv.width = innerWidth; cv.height = innerHeight; }
  addEventListener("resize", resize); resize();
  const chars = ["·",".","'","∙"];
  let particles = [];
  function spawn(n) {
    for (let i = 0; i < n; i++) {
      particles.push({
        x: Math.random()*cv.width,
        y: cv.height - 10,
        vy: -(0.2 + Math.random()*0.6),
        ch: chars[(Math.random()*chars.length)|0],
        life: 120 + Math.random()*180,
      });
    }
  }
  function frame() {
    ctx.clearRect(0,0,cv.width,cv.height);
    ctx.font = "10px 'JetBrains Mono', monospace";
    for (const p of particles) {
      p.y += p.vy; p.life -= 1;
      ctx.fillStyle = `rgba(232,168,73,${Math.max(0, p.life/300)})`;
      ctx.fillText(p.ch, p.x, p.y);
    }
    particles = particles.filter(p => p.life > 0 && p.y > -10);
    if (Math.random() < 0.05) spawn(1);
    setTimeout(frame, 80);   // ~12 fps
  }
  frame();
}
