// Shared helpers and chrome for benchmaxxing.io. Every string from the API is set with textContent or esc().
"use strict";
const BMX = window.BMX = window.BMX || {};
BMX.fmt = n => (n == null || isNaN(n)) ? "–" : Math.round(n).toLocaleString("en-US");
BMX.fmt1 = n => (n == null || isNaN(n)) ? "–" : (+n).toLocaleString("en-US", {maximumFractionDigits: 1, minimumFractionDigits: 1});
BMX.esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
BMX.ttft = s => s == null ? "–" : s < 1 ? BMX.fmt(s * 1000) + " ms" : (+s).toFixed(2) + " s";
BMX.date = t => new Date(t * 1000).toISOString().slice(0, 10);
BMX.model = id => { const s = String(id || ""); return s.includes("/") ? s.split("/").slice(1).join("/") : s; };
BMX.api = async (path, opts) => {
  const r = await fetch(path, opts);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail || j.error || ("HTTP " + r.status));
  return j;
};
BMX.SCENES = [
  ["c1", "1 agent"], ["c8", "8 agents"], ["c16", "16 agents"], ["c32", "32 agents"], ["c64", "64 agents"],
  ["ctx32k", "16 × 32K context"], ["ctx128k", "125K context"],
];
BMX.sceneName = id => (BMX.SCENES.find(s => s[0] === id) || [id, id])[1];
BMX.runHref = id => "/run/" + encodeURIComponent(id);

const icons = {
  arrow: "M4 12h16m-6-6 6 6-6 6",
  external: "M5 19 19 5M6 5h13v13",
  down: "M12 4v16m-6-6 6 6 6-6",
  plus: "M12 4v16M4 12h16",
  sort: "M8 20V4l-4 4m12-4v16l4-4",
  chevron: "m6 9 6 6 6-6",
  play: "M6 4v16l14-8Z",
  pause: "M7 5v14M17 5v14",
  again: "M3 12a9 9 0 1 0 3-6.7L3 8m0-6v6h6",
  check: "m6 12 4 4 8-8",
  menu: "M3 7h18M3 17h18",
  moon: "M20.9 13.35A9 9 0 0 1 10.65 3.1 9 9 0 1 0 20.9 13.35Z",
  sun: "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5",
  grid: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  code: "m7 7-5 5 5 5m10 0 5-5-5-5m-3-14L10 21",
  wave: "M2 10v4m4-9v14m4-11v8m4-14v20m4-15v10m4-7v4",
};
BMX.icon = name => `<svg class="icon" aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" fill="${name === "play" ? "currentColor" : "none"}" stroke-width="${name === "pause" ? 4 : 1.85}" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[name]}"/></svg>`;
BMX.goodScene = s => BMX.SCENES.some(([id]) => s === id);
BMX.badge = status => `<span class="badge ${BMX.esc(status)}">${status === "verified" ? BMX.icon("check") : ""}${BMX.esc(status)}</span>`;
BMX.replayLink = (id, scene) => BMX.runHref(id) + "?scene=" + encodeURIComponent(scene);
BMX.scenes = (current, list = BMX.SCENES) => list.map(([id, name]) =>
  `<button type="button" data-s="${id}" aria-pressed="${current === id}">${name.replace(/^(\d+) (agents?)$/, '<span>$1</span> $2')}</button>`).join("");

function siteChrome() {
  const here = location.pathname.replace(/\.html$/, "").replace(/\/$/, "") || "/";
  const link = (h, t, cls = "") => `<a href="${h}" class="${cls}"${here === h ? ' aria-current="page"' : ""}>${t}</a>`;
  const brand = `<a href="/" class="mark" aria-label="Benchmaxxing home"><img src="/favicon.svg?v=130" width="38" height="30" alt="">Benchmaxxing</a>`;
  const github = "https://github.com/puretensor/benchmaxxing";
  const hd = document.createElement("header");
  hd.className = "top";
  hd.innerHTML = `<div class="wrap">${brand}
    <nav aria-label="Main">
      <button type="button" id="navToggle" aria-label="Navigation" popovertarget="navLinks" aria-controls="navLinks">${BMX.icon("menu")}</button>
      <div id="navLinks">${link("/", "Overview")}${link("/board", "Leaderboard")}${link("/results", "Results")}${link("/method", "Methodology")}
        <a class="github" href="${github}"><img src="/assets/github.svg" width="19" height="19" alt="">GitHub ${BMX.icon("external")}</a>
      </div>
    </nav>
    <button type="button" id="themeToggle" aria-label="Dark mode">${BMX.icon("moon")}${BMX.icon("sun")}</button>
    ${link("/submit", BMX.icon("plus") + '<span>Submit<span class="submit-detail"> a run</span></span>', "btn dark")}
  </div>`;
  document.body.prepend(hd);
  BMX.bindTheme(hd.querySelector("#themeToggle"));
  const links = hd.querySelector("#navLinks"), toggle = hd.querySelector("#navToggle");
  const narrow = matchMedia("(max-width: 61rem)");
  const popover = "popover" in HTMLElement.prototype;
  function setup() {
    links.toggleAttribute("popover", narrow.matches && popover);
    if (!popover) {
      links.hidden = narrow.matches;
      toggle.setAttribute("aria-expanded", String(!links.hidden));
    }
  }
  setup();
  narrow.addEventListener("change", setup);
  if (!popover) toggle.onclick = () => {
    links.hidden = !links.hidden;
    toggle.setAttribute("aria-expanded", String(!links.hidden));
  };
  const ft = document.createElement("footer");
  ft.innerHTML = `<div class="wrap"><div>${brand}<span>By <a href="https://puretensor.ai">PureTensor</a></span></div>
    <div>${link("/board","Leaderboard")}${link("/results","Results")}${link("/method","Methodology")}${link("/submit","Submit a run")}
    ${link("/bmx.py","bmx.py")}${link(github,"GitHub")}${link(github+"/issues","Issues")}</div></div>`;
  document.body.append(ft);
}
if (new URLSearchParams(location.search).has("capture") && document.querySelector("#replay")) document.body.classList.add("cap");
else siteChrome();

function modelLogo(hfId) {
  const owner = String(hfId).split("/")[0].toLowerCase();
  const logo = owner === "deepseek-ai" ? "deepseek" : owner === "qwen" ? "qwen" : null;
  return logo ? `<img width="29" height="29" alt="" src="/assets/${logo}-color.svg">` :
    `<span class="model-icon">${BMX.icon("grid")}</span>`;
}

BMX.boardTable = (rows, {compact = false, sort = "agg_tps"} = {}) => {
  if (!rows.length) return '<div class="empty">No matching runs. Try another workload or <a href="/submit">submit a run</a>.</div>';
  const {fmt, esc, icon} = BMX;
  const peak = Math.max(1, ...rows.map(r => r.metrics.agg_tps));
  const heading = (label, field) => `<th scope="col"${sort === field ? ' aria-sort="' + (field === "ttft" ? "ascending" : "descending") + '"' : ""}>${label}${sort === field ? icon("down") : ""}</th>`;
  return `<table class="results ${compact ? "compact" : "detailed"}">
    <thead><tr><th scope="col" class="rank">Rank</th><th scope="col" class="l">Model</th><th scope="col" class="l">Hardware</th>
    ${heading("Total tok/s", "agg_tps")}${heading("Per agent", "per_agent_tps")}${heading("First token", "ttft")}
    ${compact ? "" : '<th scope="col">Peak read</th>' + heading("tok/J", "efficiency")}
    <th scope="col">Status</th><th scope="col"><span class="sr">Replay</span></th></tr></thead><tbody>` +
    rows.map((r, i) => {
      const m = r.metrics, href = BMX.replayLink(r.id, r.scene);
      const name = esc(BMX.model(r.hf_id));
      const hardware = esc(r.hardware).replace(/^(\d+)x /, "$1× ").replace(/ Workstation Edition$/, "");
      const info = [r.quant, r.engine, compact ? "" : r.engine_version].filter(Boolean).map(esc).join(" · ");
      return `<tr class="link" data-href="${href}">
        <td class="rank">${String(i + 1).padStart(2,"0")}</td>
        <th class="l model" scope="row"><a href="${href}">${modelLogo(r.hf_id)}<span>${name}<small>${info}</small></span></a></th>
        <td class="l hw" title="${esc(r.hardware)}">${hardware}${compact ? "" : `<small>@${esc(r.handle)} · ${BMX.date(r.created)}</small>`}</td>
        <td data-label="Total tok/s" class="t"><div class="throughput"><span class="meter"><i style="width:${100 * m.agg_tps / peak}%"></i></span>${fmt(m.agg_tps)}</div></td>
        <td data-label="Per agent">${BMX.fmt1(m.per_agent_tps)}</td><td data-label="First token">${BMX.ttft(m.ttft_median_s)}</td>
        ${compact ? "" : `<td data-label="Peak read">${fmt(m.peak_prefill_tps)}</td><td data-label="tok/J">${m.tok_per_joule != null ? (+m.tok_per_joule).toFixed(2) : "–"}</td>`}
        <td class="status">${BMX.badge(r.status)}</td>
        <td class="replay-cell"><a class="replay-btn" href="${href}" aria-label="Replay ${name}">${icon("play")}Replay</a></td>
      </tr>`;
    }).join("") + "</tbody></table>";
};
document.addEventListener("click", ev => {
  const tr = ev.target.closest("tr.link");
  if (tr && !ev.target.closest("a") && !window.getSelection().toString()) location.href = tr.dataset.href;
});
