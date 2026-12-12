// The replay: every token of a recorded scene, played back on the clock it was recorded on.
// BMX.mountReplay(root, run, {capture}) where run is an /api/runs/<id> object.
"use strict";
(() => {
const fmt = n => BMX.fmt(n);
const cols = n => n <= 1 ? 1 : n <= 16 ? 4 : 8;
const sizes = n => n <= 1 ? [13, 11] : n <= 8 ? [10, 9.5] : n <= 16 ? [8.6, 8.5] : n <= 32 ? [7, 8] : [6.2, 7.4];
BMX.mountReplay = (root, run, opts = {}) => {
  const capture = !!opts.capture;
  root.classList.add("stage");
  const {icon} = BMX;
  root.innerHTML = `<div class="bar-head">
    <div class="pills tabs" role="group" aria-label="Replay workload"></div>
    <button type="button" class="switch" data-a="view" aria-pressed="false">${icon("grid")} All streams</button>
  </div>
  <div role="status" class="message">Loading token trace…</div>
  <div class="player" hidden>
  <div class="hud">
    <div class="big"><div class="k">Output, all agents</div><div class="v"><span data-k="tps">0</span><small>tok/s</small></div><svg class="spark" viewBox="0 0 300 22" preserveAspectRatio="none"></svg></div>
    <div><div class="k">Agents working</div><div class="v"><span data-k="ag">0</span><small data-k="of">/ 0</small></div></div>
    <div class="pre"><div class="k">Reading input</div><div class="v"><span data-k="pre">0</span><small>tok/s</small></div></div>
    <div><div class="k">Tokens written</div><div class="v" data-k="tok">0</div></div>
    <div><div class="k">GPU power</div><div class="v"><span data-k="w">–</span><small>W</small></div><div class="gbar"></div></div>
    <div><div class="k">Clock</div><div class="v"><span data-k="clk">0.0</span><small>s</small></div></div>
  </div>
  <div class="controls">
    <button data-a="play" type="button" aria-label="Play">${icon("play")}</button>
    <button data-a="again" type="button" aria-label="Restart" title="Restart">${icon("again")}</button>
    <input class="track" type="range" min="0" value="0" step="0.001" aria-label="Run time">
    <span data-k="dur" class="clock"></span>
    <select data-a="speed" aria-label="Playback speed">
      <option>0.25×</option><option>0.5×</option><option selected>1×</option><option>2×</option><option>4×</option>
    </select>
  </div>
  <div class="sbody">
    <div class="inspector">
      <div class="agent-list">
        <label for="agent">Agent output</label>
        <select id="agent" aria-label="Agent"></select>
        <div class="map"></div>
      </div>
      <div class="terminal">
        <div class="task"><b></b><span></span></div>
        <pre tabindex="0" aria-label="Recorded agent output"></pre>
      </div>
    </div>
    <div class="grid" hidden></div><div class="card" hidden></div>
  </div>
  <div class="snote"></div>
  <div class="summary" hidden></div></div>`;
  const q = s => root.querySelector(s), K = k => root.querySelector(`[data-k="${k}"]`);
  const grid = q(".grid"), cardEl = q(".card"), spark = q(".spark"), gbar = q(".gbar");
  const track = q(".track"), agent = q("#agent"), term = q(".terminal pre"), map = q(".map");
  const play = q('[data-a="play"]'), view = q('[data-a="view"]'), speed = q('[data-a="speed"]');
  const scenes = BMX.SCENES.map(([s]) => s).filter(s => run.scenes[s]);
  const first = scenes.includes(opts.scene) ? opts.scene : scenes.includes("c64") ? "c64" : scenes[0];
  q(".tabs").innerHTML = BMX.scenes(first, BMX.SCENES.filter(([s]) => scenes.includes(s)));
  const cache = {};
  let S = null, t = -1, lastWall = null, raf = 0, ngpu = 0, ticket = 0;
  let playing = !capture && !matchMedia("(prefers-reduced-motion: reduce)").matches;
  let visible = false, selected = 0, all = capture;
  const summary = q(".summary");

  function focusAgent(index) {
    selected = index;
    agent.value = String(index);
    S.panes.forEach((p, i) => p.button.setAttribute("aria-pressed", i === index));
    q(".task b").textContent = "#" + (index + 1) + "  " + S.panes[index].s.label;
    term.textContent = "";
    render(t);
  }

  function build(d, m) {
    const steps = [];
    for (const s of d.streams) { let prev = 0; for (const e of s.ev) { steps.push([e[0], e[2] - prev]); prev = e[2]; } }
    steps.sort((a, b) => a[0] - b[0]);
    const ct = new Float64Array(steps.length), cv = new Float64Array(steps.length);
    let acc = 0; steps.forEach((x, i) => { acc += x[1]; ct[i] = x[0]; cv[i] = acc; });
    const end = Math.max(...d.streams.map(s => s.end));
    grid.replaceChildren(); map.replaceChildren(); agent.replaceChildren();
    const n = d.streams.length, c = cols(n), [fs, hs] = sizes(n);
    grid.style.gridTemplateColumns = `repeat(${c},minmax(0,1fr))`;
    grid.style.gridTemplateRows = `repeat(${Math.ceil(n / c)},minmax(0,1fr))`;
    grid.style.setProperty("--fs", fs + "px"); grid.style.setProperty("--hs", hs + "px");
    ngpu = d.gpu.length ? d.gpu[0][1].length : 0;
    q(".agent-list").hidden = n === 1;
    q(".inspector").classList.toggle("solo", n === 1);
    view.hidden = n === 1;
    if (n === 1 && !capture) all = false;
    K("w").textContent = "–";
    gbar.innerHTML = "<i><b></b></i>".repeat(ngpu);
    const panes = d.streams.map((s, i) => {
      const el = document.createElement("div"); el.className = "pane";
      el.innerHTML = `<div class="h"><span class="dot"></span><span class="l"></span><span class="n"></span></div><pre></pre>`;
      el.querySelector(".l").textContent = (n > 1 ? "#" + (i + 1) + " " : "") + (s.label || "");
      grid.appendChild(el);
      const button = document.createElement("button");
      button.type = "button";
      button.title = "Agent " + (i + 1) + " · " + s.label;
      button.setAttribute("aria-label", button.title);
      button.textContent = String(i + 1).padStart(2, "0");
      button.onclick = () => focusAgent(i);
      map.append(button);
      agent.add(new Option(button.title, String(i)));
      return {s, el, button, pre: el.querySelector("pre"), n: el.querySelector(".n"), p: 0, buf: "", tok: 0, st: "", shown: null};
    });
    return {d, m, ct, cv, end, dur: capture ? end + 2.2 : end, panes};
  }
  const cum = x => { let lo = 0, hi = S.ct.length; while (lo < hi) { const k = (lo + hi) >> 1; if (S.ct[k] <= x) lo = k + 1; else hi = k; } return lo ? S.cv[lo - 1] : 0; };
  const interp = (arr, x, f) => { if (!arr.length) return null; if (x <= arr[0][0]) return f(arr[0]);
    for (let i = 1; i < arr.length; i++) if (arr[i][0] >= x) { const a = arr[i - 1], b = arr[i], w = (x - a[0]) / (b[0] - a[0] || 1); return f(a) + (f(b) - f(a)) * w; }
    return f(arr[arr.length - 1]); };

  function render(x) {
    if (!S) return;
    if (x < t - 1e-6) for (const p of S.panes) { p.p = 0; p.buf = ""; p.tok = 0; p.st = ""; }
    t = x;
    let working = 0;

    for (const p of S.panes) {
      const s = p.s, ev = s.ev;
      while (p.p < ev.length && ev[p.p][0] <= x) { p.buf += ev[p.p][1]; p.tok = ev[p.p][2]; p.p++; }

      const st = x < s.start ? "wait" : x < s.start + s.ttft ? "read" : x < s.end ? "live" : "done";
      if (st === "read" || st === "live") working++;
      if (st !== p.st) {
        p.el.className = "pane " + st; p.st = st; p.shown = null;
        p.button.className = st;
        const state = {wait:"Waiting", read:"Reading", live:"Writing", done:"Finished"}[st];
        p.button.setAttribute("aria-label", p.button.title + " · " + state);
        if (st === "read") p.pre.innerHTML = `<div class="rd">reading ${fmt(s.prompt)} tokens<div class="bar"><b></b></div></div>`;
        if (st === "wait") p.pre.textContent = "";
      }
      if (!all) {
        if (p === S.panes[selected]) {
          const output = st === "wait" ? "Waiting for request…" : st === "read" ? "Reading " + fmt(s.prompt) + " input tokens…" : p.buf;
          if (term.textContent !== output) {
            const follow = !term.textContent || term.scrollHeight - term.scrollTop <= term.clientHeight + 14;
            term.textContent = output;
            if (follow) term.scrollTop = term.scrollHeight;
          }
          const count = fmt(p.tok) + " tok";
          if (q(".task span").textContent !== count) q(".task span").textContent = count;
        }
        continue;
      }
      if ((st === "live" || st === "done") && p.shown !== p.buf) { p.pre.textContent = p.buf.slice(-1600); p.shown = p.buf; }
      let label = "";
      if (st === "live") { const el = x - s.start - s.ttft; label = fmt(p.tok) + " tok" + (el > .25 ? " · " + fmt(p.tok / el) + " t/s" : ""); }
      else if (st === "done") label = fmt(s.tokens) + " tok · " + fmt((s.tokens - 1) / (s.end - s.start - s.ttft)) + " t/s";
      else if (st === "read") label = (x - s.start).toFixed(1) + "s";
      if (p.n.textContent !== label) p.n.textContent = label;
    }
    summary.hidden = capture || x < S.end;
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
    track.value = x;
    track.setAttribute("aria-valuetext", Math.max(0, x).toFixed(1) + " seconds");
    const N = 120, hi = Math.max(S.m.agg_tps * 1.6, 400);
    let path = "";
    for (let i = 0; i <= N; i++) { const xx = -0.6 + (S.dur + 0.6) * i / N; if (xx > x) break;
      const r = xx > 0 ? (cum(xx) - cum(xx - 1)) / Math.min(1, xx) : 0;
      path += (i ? "L" : "M") + (300 * i / N).toFixed(1) + "," + (21 - 20 * Math.min(1, r / hi)).toFixed(1); }
    spark.innerHTML = `<path d="${path}" fill="none" stroke="currentColor" stroke-width="1.5" vector-effect="non-scaling-stroke"/>`;
    cardEl.classList.toggle("on", capture && x >= S.end + 0.5);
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

  function schedule() {
    cancelAnimationFrame(raf);
    lastWall = null;
    if (S && playing && visible && !document.hidden) raf = requestAnimationFrame(tick);
  }

  function setPlaying(next) {
    playing = next;
    const label = next ? "Pause" : "Play";
    play.title = label;
    play.setAttribute("aria-label", label);
    play.innerHTML = icon(next ? "pause" : "play");
    schedule();
  }

  function tick(now) {
    if (lastWall !== null) {
      render(Math.min(S.end, t + (now - lastWall) / 1000 * parseFloat(speed.value)));
    }
    lastWall = now;
    if (t >= S.end) setPlaying(false);
    else raf = requestAnimationFrame(tick);
  }

  function displayMode() {
    grid.hidden = !all;
    q(".inspector").hidden = all;
    cardEl.hidden = !capture;
    view.setAttribute("aria-pressed", all);
    view.innerHTML = all ? icon("code") + " Single stream" : icon("grid") + " All streams";
    q(".snote").textContent = "Cyan indicates reading, blue indicates writing and green indicates completion.";
    focusAgent(selected);
  }

  async function select(sid) {
    if (!scenes.includes(sid)) return;
    const seq = ++ticket;
    const resume = playing || (S && t >= S.end && !capture && !matchMedia("(prefers-reduced-motion: reduce)").matches);
    cancelAnimationFrame(raf);
    S = null;
    view.disabled = true;
    root.querySelectorAll(".tabs button").forEach(b => b.setAttribute("aria-pressed", b.dataset.s === sid));
    const message = q(".message");
    message.textContent = "Loading token trace…";
    message.hidden = false;
    q(".player").hidden = true;
    try {
      if (!cache[sid]) cache[sid] = await BMX.api(`/api/runs/${encodeURIComponent(run.id)}/trace/${sid}`);
    } catch {
      if (seq === ticket) {
        message.innerHTML = 'Trace unavailable. <button class="btn">Try again</button>';
        message.querySelector("button").onclick = () => select(sid);
      }
      return;
    }
    if (seq !== ticket) return;
    const m = run.scenes[sid];
    S = build(cache[sid], m);
    message.hidden = true;
    q(".player").hidden = false;
    view.disabled = false;
    t = capture ? -0.6 : 0;
    selected = 0;
    track.max = S.end;
    K("dur").textContent = S.end.toFixed(1) + " s";
    if (capture) card(sid, m);
    else summary.innerHTML = `<strong>Run complete</strong><span>${fmt(m.agg_tps)} tok/s total</span>
      <span>${BMX.fmt1(m.per_agent_tps)} tok/s per agent</span><span>${BMX.ttft(m.ttft_median_s)} to first token</span>
      <span>${m.tok_per_joule != null ? (+m.tok_per_joule).toFixed(2) + " tok/J" : ""}</span>`;
    displayMode();
    if (opts.onScene) opts.onScene(sid, m);
    setPlaying(!!resume);
  }

  q(".tabs").onclick = e => {
    const b = e.target.closest("button");
    if (b && b.getAttribute("aria-pressed") !== "true") select(b.dataset.s);
  };
  agent.onchange = () => focusAgent(Number(agent.value));
  view.onclick = () => { all = !all; displayMode(); };
  play.onclick = () => { if (t >= S.end) render(0); setPlaying(!playing); };
  q('[data-a="again"]').onclick = () => { render(0); setPlaying(true); };
  track.oninput = () => { render(Number(track.value)); lastWall = null; };
  if (!capture) {
    new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      schedule();
    }).observe(root);
    document.addEventListener("visibilitychange", schedule);
  }
  function start() {
    if (!S || capture) return;
    if (t >= S.end) render(0);
    setPlaying(true);
  }
  return {select, render, start, duration: () => S?.dur, scenes, ready: select(first)};
};
})();
