// Chart behaviour on top of the server-drawn SVG: point at a line, a name, a bar or a table row and that setup goes
// ink, its values at every load appear in the readout line above the chart. The server draws everything; this only
// toggles classes and writes text.

const DEFAULT_AGENTS = [1, 8, 16, 32, 64];
const nf = (v, d = 0) => v.toLocaleString('en-GB', { minimumFractionDigits: d, maximumFractionDigits: d });
const FORMAT = {
  agg_tps: (v) => nf(v, v >= 100 ? 0 : 1),
  per_agent_tps: (v) => nf(v, v >= 100 ? 0 : 1),
  ttft_median_s: (v) => (v < 1 ? `${nf(v * 1000)} ms` : `${nf(v, v >= 10 ? 1 : 2)} s`),
  itl_p95_ms: (v) => nf(v, 1), itl_p99_ms: (v) => nf(v, 1),
  tok_per_joule: (v) => nf(v, 2),
};
const UNIT = { agg_tps: 'tok/s in total', per_agent_tps: 'tok/s for each agent', ttft_median_s: 'to the first token', tok_per_joule: 'tok/J',
  itl_p95_ms: 'P95 inter-token latency (ms)', itl_p99_ms: 'P99 inter-token latency (ms)' };

// The hint under no focus: worded for a mouse (point) and for a finger (tap); css shows the one that fits the device.
function hint() {
  const wrap = Object.assign(document.createElement('span'), { className: 'at-l hint' });
  wrap.append(
    Object.assign(document.createElement('span'), { className: 'h-fine', textContent: 'Point at a line or a row to read its values.' }),
    Object.assign(document.createElement('span'), { className: 'h-touch', textContent: 'Tap a line to read its values.' }),
  );
  return wrap;
}

export function initChart(host) {
  let sticky = null, setup = null;
  const $ = (sel) => [...host.querySelectorAll(sel)];

  function readout(id) {
    const fig = host.querySelector('.sc');
    const out = host.querySelector('.sc-readout');
    if (!fig || !out) return;
    const metric = fig.dataset.metric;
    const ser = fig.querySelector(`.sc-svg.lin .ser[data-run="${id}"]`);
    out.replaceChildren();
    if (!ser) {
      out.append(hint());
      return;
    }
    const pts = Object.fromEntries((ser.dataset.pts || '').split(' ').filter(Boolean).map((p) => p.split(':')).map(([a, v]) => [a, parseFloat(v)]));
    const cur = host.querySelector('.ruler a.stop[aria-current]')?.dataset.scene;
    const curAgents = cur && /^c\d+$/.test(cur) ? parseInt(cur.slice(1), 10) : null;
    const name = document.createElement('b');
    name.textContent = ser.dataset.name;
    out.append(name, Object.assign(document.createElement('span'), { className: 'at-l', textContent: UNIT[metric] || '' }));
    const agents = [...fig.querySelectorAll('.sc-svg.lin .gx[data-at]')].map((g) => Number(g.dataset.at)).filter((n) => Number.isFinite(n));
    for (const a of (agents.length ? agents : DEFAULT_AGENTS)) {
      const wrap = document.createElement('span');
      const l = Object.assign(document.createElement('span'), { className: 'at-l' + (a === curAgents ? ' on' : ''), textContent: a >= 1000 ? `${Math.round(a / 1000)}K ` : `${a} ` });
      const v = Object.assign(document.createElement('span'), { className: 'v', textContent: a in pts ? FORMAT[metric](pts[a]) : metric.startsWith('itl_') ? 'N/A' : 'not run' });
      wrap.append(l, v);
      out.append(wrap);
    }
  }

  function focus(id) {
    const fig = host.querySelector('.sc');
    fig?.classList.toggle('has-focus', !!id);
    $('[data-run]').forEach((el) => el.classList.toggle('is-focus', !!id && el.dataset.run === id));
    if (fig) readout(id);
  }

  const idOf = (t) => t.closest?.('[data-run]')?.dataset.run || null;
  const inScope = (t) => t.closest?.('.sc-svg, .sc-end, tbody tr, .bars li');
  host.addEventListener('pointerover', (e) => {
    if (e.pointerType === 'touch' || !inScope(e.target)) return;
    focus(idOf(e.target) || sticky);
  });
  host.addEventListener('pointerout', (e) => {
    if (e.pointerType === 'touch' || !inScope(e.target)) return;
    if (inScope(e.relatedTarget || document.body) && idOf(e.relatedTarget) === idOf(e.target)) return;
    focus(sticky);
  });
  host.addEventListener('focusin', (e) => { if (e.target.closest?.('tbody tr')) focus(idOf(e.target)); });
  host.addEventListener('focusout', (e) => { if (e.target.closest?.('tbody tr')) focus(sticky); });
  // Expose overlapping lines to keyboard and touch users as well.
  function pin(id) {
    sticky = id;
    const control = host.querySelector('[data-curve]');
    if (control) {
      control.value = sticky || '';
      setup = id && host.querySelector('tr[data-run="' + CSS.escape(id) + '"]')?.dataset.setup;
    }
    focus(sticky);
  }
  host.addEventListener('change', (e) => {
    if (e.target.matches('[data-curve]')) pin(e.target.value || null);
  });
  host.addEventListener('click', (e) => {
    if (e.target.closest('.speed-inspect, .ruler, .speed-metric, .speed-results, .filters')) return;
    const hit = e.target.closest('.sc-svg .ser, .sc-end');
    if (hit) pin(sticky === hit.dataset.run ? null : hit.dataset.run);
    else if (!e.target.closest('tbody tr')) pin(null);
  });
  host.addEventListener('bmx:swap', () => {
    // On a best-run board a different run can represent this setup at the next load.
    if (sticky && setup && host.dataset.best === '1') {
      sticky = host.querySelector('tr[data-setup="' + CSS.escape(setup) + '"]')?.dataset.run || sticky;
    }
    pin(sticky && host.querySelector('.ser[data-run="' + CSS.escape(sticky) + '"]') ? sticky : null);
  });
  focus(null);
  return { focus };
}
