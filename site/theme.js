// Apply the preference before first paint, including on direct links to a run.
(() => {
  const key = "bmx-theme";
  const system = matchMedia("(prefers-color-scheme: dark)");
  const root = document.documentElement;
  const BMX = window.BMX = window.BMX || {};
  let preference, button;

  function apply() {
    const dark = preference ? preference === "dark" : system.matches;
    root.dataset.theme = dark ? "dark" : "light";
    if (button) {
      button.setAttribute("aria-pressed", String(dark));
      button.title = dark ? "Switch to light mode" : "Switch to dark mode";
    }
  }

  function restore() {
    try {
      const saved = localStorage.getItem(key);
      preference = saved === "dark" || saved === "light" ? saved : null;
    } catch { /* Storage is optional. */ }
    apply();
  }

  BMX.bindTheme = toggle => {
    button = toggle;
    button.onclick = () => {
      preference = root.dataset.theme === "dark" ? "light" : "dark";
      apply();
      try { localStorage.setItem(key, preference); } catch { /* Keep this page's choice. */ }
    };
    apply();
  };

  restore();
  system.addEventListener("change", apply);
  window.addEventListener("storage", e => { if (e.key === key || e.key === null) restore(); });
  window.addEventListener("pageshow", e => { if (e.persisted) restore(); });
})();
