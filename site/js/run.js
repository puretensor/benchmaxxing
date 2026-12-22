// The run page. Three jobs, none of them needed to read the page:
//  1. mount the replay (and, with ?capture=1, expose window.REPLAY for filming);
//  2. switch load in place: the server stays the only renderer, we fetch the URL a reload would load and morph the marked regions;
//  3. make the checks matrix answer: select a cell, read what was measured.
import { initRuler } from './ruler.js';
import { morphRegions } from './morph.js';

const replayEl = document.getElementById('replay');
const capture = new URLSearchParams(location.search).get('capture') === '1';

// ---------------------------------------------------------------------- replay
let loadScene = () => {};
async function mountReplay() {
  if (!replayEl?.dataset.module) return;
  try {
    const mod = await import(replayEl.dataset.module);
    const list = (replayEl.dataset.scenes || '').split(',').filter(Boolean);
    mod.mountReplay(replayEl, {
      run: replayEl.dataset.run, scene: replayEl.dataset.scene, scenes: list,
      onScene: (id) => loadScene(id),   // the replay's own load buttons move the whole page
    });
  } catch (err) {
    console.warn('replay unavailable', err);
  }
}
mountReplay();

if (!capture) start();

function start() {
  const root = document.querySelector('.rn');
  if (!root) return;
  const live = document.getElementById('run-live');
  const say = (msg) => { if (live) { live.textContent = ''; setTimeout(() => { live.textContent = msg; }, 30); } };

  // -------------------------------------------------------------------- in place navigation
  let seq = 0, abort = null;
  const cache = new Map();
  const sceneOf = (url) => new URL(url, location.href).searchParams.get('scene') || 'c64';

  async function fetchDoc(url, signal) {
    if (cache.has(url)) return cache.get(url);
    const res = await fetch(url, { signal, headers: { Accept: 'text/html' } });
    if (!res.ok) throw new Error(String(res.status));
    const doc = new DOMParser().parseFromString(await res.text(), 'text/html');
    if (!doc.getElementById('run-top')) throw new Error('not a run page');
    cache.set(url, doc);
    setTimeout(() => cache.delete(url), 15000);
    return doc;
  }

  function syncReplay(doc) {
    const now = document.getElementById('replay'), next = doc.getElementById('replay');
    if (!now || !next) return;
    const { run, scene, scenes } = next.dataset;
    if (now.dataset.run === run && now.dataset.scene === scene) return;   // the replay's own buttons already moved it
    now.dataset.scenes = scenes;
    now.replay?.setRun?.(run, scene, scenes ? scenes.split(',') : undefined);
  }

  function apply(doc, history = false) {
    morphRegions(doc, { history });
    document.title = doc.title;
    const mx = document.getElementById('mx'), nmx = doc.getElementById('mx');
    if (mx && nmx) mx.dataset.cur = nmx.dataset.cur;
    syncReplay(doc);
    initRuler(root);
    const cur = root.querySelector('.ruler a.stop[aria-current]');
    say(cur ? `${cur.getAttribute('aria-label')} shown.` : 'Load changed.');
  }

  async function go(href, mode = 'push') {
    const u = new URL(href, location.href);
    const n = ++seq;   // every navigation, cached or not, outranks whatever is still on its way
    abort?.abort();
    abort = new AbortController();
    root.setAttribute('aria-busy', 'true');
    try {
      const doc = await fetchDoc(u.pathname + u.search, abort.signal);
      if (n !== seq) return;
      if (mode === 'push') history.pushState(null, '', u.pathname + u.search + u.hash);
      apply(doc, mode === 'none');
    } catch (err) {
      if (err.name === 'AbortError' || n !== seq) return;
      location.href = u.href;   // a plain page load always works
    } finally {
      if (n === seq) root.removeAttribute('aria-busy');
    }
  }
  loadScene = (id) => { if (id !== sceneOf(location.href)) go(location.pathname + '?scene=' + id, 'push'); };
  window.addEventListener('popstate', () => go(location.href, 'none'));

  document.addEventListener('click', (e) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = e.target.closest('a[href]');
    if (a && root.contains(a)) {
      const u = new URL(a.href, location.href);
      if (u.origin !== location.origin || u.pathname !== location.pathname || a.hasAttribute('download') || !u.searchParams.has('scene')) return;
      e.preventDefault();
      if (sceneOf(u) !== sceneOf(location.href)) go(u.pathname + u.search, 'push');
      return;
    }
    const tr = e.target.closest('.rn-tbl tbody tr[data-url]');
    if (tr && !e.target.closest('a, button') && !String(getSelection())) loadScene(sceneOf(tr.dataset.url));
  });

  initRuler(root);

  // -------------------------------------------------------------------- checks matrix
  const mx = document.getElementById('mx');
  const detail = document.getElementById('mx-detail');
  if (mx && detail) {
    mx.querySelectorAll('span.g').forEach((sp) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = sp.className;
      b.id = sp.id;
      Object.assign(b.dataset, sp.dataset);
      b.setAttribute('aria-pressed', 'false');
      b.append(...sp.childNodes);
      sp.replaceWith(b);
    });
    const cells = [...mx.querySelectorAll('button.g')];
    const el = (tag, text, cls) => Object.assign(document.createElement(tag), { textContent: text, className: cls || '' });
    function select(b) {
      cells.forEach((c) => c.setAttribute('aria-pressed', String(c === b)));
      detail.replaceChildren();
      if (!b) { detail.append(el('span', 'Select a cell to see what was measured.', 'mx-hint')); return; }
      const ok = b.dataset.ok === '1';
      const rule = b.closest('tr').querySelector('th')?.dataset.t;
      detail.append(el('b', `${b.dataset.row} with ${b.dataset.load}: ${ok ? 'passed' : 'failed'}.`), ' ', b.dataset.d || 'No detail was recorded.');
      if (rule) detail.append(el('span', `What it checks: ${rule}`, 'mx-rule'));
    }
    mx.addEventListener('click', (e) => { const b = e.target.closest('button.g'); if (b) select(b.getAttribute('aria-pressed') === 'true' ? null : b); });
    document.addEventListener('click', (e) => {
      const a = e.target.closest('a[data-cell]');
      if (a) select(document.getElementById(a.dataset.cell));   // the browser still scrolls to the cell
    });
    const fromHash = location.hash.startsWith('#chk-') ? document.getElementById(location.hash.slice(1)) : null;
    select(fromHash?.matches('button.g') ? fromHash : cells.find((c) => c.dataset.ok === '0') || null);
  }
}
