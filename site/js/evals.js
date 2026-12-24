// Model evaluations: additions to pages that already work without them.
// 1. Pick a system (a real button inside its header cell) to mark it in every figure. Escape or Clear lets go.
//    One Tab stop for the first set of names (arrow keys move inside it); the other sets are for the pointer.
// 2. A tooltip for the marks of the matrices: on hover, on a tap, and on focus (the matrices have one Tab stop, arrow keys move in them).
// 3. The contents entry of the section being read (doc.js).
import './doc.js';

const root = document.documentElement;
root.classList.add('ev-js');
const q = (id) => document.querySelectorAll(`[data-sys="${CSS.escape(id)}"]`);
const nameOf = (el) => (el.querySelector('.nm, .vt') || el).textContent.trim();
const sysOf = (el) => el.dataset.sys || el.closest('[data-sys]')?.dataset.sys;
let hot = null, pinned = null, bar = null;

function mark(cls, id, on) { if (id) for (const el of q(id)) el.classList.toggle(cls, on); }
function hover(id) { if (id === hot) return; mark('is-hl', hot, false); hot = id; mark('is-hl', hot, true); }

// ---- the pin buttons: the th keeps its role and its text; a button inside it does the work
const hosts = [...document.querySelectorAll('[data-pin]')].filter(sysOf);
const setFig = hosts[0]?.closest('.fig') ?? null;          // the figure whose names are the one Tab stop
const isColumn = (el) => el.tagName === 'TH' && !!el.closest('thead');
const MIN_TARGET = 24;

function enhance(el) {
  if (el.querySelector(':scope > button.pin')) return;
  const b = document.createElement('button');
  b.type = 'button'; b.className = 'pin'; b.tabIndex = -1;
  b.setAttribute('aria-pressed', String(sysOf(el) === pinned));
  b.append(...el.childNodes);
  el.append(b);
}
function release(el) {
  const b = el.querySelector(':scope > button.pin');
  if (!b) return;
  el.append(...b.childNodes);
  b.remove();
}
const buttons = (fig) => [...(fig ?? document).querySelectorAll('button.pin')].filter((b) => !fig || b.closest('.fig') === fig);

function roving() {
  const set = buttons(setFig);
  const keep = set.includes(document.activeElement) ? document.activeElement : set.find((b) => b.tabIndex === 0) ?? set[0];
  for (const b of buttons()) b.tabIndex = b === keep ? 0 : -1;
}

// Column headers narrower than a finger are left as plain text: the names in the first figure do the same job.
function sync() {
  for (const el of hosts) {
    if (isColumn(el) && el.getBoundingClientRect().width < MIN_TARGET) release(el);
    else enhance(el);
  }
  roving();
}

function pin(id, name) {
  mark('is-pin', pinned, false);
  pinned = id === pinned ? null : id;
  mark('is-pin', pinned, true);
  for (const b of buttons()) b.setAttribute('aria-pressed', String(sysOf(b.closest('[data-pin]')) === pinned));
  bar?.remove(); bar = null;
  root.classList.toggle('ev-has-bar', !!pinned);
  if (!pinned) return;
  bar = document.createElement('div');
  bar.className = 'ev-pinbar';
  bar.setAttribute('role', 'status');
  const b = document.createElement('b');
  b.textContent = name;
  const clear = document.createElement('button');
  clear.type = 'button'; clear.className = 'tbtn'; clear.textContent = 'Clear';
  clear.addEventListener('click', () => { const was = pinned; pin(pinned); buttons().find((x) => sysOf(x.closest('[data-pin]')) === was && x.tabIndex === 0)?.focus(); });
  bar.append('Marked in every figure: ', b, ' ', clear);
  // right after the first set of names, so Tab reaches Clear next; the bar itself is fixed to the bottom of the window
  (setFig ?? document.body).after(bar);
}

document.addEventListener('click', (e) => {
  const b = e.target.closest?.('button.pin');
  if (b) pin(sysOf(b.closest('[data-pin]')), nameOf(b));
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') { hideTip(); if (pinned) pin(pinned); return; }
  const b = e.target.closest?.('button.pin');
  if (!b || b.closest('.fig') !== setFig) return;
  const set = buttons(setFig), i = set.indexOf(b);
  const to = { ArrowDown: i + 1, ArrowRight: i + 1, ArrowUp: i - 1, ArrowLeft: i - 1, Home: 0, End: set.length - 1 }[e.key];
  if (to === undefined || !set[to]) return;
  e.preventDefault();
  for (const x of set) x.tabIndex = -1;
  set[to].tabIndex = 0; set[to].focus();
});

document.addEventListener('pointerover', (e) => { if (e.pointerType === 'mouse') hover(sysOf(e.target.closest?.('[data-sys]') ?? e.target) ?? null); });
document.addEventListener('pointerleave', () => hover(null));
document.addEventListener('focusin', (e) => hover(e.target.closest?.('[data-pin]') ? sysOf(e.target.closest('[data-pin]')) : e.target.dataset?.sys ?? null));
document.addEventListener('focusout', () => hover(null));

sync();
let resizing = 0;
addEventListener('resize', () => { cancelAnimationFrame(resizing); resizing = requestAnimationFrame(sync); });

// ---- tooltips for the marks of the matrices
const tip = document.createElement('div');
tip.className = 'ev-tip'; tip.hidden = true; tip.setAttribute('role', 'tooltip');
document.body.append(tip);
let tipFor = null;
function showTip(el, x, y) {
  tipFor = el; tip.textContent = el.dataset.tip; tip.hidden = false;
  const r = tip.getBoundingClientRect();
  tip.style.left = Math.max(8, Math.min(x + 14, innerWidth - r.width - 8)) + 'px';
  tip.style.top = (y + 18 + r.height > innerHeight ? y - r.height - 10 : y + 18) + 'px';
}
function hideTip() { tipFor = null; tip.hidden = true; }
document.addEventListener('pointermove', (e) => {
  if (e.pointerType !== 'mouse') return;
  const el = e.target.closest?.('[data-tip]');
  if (!el) return hideTip();
  showTip(el, e.clientX, e.clientY);
});
// a tap shows the tip of the cell, and another tap on it or anywhere else puts it away
document.addEventListener('pointerdown', (e) => {
  if (e.pointerType === 'mouse') return;
  const el = e.target.closest?.('[data-tip]');
  if (!el || el === tipFor) return hideTip();
  showTip(el, e.clientX, e.clientY);
});
document.addEventListener('scroll', () => {
  if (tipFor && tipFor === document.activeElement) { const r = tipFor.getBoundingClientRect(); showTip(tipFor, r.left + r.width / 2 - 14, r.bottom - 16); }
  else hideTip();
}, { passive: true });

// ---- the note at a thinking level: also on focus from the keyboard, and Escape puts it away
for (const b of document.querySelectorAll('.lvl-note')) {
  b.addEventListener('focus', () => { if (!b.matches(':focus-visible')) return; const r = b.getBoundingClientRect(); showTip(b, r.left - 14, r.bottom - 12); });
  b.addEventListener('blur', () => { if (tipFor === b) hideTip(); });
}
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') hideTip(); });

// ---- the matrices: one Tab stop each, arrow keys between the cells, the tip follows the focus
for (const t of document.querySelectorAll('table[data-grid]')) {
  const rows = [...t.tBodies].flatMap((tb) => [...tb.rows]).map((tr) => [...tr.querySelectorAll('td[data-tip]')]).filter((r) => r.length);
  if (!rows.length) continue;
  const at = new Map();
  rows.forEach((r, i) => r.forEach((c, j) => { c.tabIndex = -1; at.set(c, [i, j]); }));
  rows[0][0].tabIndex = 0;
  const go = (c) => { for (const x of at.keys()) if (x.tabIndex === 0) x.tabIndex = -1; c.tabIndex = 0; c.focus(); };
  t.addEventListener('focusin', (e) => {
    const c = e.target;
    if (!at.has(c)) return;
    const r = c.getBoundingClientRect();
    showTip(c, r.left + r.width / 2 - 14, r.bottom - 16);
  });
  t.addEventListener('focusout', hideTip);
  t.addEventListener('keydown', (e) => {
    const p = at.get(e.target);
    if (!p) return;
    const [i, j] = p;
    const next = { ArrowDown: [i + 1, j], ArrowUp: [i - 1, j], ArrowRight: [i, j + 1], ArrowLeft: [i, j - 1], Home: [i, 0], End: [i, rows[i].length - 1] }[e.key];
    if (!next || !rows[next[0]]?.[next[1]]) return;
    e.preventDefault();
    go(rows[next[0]][next[1]]);
  });
}
addEventListener('load', sync);
