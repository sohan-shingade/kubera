const target = document.getElementById('confirm-name');
const reason = document.getElementById('reason');
const btn = document.querySelector('.btn--signoff');
function check() {
  const ok = target.value.trim() === target.placeholder && reason.value.trim().length > 0;
  btn.disabled = !ok;
}
[target, reason].forEach(el => el?.addEventListener('input', check));
