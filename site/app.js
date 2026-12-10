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

const LOGO = '<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M7 24V8h4v16zm7 0V13h4v11zm7 0V4h4v20z" fill="#ffb547"/></svg>';
function chrome() {
  const here = location.pathname.replace(/\.html$/, "").replace(/\/$/, "") || "/";
  const link = (h, t, cls = "") => `<a href="${h}" class="${cls}${here === h ? " on" : ""}">${t}</a>`;
  const hd = document.createElement("header"); hd.className = "top";
  hd.innerHTML = `<div class="wrap"><a class="mark" href="/" aria-label="Benchmaxxing home">${LOGO}BENCHMAXXING</a>
    <nav>${link("/board", "Leaderboard", "keep ")}${link("/method", "Method")}${link("/submit", "Submit a run", "cta ")}</nav></div>`;
  document.body.prepend(hd);
  const ft = document.createElement("footer");
  ft.innerHTML = `<div class="wrap"><span>Benchmaxxing. Inference benchmarks you can watch, and check.</span>
    <span><a href="/method">Method</a> · <a href="/submit">Submit</a> · <a href="/bmx.py">bmx.py</a> · <a href="https://github.com/puretensor/benchmaxxing">GitHub</a> · <a href="https://github.com/puretensor/benchmaxxing/issues">Issues</a> · Run by PureTensor</span></div>`;
  document.body.append(ft);
}
if (!new URLSearchParams(location.search).has("capture")) chrome();
else document.body.classList.add("cap");

// Leaderboard table used on the home page and the board page.
BMX.boardTable = (rows, opts = {}) => {
  if (!rows.length) return `<div class="empty">No runs on this board yet. <a href="/submit">Be the first.</a></div>`;
  const f = BMX.fmt, e = BMX.esc;
  return `<table><thead><tr><th class="l">#</th><th class="l">Model</th><th class="l">Hardware</th><th class="l">Engine</th>
    <th>Total tok/s</th><th>Per agent</th><th>First token</th><th>Peak read</th>${opts.compact ? "" : "<th>tok/J</th><th class=\"l\">By</th><th class=\"l\">Date</th>"}<th class="l">Status</th></tr></thead><tbody>` +
    rows.map((r, i) => { const m = r.metrics;
      return `<tr class="link" data-href="${BMX.runHref(r.id)}"><td class="l rank">${i + 1}</td>
      <td class="l"><div class="m">${e(BMX.model(r.hf_id))}</div><div class="q">${e(r.quant || "")}</div></td>
      <td class="l hw">${e(r.hardware)}</td><td class="l">${e(r.engine || "")}<div class="q">${e(r.engine_version || "")}</div></td>
      <td class="t">${f(m.agg_tps)}</td><td>${f(m.per_agent_tps)}</td><td>${BMX.ttft(m.ttft_median_s)}</td><td class="c">${f(m.peak_prefill_tps)}</td>
      ${opts.compact ? "" : `<td>${m.tok_per_joule != null ? (+m.tok_per_joule).toFixed(2) : "–"}</td><td class="l">${e(r.handle)}</td><td class="l">${BMX.date(r.created)}</td>`}
      <td class="l"><span class="badge ${e(r.status)}">${e(r.status)}</span></td></tr>`; }).join("") + `</tbody></table>`;
};
document.addEventListener("click", ev => { const tr = ev.target.closest("tr.link"); if (tr && !ev.target.closest("a")) location.href = tr.dataset.href; });
