// Global key router: digit keys navigate, K enters kiosk, Esc closes overlays,
// clock ticks every second. Shift+? shows shortcuts.
const DIGIT_TO_PATH = {"1":"/","2":"/strategies","3":"/paper","4":"/live",
                      "5":"/agents","6":"/log","7":"/explainer"};

function ignoreTarget(t) {
  return t instanceof HTMLInputElement || t instanceof HTMLTextAreaElement ||
         t instanceof HTMLSelectElement || (t instanceof HTMLElement && t.isContentEditable);
}

addEventListener("keydown", (e) => {
  if (ignoreTarget(e.target)) return;
  if (e.key in DIGIT_TO_PATH) { location.href = DIGIT_TO_PATH[e.key]; return; }
  if (e.key === "k" || e.key === "K") { location.href = "/kiosk"; return; }
  if (e.key === "Escape") {
    for (const el of document.querySelectorAll('[data-open="true"]')) el.dataset.open = "false";
  }
});

function tickClock() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2,"0");
  const txt = `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())} UTC`;
  const el = document.getElementById("clock");
  if (el) el.textContent = txt;
  const strip = document.getElementById("clock-strip");
  if (strip) strip.textContent = txt;
}
tickClock(); setInterval(tickClock, 1000);
