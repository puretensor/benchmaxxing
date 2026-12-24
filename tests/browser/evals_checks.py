"""Run by the system python3 (which has playwright) against a live server: prints one JSON object of what a visitor sees on the
model evaluations pages. test_browser_evals.py starts the server and reads the answer."""
import csv
import io
import json
import sys
import urllib.request

from playwright.sync_api import sync_playwright

B = sys.argv[1].rstrip("/")
STUDIES = ["workday-3", "workday-100", "scheduling", "checkpoint-update", "clients", "wording"]
PAGES = ["/evaluations"] + ["/evaluations/" + s for s in STUDIES]
WIDTHS = (320, 390, 768, 1440)
AXIS_WIDTHS = (320, 390, 480, 600, 768, 1024, 1440)


def watch(pg, errs):
    pg.on("pageerror", lambda e: errs.append("pageerror: %s" % e))
    pg.on("console", lambda m: m.type == "error" and errs.append("console: %s" % m.text))
    pg.on("response", lambda r: r.status >= 400 and errs.append("%d %s" % (r.status, r.url)))


def links_resolve(pg):
    """Ids that the in-page links of the page point at but the page does not have."""
    return pg.evaluate("""() => [...document.querySelectorAll('.ev-toc a[href^="#"], a.figref, #measures a[href^="#"], .ev-sum a[href^="#"], .ev-limits a[href^="#"]')]
        .map(a => a.hash.slice(1)).filter(id => !document.getElementById(id))""")


AXIS_JS = """() => {
  const out = [];
  for (const ax of document.querySelectorAll('svg.ax')) {
    const tbl = ax.closest('table'); const a = ax.getBoundingClientRect();
    if (!a.width || !tbl) continue;
    const ticks = [...ax.querySelectorAll('line')].map(l => l.getBoundingClientRect().left);
    const rows = [...tbl.querySelectorAll('tbody svg.fp')].filter(s => s.getBoundingClientRect().width);
    for (const r of [rows[0], rows[rows.length - 1]].filter(Boolean)) {
      const rb = r.getBoundingClientRect();
      const marks = [...r.querySelectorAll(':scope > line.g, :scope > line.ceil, :scope > line.zero')].map(l => l.getBoundingClientRect().left);
      let worst = 0, matched = 0;
      for (const t of ticks) {
        // the mark that stands for this tick: the one at the same share of the width
        const m = marks.find(m => Math.abs((m - rb.left) / rb.width - (t - a.left) / a.width) < 0.01);
        if (m === undefined) continue;
        matched++; worst = Math.max(worst, Math.abs(t - m));
      }
      out.push({table: tbl.id || tbl.className, axis_w: a.width, row_w: rb.width, dx: Math.abs(a.left - rb.left), worst, matched});
    }
  }
  return out;
}"""


def axis_alignment(b):
    """For every plot table with a scale, how far the row gridlines and the ceiling line are from the nearest scale tick, at each width."""
    res = {}
    for w in AXIS_WIDTHS:
        c = b.new_context(viewport={"width": w, "height": 900}); p = c.new_page()
        for path in PAGES:
            p.goto(B + path); p.wait_for_timeout(250)
            for r in p.evaluate(AXIS_JS):
                res.setdefault("%d%s" % (w, path), []).append(r)
        c.close()
    return res


def get(path):
    with urllib.request.urlopen(B + path) as r:
        return r.read().decode("utf-8"), r.headers


def run(pw):
    b = pw.chromium.launch()
    out = {"errors": [], "overflow": {}, "missing": {}, "toc_counts": {}}
    ctx = b.new_context(viewport={"width": 1440, "height": 900})
    pg = ctx.new_page()
    watch(pg, out["errors"])

    for path in PAGES:
        pg.goto(B + path); pg.wait_for_timeout(500)
        out["missing"][path] = links_resolve(pg)
        out["toc_counts"][path] = pg.locator(".ev-toc a[href^='#']").count()
    for w in WIDTHS:
        c = b.new_context(viewport={"width": w, "height": 800}); p2 = c.new_page(); watch(p2, out["errors"])
        for path in PAGES:
            p2.goto(B + path); p2.wait_for_timeout(300)
            out["overflow"]["%d%s" % (w, path)] = p2.evaluate("document.documentElement.scrollWidth - innerWidth")
        c.close()

    # the contents follow the reader and a click on an entry lands on its section
    pg.goto(B + "/evaluations/clients"); pg.wait_for_timeout(500)
    pg.click(".ev-toc a[href='#limits']"); pg.wait_for_timeout(600)
    out["toc_hash"] = pg.evaluate("location.hash")
    out["toc_current"] = pg.evaluate("(document.querySelector('.ev-toc a[aria-current]')||{}).hash||''")
    out["limits_in_view"] = pg.evaluate("(() => { const r = document.getElementById('limits').getBoundingClientRect(); return r.top < innerHeight && r.bottom > 0 })()")

    # a system picked in one figure is marked in the others, and the mark goes with a second click
    pg.goto(B + "/evaluations/clients"); pg.wait_for_timeout(500)
    btn = "#scores-t tr[data-sys='codex'] th[data-pin] > button.pin"
    out["pin_is_button_in_th"] = pg.locator(btn).count()
    out["th_role"] = pg.locator("#scores-t tr[data-sys='codex'] th[data-pin]").get_attribute("role")
    pg.locator(btn).click()
    out["pin_marked"] = pg.locator("tr.is-pin[data-sys='codex']").count()
    out["pin_bar"] = pg.locator(".ev-pinbar").count()
    pg.keyboard.press("Escape")
    out["escape_cleared"] = pg.locator(".is-pin").count() + pg.locator(".ev-pinbar").count()
    pg.locator(btn).click(); pg.locator(btn).click()
    out["pin_cleared"] = pg.locator(".is-pin").count() + pg.locator(".ev-pinbar").count()

    # keyboard: one Tab stop for the names of the first figure, then the note at a thinking level, then Clear after a pin
    pg.goto(B + "/evaluations/workday-3"); pg.wait_for_timeout(500)
    out["tab_stops"] = pg.evaluate("document.querySelectorAll('button.pin[tabindex=\"0\"]').length")
    out["tab_stops_other_figures"] = pg.evaluate("[...document.querySelectorAll('button.pin')].filter(b => b.tabIndex === 0 && !b.closest('#fig-1')).length")
    pg.locator("#fig-1 button.pin").nth(2).focus(); pg.keyboard.press("Enter")
    pg.keyboard.press("Tab")
    out["note_by_keyboard"] = pg.evaluate("document.activeElement.className") + ": " + (pg.inner_text(".ev-tip") if pg.locator(".ev-tip:not([hidden])").count() else "")
    pg.keyboard.press("Tab")
    out["clear_next"] = pg.evaluate("document.activeElement.textContent")
    pg.keyboard.press("Escape")
    out["bar_after_escape"] = pg.locator(".ev-pinbar").count()

    # the header cells keep their role; the matrix has one Tab stop and a tap shows the tip
    out["matrix_roles"] = pg.eval_on_selector_all("#matrix-t thead th[data-sys]", "ths => ths.map(t => t.getAttribute('role'))")
    out["matrix_tabstops"] = pg.evaluate("document.querySelectorAll('#matrix-t td[tabindex=\"0\"]').length")
    pg.locator("#matrix-t td.cell").nth(5).scroll_into_view_if_needed()
    pg.locator("#matrix-t td.cell").nth(5).focus(); pg.wait_for_timeout(100)
    out["focus_tip"] = pg.inner_text(".ev-tip") if pg.locator(".ev-tip:not([hidden])").count() else ""
    out["cell_sr"] = sorted(set(pg.eval_on_selector_all("#matrix-t td.cell .sr", "xs => xs.map(x => x.textContent)")))
    pt = b.new_context(viewport={"width": 390, "height": 800}, has_touch=True)
    tp = pt.new_page(); tp.goto(B + "/evaluations/workday-3"); tp.wait_for_timeout(400)
    out["note_taps"] = []
    for i in range(tp.locator(".lvl-note").count()):
        n = tp.locator(".lvl-note").nth(i); n.scroll_into_view_if_needed(); tp.wait_for_timeout(150); n.tap(); tp.wait_for_timeout(150)
        out["note_taps"].append(tp.inner_text(".ev-tip") if tp.locator(".ev-tip:not([hidden])").count() else "")
    c = tp.locator("#matrix-t td.cell.s-failed").first
    c.scroll_into_view_if_needed(); c.tap(); tp.wait_for_timeout(150)
    out["tap_tip"] = tp.inner_text(".ev-tip") if tp.locator(".ev-tip:not([hidden])").count() else ""
    out["phone_matrix_buttons"] = tp.locator("#matrix-t thead th[data-pin] > button").count()
    pt.close()

    # a short screen: the sticky header of the matrix lets go, and the contents list scrolls inside itself
    sc = b.new_context(viewport={"width": 1440, "height": 500}); sp = sc.new_page(); sp.goto(B + "/evaluations/workday-3"); sp.wait_for_timeout(300)
    out["short_sticky"] = sp.evaluate("getComputedStyle(document.querySelector('#matrix-t thead th.vh')).position")
    out["short_toc"] = sp.evaluate("(() => { const t = document.querySelector('.ev-toc'); const r = t.getBoundingClientRect(); return [r.height <= innerHeight, getComputedStyle(t).overflowY]; })()")
    sc.close()

    # the same system twice
    sm = b.new_context(viewport={"width": 1440, "height": 900}); mp = sm.new_page()
    mp.goto(B + "/evaluations/workday-3?a=hydra-1-flash&b=hydra-1-flash"); mp.wait_for_timeout(200)
    out["same"] = [mp.inner_text(".cmp-out").strip(), mp.input_value("select[name=a]"), mp.input_value("select[name=b]")]
    sm.close()

    # a tooltip on the cell of the every-attempt matrix
    pg.goto(B + "/evaluations/workday-3"); pg.wait_for_timeout(500)
    cell = pg.locator("#matrix-t td.cell").first
    cell.scroll_into_view_if_needed(); cell.hover(); pg.wait_for_timeout(200)
    out["tip"] = pg.inner_text(".ev-tip") if pg.locator(".ev-tip:not([hidden])").count() else ""
    ctx.close()
    out["axis"] = axis_alignment(b)
    out["figures"] = {}
    fc = b.new_context(viewport={"width": 1440, "height": 900}); fp = fc.new_page()
    for path in PAGES[1:]:
        fp.goto(B + path); fp.wait_for_timeout(200)
        out["figures"][path] = fp.evaluate("""() => [...document.querySelectorAll('figure.fig')].map(f => ({
            id: f.id, first: f.firstElementChild.className, last: f.lastElementChild.tagName, named: !!document.getElementById(f.getAttribute('aria-labelledby')),
            title: f.firstElementChild.textContent.trim().slice(0, 12), title_y: f.firstElementChild.getBoundingClientRect().top,
            body_y: f.querySelector('.fig-body').getBoundingClientRect().top}))""")
    fc.close()

    # the compare form is a plain GET form: without JavaScript it still compares what is asked
    nj = b.new_context(viewport={"width": 1440, "height": 900}, java_script_enabled=False)
    p3 = nj.new_page()
    out["compare"] = {}
    for sid in ("workday-3", "workday-100", "scheduling"):
        p3.goto(B + "/evaluations/" + sid)
        opts = p3.eval_on_selector_all("select[name=a] option", "os => os.map(o => [o.value, o.textContent])")
        a, bb = opts[1], opts[3]
        p3.select_option("select[name=a]", a[0]); p3.select_option("select[name=b]", bb[0])
        p3.click(".cmp-form button[type=submit]"); p3.wait_for_load_state()
        out["compare"][sid] = {"url": p3.url, "a": a[1], "b": bb[1], "verdict": p3.inner_text(".cmp-verdict"),
                               "sel_a": p3.input_value("select[name=a]"), "sel_b": p3.input_value("select[name=b]"), "a_id": a[0], "b_id": bb[0]}
    p3.goto(B + "/evaluations/clients")
    out["nojs_figures"] = p3.locator(".fig").count()
    nj.close()

    # the downloads parse
    out["downloads"] = {}
    for sid in STUDIES:
        j, jh = get("/evaluations/%s.json" % sid)
        c, ch = get("/evaluations/%s.csv" % sid)
        rows = list(csv.DictReader(io.StringIO(c)))
        out["downloads"][sid] = {"study": json.loads(j).get("study"), "csv_rows": len(rows), "csv_cols": list(rows[0]) if rows else [],
                                 "csv_disposition": ch.get("Content-Disposition", ""), "json_type": jh.get_content_type()}
    b.close()
    print(json.dumps(out))


with sync_playwright() as pw:
    run(pw)
