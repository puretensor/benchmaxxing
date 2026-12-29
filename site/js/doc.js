// Documents: mark the contents entry of the section being read. The page works without this.
const links = [...document.querySelectorAll('.toc a[href^="#"]')];
const byId = new Map(links.map((a) => [a.hash.slice(1), a]));
const sections = [...byId.keys()].map((id) => document.getElementById(id)).filter(Boolean);

function mark(id) {
  for (const a of links) {
    if (byId.get(id) === a) a.setAttribute('aria-current', 'location');
    else a.removeAttribute('aria-current');
  }
}

if (sections.length && 'IntersectionObserver' in window) {
  const seen = new Set();
  const last = sections[sections.length - 1];
  let atEnd = false;
  function update() {
    const current = atEnd ? last : sections.find((s) => seen.has(s.id));
    if (current) mark(current.id);
  }
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) (e.isIntersecting ? seen.add(e.target.id) : seen.delete(e.target.id));
    update();
  }, { rootMargin: '-10% 0px -60% 0px' });
  sections.forEach((s) => io.observe(s));
  // A short final guide section can be entirely below the reading band even at the scroll limit.
  if (last.closest('.speed-doc')) {
    new IntersectionObserver(([entry]) => {
      atEnd = entry.intersectionRatio >= 1;
      update();
    }, { threshold: 1 }).observe(last);
  }
  if (location.hash && byId.has(location.hash.slice(1))) mark(location.hash.slice(1));
}
