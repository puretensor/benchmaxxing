// The one DOM morph the site uses. morph(a, b) makes the live node `a` look like the freshly parsed node `b` while
// keeping what the visitor is doing: elements are matched by id or by data-run so they keep focus, scroll position,
// open <details> and text being typed; everything else is matched by position and tag.
// Used by board.js and run.js, which fetch the URL a reload would load and morph the regions marked data-morph.

// True while a morph answers history (Back or Forward): the address says what the page is, so even a field the visitor is
// in takes the server's value.
let force = false;

// Attributes the page changes itself and the server never sends.
const SKIP_ATTR = new Set(['open', 'data-wired']);

const keyOf = (n) => (n.nodeType === 1 ? n.id || (n.dataset?.run ? `${n.localName}:${n.dataset.run}` : null) : null);

function morphAttrs(a, b) {
  for (const { name } of [...a.attributes]) if (!b.hasAttribute(name) && !SKIP_ATTR.has(name)) a.removeAttribute(name);
  for (const { name, value } of [...b.attributes]) {
    if (SKIP_ATTR.has(name)) continue;
    if (a.getAttribute(name) !== value) a.setAttribute(name, value);
  }
}

function morphChildren(a, b) {
  const old = [...a.childNodes];
  const byKey = new Map();
  for (const n of old) { const k = keyOf(n); if (k) byKey.set(k, n); }
  const used = new Set();
  let cursor = 0;
  let ref = a.firstChild;
  for (const nn of [...b.childNodes]) {
    const k = keyOf(nn);
    let match = null;
    if (k) match = byKey.get(k) || null;
    else {
      while (cursor < old.length) {
        const c = old[cursor];
        if (!used.has(c) && !keyOf(c) && c.nodeType === nn.nodeType && c.localName === nn.localName) { match = c; break; }
        cursor++;
      }
    }
    if (match && !used.has(match)) {
      used.add(match);
      if (match === ref) ref = ref.nextSibling;
      else if (match.contains(document.activeElement)) ref = match.nextSibling;   // moving a node that holds focus would drop the focus
      else a.insertBefore(match, ref);
      morph(match, nn);
    } else {
      a.insertBefore(document.importNode(nn, true), ref);
    }
  }
  for (const n of old) if (!used.has(n) && n.parentNode === a) n.remove();
}

export function morph(a, b) {
  if (a.nodeType === 3 || a.nodeType === 8) { if (a.nodeValue !== b.nodeValue) a.nodeValue = b.nodeValue; return; }
  morphAttrs(a, b);
  const tag = a.localName;
  if (tag === 'input') {
    // a ticked compare box belongs to the visitor (data-pick); every other control follows the server unless it has focus
    if (a.type === 'checkbox' && !a.hasAttribute('data-pick')) a.checked = b.hasAttribute('checked');
    else if (a.type !== 'checkbox' && (force || document.activeElement !== a)) a.value = b.getAttribute('value') ?? '';
    return;
  }
  morphChildren(a, b);
  if (tag === 'select' && (force || document.activeElement !== a)) {
    const sel = [...b.options].find((o) => o.hasAttribute('selected'));
    a.value = sel ? sel.value : '';
  }
}

// Morph every region of `doc` marked data-morph into the matching (same id) region of the live document.
export function morphRegions(doc, { history = false } = {}) {
  force = history;
  try {
    for (const next of doc.querySelectorAll('[data-morph]')) {
      const cur = next.id && document.getElementById(next.id);
      if (cur) morph(cur, next);
    }
  } finally {
    force = false;
  }
}
