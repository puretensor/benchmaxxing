// Method: mark the contents entry of the section being read. The page works without this.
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
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) (e.isIntersecting ? seen.add(e.target.id) : seen.delete(e.target.id));
    const first = sections.find((s) => seen.has(s.id));
    if (first) mark(first.id);
  }, { rootMargin: '-10% 0px -60% 0px' });
  sections.forEach((s) => io.observe(s));
  if (location.hash && byId.has(location.hash.slice(1))) mark(location.hash.slice(1));
}
