"""/results and /method are published text. Every word of the old pages must still be on the new ones, in the same
order, and the pages must carry the structure the design asks for (anchors, a real table, no hidden columns)."""
import html
import json
import re
from pathlib import Path

import pytest

FIX = json.loads((Path(__file__).parent / "fixtures" / "old_pages_text.json").read_text(encoding="utf-8"))
SITE = Path(__file__).resolve().parent.parent / "site"

# Old labels that were page furniture, not content: the one-word eyebrow above each heading. The nav, the page title
# and the section headings carry the same words. Everything else must survive.
DROPPED = {"results": {"Results"}, "method": {"Method", "The suite", "Metrics", "Checks"}}


def words(text):
    text = html.unescape(text).replace("\xa0", " ")
    return [w for w in (x.strip(".:,;") for x in text.split()) if w]


def main_text(page):
    m = page[page.index("<main"):page.index("</main>")]
    m = re.sub(r"<(script|style)\b.*?</\1>", " ", m, flags=re.S)
    m = re.sub(r"<!--.*?-->", " ", m, flags=re.S)
    return re.sub(r"<[^>]+>", " ", m)


def missing_words(old_nodes, page):
    """Old words, in order, that cannot be found in order in the new page. Words may be added; none may go or move."""
    new, i, lost = words(main_text(page)), 0, []
    for w in (w for n in old_nodes for w in words(n)):
        try:
            i = new.index(w, i) + 1
        except ValueError:
            lost.append(w)
    return lost


def old_results():
    return [n for n in FIX["results"] if n not in DROPPED["results"]]


# The one sentence of the old method page that is deliberately different now: it said "Plausible" once for two checks.
# Each check has its own sentence; the words of the old one are all still there, in order, across the two.
# A second reviewed change (2026-12-22): each metric has one name on every page, so the glossary uses the names the board,
# the run page and compare use. The words of the description under each name are unchanged.
REWORDED = {"1.2 to 12 characters per token, and no agent over 4,000 tok/s.":
            ["1.2 to 12 characters per token.", "Plausible speed", "median agent speed at most 4,000 tok/s."],
            "Total tok/s.": ["Total."], "Per agent.": ["Each agent."], "Peak read.": ["Input read."], "tok/J.": ["Per joule."]}


def old_method(suite):
    rows = ["Scene", "What it runs", "Agents", "Context", "Output cap"]
    for sid, s in suite["scenes"].items():
        ctx = f'{s["ctx_chars"]:,} chars' if s.get("ctx_chars") else "task only"
        rows += [sid, s["title"], str(s["streams"]), ctx, f'{s["max_tokens"]:,}']
    out = []
    for n in FIX["method"]:
        if n in DROPPED["method"]:
            continue
        out += rows if n == "@@SUITE_TABLE@@" else REWORDED.get(n, [n])
    return out


def test_results_keep_every_word_of_the_old_page(client):
    d = json.loads((SITE / "results.json").read_text(encoding="utf-8"))
    if d["updated"] != "2026-12-19":
        pytest.skip("results.json moved on from the data the fixture was taken from; the data tests still guard it")
    page = client.get("/results").text
    assert missing_words(old_results(), page) == []


def test_results_check_catches_a_lost_word(client):
    page = client.get("/results").text.replace("Saturated at the top.", "")
    assert "Saturated" in missing_words(old_results(), page)
    page = client.get("/results").text.replace("52 fresh synthetic tasks", "52 synthetic tasks")
    assert "fresh" in missing_words(old_results(), page)


def test_method_keeps_every_word_of_the_old_page(client):
    page = client.get("/method").text
    assert missing_words(old_method(client.get("/api/suite").json()), page) == []


def test_method_check_catches_a_lost_word(client):
    suite = client.get("/api/suite").json()
    page = client.get("/method").text.replace("the median across agents", "across agents")
    assert "median" in missing_words(old_method(suite), page)


def test_method_anchors_and_contents(client):
    page = client.get("/method").text
    for a in ("suite", "metrics", "checks", "limits"):
        assert f'id="{a}"' in page and f'href="#{a}"' in page
    assert page.count("<h1") == 1 and 'aria-label="Contents"' in page
    # the two Plausible checks each say their own true thing, and no workaround sentence explains them
    assert "<dt>Plausible</dt><dd>1.2 to 12 characters per token.</dd>" in page
    assert "<dt>Plausible speed</dt><dd>median agent speed at most 4,000 tok/s.</dd>" in page
    assert page.count("1.2 to 12 characters per token") == 1 and "Plausible counts as two" not in page
    assert "47 checks across the suite" in page
    assert "<script>" not in page.split("<main")[1]  # no inline script in the content (CSP)


def test_results_structure(client):
    d = json.loads((SITE / "results.json").read_text(encoding="utf-8"))
    page = client.get("/results").text
    assert page.count("<h1") == 1 and page.count("<table") == len(d["studies"])
    for s in d["studies"]:
        assert f'id="{s["id"]}"' in page
    # every row of every study is a table row with its rank cell and a score cell for each column
    for s in d["studies"]:
        for r in s["rows"]:
            assert html.escape(r["system"]) in page
    assert "Saturated at the top." in page and 'class="notice"' in page
    assert page.count('<th scope="col"') >= 4 * len(d["studies"])
    assert "overflow-x" not in (SITE / "css" / "doc.css").read_text()  # no sideways scroll to reach a column


def test_404_page(client):
    r = client.get("/no-such-page")
    assert r.status_code == 404 and "Error 404" in r.text and 'href="/results"' in r.text and "noindex" in r.text
    r = client.get("/api/no-such-thing")
    assert r.status_code == 404 and "text/html" not in r.headers["content-type"]
