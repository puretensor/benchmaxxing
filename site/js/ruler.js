// The ruler: stops are real links. Here they also take the arrow keys and can be dragged.
// Releasing after a drag clicks the nearest stop, so a page that intercepts links (the board) swaps in place
// and any other page simply navigates.

const stopsOf = (ruler) => [...ruler.querySelectorAll('a.stop')];
const wired = new WeakSet();   // not an attribute: a morph must never make a wired ruler look new

// The dotted vertical gridline at the chosen load would show through the accent reading line, so it is hidden there.
// The server marks it for the load it renders; this follows the line while it is dragged.
function markGrid(box, agents) {
  box.querySelectorAll('.gx').forEach((g) => g.classList.toggle('is-at', agents !== null && Number(g.dataset.at) === agents));
}
const agentsOf = (stop) => (/^c\d+$/.test(stop?.dataset.scene || '') ? parseInt(stop.dataset.scene.slice(1), 10) : null);
const num = (el, name) => parseFloat(el.style.getPropertyValue(name));

export function initRuler(scope = document) {
  scope.querySelectorAll('.ruler').forEach((ruler) => {
    if (wired.has(ruler)) return;
    wired.add(ruler);
    const box = ruler.closest('.instrument');

    // Arrow keys move focus between stops; Enter or Space on a link is the browser's own.
    ruler.addEventListener('keydown', (e) => {
      if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End'].includes(e.key)) return;
      const stops = stopsOf(ruler);
      const i = stops.indexOf(document.activeElement);
      if (i < 0) return;
      const j = e.key === 'Home' ? 0 : e.key === 'End' ? stops.length - 1
        : Math.max(0, Math.min(stops.length - 1, i + (e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 1)));
      e.preventDefault();
      stops[j].focus();
    });

    // Dragging: the reading line follows the pointer between stops, releasing picks the nearest one.
    let drag = null, stoppedAt = -1e9;
    ruler.addEventListener('click', (ev) => {
      if (performance.now() - stoppedAt < 350) { ev.stopPropagation(); ev.preventDefault(); }
    }, true);
    const nearest = (x) => {
      let best = null, bd = Infinity;
      for (const s of stopsOf(ruler)) {
        const r = s.getBoundingClientRect();
        const d = Math.abs(x - (r.left + r.width / 2));
        if (d < bd) { bd = d; best = s; }
      }
      return best;
    };
    const show = (stop) => {
      if (!box) return;
      ruler.querySelectorAll('.is-near').forEach((n) => n.classList.remove('is-near'));
      stop.classList.add('is-near');
      const x = num(stop, '--x'), xo = num(stop, '--xo');
      if (!Number.isNaN(xo)) {
        box.dataset.kind = 'agents';
        box.style.setProperty('--at-n', x);
        box.style.setProperty('--at-o', xo);
      } else {
        box.dataset.kind = 'context';
      }
      markGrid(box, agentsOf(stop));
    };
    ruler.addEventListener('pointerdown', (e) => {
      if (e.button !== 0 || (e.pointerType === 'mouse' && e.detail > 1)) return;
      drag = { x: e.clientX, id: e.pointerId, moved: false, kind: box?.dataset.kind, n: box?.style.getPropertyValue('--at-n'), o: box?.style.getPropertyValue('--at-o') };
    });
    ruler.addEventListener('pointermove', (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      if (!drag.moved) {
        if (Math.abs(e.clientX - drag.x) < 6) return;
        drag.moved = true;
        ruler.setPointerCapture(e.pointerId);
        box?.classList.add('is-dragging');
      }
      show(nearest(e.clientX));
    });
    const end = (e, cancel) => {
      if (!drag || e.pointerId !== drag.id) return;
      const d = drag;
      drag = null;
      if (!d.moved) return;
      box?.classList.remove('is-dragging');
      ruler.querySelectorAll('.is-near').forEach((n) => n.classList.remove('is-near'));
      const stop = cancel ? null : nearest(e.clientX);
      if (!stop || stop.hasAttribute('aria-current')) {
        if (box) {
          box.dataset.kind = d.kind; box.style.setProperty('--at-n', d.n); box.style.setProperty('--at-o', d.o);
          markGrid(box, agentsOf(ruler.querySelector('a.stop[aria-current]')));
        }
        return;
      }
      stop.click();
      stoppedAt = performance.now();   // the click that ends a drag must not also fire on what is under the pointer
    };
    ruler.addEventListener('pointerup', (e) => end(e, false));
    ruler.addEventListener('pointercancel', (e) => end(e, true));
    ruler.addEventListener('dragstart', (e) => e.preventDefault());
  });
}
