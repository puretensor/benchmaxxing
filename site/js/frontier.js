// One immutable snapshot underlies the charts, the server table and the CSV.
const $ = id => document.getElementById('fr-' + id);
const root = document.querySelector('[data-frontier]');
const { rows, sizes, domains } = JSON.parse(root.dataset.frontier);
const panels = { f1: 'Frontier-1', f2: 'Frontier-2' };
const metrics = { score: 'First-pass accuracy', tokens: 'Output tokens per question', cutoff: 'Cutoff rate' };
const number = n => Math.round(n).toLocaleString('en-US');
const pct = n => n.toFixed(2) + '%';
const ci = s => s.ci.map(x => x.toFixed(2)).join('–') + '%';
const config = r => r.name + ' · ' + r.variant;
const subset = p => rows.filter(r => r[p]);
const node = (tag, cls, text) => {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text !== undefined) el.textContent = text;
  return el;
};
const span = (cls, text) => node('span', cls, text);
const tabs = root.querySelectorAll('[data-panel]');
const selectors = root.querySelectorAll('[data-focus-panel]');
let mode = 'both', focus = 'f2';
let [current, second] = subset(focus);
let first = current;

function measure(r, p, metric) {
  if (metric === 'tokens') return r[p].tokens / sizes[p];
  return 100 * r[p][metric === 'score' ? 'correct' : 'length'] / sizes[p];
}

function bars() {
  const metric = $('metric').value;
  const tokens = metric === 'tokens';
  const tests = mode === 'both' ? ['f1', 'f2'] : [mode];
  const shown = subset(tests.at(-1));
  const max = tokens ? Math.ceil(Math.max(...shown.flatMap(r =>
    tests.map(p => measure(r, p, metric)))) / 4000) * 4000 : 100;
  const count = tests.reduce((sum, p) => sum + sizes[p], 0);
  $('coverage').textContent = [shown.length + ' configurations', count + ' questions', domains.length + ' domains'].join('  ·  ');
  $('chart-h').textContent = metrics[metric];
  $('key').replaceChildren(...tests.map(p => {
    const key = span('fr-key-item ' + p, panels[p]);
    key.append(span('', sizes[p] + ' questions'));
    return key;
  }));
  const axis = node('div', 'fr-axis');
  axis.setAttribute('aria-hidden', 'true');
  for (let i = 0; i <= 4; i++) {
    axis.append(span('', tokens ? (i ? max * i / 4000 + 'k' : '0') : i * 25 + '%'));
  }
  const plot = $('bars');
  plot.replaceChildren(axis);
  for (const row of shown) {
    const button = node('button', 'fr-row');
    button.type = 'button';
    button.setAttribute('aria-pressed', String(current === row));
    button.setAttribute('aria-controls', 'fr-outcome');
    const label = span('fr-name', row.name);
    label.append(span('fr-variant', row.variant + ' · ' + row.profile));
    const tracks = span('fr-tracks'), values = span('fr-values');
    for (const p of tests) {
      const v = measure(row, p, metric);
      const bar = span('fr-fill ' + p);
      bar.style.width = v * 100 / max + '%';
      const value = span(p, tokens ? number(v) : pct(v));
      value.prepend(span('sr', panels[p] + ' '));
      tracks.append(bar);
      values.append(value);
    }
    button.append(label, tracks, values);
    button.addEventListener('click', () => {
      plot.querySelector('[aria-pressed=true]').setAttribute('aria-pressed', 'false');
      button.setAttribute('aria-pressed', 'true');
      current = row;
      breakdown();
    });
    plot.append(button);
  }
  $('hint').textContent = 'Select a row to inspect its answers. ' + (tokens ?
    'Counts include reasoning and capped responses.' : metric === 'cutoff' ?
      'Cutoffs reached the 32,768-token limit.' : 'Thinking settings vary by model.');
}

function breakdown() {
  const s = current[focus], n = sizes[focus];
  const title = node('h3', '', current.name);
  title.id = 'fr-current';
  const profile = node('p', 'fr-detail', current.variant + ' · ' + current.profile);
  const score = node('p', 'fr-score', pct(100 * s.correct / n));
  score.append(span('', s.correct + ' / ' + n + ' correct'));
  const grid = node('div', 'fr-waffle ' + focus);
  grid.setAttribute('aria-hidden', 'true');
  const legend = node('dl', 'fr-outcomes');
  for (const [key, text, count] of [
    ['pass', 'Correct', s.correct], ['cap', 'Token limit', s.length],
    ['miss', 'Wrong answer', s.wrong], ['invalid', 'Invalid format', s.invalid]
  ]) {
    if (key === 'invalid' && !count) continue;
    for (let i = 0; i < count; i++) grid.append(span(key));
    legend.append(node('dt', key, text), node('dd', '', count));
  }
  const interval = node('p', 'fr-ci', '95% interval');
  interval.append(span('', ci(s)));
  $('outcome').replaceChildren(title, profile, score, grid, legend, interval);
}

function heatmap() {
  const n = sizes[focus] / domains.length;
  $('heat-note').textContent = n + ' questions per domain. Each answer is worth ' + 100 / n + ' percentage points.';
  const head = node('thead'), body = node('tbody'), labels = head.insertRow();
  for (const [name, full] of [['Configuration', ''], ...domains]) {
    const th = node('th', '', name);
    th.scope = 'col';
    th.title = full;
    labels.append(th);
  }
  for (const r of subset(focus)) {
    const tr = body.insertRow();
    const th = node('th', '', r.name);
    th.append(span('', r.variant + ' · ' + r.profile));
    th.scope = 'row';
    tr.append(th);
    r[focus].domains.forEach((value, i) => {
      const fraction = value / n;
      const cell = tr.insertCell();
      const label = [config(r), domains[i][1], value + ' of ' + n + ' correct'].join(' · ');
      const b = node('button', fraction >= 0.75 ? 'fr-rich' : '', 100 * value / n + '%');
      b.type = 'button';
      b.setAttribute('aria-label', label);
      b.style.setProperty('--level', 100 * fraction + '%');
      b.tabIndex = !body.querySelector('button') ? 0 : -1;
      const show = () => { $('cell-info').textContent = label; };
      b.addEventListener('mouseenter', show);
      b.addEventListener('click', show);
      b.addEventListener('focus', () => {
        body.querySelector('[tabindex="0"]').tabIndex = -1;
        b.tabIndex = 0;
        show();
      });
      b.addEventListener('keydown', e => {
        const offset = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[e.key];
        if (!offset) return;
        e.preventDefault();
        const next = body.rows[tr.sectionRowIndex + offset[0]]?.cells[cell.cellIndex + offset[1]]?.querySelector('button');
        next?.focus({ preventScroll: true });
        next?.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: 'instant' });
      });
      cell.append(b);
    });
  }
  $('heat').replaceChildren(head, body);
  $('cell-info').textContent = 'Hover, tap or use the arrow keys to see exact counts.';
}

function comparison() {
  const n = sizes[focus];
  const table = node('table', 'fr-table');
  const head = table.createTHead().insertRow();
  for (const col of ['Measure', 'A', 'B']) {
    const th = node('th', '', col);
    th.scope = 'col';
    head.append(th);
  }
  const body = table.createTBody();
  function line(label, value) {
    const tr = body.insertRow();
    const th = node('th', '', label);
    th.scope = 'row';
    tr.append(th);
    for (const r of [first, second]) tr.insertCell().textContent = value(r[focus], r);
  }
  line('Variant', (_, r) => r.variant);
  line('Thinking', (_, r) => r.profile);
  line('Correct', s => s.correct + ' / ' + n);
  line('Accuracy', s => pct(100 * s.correct / n));
  line('95% interval', ci);
  line('Token limit', s => s.length);
  line('Tokens per question', s => number(s.tokens / n));
  line('Repeat scores', s => s.repeats.length ? s.repeats.map(x => x + '/' + n).join(', ') : '—');
  $('summary').replaceChildren(table);
  const diff = first[focus].correct - second[focus].correct;
  $('note').textContent = first.profile !== second.profile ?
    'Different thinking profiles. Compare these results descriptively.' :
    (diff ? (diff > 0 ? 'A' : 'B') + ' solved ' + Math.abs(diff) + ' more ' +
      (Math.abs(diff) === 1 ? 'question' : 'questions') + ' on the first pass.' :
      'Both solved the same number of questions on the first pass.') +
    ' Repeat scores are separate checks on the same questions.';
}

function pairSelectors() {
  for (const [id, chosen] of [['a', first], ['b', second]]) {
    $(id).replaceChildren(...subset(focus).map(r =>
      new Option(config(r) + ' · ' + r.profile, String(rows.indexOf(r)), false, chosen === r)));
  }
  comparison();
}
$('a').addEventListener('change', () => {
  if (rows[$('a').value] === second) second = first;
  first = rows[$('a').value];
  pairSelectors();
});
$('b').addEventListener('change', () => {
  if (rows[$('b').value] === first) first = second;
  second = rows[$('b').value];
  pairSelectors();
});

function render() {
  if (!current[focus] || (mode === 'both' && !current.f2)) current = subset('f2')[0];
  if (!first[focus]) first = subset(focus)[0];
  if (!second[focus] || second === first) second = subset(focus).find(r => r !== first);
  for (const t of tabs) t.setAttribute('aria-pressed', String(t.dataset.panel === mode));
  for (const s of selectors) s.value = focus;
  bars();
  breakdown();
  heatmap();
  pairSelectors();
}
for (const t of tabs) t.addEventListener('click', () => {
  mode = t.dataset.panel;
  focus = mode === 'both' ? 'f2' : mode;
  render();
});
for (const s of selectors) s.addEventListener('change', () => {
  focus = s.value;
  if (mode !== 'both') mode = focus;
  render();
});
$('metric').addEventListener('change', bars);

function reveal() {
  const target = document.getElementById(location.hash.slice(1));
  const drawer = target?.closest('details');
  if (drawer && root.contains(drawer)) {
    drawer.open = true;
    target.scrollIntoView();
  }
}
window.addEventListener('hashchange', reveal);
root.querySelector('.fr-method-link').addEventListener('click', () => { document.getElementById('method').open = true; });
render();
root.querySelector('.fr-dashboard').hidden = false;
$('data').open = false;
reveal();
