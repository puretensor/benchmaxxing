// The board in place. The server is the only renderer: a change of load, sort, filter or search fetches the same URL
// a reload would load and morphs the regions marked data-morph, keeping focus, scroll and typing. History works and
// the address bar always holds a shareable URL. Rows slide to their new rank.
import { initChart } from './chart.js';
import { initRuler } from './ruler.js';
import { morphRegions } from './morph.js';

const board = document.getElementById('board');
if (board) {
  const live = document.getElementById('board-live');
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const narrow = matchMedia('(max-width: 719px)');
  const chart = initChart(board);

  // ------------------------------------------------------------------ picks for compare (kept across swaps)
  // run id -> { name, setup }. A setup's best run differs from load to load, so on the best-run board a pick follows its
  // setup to whichever run the row now shows (see paintPicks); with "All runs" every row is its own pick.
  const picked = new Map();
  try {
    for (const [k, v] of JSON.parse(sessionStorage.getItem('bmx-picks') || '[]')) if (v && typeof v.name === 'string') picked.set(k, v);
  } catch { /* none */ }
  const tray = document.getElementById('tray');
  function followSetups() {
    if (board.dataset.best !== '1') return;
    const rows = [...board.querySelectorAll('tbody tr[data-run]')];
    const shown = new Map(rows.map((tr) => [tr.dataset.setup, tr.dataset.run]));
    for (const [id, p] of [...picked]) {
      const now = p.setup && shown.get(p.setup);
      if (!now || now === id) continue;
      picked.delete(id);
      if (!picked.has(now)) picked.set(now, p);   // two picks of one setup become one
    }
  }
  function paintPicks() {
    followSetups();
    board.querySelectorAll('[data-pick]').forEach((box) => { box.checked = picked.has(box.dataset.pick); box.closest('tr')?.classList.toggle('is-picked', box.checked); });
    const ids = [...picked.keys()];
    tray.hidden = ids.length === 0;
    document.getElementById('tray-n').textContent = ids.length;
    const names = document.getElementById('tray-names');
    names.replaceChildren();
    if (ids.length) {
      names.append(': ');
      ids.forEach((id, i) => {
        const b = Object.assign(document.createElement('button'), { type: 'button', className: 'tp', textContent: picked.get(id).name });
        b.dataset.unpick = id;
        b.title = 'Remove from the comparison';
        names.append(b, i < ids.length - 1 ? ', ' : '');
      });
    }
    document.getElementById('tray-go').href = '/compare?runs=' + ids.join(',');
    document.getElementById('tray-go').hidden = ids.length < 2;
    board.classList.toggle('picks-full', ids.length >= 4);
    try { sessionStorage.setItem('bmx-picks', JSON.stringify([...picked])); } catch { /* ignore */ }
  }
  board.addEventListener('change', (e) => {
    const box = e.target.closest('[data-pick]');
    if (!box) return;
    if (box.checked && picked.size >= 4) { box.checked = false; announce('Up to four runs can be compared.'); return; }
    const tr = box.closest('tr');
    if (box.checked) picked.set(box.dataset.pick, { name: tr.dataset.name, setup: tr.dataset.setup || '' }); else picked.delete(box.dataset.pick);
    paintPicks();
  });
  tray.addEventListener('click', (e) => {
    const b = e.target.closest('[data-unpick]');
    if (b) { picked.delete(b.dataset.unpick); paintPicks(); }
  });
  document.getElementById('tray-clear').addEventListener('click', () => { picked.clear(); paintPicks(); });

  function announce(msg) { if (live) { live.textContent = ''; setTimeout(() => { live.textContent = msg; }, 30); } }

  // ------------------------------------------------------------------ navigation
  let seq = 0, abort = null, typing = false;
  const cache = new Map();

  function rowTops() {
    const body = board.querySelector('tbody');
    const base = body ? body.getBoundingClientRect().top : 0;
    return new Map([...board.querySelectorAll('tbody tr[data-run]')].map((tr) => [tr.dataset.run, tr.getBoundingClientRect().top - base]));
  }
  function flip(first) {
    if (reduce.matches || !first.size) return;
    const body = board.querySelector('tbody');
    if (!body) return;
    const base = body.getBoundingClientRect().top;
    board.querySelectorAll('tbody tr[data-run]').forEach((tr) => {
      const was = first.get(tr.dataset.run);
      if (was === undefined) { tr.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 220, easing: 'ease-out' }); return; }
      const dy = was - (tr.getBoundingClientRect().top - base);
      if (Math.abs(dy) > 1) tr.animate([{ transform: `translateY(${dy}px)` }, { transform: 'none' }], { duration: 260, easing: 'cubic-bezier(.2,.8,.2,1)' });
    });
  }

  function syncReplay(doc) {
    const now = document.getElementById('replay'), next = doc.getElementById('replay');
    if (!now || !next) return;
    const run = next.dataset.run, scene = next.dataset.scene, scenes = next.dataset.scenes;
    if (now.dataset.run === run && now.dataset.scene === scene) return;
    now.dataset.run = run; now.dataset.scene = scene; now.dataset.scenes = scenes; now.dataset.trace = next.dataset.trace || '';
    now.replay?.setRun?.(run, scene, scenes ? scenes.split(',') : undefined);
  }

  function apply(doc, history = false) {
    const first = rowTops();
    const was = document.activeElement;
    morphRegions(doc, { history });
    document.title = doc.title;
    syncReplay(doc);
    initRuler(board);
    if (was && was !== document.body && was.isConnected && document.activeElement !== was) was.focus({ preventScroll: true });   // a morph must never cost the visitor their place
    paintPicks();
    flip(first);
    board.dispatchEvent(new CustomEvent('bmx:swap'));
    const stop = board.querySelector('.ruler a.stop[aria-current]');
    const count = board.querySelector('.f-count')?.textContent;
    announce(`${stop ? stop.getAttribute('aria-label').replace(/ \(\d+ setups?\)$/, '') : 'Board'} shown. ${count || ''}`);
  }

  async function load(url, signal) {
    if (cache.has(url)) return cache.get(url);
    const res = await fetch(url, { signal, headers: { Accept: 'text/html' } });
    if (!res.ok) throw new Error(String(res.status));
    const doc = new DOMParser().parseFromString(await res.text(), 'text/html');
    if (!doc.getElementById('board')) throw new Error('not a board');
    cache.set(url, doc);
    setTimeout(() => cache.delete(url), 15000);
    return doc;
  }

  async function go(href, mode = 'push') {
    const u = new URL(href, location.href);
    const n = ++seq;   // every navigation, cached or not, outranks whatever is still on its way
    abort?.abort();
    abort = new AbortController();
    board.setAttribute('aria-busy', 'true');
    try {
      const doc = await load(u.pathname + u.search, abort.signal);
      if (n !== seq) return;
      if (mode === 'push') history.pushState(null, '', u.pathname + u.search);
      else if (mode === 'replace') history.replaceState(null, '', u.pathname + u.search);
      apply(doc, mode === 'none');
    } catch (err) {
      if (err.name === 'AbortError' || n !== seq) return;
      location.href = u.href;   // a plain page load always works
    } finally {
      if (n === seq) board.removeAttribute('aria-busy');
    }
  }
  window.addEventListener('popstate', () => { typing = false; go(location.href, 'none'); });

  board.addEventListener('click', (e) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = e.target.closest('a[href]');
    if (a && board.contains(a)) {
      if (a.getAttribute('href').startsWith('#')) return;
      const u = new URL(a.href, location.href);
      if (u.origin !== location.origin || u.pathname !== location.pathname) return;   // run pages, compare: plain navigation
      e.preventDefault();
      typing = false;
      if (a.hasAttribute('data-more')) { const y = scrollY; go(u, 'push').then(() => scrollTo(0, y)); } else go(u, 'push');
      return;
    }
    // the whole row opens the run
    const tr = e.target.closest('tbody tr[data-url]');
    if (tr && !e.target.closest('a, button, input, label, select') && !String(getSelection())) location.href = tr.dataset.url;
  });

  board.addEventListener('change', (e) => {
    if (e.target.matches('[data-speed-metric]')) {
      typing = false;
      go(e.target.value, 'push');
    }
  });

  // ------------------------------------------------------------------ filters: a GET form made live
  const form = board.querySelector('[data-filters]');
  function formUrl() {
    const p = new URLSearchParams();
    for (const [k, v] of new FormData(form)) {
      if (v === '' || (k === 'sort' && v === 'agg_tps') || (k === 'scene' && v === 'c64')) continue;
      p.append(k, v);
    }
    const q = p.toString();
    return board.dataset.path + (q ? '?' + q : '');
  }
  let debounce;
  form.addEventListener('submit', (e) => { e.preventDefault(); clearTimeout(debounce); typing = false; go(formUrl(), 'push'); });
  form.addEventListener('change', (e) => { if (e.target.name === 'q') return; typing = false; go(formUrl(), 'push'); });
  form.addEventListener('input', (e) => {
    if (e.target.name !== 'q') return;
    clearTimeout(debounce);
    debounce = setTimeout(() => { go(formUrl(), typing ? 'replace' : 'push'); typing = true; }, 260);
  });

  // The filter panel is open on a wide screen; on a phone it starts closed unless something is set.
  const det = board.querySelector('.fdet');
  if (det && narrow.matches && !board.querySelector('.fn')) det.open = false;
  narrow.addEventListener?.('change', () => { if (det) det.open = !narrow.matches; });

  paintPicks();
}
