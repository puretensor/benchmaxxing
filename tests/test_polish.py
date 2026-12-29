"""Art-direction and engineering fixes: versioned assets, hardware names, chart labels, the reading line, run and compare
wording, the flagged-row count, the 404 menu and the admin 404s."""
import json
import re
from pathlib import Path

from benchmaxxing import content, fmt, pages, queries
from support import seed

SITE = Path(__file__).resolve().parent.parent / "site"
WS = "RTX PRO 6000 Blackwell Max-Q Workstation Edition"


def runs(**over):
    base = [
        dict(id="r1", handle="ann", hf_id="o/DeepSeek-X", quant="MXFP4", engine="flare", gpu_name=WS, hardware="4x " + WS, created=1,
             scenes={"c1": {"agg_tps": 800.0}, "c8": {"agg_tps": 2000.0}, "c64": {"agg_tps": 5037.04, "per_agent_tps": 83.5,
                                                                              "ttft_median_s": 0.19, "ttft_p90_s": 0.35}}),
        dict(id="r2", handle="bob", hf_id="o/DeepSeek-X", quant="FP8", engine="vllm", gpu_name="CMP 170HX", hardware="4x CMP 170HX",
             created=2, scenes={"c1": {"agg_tps": 300.0}, "c64": {"agg_tps": 2900.0}}),
    ]
    return base


def flag_checks(ctx, rid, n, scene="c64"):
    with ctx.db.tx() as c:
        checks = [{"name": "%s: check %d" % (scene, i), "ok": False, "detail": "x"} for i in range(n)]
        checks.append({"name": "c1: all agents sent together", "ok": True, "detail": ""})
        c.execute("UPDATE runs SET status='flagged', checks=? WHERE id=?", (json.dumps(checks), rid))
        c.execute("UPDATE scenes SET status='flagged' WHERE run_id=? AND scene=?", (rid, scene))
    ctx.snapshot.invalidate()


# ------------------------------------------------------------ hardware names
def test_hardware_names():
    assert fmt.hardware(4, WS, "4x " + WS) == ("4\u00d7 RTX PRO 6000 Blackwell Max-Q", "4\u00d7 " + WS)
    assert fmt.hardware(1, "RTX PRO 6000 Blackwell Workstation Edition", "")[0] == "1\u00d7 RTX PRO 6000 Blackwell"
    assert fmt.hardware(2, "H100 Server Edition", "")[0] == "2\u00d7 H100 Server Edition"        # Server Edition stays
    assert fmt.hardware(None, None, "4x CMP 170HX") == ("4\u00d7 CMP 170HX", "4\u00d7 CMP 170HX")  # no count: the typed name, with the sign
    assert fmt.hardware(None, None, None) == ("", "")
    assert fmt.gpu_display(WS) == "RTX PRO 6000 Blackwell Max-Q"


def test_board_shows_short_hardware_with_the_full_name_in_the_title(client, ctx):
    seed(ctx.db, runs())
    t = client.get("/board").text
    visible = re.sub(r"<[^>]+>", " ", t.split("<main")[1])
    assert "Workstation Edition" not in visible and "4x" not in visible
    assert "1\u00d7 RTX PRO 6000 Blackwell Max-Q" in visible
    assert 'title="1\u00d7 %s"' % WS in t


def test_run_page_keeps_the_full_name_only_in_the_setup_list(client, ctx):
    seed(ctx.db, runs())
    t = client.get("/run/r1").text
    head = t.split('id="setup-h"')[0]
    assert "Workstation Edition" not in re.sub(r"<[^>]+>", " ", head.split("<main")[1])
    assert "1\u00d7 RTX PRO 6000 Blackwell Max-Q Workstation Edition" in t        # <title>, the tooltip and the setup list


def test_filter_list_shortens_gpu_names_but_submits_the_real_one(client, ctx):
    seed(ctx.db, runs())
    t = client.get("/board").text
    assert 'value="%s">RTX PRO 6000 Blackwell Max-Q (1)' % WS in t


# ------------------------------------------------------------ board headline, labels, caption
def test_headline_names_the_model_only(client, ctx):
    seed(ctx.db, runs())
    h = re.search(r'<h1 class="h1" id="answer-h">(.*?)</h1>', client.get("/board").text, re.S).group(1)
    assert "<b>DeepSeek-X</b>" in h and "MXFP4" not in h and "\u00b7" not in h


def test_two_setups_with_one_model_name_are_told_apart_by_engine(client, ctx):
    seed(ctx.db, runs())
    t = client.get("/board").text
    ends = re.findall(r'class="sc-end[^"]*"[^>]*>([^<]*)<', t)
    assert "DeepSeek-X \u00b7 flare" in ends and "DeepSeek-X \u00b7 vllm" in ends
    assert not any("FP8" in e or "MXFP4" in e for e in ends)


def test_up_to_twelve_setups_are_labelled_and_the_caption_names_a_cap_only_when_it_applies(client, ctx):
    many = [dict(id="m%02d" % i, handle="u", hf_id="o/M%02d" % i, engine="e", gpu_name="G", created=i,
                 scenes={"c64": {"agg_tps": 1000.0 - i}, "c1": {"agg_tps": 100.0}}) for i in range(14)]
    seed(ctx.db, many)
    t = client.get("/board").text
    labelled = re.findall(r'class="sc-end s\d+ is-top[^"]*"', t)
    assert len(labelled) == 12 and "The top 12 are named." in t
    ctx.snapshot.invalidate()
    seed(ctx.db, [dict(id="z1", handle="z", hf_id="o/Z", engine="e", gpu_name="G", scenes={"c64": {}})])
    with ctx.db.tx() as c:
        c.execute("UPDATE runs SET hidden=1 WHERE id LIKE 'm%' AND id > 'm02'")
    ctx.snapshot.invalidate()
    assert "are named" not in client.get("/board").text


# ------------------------------------------------------------ the reading line
def test_the_gridline_at_the_chosen_load_is_marked_and_the_hint_is_clear_of_the_line(client, ctx):
    seed(ctx.db, runs())
    t = client.get("/board?scene=c8").text
    grid = re.findall(r'<line class="grid gx( is-at)?" data-at="(\d+)"', t)
    assert grid and {a for hit, a in grid if hit} == {"8"} and {a for _, a in grid} == {"1", "8", "16", "32", "64"}
    assert 'class="grid gx"' in t
    # the context loads have no line, so nothing is marked there
    assert not re.search(r"gx is-at", client.get("/board?scene=ctx32k").text)
    # the hint is worded for both devices and sits above the ruler, outside the instrument the line runs through
    assert t.index('id="chart-readout"') < t.index('class="instrument"')
    assert "Point at a line or a row to read its values." in t and "Tap a line to read its values." in t


def test_run_page_marks_its_gridline_too(client, ctx):
    seed(ctx.db, runs())
    assert set(re.findall(r'gx is-at" data-at="(\d+)"', client.get("/run/r1").text)) == {"64"}


# ------------------------------------------------------------ end values
def test_end_values_are_written_as_people_write_them():
    assert fmt.short_value("agg_tps", 5037.04) == "5,037" and fmt.short_value("per_agent_tps", 83.54) == "83.5"
    assert fmt.short_value("ttft_median_s", 0.19) == "190 ms" and fmt.short_value("ttft_median_s", 4.6) == "4.60 s"
    assert fmt.short_value("ttft_median_s", 12.34) == "12.3 s" and fmt.short_value("agg_tps", None) == "\u2013"


def test_run_charts_print_end_values_plainly(client, ctx):
    seed(ctx.db, runs())
    t = client.get("/run/r1").text
    ends = re.findall(r'class="sc-end[^"]*is-self[^"]*"[^>]*>([^<]*)<', t)
    assert "5,037" in ends and "83.5" in ends and "190 ms" in ends
    assert "5,037.0" not in "".join(ends) and "0.19" not in "".join(ends)


def test_compare_prints_each_unit_once_with_the_boards_column_names(client, ctx):
    seed(ctx.db, runs())
    t = client.get("/compare?runs=r1,r2").text
    assert "tok/s tok/s" not in re.sub(r"<[^>]+>", " ", t).replace("  ", " ")
    rows = re.findall(r'<th scope="row">([^<]*)(?: <span class="u">([^<]*)</span>)?</th>', t)
    assert ("Total", "tok/s") in rows and ("Each agent", "tok/s") in rows and ("Per joule", "tok/J") in rows and ("First token", "") in rows


# ------------------------------------------------------------ flagged rows
def test_a_flagged_row_says_how_many_checks_failed_at_that_load(client, ctx):
    seed(ctx.db, runs())
    flag_checks(ctx, "r1", 2)
    t = client.get("/board").text
    assert "Flagged: 2 checks failed" in t
    assert "Flagged: 2 checks failed" not in client.get("/board?scene=c1").text       # at c1 the run is verified
    flag_checks(ctx, "r1", 1)
    assert "Flagged: 1 check failed" in client.get("/board").text
    v = queries.board_view(ctx.snapshot.get(), "c64")
    assert [r["failed_checks"] for r in v["rows"]] == [1, 0]


def test_flagged_without_a_failed_check_says_only_flagged(client, ctx):
    seed(ctx.db, runs())
    client.post("/api/admin/runs/r2", json={"status": "flagged"}, headers={"x-admin-token": "adm"})
    t = client.get("/board").text
    assert re.search(r'class="flag">Flagged</span>', t)


# ------------------------------------------------------------ submit, method, 404, admin
def test_submit_says_two_common_variations(client):
    t = client.get("/submit").text
    assert "Two common variations" in t and "Two other shapes" not in t


def test_the_board_links_to_the_method_in_plain_words(client):
    t = client.get("/board").text
    assert "Read the full method" in t and "all 47 checks" not in t


def test_the_two_plausible_checks_have_their_own_sentences():
    texts = {c["id"]: c["text"] for c in content.SOFT_CHECKS}
    assert texts["plausible-chars"] == "1.2 to 12 characters per token."
    assert texts["plausible-speed"] == "median agent speed at most 4,000 tok/s."
    assert len({c["text"] for c in content.SOFT_CHECKS}) == len(content.SOFT_CHECKS)


def test_404_lists_the_header_menu_in_its_order_and_names(client):
    t = client.get("/nope").text
    header = re.search(r'<nav class="main-nav".*?</nav>', t, re.S).group(0)
    menu = re.findall(r'<a href="([^"]+)"[^>]*>([^<]+)</a>', header)
    nav404 = re.search(r'<nav aria-labelledby="lost-go">.*?</nav>', t, re.S).group(0)
    assert re.findall(r'<a href="([^"]+)">([^<]+)</a>', nav404) == menu == [(u, n) for n, u, _ in pages.NAV]


def test_og_caption_has_no_counts():
    src = (Path(__file__).resolve().parent.parent / "tool" / "make_og.py").read_text()
    assert "setups" not in re.search(r'caption = .*', src).group(0) and "run_count" not in src


def test_admin_on_an_unknown_run_or_user_is_404(client, ctx, api):
    h = {"x-admin-token": "adm"}
    seed(ctx.db, runs())
    api.key("carol")
    assert client.post("/api/admin/runs/nope", json={"hidden": True}, headers=h).status_code == 404
    assert client.post("/api/admin/users/nobody", json={"banned": True}, headers=h).status_code == 404
    assert client.post("/api/admin/runs/r1", json={"hidden": True}, headers=h).json() == {"ok": True}
    assert client.post("/api/admin/users/carol", json={"banned": True}, headers=h).json() == {"ok": True}
    assert client.post("/api/admin/runs/nope", json={}).status_code == 403                  # auth still comes first


# ------------------------------------------------------------ shared code
def test_one_morph_module_and_no_double_wired_ruler():
    js = {p.name: p.read_text() for p in (SITE / "js").glob("*.js")}
    assert "export function morph" in js["morph.js"] and "data-wired" in js["morph.js"]
    for name in ("board.js", "run.js"):
        assert "from './morph.js'" in js[name] and "function morphNode" not in js[name] and "function morphChildren" not in js[name]
    assert "WeakSet" in js["ruler.js"] and "dataset.wired" not in js["ruler.js"]


def test_site_css_defines_every_property_replay_css_reads():
    read = set(re.findall(r"var\((--[a-z-]+)", (SITE / "css" / "replay.css").read_text())) - {r for r in re.findall(r"(--rp-[a-z-]+)", "") }
    read = {v for v in read if not v.startswith("--rp-")}
    root = re.search(r"@layer tokens\{\s*:root\{(.*?)\n  \}", (SITE / "css" / "site.css").read_text(), re.S).group(1)
    defined = set(re.findall(r"(--[a-z0-9-]+)\s*:", root))
    assert {"--secondary", "--muted", "--hair", "--rule", "--chart-grey", "--accent-text", "--font", "--mono"} <= read | {"--rule", "--mono"}
    assert read <= defined, read - defined
    for css in (SITE / "css").glob("*.css"):
        if css.name != "site.css":
            assert not re.search(r"--(secondary|hair|chart-grey|accent-text)\s*:", css.read_text()), css.name


def test_no_deprecated_macros_or_dead_templates_remain():
    m = (Path(pages.__file__).parent.parent / "templates" / "_macros.html").read_text()
    for name in ("dump", "line_chart", "sparkline", "curve_table", "DEPRECATED"):
        assert name not in m
    for name in ("curve_chart", "sparkline"):
        assert not hasattr(pages, name)


def test_speed_key_matches_the_displayed_chart_scale(client, ctx):
    data = runs()
    for scene in ("ctx32k", "ctx128k"):
        data[0]["scenes"][scene] = {"agg_tps": 100.0, "per_agent_tps": 6.25, "ttft_median_s": 2.0}
    seed(ctx.db, data)
    for sort in ("ttft", "per_agent_tps", "agg_tps", "efficiency"):
        for scene in ("c64", "ctx32k", "ctx128k"):
            page = client.get("/board", params={"sort": sort, "scene": scene}).text
            assert ('<ol class="bars">' in page) == (scene != "c64")
            key = page.split('class="speed-key">', 1)[1].split("</div>", 1)[0]
            assert ("log scale" in key) == (scene == "c64" and sort in ("ttft", "per_agent_tps"))
