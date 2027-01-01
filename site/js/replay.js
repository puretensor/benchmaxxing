/* Replay: every agent of one scene, on the clock it was recorded on.

   <div data-replay id="replay" data-run="ID" data-scene="c64" data-scenes="c1,c8,c16"></div>

   mountReplay(el, {run, scene, scenes, onScene}) returns
   {render(t), duration(), scenes, select(scene), ready, setRun(run, scene, scenes)} and sets el.replay.
   Everything on screen is a pure function of the clock t, so render(t) is deterministic.
   With ?capture=1 the controls go away, the root fills the viewport and window.REPLAY is set. */

const NF = new Intl.NumberFormat('en-GB', { maximumFractionDigits: 0 });
const nf = (n) => NF.format(Math.round(n) || 0);
const sec = (n) => (Math.round(n * 10) / 10 || 0).toFixed(1);
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const num = (v, d = 0) => (typeof v === 'number' && Number.isFinite(v) ? v : d);

const SPEEDS = [0.25, 0.5, 1, 2, 4];
const LIGHT = { bg: '#f4f4f1', ink: '#15171a', secondary: '#464b52', muted: '#5f656c', hair: '#dcddd8', rule: '#15171a', grey: '#7f858c', accent: '#d6411c', accentText: '#b0300d' };
const DARK = { bg: '#202327', ink: '#ecebe6', secondary: '#c3c6c8', muted: '#a3a9ae', hair: '#373b40', rule: '#ecebe6', grey: '#7d848b', accent: '#f2693c', accentText: '#ff8a62' };
const FONT = '"Hanken Grotesk", system-ui, -apple-system, "Segoe UI", sans-serif';
const MONO = '"IBM Plex Mono", ui-monospace, Menlo, Consolas, monospace';

/* ---- scenes ---------------------------------------------------------------------------------- */
const AGENTS = { ctx32k: 16, ctx128k: 1 };
const agentsOf = (id) => AGENTS[id] ?? (/^c(\d+)$/.test(id) ? Number(id.slice(1)) : 8);
const sceneShort = (id) => (id === 'ctx32k' ? '16\u00a0\u00d7\u00a032K' : id === 'ctx128k' ? '1\u00a0\u00d7\u00a0125K' : id === 'c1024' ? '1K' : id.replace(/^c/, ''));
function sceneName(id) {
  if (id === 'ctx32k') return '16 agents, 32K tokens each';
  if (id === 'ctx128k') return '1 agent, 125K tokens';
  const n = agentsOf(id);
  return n === 1 ? '1 agent' : n + ' agents at once';
}
/* Lane labels are short; the full name stays in the reader and the select. */
const LANG_ABBR = { python: 'Py', rust: 'Rs', go: 'Go', golang: 'Go', typescript: 'TS', javascript: 'JS', ruby: 'Rb', kotlin: 'Kt', swift: 'Sw', java: 'Java', 'c++': 'C++', 'c#': 'C#', c: 'C' };
function abbrev(lang, named) {
  if (!named) return '';
  const k = lang.toLowerCase();
  if (LANG_ABBR[k]) return LANG_ABBR[k];
  return lang.length <= 4 ? lang : lang.slice(0, 3) + '\u2026';
}
const cleanScenes = (list) => [...new Set((list || []).map(String).filter((s) => /^[A-Za-z0-9_-]{1,16}$/.test(s)))];

/* ---- text safety ------------------------------------------------------------------------------
   Control characters, bidirectional overrides and lone surrogates never reach the page or the canvas. */
// eslint-disable-next-line no-control-regex
const UNSAFE = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F-\u009F\u061C\u200B\u200E\u200F\u202A-\u202E\u2060-\u2064\u2066-\u2069\uFEFF\uFFF9-\uFFFB]/g;
const LONE = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g;
function clean(v) {
  return String(v ?? '').replace(UNSAFE, '').replace(/\r\n?/g, '\n').replace(LONE, '\uFFFD');
}

/* ---- the trace as a model -------------------------------------------------------------------- */
function bsearch(a, x) { // number of entries with a[i] <= x
  let lo = 0, hi = a.length;
  while (lo < hi) { const m = (lo + hi) >> 1; if (a[m] <= x) lo = m + 1; else hi = m; }
  return lo;
}

function rows(list, width) {
  return (Array.isArray(list) ? list : []).filter((r) => Array.isArray(r) && r.length >= width && Number.isFinite(r[0])).sort((a, b) => a[0] - b[0]);
}

function buildModel(raw) {
  const src = Array.isArray(raw?.streams) ? raw.streams : [];
  const streams = src.map((s, i) => {
    const ev = Array.isArray(s?.ev) ? s.ev : [];
    const t = new Float64Array(ev.length), k = new Float64Array(ev.length), off = new Int32Array(ev.length);
    const parts = [];
    let len = 0, prev = 0;
    ev.forEach((e, j) => {
      const text = clean(Array.isArray(e) ? e[1] : '');
      t[j] = prev = Math.max(prev, num(Array.isArray(e) ? e[0] : 0));
      k[j] = num(Array.isArray(e) ? e[2] : 0);
      parts.push(text);
      len += text.length;
      off[j] = len;
    });
    const label = clean(s?.label).replace(/\s+/g, ' ').trim().slice(0, 240);
    const dot = label.indexOf(' \u00b7 ');
    const lastT = ev.length ? t[ev.length - 1] : 0;
    const start = Math.max(0, num(s?.start));
    const end = Math.max(start, num(s?.end, lastT));
    const ttft = clamp(num(s?.ttft, end - start), 0, end - start);
    const last = ev.length ? k[ev.length - 1] : 0;
    const lang = (dot > 0 ? label.slice(0, dot) : label).slice(0, 40) || 'Agent ' + (i + 1);
    return {
      i, label, lang,
      task: dot > 0 ? label.slice(dot + 3) : '', named: dot > 0, abbr: abbrev(lang, dot > 0),
      prompt: Math.max(0, num(s?.prompt)), start, first: start + ttft, ttft, end,
      tokens: Math.max(0, num(s?.tokens, last)), t, k, off, text: parts.join(''), last,
    };
  });
  /* Running total of all output: stream counts as logged, snapped to the server's final count when the stream ends. */
  const steps = [];
  for (const s of streams) {
    let prev = 0;
    for (let j = 0; j < s.t.length; j++) { if (s.t[j] >= s.end) break; steps.push([s.t[j], s.k[j] - prev]); prev = s.k[j]; }
    steps.push([s.end, s.tokens - prev]);
  }
  steps.sort((a, b) => a[0] - b[0]);
  const gt = new Float64Array(steps.length), gv = new Float64Array(steps.length);
  let acc = 0;
  steps.forEach((p, i) => { gt[i] = p[0]; gv[i] = acc += p[1]; });
  const dur = streams.reduce((m, s) => Math.max(m, s.end), 0);
  const tel = rows(raw?.tel, 3), gpu = rows(raw?.gpu, 2).filter((r) => Array.isArray(r[1]));
  return {
    streams, n: streams.length, dur, gt, gv, tel, gpu,
    telT: Float64Array.from(tel, (r) => r[0]), gpuT: Float64Array.from(gpu, (r) => r[0]),
    ngpu: gpu.length ? gpu[0][1].length : 0,
    cap: Math.max(1, ...streams.map((s) => s.tokens)),
    longPrompt: streams.some((s) => s.prompt >= 4000),
    queued: streams.some((s) => s.start > 0.05),
    total: streams.reduce((a, s) => a + s.tokens, 0),
  };
}

const written = (M, x) => { const i = bsearch(M.gt, x); return i ? M.gv[i - 1] : 0; };
/* Total output over the trailing second: the figure on the status line, and the curve under the scrubber. */
const rateAt = (M, x) => { if (x >= M.dur) return 0; const w = Math.min(1, x); return w > 0 ? (written(M, x) - written(M, x - w)) / w : 0; };
/* A plain area for the scrubber: one sample per ~2 px, each keeping the highest rate seen inside its cell so no spike is lost.
   The peak is exact: the rate can only reach a maximum at the instant a token arrives. */
function rateCurve(M, n) {
  const v = new Float64Array(n);
  let peak = 0, at = 0;
  for (let i = 0; i < n; i++) {
    const a = (M.dur * i) / (n - 1), z = (M.dur * (i + 1)) / (n - 1);
    let m = rateAt(M, a);
    if (m > v[i]) v[i] = m;
    for (let j = bsearch(M.gt, a - 1e-12); j < M.gt.length && M.gt[j] < z && i < n - 1; j++) { const r = rateAt(M, M.gt[j]); if (r > v[i]) v[i] = r; }
    if (v[i] > peak) { peak = v[i]; at = a; }
  }
  return { v, peak, at };
}
function niceStep(dur) {
  for (const s of [1, 2, 5, 10, 15, 20, 30, 60, 120, 300, 600, 1800, 3600]) if (dur / s <= 6) return s;
  return 3600;
}
function interp(times, vals, x) { // linear between samples, flat outside them
  const n = times.length;
  if (!n) return 0;
  if (x <= times[0]) return vals(0);
  if (x >= times[n - 1]) return vals(n - 1);
  const i = bsearch(times, x), a = i - 1, w = (x - times[a]) / (times[i] - times[a] || 1);
  return vals(a) + (vals(i) - vals(a)) * w;
}
const ST_WAIT = 0, ST_READ = 1, ST_WRITE = 2, ST_DONE = 3;
const stateAt = (s, x) => (x < s.start ? ST_WAIT : x < s.first ? ST_READ : x < s.end ? ST_WRITE : ST_DONE);
const stateWords = (M) => ['not sent', M.longPrompt ? 'reading' : 'waiting', 'writing', 'finished'];

/* ---- DOM template (static text only; everything dynamic goes in through textContent) ---------- */
const TEMPLATE = `
<div class="rp-cap" aria-hidden="true"><p class="rp-cap-name"></p><p class="rp-cap-load"></p></div>
<div class="rp-top">
  <div class="rp-picker" role="group" aria-label="Agents at once"></div>
  <div class="rp-controls">
    <button type="button" class="rp-play">Play</button>
    <div class="rp-wave">
      <canvas aria-hidden="true"></canvas>
      <input class="rp-range" type="range" min="0" max="1" step="any" value="0" aria-label="Position in the replay" disabled>
    </div>
    <p class="rp-clock"><span class="rp-now">0.0</span> / <span class="rp-dur">0.0</span> s</p>
    <div class="rp-speed" role="group" aria-label="Playback speed"></div>
  </div>
</div>
<dl class="rp-status">
  <div data-k="rate"><dt>Output now</dt><dd><b>\u2013</b> <i>tok/s</i></dd></div>
  <div data-k="read"><dt>Reading</dt><dd><b>\u2013</b></dd></div>
  <div data-k="write"><dt>Writing</dt><dd><b>\u2013</b></dd></div>
  <div data-k="done"><dt>Finished</dt><dd><b>\u2013</b> <i></i></dd></div>
  <div data-k="wait" hidden><dt>Not sent yet</dt><dd><b>\u2013</b></dd></div>
  <div data-k="tokens"><dt>Tokens written</dt><dd><b>\u2013</b></dd></div>
  <div data-k="power" hidden><dt>GPU power</dt><dd><b>\u2013</b> <i>W</i></dd></div>
  <div data-k="input" hidden><dt>Input being read</dt><dd><b>\u2013</b> <i>tok/s</i></dd></div>
</dl>
<div class="rp-stage">
  <div class="rp-lanes">
    <canvas role="img" aria-label="All agents, one lane each. The agent chosen in the reader is marked."></canvas>
    <div class="rp-note" role="status"></div>
  </div>
  <section class="rp-reader" aria-label="Agent output">
    <div class="rp-rhead">
      <label class="rp-pick"><span>Agent</span><select aria-label="Agent to read"></select></label>
      <button type="button" class="rp-prev">Previous</button>
      <button type="button" class="rp-next">Next</button>
    </div>
    <h3 class="rp-who"></h3>
    <p class="rp-task"></p>
    <p class="rp-state"></p>
    <div class="rp-body">
      <pre class="rp-text" tabindex="0" aria-label="Output of the chosen agent"></pre>
      <p class="rp-empty"></p>
      <button type="button" class="rp-follow" hidden>Follow</button>
    </div>
  </section>
</div>
<div class="rp-summary" hidden><p class="rp-sum" role="status"></p><button type="button" class="rp-again">Play again</button></div>`;

/* ---- lane geometry --------------------------------------------------------------------------- */
function planLanes(N, W, fitH, capture, langNeed = 0, monoWidth = null) {
  if (N > 64) {
    /* High-concurrency scenes (128..1024) render as a compact multi-column telemetry grid so canvas height
       stays around 512-640 px instead of growing to thousands of pixels. Every cell stays clickable. */
    const cols = N <= 128 ? 4 : N <= 256 ? 8 : N <= 512 ? 16 : 32;
    const rowsPer = Math.ceil(N / cols);
    const gap = N <= 128 ? 6 : N <= 256 ? 4 : 2;
    const colW = Math.max(6, Math.floor((W - gap * (cols - 1)) / cols));
    const rowH = capture && fitH ? clamp(Math.floor(fitH / rowsPer), 10, 24) : (N <= 128 ? 20 : N <= 256 ? 18 : 16);
    const H = rowsPer * rowH;
    return { N, cols, rowsPer, gap, colW, rowH, fs: 11, fm: 11, numW: 0, cntW: 0, g: 2, langW: 0, barW: colW, tailW: 0, W, H, bh: Math.max(6, rowH - 4), cw: 6, dense: true };
  }
  const cols = N >= 32 ? 2 : 1;
  const rowsPer = Math.ceil(N / cols);
  const gap = W < 560 ? 16 : 32;
  const colW = Math.floor((W - gap * (cols - 1)) / cols);
  let rowH;
  if (capture && fitH) rowH = clamp(Math.floor(fitH / rowsPer), 20, 64);
  else rowH = N <= 8 ? 36 : N <= 16 ? 30 : N <= 32 ? 28 : 26;
  if (!capture && W < 560 && N > 16) rowH = 25;
  const big = capture ? 1.35 : 1;
  const fs = capture ? clamp(Math.round(rowH * 0.56), 14, 24) : 13;
  const fm = capture ? fs : rowH >= 28 ? 13 : 12;
  const numW = Math.round(22 * big), cntW = Math.round(44 * big), g = capture ? 12 : 8;
  const cw = monoWidth ? monoWidth(fm) : fm * 0.6;
  let langW = capture ? (colW >= 300 ? 150 : 0) : colW >= 240 ? Math.ceil(langNeed) : 0;
  let avail = colW - 8 - numW - cntW - g * 2 - (langW ? langW + g : 0);
  let barW, tailW = 0;
  if (capture) {
    if (avail - 56 - g >= 200) { barW = clamp(Math.round(avail * 0.4), 56, 200); tailW = avail - barW - g; }
    else barW = Math.min(avail, 260);
  } else {
    /* The tail gets at least 26 characters when there is room for it; the bar takes what is left, never under 48 px. */
    const barPref = clamp(Math.round(avail * 0.4), 48, 150);
    for (let ch = 26; ch >= 14; ch -= 2) {
      const need = Math.ceil(ch * cw) + 2;
      if (avail - g - need >= 48) { tailW = Math.max(need, avail - g - barPref); barW = avail - g - tailW; break; }
    }
    if (!tailW) barW = Math.max(0, Math.min(avail, 260));
  }
  const H = rowsPer * rowH;
  return { N, cols, rowsPer, gap, colW, rowH, fs, fm, numW, cntW, g, langW, barW, tailW, W, H, bh: Math.min(capture ? 14 : 8, rowH - 12), cw, dense: false };
}

/* ---- the component --------------------------------------------------------------------------- */
export function mountReplay(el, opts = {}) {
  if (el.replay && typeof el.replay.destroy === 'function') el.replay.destroy();
  const q = new URLSearchParams(location.search);
  const capture = opts.capture ?? q.get('capture') === '1';
  const fallbackLabel = (el.textContent || '').trim();

  let run = String(opts.run ?? el.dataset.run ?? '');
  let sceneList = cleanScenes(opts.scenes ?? (el.dataset.scenes ? el.dataset.scenes.split(',') : []));
  let scene = String(opts.scene ?? el.dataset.scene ?? '');
  if (!sceneList.length) sceneList = scene ? [scene] : ['c64'];
  if (!sceneList.includes(scene)) scene = sceneList.includes('c64') ? 'c64' : sceneList[sceneList.length - 1];
  const hintAgents = Number(el.dataset.agents) || 0, hintScene = scene;

  el.replaceChildren();
  el.classList.add('rp');
  el.classList.toggle('capture', capture);
  el.insertAdjacentHTML('beforeend', TEMPLATE);
  el.dataset.state = 'loading';
  const $ = (s) => el.querySelector(s);
  const dom = {
    picker: $('.rp-picker'), play: $('.rp-play'), wave: $('.rp-wave'), waveCv: $('.rp-wave canvas'), range: $('.rp-range'),
    now: $('.rp-now'), dur: $('.rp-dur'), speed: $('.rp-speed'), lanes: $('.rp-lanes'), cv: $('.rp-lanes canvas'),
    note: $('.rp-note'), select: $('.rp-pick select'), prev: $('.rp-prev'), next: $('.rp-next'), who: $('.rp-who'),
    task: $('.rp-task'), state: $('.rp-state'), pre: $('.rp-text'), empty: $('.rp-empty'), follow: $('.rp-follow'),
    summary: $('.rp-sum'), sumBox: $('.rp-summary'), again: $('.rp-again'), capName: $('.rp-cap-name'), capLoad: $('.rp-cap-load'), reader: $('.rp-reader'), stage: $('.rp-stage'),
  };
  const fig = {};
  el.querySelectorAll('.rp-status > div').forEach((d) => { fig[d.dataset.k] = { box: d, b: d.querySelector('b'), i: d.querySelector('i'), label: d.querySelector('dt') }; });
  const textNode = document.createTextNode('');
  dom.pre.append(textNode);
  const ctx = dom.cv.getContext('2d'), wctx = dom.waveCv.getContext('2d');

  /* state */
  let M = null;               // current model
  let t = 0, dur = 0;         // the clock
  let playing = false, speed = 1, sel = 0, hover = -1;
  let visible = true, wantPlay = false;
  /* autoplay: once per trace, when most of the lanes are on screen, unless the visitor paused or touched the clock */
  let autoArmed = true, userPaused = false, preview = false;
  let near = capture, pendingScene = null, pendingResume = false, deferredResolve = null;
  const seen = new Map();
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let printing = false, dead = false;
  let L = null, waveBins = null, waveKey = '', lastWaveX = -1;
  let pal = LIGHT, hatch = null;
  let abort = null, seq = 0, readyP = Promise.resolve(true);
  let rdSel = -1, rdOff = 0, follow = true;
  let raf = 0, lastWall = 0;
  const cache = new Map();
  const opt = { optStates: [] };
  const shown = new Map();
  let runLabel = String(el.dataset.label || '');

  /* ---- colours -------------------------------------------------------------------------------- */
  function readPalette() {
    const theme = document.documentElement.dataset.theme;
    const dark = !printing && (theme === 'dark' || (theme !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches));
    const base = dark ? DARK : LIGHT;
    if (printing) { pal = { ...base, font: FONT, mono: MONO }; } else {
      const cs = getComputedStyle(el), v = (n, d) => cs.getPropertyValue(n).trim() || d;
      pal = {
        bg: v('--bg', base.bg), ink: v('--ink', base.ink), secondary: v('--secondary', base.secondary), muted: v('--muted', base.muted),
        hair: v('--hair', base.hair), rule: v('--rule', base.rule), grey: v('--chart-grey', base.grey), accent: v('--accent', base.accent),
        accentText: v('--accent-text', base.accentText), font: v('--font', FONT), mono: v('--mono', MONO),
      };
    }
    hatch = null; layerDirty = true;
    redraw();
  }

  function makeHatch() {
    const dpr = L ? L.dpr : 1, size = Math.max(1, Math.round(6 * dpr));
    const c = document.createElement('canvas');
    c.width = c.height = size;
    const g = c.getContext('2d');
    g.strokeStyle = pal.grey;
    g.lineWidth = Math.max(1, dpr * 1.25);
    g.beginPath();
    for (const o of [-size, 0, size]) { g.moveTo(o, size); g.lineTo(o + size, 0); }
    g.stroke();
    const p = ctx.createPattern(c, 'repeat');
    try { p.setTransform(new DOMMatrix().scale(1 / dpr)); } catch { /* old engines draw it at device scale */ }
    return p;
  }

  /* ---- layout --------------------------------------------------------------------------------- */
  function expectedAgents() { return M ? M.n : hintAgents && scene === hintScene ? hintAgents : agentsOf(scene); }

  /* resizing a canvas clears it, so only do it when the size really changed */
  function sizeCanvas(cv, w, h, dpr) {
    const pw = Math.round(w * dpr), ph = Math.round(h * dpr);
    if (cv.width !== pw || cv.height !== ph) { cv.width = pw; cv.height = ph; }
    cv.style.width = w + 'px'; cv.style.height = h + 'px';
  }

  /* the widest abbreviated language label, and the width of one monospace character, at the lane font sizes */
  function measureLang() {
    if (!M) return 26;
    let w = 0;
    ctx.font = `650 13px ${pal.font}`;
    for (const s of M.streams) if (s.abbr) w = Math.max(w, ctx.measureText(s.abbr).width);
    return w ? w + 3 : 0;
  }
  const monoWidth = (fm) => { ctx.font = `400 ${fm}px ${pal.mono}`; return ctx.measureText('M').width; };

  function layout() {
    const W = Math.floor(dom.lanes.clientWidth);
    if (W < 40) return;
    const N = expectedAgents();
    const dpr = clamp(window.devicePixelRatio || 1, 1, 3);
    const solo = N <= 1;
    el.classList.toggle('solo', solo);
    if (solo) {
      L = { N, W, H: 0, dpr, solo: true };
    } else {
      const fitH = capture ? dom.lanes.clientHeight : 0;
      L = { ...planLanes(N, W, fitH, capture, measureLang(), monoWidth), dpr, solo: false };
      if (!capture) dom.lanes.style.height = L.H + 'px';
      sizeCanvas(dom.cv, W, L.H, dpr);
      el.style.setProperty('--rp-lanes-h', L.H + 'px');
      if (M) for (const s of M.streams) s.fit = null;
    }
    /* waveform */
    const ww = Math.floor(dom.wave.clientWidth), wh = Math.floor(dom.wave.clientHeight);
    if (ww > 10 && wh > 4) {
      sizeCanvas(dom.waveCv, ww, wh, dpr);
      L.ww = ww; L.wh = wh;
      waveBins = null; lastWaveX = -1;
    }
    hatch = null; layerDirty = true;
    if (M) { lastWaveX = -2; draw(); }
  }

  /* ---- drawing -------------------------------------------------------------------------------- */
  const px = (v) => Math.round(v * L.dpr) / L.dpr; // snap to a device pixel

  function fitText(c, text, w, font) {
    c.font = font;
    if (c.measureText(text).width <= w) return text;
    let lo = 0, hi = text.length;
    while (lo < hi) { const m = (lo + hi + 1) >> 1; if (c.measureText(text.slice(0, m) + '\u2026').width <= w) lo = m; else hi = m - 1; }
    return text.slice(0, lo) + '\u2026';
  }

  function tailOf(s, off, chars) {
    if (off <= 0) return '';
    let a = s.text.slice(Math.max(0, off - chars * 3), off).replace(/\s+/g, ' ');
    if (a.length > chars) a = a.slice(a.length - chars);
    const c = a.charCodeAt(0);
    if (c >= 0xdc00 && c <= 0xdfff) a = a.slice(1);
    return a;
  }

  /* what every lane shows at time x */
  function laneStates(x) {
    const out = M.laneNow || (M.laneNow = { st: new Uint8Array(M.n), cnt: new Float64Array(M.n), off: new Int32Array(M.n) });
    for (let i = 0; i < M.n; i++) {
      const s = M.streams[i], st = stateAt(s, x);
      const j = st === ST_WAIT || st === ST_READ ? 0 : bsearch(s.t, x);
      out.st[i] = st;
      out.cnt[i] = st === ST_DONE ? s.tokens : j ? s.k[j - 1] : 0;
      out.off[i] = j ? s.off[j - 1] : 0;
    }
    return out;
  }

  /* The parts of a lane that only change with the layout, the chosen agent or the theme are painted once on a
     second canvas; a frame copies it, then draws bars, text tails and counts on top. */
  const layer = document.createElement('canvas');
  const lctx = layer.getContext('2d');
  let layerDirty = true;
  const origin = (i) => ({ x: Math.floor(i / L.rowsPer) * (L.colW + L.gap), y: (i % L.rowsPer) * L.rowH });

  function paintLayer() {
    const g = L, c = lctx;
    if (layer.width !== dom.cv.width || layer.height !== dom.cv.height) { layer.width = dom.cv.width; layer.height = dom.cv.height; }
    c.setTransform(g.dpr, 0, 0, g.dpr, 0, 0);
    c.clearRect(0, 0, g.W, g.H);
    if (g.dense) {
      const ch = Math.max(4, g.rowH - 3);
      for (let i = 0; i < M.n; i++) {
        const { x: x0, y: y0 } = origin(i);
        c.fillStyle = pal.hair;
        c.globalAlpha = i === hover ? 0.85 : 0.45;
        c.fillRect(x0, y0 + 1, g.colW, ch);
      }
      c.globalAlpha = 1;
      layerDirty = false;
      return;
    }
    const mid = g.rowH / 2, ty = mid + g.fs * 0.36;
    const sans = (w) => `${w} ${g.fs}px ${pal.font}`;
    const barX = 8 + g.numW + g.g + (g.langW ? g.langW + g.g : 0);
    for (let i = 0; i < M.n; i++) {
      const s = M.streams[i], isSel = i === sel, { x: x0, y: y0 } = origin(i);
      c.save();
      c.beginPath(); c.rect(x0, y0, g.colW, g.rowH); c.clip();
      if (isSel) { c.globalAlpha = 0.09; c.fillStyle = pal.accent; c.fillRect(x0, y0, g.colW, g.rowH - 1); c.globalAlpha = 1; c.fillStyle = pal.accent; c.fillRect(x0, y0, 2, g.rowH - 1); }
      else if (i === hover) { c.globalAlpha = 0.06; c.fillStyle = pal.ink; c.fillRect(x0, y0, g.colW, g.rowH - 1); c.globalAlpha = 1; }
      c.fillStyle = pal.hair; c.fillRect(x0, y0 + g.rowH - 1, g.colW, 1);
      c.fillRect(x0 + barX, y0 + Math.round(mid), g.barW, 1);
      c.translate(x0 + 8, y0);
      c.textAlign = 'right'; c.font = sans(isSel ? 650 : 450);
      c.fillStyle = isSel ? pal.accentText : pal.muted;
      c.fillText(String(i + 1), g.numW, ty);
      if (g.langW) {
        c.textAlign = 'left'; c.font = sans(isSel ? 650 : 450);
        if (!s.fit || s.fitW !== g.langW) { s.fit = fitText(c, capture ? s.lang : s.abbr, g.langW, c.font); s.fitW = g.langW; }
        c.fillStyle = pal.ink;
        c.fillText(s.fit, g.numW + g.g, ty);
      }
      c.restore();
    }
    layerDirty = false;
  }

  /* state words from longest to shortest; the first one that fits the tail is used */
  function laneWords(s, st) {
    if (st === ST_WAIT) return ['not sent yet', 'not sent'];
    if (st === ST_READ) return M.longPrompt ? ['reading ' + nf(s.prompt) + ' tokens', 'reading ' + (s.prompt >= 1000 ? Math.round(s.prompt / 1000) + 'K' : nf(s.prompt)), 'reading'] : ['waiting for first token', 'waiting for token', 'waiting'];
    return ['done in ' + sec(s.end - s.start) + ' s', sec(s.end - s.start) + ' s', 'done'];
  }
  const firstFit = (list, chars) => list.find((x) => x.length <= chars) || list[list.length - 1];

  function drawLanes(now) {
    if (!L || L.solo || !M) return;
    const c = ctx, g = L;
    if (layerDirty) paintLayer();
    if (!hatch) hatch = makeHatch();
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, dom.cv.width, dom.cv.height);
    c.drawImage(layer, 0, 0);
    c.setTransform(g.dpr, 0, 0, g.dpr, 0, 0);
    if (g.dense) {
      const ch = Math.max(4, g.rowH - 3);
      for (let i = 0; i < M.n; i++) {
        const st = now.st[i], o = origin(i), isSel = i === sel;
        if (st === ST_READ) {
          c.fillStyle = hatch;
          c.fillRect(o.x, o.y + 1, g.colW, ch);
        } else if (st === ST_WRITE) {
          const w = Math.max(2, Math.round((now.cnt[i] / M.cap) * g.colW));
          c.fillStyle = isSel ? pal.accent : pal.ink;
          c.fillRect(o.x, o.y + 1, w, ch);
        } else if (st === ST_DONE) {
          c.fillStyle = isSel ? pal.accent : pal.ink;
          c.globalAlpha = isSel ? 0.9 : 0.35;
          c.fillRect(o.x, o.y + 1, g.colW, ch);
          c.globalAlpha = 1;
        }
        if (isSel) {
          c.strokeStyle = pal.accent;
          c.lineWidth = 1.5;
          c.strokeRect(o.x + 0.75, o.y + 1.75, Math.max(1, g.colW - 1.5), Math.max(1, ch - 1.5));
        }
      }
      return;
    }
    const mid = g.rowH / 2, ty = mid + g.fs * 0.36, tm = mid + g.fm * 0.36;
    const barX = 8 + g.numW + g.g + (g.langW ? g.langW + g.g : 0), tailX = barX + g.barW + g.g;
    const mono = `400 ${g.fm}px ${pal.mono}`, sans = `450 ${g.fs}px ${pal.font}`;
    c.font = mono;
    const cw = c.measureText('M').width, chars = Math.floor((g.tailW + 0.5) / cw);
    const bar = (i, st, x0, y0) => {
      const bx = px(x0 + barX), w = Math.max(1, Math.round((now.cnt[i] / M.cap) * g.barW));
      if (st === ST_READ) { c.fillStyle = hatch; c.fillRect(bx, y0 + Math.round(mid - g.bh / 2), g.barW, g.bh); }
      else if (st === ST_WRITE) { c.fillStyle = i === sel ? pal.accent : pal.ink; c.fillRect(bx, y0 + Math.round(mid - g.bh / 2), w, g.bh); }
      else if (st === ST_DONE) { c.fillStyle = i === sel ? pal.accent : pal.ink; c.fillRect(bx, y0 + Math.round(mid) - 1, w, 2); }
    };
    /* bars */
    for (let i = 0; i < M.n; i++) { const o = origin(i); bar(i, now.st[i], o.x, o.y); }
    /* counts */
    c.font = sans; c.textAlign = 'right';
    for (let i = 0; i < M.n; i++) {
      const st = now.st[i], o = origin(i);
      c.fillStyle = st === ST_WRITE ? pal.ink : pal.muted;
      c.fillText(st === ST_WAIT || st === ST_READ ? '\u2013' : nf(now.cnt[i]), o.x + g.colW, o.y + ty);
    }
    /* text tails, clipped to their own cells so nothing can spill into a neighbour */
    if (g.tailW) {
      c.save();
      const clip = new Path2D();
      for (let i = 0; i < M.n; i++) { const o = origin(i); clip.rect(o.x + tailX, o.y, g.tailW, g.rowH); }
      c.clip(clip);
      c.font = mono; c.textAlign = 'left';
      for (let i = 0; i < M.n; i++) {
        const s = M.streams[i], st = now.st[i], o = origin(i);
        let msg;
        if (st === ST_WRITE) {
          msg = tailOf(s, now.off[i], chars);
          c.fillStyle = pal.secondary;
          if (msg.length * cw > g.tailW) { c.textAlign = 'right'; c.fillText(msg, o.x + tailX + g.tailW, o.y + tm); c.textAlign = 'left'; continue; }
        } else {
          c.fillStyle = pal.muted;
          msg = firstFit(laneWords(s, st), chars);
        }
        c.fillText(msg, o.x + tailX, o.y + tm);
      }
      c.restore();
    }
  }

  function computeWave() {
    const n = Math.max(8, Math.ceil(L.ww / 2) + 1);
    const key = M.dur + ':' + n;
    if (waveBins && waveKey === key) return waveBins;
    waveKey = key;
    return (waveBins = rateCurve(M, n));
  }

  /* Total output as a plain area from a zero baseline: played part ink, the rest grey, an accent line at the clock. */
  function drawWave() {
    if (!L || !L.ww || !M) return;
    const w = L.ww, h = L.wh, c = wctx;
    const playX = M.dur ? clamp(t / M.dur, 0, 1) * w : 0;
    const { v, peak, at } = computeWave();
    const n = v.length, top = 15, base = h - 17, ph = base - top;
    const X = (i) => (i * w) / (n - 1), Y = (val) => base - (peak ? (val / peak) * ph : 0);
    c.setTransform(L.dpr, 0, 0, L.dpr, 0, 0);
    c.clearRect(0, 0, w, h);
    const area = new Path2D(), line = new Path2D();
    area.moveTo(0, base);
    for (let i = 0; i < n; i++) { area.lineTo(X(i), Y(v[i])); if (i) line.lineTo(X(i), Y(v[i])); else line.moveTo(X(i), Y(v[i])); }
    area.lineTo(w, base); area.closePath();
    const paint = (x0, x1, color) => {
      if (x1 <= x0) return;
      c.save(); c.beginPath(); c.rect(x0, 0, x1 - x0, h); c.clip();
      c.globalAlpha = 0.2; c.fillStyle = color; c.fill(area);
      c.globalAlpha = 1; c.strokeStyle = color; c.lineWidth = 1.5; c.lineJoin = 'round'; c.stroke(line);
      c.restore();
    };
    paint(0, playX, pal.ink);
    paint(playX, w, pal.grey);
    c.fillStyle = pal.grey; c.fillRect(0, px(base), w, 1);
    /* second ticks and the one peak label */
    c.font = `400 11px ${pal.font}`; c.fillStyle = pal.muted; c.textBaseline = 'alphabetic';
    const step = niceStep(M.dur);
    for (let sx = 0; sx <= M.dur + 1e-9; sx += step) {
      const x = clamp(px((sx / (M.dur || 1)) * w), 0, w - 1), label = sx === 0 ? '0' : nf(sx);
      c.fillStyle = pal.grey; c.fillRect(x, px(base), 1, 4);
      c.fillStyle = pal.muted;
      const tw = c.measureText(label).width, last = sx + step > M.dur + 1e-9;
      const text = last ? label + ' s' : label, twl = last ? c.measureText(text).width : tw;
      c.textAlign = 'left';
      c.fillText(text, clamp(x - twl / 2, 0, w - twl), h - 3);
    }
    if (peak > 0) {
      const text = 'peak ' + nf(peak) + ' tok/s', tw = c.measureText(text).width;
      c.fillStyle = pal.secondary; c.textAlign = 'left';
      c.fillText(text, clamp((at / (M.dur || 1)) * w - tw / 2, 0, w - tw), 11);
    }
    c.fillStyle = pal.accent;
    c.fillRect(clamp(px(playX) - 1, 0, w - 2), 0, 2, h);
  }

  /* ---- the DOM figures ------------------------------------------------------------------------ */
  const put = (node, text) => { if (shown.get(node) !== text) { shown.set(node, text); node.textContent = text; } };
  const flag = (box, hidden) => { if (box.hidden !== hidden) box.hidden = hidden; };

  function updateStatus(now) {
    const counts = [0, 0, 0, 0];
    for (let i = 0; i < M.n; i++) counts[now.st[i]]++;
    put(fig.rate.b, nf(rateAt(M, t)));
    put(fig.read.b, nf(counts[ST_READ]));
    put(fig.read.label, M.longPrompt ? 'Reading' : 'Waiting');
    put(fig.write.b, nf(counts[ST_WRITE]));
    put(fig.done.b, nf(counts[ST_DONE]));
    put(fig.done.i, 'of ' + nf(M.n));
    put(fig.wait.b, nf(counts[ST_WAIT]));
    put(fig.tokens.b, nf(written(M, t)));
    if (M.ngpu) put(fig.power.b, nf(interp(M.gpuT, (i) => M.gpu[i][1].reduce((a, p) => a + num(p), 0), t)));
    if (M.longPrompt && M.tel.length > 1) {
      const b = (i) => num(M.tel[i][2]);
      put(fig.input.b, nf(Math.max(0, interp(M.telT, b, t) - interp(M.telT, b, t - 1))));
    }
  }

  function updateClock() {
    put(dom.now, sec(t));
    const v = String(t);
    if (dom.range.value !== v) dom.range.value = v;
    const text = sec(t) + ' of ' + sec(M.dur) + ' seconds';
    if (dom.range.getAttribute('aria-valuetext') !== text) dom.range.setAttribute('aria-valuetext', text);
    const end = t >= M.dur;
    const label = playing ? 'Pause' : end ? 'Play again' : 'Play';
    put(dom.play, label);
    dom.play.setAttribute('aria-pressed', 'false');
    if (!capture) {
      const pk = end && L && L.ww ? computeWave().peak : 0;
      const msg = end ? `${nf(M.n)} ${M.n === 1 ? 'agent' : 'agents'} wrote ${nf(M.total)} tokens in ${sec(M.dur)} s, ${nf(M.total / (M.dur || 1))} tokens a second on average` + (pk > 0 ? `, ${nf(pk)} at the peak.` : '.') : '';
      put(dom.summary, msg);
      flag(dom.sumBox, !end);
    }
  }

  function updateReader(now, force) {
    const s = M.streams[sel];
    if (!s) return;
    const st = now.st[sel], off = now.off[sel];
    if (force || rdSel !== sel || off < rdOff) {
      textNode.data = s.text.slice(0, off);
      rdOff = off;
      if (rdSel !== sel) follow = true;
      rdSel = sel;
      if (follow) dom.pre.scrollTop = dom.pre.scrollHeight;
    } else if (off > rdOff) {
      textNode.appendData(s.text.slice(rdOff, off));
      rdOff = off;
      if (follow) dom.pre.scrollTop = dom.pre.scrollHeight;
    }
    const cnt = now.cnt[sel];
    let line;
    const wait = s.ttft < 1 ? Math.round(s.ttft * 1000) + ' ms' : sec(s.ttft) + ' s';
    if (st === ST_WAIT) line = 'Not sent yet. This agent sends its request at ' + sec(s.start) + ' s.';
    else if (st === ST_READ) line = (M.longPrompt ? 'Reading the prompt, ' + nf(s.prompt) + ' tokens. ' : 'Waiting for the first token, prompt of ' + nf(s.prompt) + ' tokens. ') + 'It arrives after ' + wait + '.';
    else if (st === ST_WRITE) { const e = t - s.first; line = 'Writing. ' + nf(cnt) + ' tokens' + (e > 0.25 ? ', ' + nf(cnt / e) + ' tok/s' : '') + '.'; }
    else { const e = s.end - s.first; line = 'Finished. ' + nf(s.tokens) + ' tokens in ' + sec(s.end - s.start) + ' s' + (e > 0 ? ', ' + nf((s.tokens - 1) / e) + ' tok/s' : '') + '.'; }
    put(dom.state, line);
    put(dom.empty, off === 0 ? (st === ST_WAIT || st === ST_READ ? 'Nothing written yet.' : '') : '');
    dom.empty.hidden = off !== 0;
    if (M.n > 1) {
      for (let i = 0; i < M.n; i++) {
        if (opt.optStates[i] !== now.st[i]) { opt.optStates[i] = now.st[i]; dom.select.options[i].textContent = `${i + 1}. ${M.streams[i].lang} (${stateWords(M)[now.st[i]]})`; }
      }
    }
  }

  function setReaderHead() {
    const s = M.streams[sel];
    put(dom.who, s.named ? (M.n > 1 ? `${sel + 1}. ${s.lang}` : s.lang) : 'Agent ' + (sel + 1));
    put(dom.task, s.named ? s.task : s.label);
    dom.pre.setAttribute('aria-label', `Output of agent ${sel + 1}`);
    dom.select.value = String(sel);
    dom.prev.disabled = sel <= 0;
    dom.next.disabled = sel >= M.n - 1;
  }

  /* one frame, a pure function of t */
  function draw() {
    if (!M || dead) return;
    const now = laneStates(t);
    drawLanes(now);
    const wx = L && L.ww ? Math.round((M.dur ? t / M.dur : 0) * L.ww * L.dpr) : -1;
    if (wx !== lastWaveX) { lastWaveX = wx; drawWave(); }
    updateStatus(now);
    updateClock();
    updateReader(now, false);
  }
  let pending = 0;
  function redraw() { if (M && !pending) pending = requestAnimationFrame(() => { pending = 0; lastWaveX = -1; draw(); }); }

  /* ---- clock and playback ---------------------------------------------------------------------- */
  function seek(x) {
    if (!M) return;
    preview = false;
    t = clamp(num(Number(x)), 0, dur);
    lastWaveX = -2;
    draw();
  }
  /* public: show the frame at x. It holds the clock there, so a frame is the same whenever it is asked for. */
  function render(x) {
    if (!M) return;
    touched();
    if (playing) { playing = false; wantPlay = false; schedule(); }
    seek(x);
  }

  function running() { return playing && visible && !document.hidden && !dead; }
  function schedule() {
    cancelAnimationFrame(raf);
    lastWall = 0;
    if (running()) raf = requestAnimationFrame(tick);
  }
  function tick(now) {
    if (lastWall) t = Math.min(dur, t + Math.min(0.25, (now - lastWall) / 1000) * speed);
    lastWall = now;
    if (t >= dur) { playing = false; wantPlay = false; }
    lastWaveX = -2; draw();
    if (running()) raf = requestAnimationFrame(tick);
  }
  function setPlaying(on) {
    playing = !!M && on && !capture;
    wantPlay = playing;
    if (playing) { autoArmed = false; if (t >= dur || preview) t = 0; preview = false; }
    schedule();
    if (M) draw();
  }
  /* the visitor's own Play and Pause; a pause sticks and nothing restarts it by itself */
  function toggle() {
    const on = !playing;
    userPaused = !on;
    autoArmed = false;
    setPlaying(on);
  }
  /* any seek or choice of agent by the visitor means autoplay is no longer wanted */
  function touched() { autoArmed = false; preview = false; }

  /* at least 40% of the lanes in view (less when the lanes are taller than the screen); the reader stands in for a single agent */
  function lanesInView() {
    const e = seen.get(L && L.solo ? dom.reader : dom.lanes);
    if (!e || !e.boundingClientRect.height) return false;
    const vh = e.rootBounds ? e.rootBounds.height : window.innerHeight;
    return e.intersectionRect.height >= Math.min(0.4 * e.boundingClientRect.height, 0.85 * vh) - 1;
  }
  function maybeAuto() {
    if (!M || capture || !autoArmed || userPaused || playing || reduced.matches || document.hidden || !visible || !lanesInView()) return;
    setPlaying(true);
  }

  /* ---- loading ---------------------------------------------------------------------------------- */
  function setState(state, message, retry) {
    el.dataset.state = state;
    dom.note.replaceChildren();
    if (message) {
      dom.note.append(document.createTextNode(message));
      if (retry) {
        const b = document.createElement('button');
        b.type = 'button'; b.className = 'rp-retry'; b.textContent = 'Try again';
        b.addEventListener('click', () => load(scene, false));
        dom.note.append(b);
      }
    }
    dom.note.setAttribute('role', state === 'error' ? 'alert' : 'status');
  }

  function resetFigures() {
    for (const k of Object.keys(fig)) { put(fig[k].b, '\u2013'); if (fig[k].i && k === 'done') put(fig[k].i, ''); }
    put(dom.now, '0.0'); put(dom.dur, '0.0');
    dom.range.disabled = true; dom.range.value = '0';
    dom.play.disabled = true;
    ctx.clearRect(0, 0, dom.cv.width, dom.cv.height);
    wctx.clearRect(0, 0, dom.waveCv.width, dom.waveCv.height);
    put(dom.summary, '');
    dom.sumBox.hidden = true;
    /* the optional figures are shown by what is usual for the load, so the line does not change height when the trace arrives */
    flag(fig.power.box, false); flag(fig.input.box, !/^ctx/.test(scene)); flag(fig.wait.box, true);
  }

  function drawPickers() {
    dom.picker.replaceChildren();
    dom.picker.hidden = sceneList.length < 2 || capture || el.dataset.picker === 'off';
    for (const id of sceneList) {
      const b = document.createElement('button');
      b.type = 'button'; b.dataset.scene = id; b.textContent = sceneShort(id);
      if (/^ctx/.test(id)) b.setAttribute('aria-label', sceneShort(id) + ': ' + sceneName(id));
      b.setAttribute('aria-pressed', String(id === scene));
      b.addEventListener('click', () => { if (id !== scene) { select(id); opts.onScene?.(id); } });
      dom.picker.append(b);
    }
  }
  function markScene() { dom.picker.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.scene === scene))); }

  async function fetchTrace(id, sc, signal) {
    const res = await fetch(`/api/runs/${encodeURIComponent(id)}/trace/${encodeURIComponent(sc)}`, { signal, headers: { accept: 'application/json' } });
    if (!res.ok) { const e = new Error('HTTP ' + res.status); e.status = res.status; throw e; }
    return buildModel(await res.json());
  }

  /* forget the current trace and show the empty frame; the lane block keeps its height, so nothing moves */
  function reset(sc) {
    abort?.abort();
    seq++;
    scene = sc;
    markScene();
    playing = false; cancelAnimationFrame(raf);
    M = null; t = 0; dur = 0; rdSel = -1; rdOff = 0; preview = false;
    el.dataset.scene = sc;
    layout();
    resetFigures();
    dom.cv.setAttribute('aria-label', `Replay lanes for ${sceneName(sc)}.`);
  }

  /* Ask for a scene. The trace is fetched once the replay is within about a screen of the viewport (or at once when asked for
     by name: select(), the ready promise, capture); until then the frame is held empty. */
  function want(sc, force, resumeArg) {
    const resume = resumeArg ?? (wantPlay || playing);
    if (force || near || capture) { pendingScene = null; return load(sc, resume); }
    reset(sc);
    pendingScene = sc; pendingResume = resume;
    setState('idle');
    if (!deferredResolve) readyP = new Promise((res) => { deferredResolve = res; });
    return readyP;
  }
  function startPending() {
    if (pendingScene == null) return;
    const sc = pendingScene, resume = pendingResume, done = deferredResolve;
    pendingScene = null; deferredResolve = null;
    load(sc, resume).then((v) => done?.(v));
  }

  function load(sc, resumeArg) {
    const resume = resumeArg ?? (wantPlay || playing);
    reset(sc);
    if (!userPaused) autoArmed = true;
    const my = seq;
    const ctl = (abort = new AbortController());
    setState('loading', 'Loading the token trace.');
    const key = run + '/' + sc;
    const work = cache.has(key) ? Promise.resolve(cache.get(key)) : fetchTrace(run, sc, ctl.signal);
    readyP = work.then((model) => {
      if (my !== seq || dead) return false;
      if (!model.n || !(model.dur > 0)) throw Object.assign(new Error('empty'), { status: 204 });
      cache.set(key, model);
      for (const k of [...cache.keys()]) if (cache.size > 2 && k !== key) { cache.delete(k); break; }
      for (const s of model.streams) s.fit = null;
      model.laneNow = null;
      M = model; dur = model.dur; t = 0;
      sel = clamp(sel, 0, M.n - 1);
      opt.optStates = [];
      buildSelect();
      layout();
      setState('ready');
      dom.range.disabled = false; dom.play.disabled = false;
      dom.range.max = String(dur);
      put(dom.dur, sec(dur));
      flag(fig.wait.box, !M.queued);
      flag(fig.power.box, !M.ngpu);
      flag(fig.input.box, !(M.longPrompt && M.tel.length > 1));
      setReaderHead();
      if (!capture && !resume && reduced.matches) { t = dur / 2; preview = true; }  // no autoplay: a still frame at half time
      draw();
      setPlaying(resume);
      maybeAuto();
      return true;
    }).catch((err) => {
      if (my !== seq || dead || err?.name === 'AbortError') return false;
      if (err?.status === 404 || err?.status === 204) setState('error', err.status === 404 ? 'This run has no trace for this load.' : 'The trace for this load is empty.', false);
      else setState('error', 'The trace could not be loaded.', true);
      return false;
    });
    return readyP;
  }

  function buildSelect() {
    dom.select.replaceChildren();
    M.streams.forEach((s, i) => dom.select.append(new Option(`${i + 1}. ${s.lang}`, String(i))));
    el.classList.toggle('solo', M.n <= 1);
  }

  /* ---- input ------------------------------------------------------------------------------------ */
  function pick(i) {
    if (!M) return;
    touched();
    sel = clamp(i, 0, M.n - 1);
    layerDirty = true;
    setReaderHead();
    lastWaveX = -2; draw();
    updateReader(M.laneNow, true);
  }
  dom.play.addEventListener('click', toggle);
  dom.again.addEventListener('click', () => { userPaused = false; autoArmed = false; setPlaying(true); dom.play.focus(); });
  dom.range.addEventListener('input', () => { if (M) { touched(); t = clamp(Number(dom.range.value), 0, dur); lastWall = 0; lastWaveX = -2; draw(); if (t >= dur) { playing = false; schedule(); draw(); } } });
  dom.range.addEventListener('keydown', (e) => {
    if (!M) return;
    const step = clamp(dur / 40, 0.25, 5);
    const to = { ArrowRight: t + step, ArrowUp: t + step, ArrowLeft: t - step, ArrowDown: t - step, PageUp: t + step * 5, PageDown: t - step * 5, Home: 0, End: dur }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    touched();
    seek(to);
  });
  const speedButtons = SPEEDS.map((s) => {
    const b = document.createElement('button');
    b.type = 'button'; b.textContent = s + '\u00d7';
    b.setAttribute('aria-pressed', String(s === speed));
    b.addEventListener('click', () => { speed = s; speedButtons.forEach((x, i) => x.setAttribute('aria-pressed', String(SPEEDS[i] === s))); });
    dom.speed.append(b);
    return b;
  });
  dom.select.addEventListener('change', () => pick(Number(dom.select.value)));
  dom.prev.addEventListener('click', () => pick(sel - 1));
  dom.next.addEventListener('click', () => pick(sel + 1));
  dom.pre.addEventListener('scroll', () => {
    follow = dom.pre.scrollHeight - dom.pre.scrollTop - dom.pre.clientHeight < 24;
    dom.follow.hidden = follow;
  });
  dom.follow.addEventListener('click', () => { follow = true; dom.pre.scrollTop = dom.pre.scrollHeight; dom.follow.hidden = true; });
  const laneAt = (e) => {
    if (!L || L.solo || !M) return -1;
    const r = dom.cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
    const col = L.cols === 1 ? 0 : Math.min(L.cols - 1, Math.floor(x / (L.colW + L.gap)));
    if (x - col * (L.colW + L.gap) > L.colW) return -1;
    const row = Math.floor(y / L.rowH);
    const i = col * L.rowsPer + row;
    return row >= 0 && row < L.rowsPer && i < M.n ? i : -1;
  };
  if (!capture) {
    dom.cv.addEventListener('click', (e) => { const i = laneAt(e); if (i >= 0) pick(i); });
    dom.cv.addEventListener('pointermove', (e) => { const i = e.pointerType === 'touch' ? -1 : laneAt(e); if (i !== hover) { hover = i; layerDirty = true; dom.cv.style.cursor = i >= 0 ? 'pointer' : ''; if (!running()) redraw(); } });
    dom.cv.addEventListener('pointerleave', () => { if (hover !== -1) { hover = -1; layerDirty = true; dom.cv.style.cursor = ''; if (!running()) redraw(); } });
  }

  /* ---- environment ------------------------------------------------------------------------------ */
  // layout() sets lane height. Defer writes so they cannot resize an observed element during delivery.
  let resizeFrame = 0;
  const ro = new ResizeObserver(() => {
    if (resizeFrame || dead) return;
    resizeFrame = requestAnimationFrame(() => {
      resizeFrame = 0;
      if (!dead) layout();
    });
  });
  ro.observe(dom.lanes); ro.observe(dom.wave);
  const io = capture ? null : new IntersectionObserver((es) => { visible = es[es.length - 1].isIntersecting; schedule(); maybeAuto(); });
  io?.observe(el);
  /* the trace is fetched when the replay comes within about a screen of the viewport */
  const ioNear = capture ? null : new IntersectionObserver((es) => { near = es[es.length - 1].isIntersecting; if (near) startPending(); }, { rootMargin: '100% 0px 100% 0px' });
  ioNear?.observe(el);
  /* how much of the lanes (or the reader, for one agent) is on screen */
  const ioView = capture ? null : new IntersectionObserver((es) => { for (const e of es) seen.set(e.target, e); maybeAuto(); }, { threshold: Array.from({ length: 51 }, (_, i) => i / 50) });
  ioView?.observe(dom.lanes); ioView?.observe(dom.reader);
  const onVisibility = () => { schedule(); maybeAuto(); };
  const onTheme = () => readPalette();
  const onResize = () => { if (L && clamp(window.devicePixelRatio || 1, 1, 3) !== L.dpr) layout(); };
  const mo = new MutationObserver(onTheme);
  mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'class'] });
  const mq = matchMedia('(prefers-color-scheme: dark)');
  const onBeforePrint = () => { printing = true; readPalette(); if (M) draw(); };
  const onAfterPrint = () => { printing = false; readPalette(); };
  document.addEventListener('visibilitychange', onVisibility);
  window.addEventListener('resize', onResize);
  window.addEventListener('beforeprint', onBeforePrint);
  window.addEventListener('afterprint', onAfterPrint);
  mq.addEventListener('change', onTheme);
  document.fonts?.addEventListener?.('loadingdone', () => { for (const s of M?.streams ?? []) s.fit = null; layerDirty = true; layout(); });
  document.fonts?.ready.then(() => layout());

  async function loadCaptureName() {
    if (!capture) return;
    let label = runLabel;
    if (!label) {
      try {
        const r = await fetch('/api/runs/' + encodeURIComponent(run), { headers: { accept: 'application/json' } });
        if (r.ok) { const d = await r.json(); label = [String(d.hf_id || '').split('/').pop(), d.hardware && 'on ' + clean(d.hardware), d.engine && '\u00b7 ' + clean(d.engine) + (d.engine_version ? ' ' + clean(d.engine_version) : '')].filter(Boolean).join(' '); }
      } catch { /* the figures matter more than the name */ }
    }
    dom.capName.textContent = label || run;
  }
  function refreshCapture() {
    if (capture) dom.capLoad.textContent = sceneName(scene);
  }

  /* ---- public API ------------------------------------------------------------------------------- */
  function select(sc) {
    sc = String(sc);
    if (!sceneList.includes(sc)) { sceneList = [...sceneList, ...cleanScenes([sc])]; drawPickers(); }
    refreshCapture();
    return want(sc, true);
  }
  function setRun(nextRun, nextScene, nextScenes) {
    run = String(nextRun);
    el.dataset.run = run;
    cache.clear();
    const list = cleanScenes(nextScenes ?? sceneList);
    sceneList = list.length ? list : [nextScene || scene];
    const sc = nextScene && sceneList.includes(nextScene) ? nextScene : sceneList.includes(scene) ? scene : sceneList.includes('c64') ? 'c64' : sceneList[sceneList.length - 1];
    runLabel = '';
    drawPickers();
    loadCaptureName();
    refreshCapture();
    return want(sc, false);
  }
  function destroy() {
    dead = true; seq++;
    abort?.abort(); cancelAnimationFrame(raf); cancelAnimationFrame(pending);
    ro.disconnect(); cancelAnimationFrame(resizeFrame);
    io?.disconnect(); ioNear?.disconnect(); ioView?.disconnect(); mo.disconnect();
    document.removeEventListener('visibilitychange', onVisibility);
    window.removeEventListener('resize', onResize);
    window.removeEventListener('beforeprint', onBeforePrint);
    window.removeEventListener('afterprint', onAfterPrint);
    mq.removeEventListener('change', onTheme);
    el.classList.remove('rp', 'capture', 'solo');
    delete el.dataset.state;
    el.replaceChildren();
    if (fallbackLabel) el.textContent = fallbackLabel;
    delete el.replay;
  }

  const api = {
    render, select, setRun, destroy,
    duration: () => dur,
    get scenes() { return sceneList.slice(); },
    get ready() { startPending(); return readyP; },
    get time() { return t; },
    play: () => setPlaying(true),
    pause: () => setPlaying(false),
    agent: (i) => pick(Number(i) || 0),
    get end() { return dur; },
  };
  el.replay = api;
  drawPickers();
  readPalette();
  layout();
  refreshCapture();
  loadCaptureName();
  want(scene, false);
  if (capture) window.REPLAY = api;
  return api;
}

function mountAll() { document.querySelectorAll('[data-replay]').forEach((el) => { if (!el.replay) mountReplay(el); }); }
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mountAll); else mountAll();
