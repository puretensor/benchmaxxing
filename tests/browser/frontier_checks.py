"""Exercise the synthetic Frontier page and real assets on a loopback server."""
import csv
import sys

from playwright.sync_api import sync_playwright

with sync_playwright() as pl:
    browser = pl.chromium.launch()
    page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce", color_scheme="light")
    page.set_default_timeout(5000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type in ("error", "warning") else None)
    page.on("requestfailed", lambda r: errors.append(r.url))
    page.on("response", lambda r: errors.append(r.url) if r.status >= 400 else None)
    assert page.goto(sys.argv[1]).status == 200
    q = page.locator
    assert q(".fr-row").count() == 2, (page.title(), errors, page.url, q("body").inner_text()[:160])
    assert q(".fr-waffle .pass").count() == 72 and q(".fr-waffle .invalid").count() == 1
    assert q("#fr-data").evaluate("d => !d.open")
    q("[data-panel=f1]").click()
    assert q(".fr-row").count() == 3 and q(".fr-waffle span").count() == 300
    q(".fr-row").last.click()
    assert "Red" in q("#fr-outcome").inner_text()
    q("#fr-metric").select_option("tokens")
    assert "1,024" in q(".fr-row").last.inner_text()
    q("#fr-a").select_option("2")
    assert "250/300" in q("#fr-summary").inner_text()
    q("[data-panel=f2]").click()
    assert "Red" not in q("#fr-outcome").inner_text() and q("#fr-a option").count() == 2
    q("#fr-metric").select_option("cutoff")
    assert "1.04%" in q(".fr-row").first.inner_text()
    q("[data-theme-toggle]").click()
    assert q("html").get_attribute("data-theme") == "dark"
    page.set_viewport_size({"width": 320, "height": 720})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    q("#fr-heat button").first.focus()
    for direction in ["Right"] * 11 + ["Left"] * 11:
        page.keyboard.press("Arrow" + direction)
        assert page.evaluate("""() => {
            const cell = document.activeElement;
            const rect = cell.getBoundingClientRect();
            return rect.left >= cell.closest('tr').cells[0].getBoundingClientRect().right - 1 &&
              rect.right <= cell.closest('.fr-scroll').getBoundingClientRect().right + 1;
        }""")
    assert "6 of 8" in q("#fr-cell-info").inner_text()
    with page.expect_download() as download:
        q(".fr-download").click()
    with download.value.path().open() as f:
        assert len(list(csv.DictReader(f))) == 5
    q(".fr-method-link").click()
    assert q("#method").evaluate("d => d.open")
    assert errors == [], errors
    browser.close()
