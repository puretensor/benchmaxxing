"""Every page renders, with and without data, and bad parameters fall back instead of failing."""
import hashlib
import base64
import html
import re

import pytest

from benchmaxxing import pages
from support import seed

PAGES = ["/", "/board", "/compare", "/submit", "/method", "/evaluations", "/evaluations/workday-3", "/evaluations/workday-100"]


@pytest.fixture
def seeded(ctx):
    seed(ctx.db, [
        dict(id="r1", handle="ann", hf_id="o/model-a", quant="FP8", engine="vllm", gpu_name="G1", created=1,
             scenes={"c1": {"agg_tps": 100.0}, "c8": {"agg_tps": 400.0}, "c64": {"agg_tps": 800.0, "tok_per_joule": 2.0}}),
        dict(id="r2", handle="bob", hf_id="o/model-b", quant="Q4", engine="sglang", gpu_name="G2", created=2,
             scenes={"c1": {"agg_tps": 90.0}, "c64": {"agg_tps": 700.0}}, scene_status="flagged"),
    ])
    return ctx


@pytest.mark.parametrize("path", PAGES)
def test_pages_render_with_no_runs_at_all(client, path):
    r = client.get(path)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert "<title>" in r.text and 'rel="canonical"' in r.text


@pytest.mark.parametrize("path", PAGES + ["/run/r1", "/run/r1?scene=c8", "/run/r2?scene=ctx128k", "/compare?runs=r1,r2", "/board?scene=c8&sort=ttft&all=1&verified=1&q=model"])
def test_pages_render_with_runs(client, seeded, path):
    r = client.get(path)
    assert r.status_code == 200, path
    head = client.head(path)
    assert head.status_code == 200 and head.headers["etag"] == r.headers["etag"]   # same validator as GET


@pytest.mark.parametrize("qs", [
    "scene=zz", "sort=%00", "model=nope", "gpu=%27%3E%3Cscript%3E", "engine=%ff", "q=" + "x" * 5000, "verified=maybe", "all=banana",
    "m=sideways", "scene=c1&scene=c8", "scene[]=c1", "q=%0d%0aSet-Cookie:x=1", "limit=-1", "runs=a,b,c"])
def test_bad_parameters_fall_back_on_pages(client, seeded, qs):
    for path in ("/", "/board", "/compare", "/submit", "/run/r1"):
        r = client.get(path + "?" + qs)
        assert r.status_code == 200, (path, qs, r.status_code)
        theme = str(client.app.state.jinja.globals["theme_script"])
        assert "<script>" not in r.text.replace("<script>" + theme + "</script>", "")


def test_fallbacks_choose_the_defaults(client, seeded):
    bad = client.get("/board?scene=zz&sort=nope&m=x").text
    default = client.get("/board").text
    assert bad == default
    # an unknown model, GPU or engine is still not applied, but the page says so instead of showing an "Any" select alone
    unk = client.get("/board?scene=zz&sort=nope&model=nope&m=x").text
    assert "No run has the model \u201cnope\u201d, so that filter is not applied." in unk
    assert unk.replace(re.search(r'<p class="note" id="board-note">.*?</p>', unk).group(0), "") == default


def test_board_state_lives_in_the_url(client, seeded):
    t = client.get("/board?scene=c1&sort=per_agent_tps&engine=sglang&verified=1&all=1&q=bob").text
    assert 'name="q" value="bob"' in t and 'name="verified" value="1" checked' in t and 'name="all" value="1" checked' in t
    assert '<option value="sglang" selected>' in t and '<option value="per_agent_tps" selected>' in t
    assert 'name="scene" value="c1"' in t
    c8 = client.get("/board?scene=c8").text.split("<tbody>")[1].split("</tbody>")[0]
    assert "/run/r1?scene=c8" in c8 and "r2" not in c8   # r2 never ran c8


def test_filtering_actually_filters(client, seeded):
    body = lambda q: client.get("/board" + q).text.split("<tbody>")[1].split("</tbody>")[0]
    assert "/run/r1?" in body("?scene=c64") and "/run/r2?" in body("?scene=c64")
    assert "/run/r2?" not in body("?scene=c64&engine=vllm")
    assert "/run/r1?" not in body("?scene=c64&q=sglang")
    assert "/run/r2?" not in body("?scene=c64&verified=1")


def test_unknown_run_is_a_404_page(client, seeded):
    for p in ("/run/nope", "/run/a.b", "/run/%2e%2e", "/nowhere", "/run/r1/extra"):
        r = client.get(p)
        assert r.status_code == 404 and "Page not found" in r.text and 'href="/board"' in r.text and r.headers["cache-control"] == "no-store"
    assert client.get("/nowhere").text.count("/run/r2") == 1  # recent runs are offered


def test_api_404s_stay_json(client):
    r = client.get("/api/runs/nope")
    assert r.status_code == 404 and r.json() == {"detail": "no such run"}
    assert client.get("/api/nothing").json() == {"detail": "Not Found"}
    assert client.post("/board").status_code == 405


def test_hidden_run_has_no_page(client, seeded):
    client.post("/api/admin/runs/r1", json={"hidden": True}, headers={"x-admin-token": "adm"})
    assert client.get("/run/r1").status_code == 404 and "r1" not in client.get("/board?scene=c64").text.split("<tbody>")[1]


def test_security_headers_and_csp(client, seeded):
    r = client.get("/board")
    h = r.headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY" and h["referrer-policy"]
    csp = h["content-security-policy"]
    theme = client.app.state.jinja.globals["theme_script"]
    digest = "sha256-" + base64.b64encode(hashlib.sha256(str(theme).encode()).digest()).decode()
    assert "'%s'" % digest in csp and "script-src 'self' '%s'" % digest in csp
    assert "unsafe-inline" not in csp.split("script-src")[1].split(";")[0] and "unsafe-eval" not in csp
    assert "default-src 'self'" in csp and "object-src 'none'" in csp and "frame-ancestors 'none'" in csp and "base-uri 'none'" in csp
    assert client.get("/api/health").headers["x-content-type-options"] == "nosniff"
    assert "content-security-policy" not in client.get("/api/health").headers


@pytest.mark.parametrize("path", PAGES + ["/run/r1", "/compare?runs=r1,r2", "/nowhere"])
def test_no_inline_script_except_the_hashed_theme_snippet(client, seeded, path):
    r = client.get(path)
    theme = str(client.app.state.jinja.globals["theme_script"])
    scripts = re.findall(r"<script\b([^>]*)>(.*?)</script>", r.text, flags=re.S)
    for attrs, body in scripts:
        if "src=" in attrs:
            assert body == ""
        elif 'type="application/json"' in attrs:
            continue                                  # data, never executed
        else:
            assert body == theme, "an inline script that the CSP would block (or that is not the hashed one)"
    assert not re.search(r"\son[a-z]+\s*=\s*[\"']", r.text), "inline event handler"
    assert "javascript:" not in r.text
    # the digest in the header matches the snippet that was sent
    digest = "sha256-" + base64.b64encode(hashlib.sha256(theme.encode()).digest()).decode()
    assert digest in r.headers["content-security-policy"]


def test_meta_per_page_and_per_run(client, seeded):
    t = client.get("/run/r1").text
    assert "<title>model-a FP8 on 1× G1 \u00b7 Benchmaxxing</title>" in t
    assert 'rel="canonical" href="https://benchmaxxing.io/run/r1"' in t
    assert 'property="og:title" content="model-a FP8 on 1× G1' in t and 'property="og:image" content="https://benchmaxxing.io/og.png"' in t
    desc = re.search(r'name="description" content="([^"]*)"', t).group(1)
    assert "ann" in desc and "o/model-a" in desc and "800.0 tok/s total" in html.unescape(desc)
    assert 'canonical" href="https://benchmaxxing.io/run/r1?scene=c8"' in client.get("/run/r1?scene=c8").text
    assert 'canonical" href="https://benchmaxxing.io/board?scene=c8"' in client.get("/board?scene=c8&q=x&sort=ttft").text
    assert 'canonical" href="https://benchmaxxing.io/"' in client.get("/").text
    for p in ("/method", "/submit", "/evaluations", "/compare"):
        t = client.get(p).text
        assert re.search(r'name="description" content="[^"]+"', t) and 'property="og:url"' in t
    assert 'name="robots" content="noindex"' in client.get("/nowhere").text


def test_home_has_the_replay_and_board_does_not(client, seeded):
    assert 'id="replay"' in client.get("/").text and 'data-run="r1"' in client.get("/").text
    assert 'id="replay"' not in client.get("/board").text


def test_home_leads_to_the_newest_study_and_board_does_not_repeat_it(client, seeded):
    t = client.get("/").text
    block = t.split('class="wrap study-in"')[1].split("</aside>")[0]
    assert t.index("study-in") < t.index('id="board"')                       # above the speed result, outside the part that filters replace
    n = len({m for m in re.findall(r'href="/evaluations/([a-z0-9-]+)"', client.get("/evaluations").text)})
    assert block.count('href="/evaluations/workday-100"') == 2 and 'href="/evaluations"' in block and f"All {n} studies" in block
    assert "33 of 48" in block and "not a ranking of intelligence" in block   # a score never stands without what it means
    assert "study-in" not in client.get("/board").text


def test_capture_mode_hides_the_chrome_and_keeps_the_replay_target(client, seeded):
    t = client.get("/run/r1?capture=1&scene=c8").text
    assert '<body class="capture">' in t and "<header" not in t and "<footer" not in t
    assert 'id="replay"' in t and 'data-scene="c8"' in t and 'data-agents="8"' in t
    n = client.get("/run/r1?scene=c8").text
    assert "<header" in n and 'class="capture"' not in n


def test_legacy_urls_redirect(client):
    r = client.get("/board.html?scene=c8", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/board?scene=c8"
    assert client.get("/index.html", follow_redirects=False).headers["location"] == "/"
    for old in ("/results", "/results.html"):
        r = client.get(old, follow_redirects=False)
        assert r.status_code == 301 and r.headers["location"] == "/evaluations"


def test_page_caching(client, seeded):
    r = client.get("/board")
    assert r.headers["etag"] and "max-age" in r.headers["cache-control"]
    assert client.get("/board", headers={"if-none-match": r.headers["etag"]}).status_code == 304


def test_asset_helper_versions_the_whole_asset_tree(tmp_path):
    root = tmp_path / "site"
    for d in ("css", "js", "fonts"):
        (root / d).mkdir(parents=True)
    (root / "css" / "a.css").write_text("body{}")
    (root / "js" / "m.js").write_text("export {}")
    (root / "fonts" / "f.woff2").write_bytes(b"font")
    (root / "bmx.py").write_text("not an asset")
    a = pages.Assets(root)
    u = a("css/a.css")
    m = re.fullmatch(r"/static/v-([0-9a-f]{8})/css/a\.css", u)
    assert m, u
    # every asset shares the one prefix, so relative imports and font urls inherit it
    assert a("js/m.js") == "/static/v-%s/js/m.js" % m.group(1) and a("/fonts/f.woff2").startswith("/static/v-%s/" % m.group(1))
    # an edit to ANY file under css, js, fonts or img changes the prefix of ALL of them
    (root / "js" / "m.js").write_text("export const x = 1")
    a._checked = 0
    assert a("css/a.css") != u
    u2 = a("css/a.css")
    (root / "img").mkdir()
    (root / "img" / "p.png").write_bytes(b"png")
    a._checked = 0
    assert a("css/a.css") != u2
    # files outside the four directories do not count; missing files and escapes are not versioned
    u3 = a("css/a.css")
    (root / "bmx.py").write_text("changed")
    a._checked = 0
    assert a("css/a.css") == u3
    assert a("css/missing.css") == "/static/css/missing.css"
    assert a("../outside") == "/static/../outside"


def test_pages_link_versioned_assets_and_fonts(client):
    t = client.get("/board").text
    refs = re.findall(r'(?:href|src)="(/static/[^"]+)"', t)
    assert refs and all(re.match(r"/static/v-[0-9a-f]{8}/", r) for r in refs), refs
    assert any(r.endswith("hanken-grotesk-var.woff2") for r in refs)
    assert len({r.split("/")[2] for r in refs}) == 1


def test_template_helpers_and_filters(client):
    env = client.app.state.jinja
    assert env.from_string("{{ 1234.5|num(1) }} {{ x|metric('agg_tps') }} {{ 0.31234|metric('ttft_median_s') }} {{ 12.34|metric('ttft_p90_s') }}"
                           " {{ n|metric('tok_per_joule') }} {{ 0.5|pct }} {{ 1200|compact }}").render(x=5037.04, n=None) == \
        "1,234.5 5,037.0 0.31 12.3 \u2013 50% 1.2k"
    assert env.from_string("{{ qs('/board', scene='c8', q='', all=True, sort=None) }}").render() == "/board?scene=c8&amp;all=1"
    assert env.from_string("{{ '<b>' }}").render() == "&lt;b&gt;"  # autoescape is on
    with pytest.raises(Exception):
        env.from_string("{{ nothing_here.x }}").render()          # undefined names fail loudly


def test_html_is_escaped(client, ctx):
    seed(ctx.db, [dict(id="x1", handle="ann", hf_id="o/<img src=x onerror=alert(1)>", engine="<b>e</b>", gpu_name="G", scenes={"c64": {}})])
    ctx.snapshot.invalidate()
    for p in ("/board", "/run/x1", "/compare?runs=x1", "/board?q=%3Cscript%3Ealert(1)%3C/script%3E"):
        t = client.get(p).text
        assert "<img src=x" not in t and "<b>e</b>" not in t and "<script>alert" not in t


def test_dev_serves_static_and_root_files(tmp_path, settings):
    from benchmaxxing.app import create_app
    from benchmaxxing.config import Settings
    from fastapi.testclient import TestClient
    site = tmp_path / "site"
    (site / "css").mkdir(parents=True)
    (site / "suite").mkdir()
    (site / "css" / "site.css").write_text("x{}")
    for name in ("bmx.py", "og.png", "favicon.svg"):
        (site / name).write_text(name)
    (site / "suite" / "bmx-suite-1-corpus.txt").write_text("c")
    c = TestClient(create_app(Settings(data=tmp_path / "d", site=site, admin="a", dev=True)), raise_server_exceptions=False)
    assert c.get("/static/css/site.css?v=abcd1234").text == "x{}"
    plain = c.get("/static/css/site.css")
    assert plain.text == "x{}" and "immutable" not in plain.headers["cache-control"] and "max-age=60" in plain.headers["cache-control"]
    v = c.get("/static/v-0123abcd/css/site.css")           # the version segment is stripped, the answer is immutable
    assert v.text == "x{}" and "immutable" in v.headers["cache-control"] and "max-age=31536000" in v.headers["cache-control"]
    assert c.get("/static/v-0123abcd/css/nope.css").status_code == 404
    assert [c.get(p).text for p in ("/bmx.py", "/og.png", "/favicon.svg", "/suite/bmx-suite-1-corpus.txt")] == ["bmx.py", "og.png", "favicon.svg", "c"]
    assert c.get("/suite/../../etc/passwd").status_code == 404 and c.get("/static/../x").status_code in (404, 400)
    assert c.get("/suite/nope").status_code == 404
    prod = TestClient(create_app(Settings(data=tmp_path / "d2", site=site, admin="a")), raise_server_exceptions=False)
    assert prod.get("/static/css/site.css").status_code == 404 and prod.get("/bmx.py").status_code == 404
