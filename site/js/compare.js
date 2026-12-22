// Compare page: link a run's column, key and chart line to each other, the add list, the extra rows. All of it is optional;
// the page is complete without this file.

const host = document.querySelector('.cmp');
if (host) {
  const charts = [...host.querySelectorAll('.sc')];

  // ---- point at a run anywhere (key, column head, chart line or label) and it lights up everywhere
  function focus(id) {
    host.querySelectorAll('[data-run]').forEach((el) => el.classList.toggle('is-focus', !!id && el.dataset.run === id));
    charts.forEach((c) => c.classList.toggle('has-focus', !!id));
  }
  const idOf = (t) => t.closest?.('[data-run]')?.dataset.run || null;
  host.addEventListener('pointerover', (e) => { if (e.pointerType !== 'touch') focus(idOf(e.target)); });
  host.addEventListener('pointerout', (e) => { if (e.pointerType !== 'touch' && idOf(e.relatedTarget || document.body) !== idOf(e.target)) focus(null); });
  host.addEventListener('focusin', (e) => focus(idOf(e.target)));
  host.addEventListener('focusout', () => focus(null));

  // ---- extra measurements: the table shows the five that matter, a button adds the rest
  const table = document.getElementById('cmp-t');
  const more = document.getElementById('more-btn');
  if (table && more) {
    more.hidden = false;
    more.addEventListener('click', () => {
      const on = table.classList.toggle('all');
      more.setAttribute('aria-pressed', String(on));
      more.textContent = on ? 'Show fewer measurements' : 'Show all measurements';
    });
  }

  // ---- the add list: a filter when it is long, Escape and outside click close it
  const add = document.querySelectorAll('.add');
  add.forEach((d) => {
    const list = d.querySelector('.add-list');
    const items = [...list.querySelectorAll('li')];
    if (items.length > 8) {
      const label = Object.assign(document.createElement('label'), { className: 'add-find' });
      const cap = Object.assign(document.createElement('span'), { textContent: 'Search by model, engine, hardware or submitter' });
      const input = Object.assign(document.createElement('input'), { type: 'search', autocomplete: 'off', spellcheck: false });
      const none = Object.assign(document.createElement('p'), { className: 'add-none', textContent: 'No setup matches.', hidden: true });
      label.append(cap, input);
      list.before(label);
      list.after(none);
      input.addEventListener('input', () => {
        const q = input.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
        let n = 0;
        items.forEach((li) => {
          const hay = li.querySelector('a').dataset.find || '';
          const show = q.every((w) => hay.includes(w));
          li.hidden = !show;
          if (show) n++;
        });
        none.hidden = n > 0;
      });
      d.addEventListener('toggle', () => { if (d.open && matchMedia('(hover:hover)').matches) input.focus(); });
    }
    d.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && d.open && !d.closest('.empty-state')) { d.open = false; d.querySelector('summary').focus(); }
    });
  });
  document.addEventListener('click', (e) => {
    add.forEach((d) => { if (d.open && !d.contains(e.target) && !d.closest('.empty-state')) d.open = false; });
  });
}
