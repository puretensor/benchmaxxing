"""Run by the system python3 (which has playwright) against a live server: prints one JSON object of what a visitor
sees after the interactions that once went wrong. test_browser.py starts the server and reads the answer."""
import json
import sys

from playwright.sync_api import sync_playwright

B = sys.argv[1].rstrip("/")
only = sys.argv[2] if len(sys.argv) > 2 else "chromium"


def run(pw):
    b = getattr(pw, only).launch()
    out = {}
    pg = b.new_context(viewport={"width": 1440, "height": 900}).new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    active = "(document.activeElement.dataset||{}).scene||document.activeElement.tagName"

    # keyboard focus survives a change between agent loads and the long-prompt loads
    pg.goto(B + "/board?scene=c8"); pg.wait_for_timeout(600)
    for scene in ("ctx32k", "c1", "c8"):
        pg.focus('#ruler a.stop[data-scene="%s"]' % scene); pg.keyboard.press("Enter"); pg.wait_for_timeout(500)
        out["focus_" + scene] = pg.evaluate(active)

    # Back restores the search box along with the URL and the table
    pg.goto(B + "/board"); pg.wait_for_timeout(600)
    pg.click("input[name=q]"); pg.keyboard.type("alpha", delay=50); pg.wait_for_timeout(700)
    out["typed_rows"] = pg.locator("tbody tr[data-run]").count()
    pg.go_back(); pg.wait_for_timeout(700)
    out["back_q"], out["back_url"], out["back_rows"] = pg.input_value("input[name=q]"), pg.url, pg.locator("tbody tr[data-run]").count()

    # a pick follows its setup to the run that setup shows at another load, and cannot be added twice
    pg.goto(B + "/board?scene=c1"); pg.wait_for_timeout(500); pg.evaluate("sessionStorage.clear()"); pg.reload(); pg.wait_for_timeout(500)
    pg.locator('tr[data-name^="alpha"] input[data-pick]').check()
    pg.click('#ruler a.stop[data-scene="c8"]'); pg.wait_for_timeout(600)
    out["pick_checked_at_c8"] = pg.locator("input[data-pick]:checked").count()
    out["pick_tray"] = pg.inner_text(".tray-t")
    pg.locator('tr[data-name^="alpha"] input[data-pick]').uncheck(); pg.wait_for_timeout(100)
    out["pick_tray_after"] = pg.locator("#tray:not([hidden])").count()
    pg.locator('tr[data-name^="alpha"] input[data-pick]').check()
    pg.click("[data-unpick]"); pg.wait_for_timeout(100)
    out["pick_removed_from_tray"] = pg.locator("#tray:not([hidden])").count()

    # the last choice wins when an earlier, slower answer arrives after a later cached one
    pg.goto(B + "/board?scene=c64"); pg.wait_for_timeout(500)
    pg.click('#ruler a.stop[data-scene="c8"]'); pg.wait_for_timeout(800)
    pg.route("**/board?scene=c32*", lambda r: (pg.wait_for_timeout(1200), r.continue_()))
    pg.click('#ruler a.stop[data-scene="c32"]'); pg.wait_for_timeout(100)
    pg.click('#ruler a.stop[data-scene="c8"]'); pg.wait_for_timeout(2500)
    out["race_url"] = pg.url
    out["race_current"] = pg.evaluate("document.querySelector('#ruler a.stop[aria-current]').dataset.scene")

    # Empty results must leave the same search input active and able to recover.
    pg.goto(B + "/board")
    pg.set_default_timeout(6000)
    search = pg.locator('input[name=q]')
    out["search_focus"] = []
    for term, count in (("zz-unmatched", 0), ("alpha", 1), ("", 2)):
        search.fill(term)
        pg.wait_for_function("n => document.querySelectorAll('tr[data-run]').length === n && !document.getElementById('board').hasAttribute('aria-busy')", arg=count)
        out["search_focus"].append(search.evaluate("e => document.activeElement === e"))

    # A pinned setup follows its best run to the next load. Phones also get the same sorting and comparison controls.
    pg.set_viewport_size({"width": 390, "height": 820})
    pg.select_option("[data-curve]", value="alphaone")
    pg.click('#ruler a.stop[data-scene="c8"]')
    pg.wait_for_selector('#board[data-scene="c8"]')
    out["pinned"] = pg.input_value("[data-curve]")
    pg.select_option('[data-speed-metric]', label='Per agent')
    pg.wait_for_selector('#chart[data-metric="per_agent_tps"]')
    out["speed_sort"] = pg.input_value('select[name=sort]')
    selected = pg.select_option("[data-curve]", index=1)[0]
    out["curve"] = pg.locator(".sc-svg.lin .ser.is-focus").get_attribute("data-run") == selected
    out["mobile_pick"] = pg.locator("input[data-pick]").first.is_visible()

    # text at 200% never pushes the page sideways or the menu off a 320px screen
    for w in (320, 390, 1440):
        c = b.new_context(viewport={"width": w, "height": 800}, bypass_csp=True); p2 = c.new_page()
        for path in ("/", "/board", "/submit"):
            p2.goto(B + path); p2.add_style_tag(content="html{font-size:200% !important}"); p2.wait_for_timeout(400)
            out["overflow_%d%s" % (w, path)] = p2.evaluate("document.documentElement.scrollWidth - innerWidth")
        if w < 700:
            out["menu_inside_%d" % w] = p2.evaluate("(()=>{const r=document.querySelector('.menu-btn').getBoundingClientRect();return r.right<=innerWidth&&r.left>=0})()")
        c.close()
    out["errors"] = errs
    b.close()
    return out


with sync_playwright() as pw:
    print(json.dumps(run(pw)))
