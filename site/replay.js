// The replay: every token of a recorded scene, played back on the clock it was recorded on.
// BMX.mountReplay(root, run, {capture}) where run is an /api/runs/<id> object.
"use strict";
(() => {
const fmt = n => BMX.fmt(n);
const cols = n => n <= 1 ? 1 : n <= 16 ? 4 : 8;
const sizes = n => n <= 1 ? [13, 11] : n <= 8 ? [10, 9.5] : n <= 16 ? [8.6, 8.5] : n <= 32 ? [7, 8] : [6.2, 7.4];
const ORDER = ["c64", "ctx32k", "ctx128k", "c32", "c16", "c8", "c1"];

BMX.mountReplay = (root, run, opts = {}) => {
  const capture = !!opts.capture;
  root.classList.add("stage");
  root.innerHTML = `<div class="tabs" role="tablist"></div>
  <div class="hud">
    <div class="big"><div class="k">Output, all agents</div><div class="v"><span data-k="tps">0</span><small>tok/s</small></div><svg class="spark" viewBox="0 0 300 22" preserveAspectRatio="none"></svg></div>
    <div><div class="k">Agents working</div><div class="v"><span data-k="ag">0</span><small data-k="of">/ 0</small></div></div>
    <div class="pre"><div class="k">Reading input</div><div class="v"><span data-k="pre">0</span><small>tok/s</small></div></div>
    <div><div class="k">Tokens written</div><div class="v" data-k="tok">0</div></div>
    <div><div class="k">GPU power</div><div class="v"><span data-k="w">–</span><small>W</small></div><div class="gbar"></div></div>
    <div><div class="k">Clock</div><div class="v"><span data-k="clk">0.0</span><small>s</small></div></div>
  </div>
  <div class="sbody"><div class="grid"></div><div class="card"></div></div>
  <div class="controls"><button data-a="play" type="button">Pause</button><button data-a="again" type="button">Replay</button>
    <div class="track"><b></b></div><div class="clock" data-k="dur"></div></div>
  <div class="snote"></div>`;
  const q = s => root.querySelector(s), K = k => root.querySelector(`[data-k="${k}"]`);
  const grid = q(".grid"), cardEl = q(".card"), spark = q(".spark"), gbar = q(".gbar"), trackb = q(".track b");
  const scenes = ORDER.filter(s => run.scenes[s]);
  q(".tabs").innerHTML = scenes.map(s => { const m = run.scenes[s];
    const small = s.startsWith("ctx") ? fmt(m.peak_prefill_tps) + " tok/s read" : fmt(m.agg_tps) + " tok/s";
    return `<button role="tab" data-s="${s}"><span>${BMX.esc(BMX.sceneName(s))}</span><small>${small}</small></button>`; }).join("");
  const cache = {};
  let S = null, t = -1, playing = !capture, lastWall = null, raf = 0, ngpu = 0;

  function build(d, m) {
    const steps = [];
    for (const s of d.streams) { let prev = 0; for (const e of s.ev) { steps.push([e[0], e[2] - prev]); prev = e[2]; } }
    steps.sort((a, b) => a[0] - b[0]);
    const ct = new Float64Array(steps.length), cv = new Float64Array(steps.length);
    let acc = 0; steps.forEach((x, i) => { acc += x[1]; ct[i] = x[0]; cv[i] = acc; });
    const end = Math.max(...d.streams.map(s => s.end));
    grid.innerHTML = "";
    const n = d.streams.length, c = cols(n), [fs, hs] = sizes(n);
    grid.style.gridTemplateColumns = `repeat(${c},minmax(0,1fr))`;
    grid.style.gridTemplateRows = `repeat(${Math.ceil(n / c)},minmax(0,1fr))`;
    grid.style.setProperty("--fs", fs + "px"); grid.style.setProperty("--hs", hs + "px");
    ngpu = d.gpu.length ? d.gpu[0][1].length : 0;
    gbar.innerHTML = "<i><b></b></i>".repeat(ngpu);
    const panes = d.streams.map((s, i) => {
      const el = document.createElement("div"); el.className = "pane";
      el.innerHTML = `<div class="h"><span class="dot"></span><span class="l"></span><span class="n"></span></div><pre></pre>`;
      el.querySelector(".l").textContent = (n > 1 ? "#" + (i + 1) + " " : "") + (s.label || "");
      grid.appendChild(el);
      return {s, el, pre: el.querySelector("pre"), n: el.querySelector(".n"), p: 0, buf: "", tok: 0, st: "", shown: null};
    });
    return {d, m, ct, cv, end, dur: end + 2.2, panes};
  }
  const cum = x => { let lo = 0, hi = S.ct.length; while (lo < hi) { const k = (lo + hi) >> 1; if (S.ct[k] <= x) lo = k + 1; else hi = k; } return lo ? S.cv[lo - 1] : 0; };
  const interp = (arr, x, f) => { if (!arr.length) return null; if (x <= arr[0][0]) return f(arr[0]);
    for (let i = 1; i < arr.length; i++) if (arr[i][0] >= x) { const a = arr[i - 1], b = arr[i], w = (x - a[0]) / (b[0] - a[0] || 1); return f(a) + (f(b) - f(a)) * w; }
    return f(arr[arr.length - 1]); };

  function render(x) {
    if (!S) return;
    if (x < t - 1e-6) for (const p of S.panes) { p.p = 0; p.buf = ""; p.tok = 0; p.st = ""; p.shown = null; }
    t = x;
    let working = 0;
    const maxBuf = S.panes.length > 16 ? 900 : S.panes.length > 1 ? 1600 : 6000;
    for (const p of S.panes) {
      const s = p.s, ev = s.ev;
      while (p.p < ev.length && ev[p.p][0] <= x) { p.buf += ev[p.p][1]; p.tok = ev[p.p][2]; p.p++; }
      if (p.buf.length > maxBuf) p.buf = p.buf.slice(-maxBuf);
      const st = x < s.start ? "wait" : x < s.start + s.ttft ? "read" : x < s.end ? "live" : "done";
      if (st === "read" || st === "live") working++;
      if (st !== p.st) {
        p.el.className = "pane " + st; p.st = st; p.shown = null;
        if (st === "read") p.pre.innerHTML = `<div class="rd">reading ${fmt(s.prompt)} tokens<div class="bar"><b></b></div></div>`;
        if (st === "wait") p.pre.textContent = "";
      }
      if ((st === "live" || st === "done") && p.shown !== p.buf) { p.pre.textContent = p.buf; p.shown = p.buf; }
      let label = "";
      if (st === "live") { const el = x - s.start - s.ttft; label = fmt(p.tok) + " tok" + (el > .25 ? " · " + fmt(p.tok / el) + " t/s" : ""); }
      else if (st === "done") label = fmt(s.tokens) + " tok · " + fmt((s.tokens - 1) / (s.end - s.start - s.ttft)) + " t/s";
      else if (st === "read") label = (x - s.start).toFixed(1) + "s";
      if (p.n.textContent !== label) p.n.textContent = label;
    }
    const rate = x > 0 ? (cum(x) - cum(x - 1)) / Math.min(1, x) : 0;
    K("tps").textContent = fmt(x >= S.end + .05 ? 0 : rate);
    K("ag").textContent = working; K("of").textContent = "/ " + S.panes.length;
    const tel = S.d.tel;
    K("pre").textContent = tel.length > 1 ? fmt(Math.max(0, interp(tel, x, r => r[2]) - interp(tel, x - 1, r => r[2]))) : "–";
    K("tok").textContent = fmt(cum(x));
    if (ngpu) {
      const pw = Array.from({length: ngpu}, (_, i) => interp(S.d.gpu, x, r => r[1][i]));
      K("w").textContent = fmt(pw.reduce((a, b) => a + b, 0));
      gbar.querySelectorAll("b").forEach((b, i) => { b.style.width = Math.min(100, pw[i] / 600 * 100) + "%"; });
    }
    K("clk").textContent = Math.max(0, x).toFixed(1);
    trackb.style.width = Math.max(0, Math.min(100, (x + 0.6) / (S.dur + 0.6) * 100)) + "%";
    const N = 120, hi = Math.max(S.m.agg_tps * 1.6, 400);
    let path = "";
    for (let i = 0; i <= N; i++) { const xx = -0.6 + (S.dur + 0.6) * i / N; if (xx > x) break;
      const r = xx > 0 ? (cum(xx) - cum(xx - 1)) / Math.min(1, xx) : 0;
      path += (i ? "L" : "M") + (300 * i / N).toFixed(1) + "," + (21 - 20 * Math.min(1, r / hi)).toFixed(1); }
    spark.innerHTML = `<path d="${path}" fill="none" stroke="#ffb547" stroke-width="1.5" vector-effect="non-scaling-stroke"/>`;
    cardEl.classList.toggle("on", x >= S.end + 0.5);
  }

  function card(sid, m) {
    const ctx = sid.startsWith("ctx") ? `${fmt(m.prompt_tokens)} tokens read cold` : `${m.agents} different tasks`;
    cardEl.innerHTML = `<h3>${BMX.esc(BMX.sceneName(sid))}</h3><p>${ctx}, ${fmt(m.generated)} tokens written. Replayed on the clock it was recorded on.</p>
    <dl><div><dt>Total output</dt><dd class="t">${fmt(m.agg_tps)}<small> tok/s</small></dd></div>
    <div><dt>Per agent</dt><dd>${fmt(m.per_agent_tps)}<small> tok/s</small></dd></div>
    <div><dt>First token, median</dt><dd>${BMX.ttft(m.ttft_median_s).replace(/ (ms|s)$/, "<small> $1</small>")}</dd></div>
    ${sid.startsWith("ctx") ? `<div><dt>Peak reading</dt><dd class="c">${fmt(m.peak_prefill_tps)}<small> tok/s</small></dd></div>`
      : `<div><dt>Agents finished</dt><dd>${m.agents}<small> / ${m.agents}</small></dd></div>`}
    <div><dt>Wall time</dt><dd>${(+m.wall_s).toFixed(1)}<small> s</small></dd></div>
    <div><dt>Energy</dt><dd>${m.tok_per_joule != null ? (+m.tok_per_joule).toFixed(2) + "<small> tok/J</small>" : "–"}</dd></div></dl>`;
  }

  async function select(sid) {
    cancelAnimationFrame(raf);
    root.querySelectorAll(".tabs button").forEach(b => b.setAttribute("aria-selected", b.dataset.s === sid));
    if (!cache[sid]) cache[sid] = await BMX.api(`/api/runs/${encodeURIComponent(run.id)}/trace/${sid}`);
    const m = run.scenes[sid];
    S = build(cache[sid], m); t = 1e9; card(sid, m);
    K("dur").textContent = (+m.wall_s).toFixed(1) + " s real time";
    q(".snote").textContent = sid.startsWith("ctx") ? "Cyan panes are reading their input; amber panes are writing; green dots have finished." : "Amber panes are writing; green dots have finished.";
    render(-0.6); lastWall = null;
    if (opts.onScene) opts.onScene(sid, m);
    if (!capture) { playing = true; q('[data-a="play"]').textContent = "Pause"; raf = requestAnimationFrame(tick); }
  }
  function tick(now) {
    if (playing) { if (lastWall != null) render(Math.min(S.dur, t + (now - lastWall) / 1000)); lastWall = now;
      if (t >= S.dur) { playing = false; q('[data-a="play"]').textContent = "Play"; } }
    else lastWall = null;
    raf = requestAnimationFrame(tick);
  }
  q(".tabs").addEventListener("click", e => { const b = e.target.closest("button"); if (b) select(b.dataset.s); });
  q('[data-a="play"]').onclick = () => { if (t >= S.dur) render(-0.6); playing = !playing; q('[data-a="play"]').textContent = playing ? "Pause" : "Play"; };
  q('[data-a="again"]').onclick = () => { render(-0.6); playing = true; q('[data-a="play"]').textContent = "Pause"; };
  q(".track").onclick = e => { const r = q(".track").getBoundingClientRect(); render(-0.6 + (e.clientX - r.left) / r.width * (S.dur + 0.6)); };
  // Pause when off screen, so a page with a replay costs nothing while you read the rest.
  if ("IntersectionObserver" in window && !capture) new IntersectionObserver(es => es.forEach(e => { if (!e.isIntersecting) playing = false; else if (S && t < S.dur) playing = true; })).observe(root);
  const api = {select, render, duration: () => S.dur, scenes, ready: select(opts.scene && run.scenes[opts.scene] ? opts.scene : scenes[0])};
  return api;
};
})();
