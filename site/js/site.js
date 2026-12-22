// Site-wide behaviour: theme switch, copy buttons, the ruler. Every page works without it.
import { initRuler } from './ruler.js';

const root = document.documentElement;
const KEY = 'bmx-theme';
const store = {
  get() { try { return localStorage.getItem(KEY); } catch { return null; } },
  set(v) { try { localStorage.setItem(KEY, v); } catch { /* private mode: the choice lasts for this page only */ } },
};

// ---- theme: follows the device until the visitor picks, then remembered
const toggle = document.querySelector('[data-theme-toggle]');
function paintToggle() {
  if (!toggle) return;
  const dark = root.dataset.theme === 'dark';
  toggle.textContent = dark ? 'Light' : 'Dark';
  toggle.title = dark ? 'Switch to the light theme' : 'Switch to the dark theme';
  toggle.hidden = false;
}
paintToggle();
toggle?.addEventListener('click', () => {
  const next = root.dataset.theme === 'dark' ? 'light' : 'dark';
  root.dataset.theme = next;
  store.set(next);
  paintToggle();
  document.dispatchEvent(new CustomEvent('bmx:theme', { detail: next }));
});
const mq = matchMedia('(prefers-color-scheme: dark)');
mq.addEventListener?.('change', () => {
  const s = store.get();
  if (s === 'dark' || s === 'light') return;
  root.dataset.theme = mq.matches ? 'dark' : 'light';
  paintToggle();
  document.dispatchEvent(new CustomEvent('bmx:theme', { detail: root.dataset.theme }));
});

// ---- copy buttons: <button data-copy="#id" hidden>. The text stays selectable without JS.
let say;
function announce(msg) {
  if (!say) {
    say = Object.assign(document.createElement('p'), { className: 'sr' });
    say.setAttribute('role', 'status');
    document.body.append(say);
  }
  say.textContent = '';
  setTimeout(() => { say.textContent = msg; }, 30);
}
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* fall back below */ }
  const ta = Object.assign(document.createElement('textarea'), { value: text });
  ta.setAttribute('readonly', '');
  ta.style.cssText = 'position:fixed;left:-9999px;top:0';
  document.body.append(ta);
  ta.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch { ok = false; }
  ta.remove();
  return ok;
}
export function wireCopy(scope = document) {
  scope.querySelectorAll('[data-copy]').forEach((btn) => {
    if (btn.dataset.wired) return;
    btn.dataset.wired = '1';
    btn.hidden = false;
    const label = btn.textContent;
    let timer;
    btn.addEventListener('click', async () => {
      const src = document.querySelector(btn.dataset.copy);
      if (!src) return;
      const ok = await copyText(src.value ?? src.textContent.trim());
      btn.textContent = ok ? 'Copied' : 'Press Ctrl+C';
      btn.toggleAttribute('data-done', ok);
      announce(ok ? 'Copied to the clipboard' : 'Copy failed. Select the text and copy it.');
      clearTimeout(timer);
      timer = setTimeout(() => { btn.textContent = label; btn.removeAttribute('data-done'); }, 1800);
    });
  });
}
wireCopy();

// ---- the ruler: arrow keys and dragging (pages without a ruler do nothing)
initRuler();

// ---- the menu popover closes when a link inside it is followed on the same page
document.getElementById('site-menu')?.addEventListener('click', (e) => {
  if (e.target.closest('a')) e.currentTarget.hidePopover?.();
});
