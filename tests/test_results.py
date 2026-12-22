"""The results view: the committed data is publishable, and inconsistent data is refused with the same messages the
bake tool gives."""
import copy
import json
from pathlib import Path

import pytest

from benchmaxxing import results

SITE = Path(__file__).resolve().parent.parent / "site"

# Two easy tasks, four middling and two hard, of which the systems solve 2+4+1, 2+2+0 and 1+0+0.
DATA = {"updated": "2026-01-02", "studies": [{
    "id": "demo", "title": "Demo", "kicker": "", "summary": "", "tasks": 8, "columns": [["A", 5], ["B", 3]],
    "rows": [{"system": "One", "run": "client", "added": "2026-01-01", "scores": [5, 2], "total": 7},
             {"system": "Two", "run": "local", "added": "2026-01-01", "scores": [3, 1], "total": 4},
             {"system": "Three", "run": "local", "added": "2026-01-02", "scores": [1, 0], "total": 1}],
    "links": [], "notes": ["A note."],
    "calibration": {"category": "Demo", "description": "Eight tasks across three published systems.", "method": "",
                    "systems": 3, "group_size": 1,
                    "levels": [{"tasks": 2, "passes": 5, "omit_min": 3, "omit_max": 4},
                               {"tasks": 4, "passes": 6, "omit_min": 2, "omit_max": 6},
                               {"tasks": 2, "passes": 1, "omit_min": 0, "omit_max": 1}]}}]}


def committed():
    return json.loads((SITE / "results.json").read_text(encoding="utf-8"))


def test_committed_results_are_consistent():
    v = results.results_view(committed())
    assert v["updated"] and v["studies"] and v["footnote"].startswith("Updated ")
    for s in v["studies"]:
        assert [r["rank"] for r in s["rows"]] == sorted(r["rank"] for r in s["rows"])
        assert len(s["calibration"]["levels"]) == 3


def test_ranks_ties_and_ceiling():
    d = copy.deepcopy(DATA)
    v = results.results_view(d)["studies"][0]
    assert [(r["rank"], r["rank_text"], r["tied"], r["at_ceiling"]) for r in v["rows"]] == [
        (1, "1", False, False), (2, "2", False, False), (3, "3", False, False)]
    assert v["ceiling_notice"] is None and v["saturated"] is False
    # two perfect scores: saturated, both marked "=" and sharing rank 1
    d["studies"][0]["rows"][0]["scores"] = [5, 3]; d["studies"][0]["rows"][0]["total"] = 8
    d["studies"][0]["rows"][1]["scores"] = [5, 3]; d["studies"][0]["rows"][1]["total"] = 8
    d["studies"][0]["calibration"]["levels"] = [{"tasks": 2, "passes": 6, "omit_min": 4, "omit_max": 4},
                                                {"tasks": 4, "passes": 10, "omit_min": 6, "omit_max": 8},
                                                {"tasks": 2, "passes": 1, "omit_min": 0, "omit_max": 1}]
    v = results.results_view(d)["studies"][0]
    assert v["saturated"] and v["top_count"] == 2
    assert v["ceiling_notice"] == {"lead": "Saturated at the top.", "text": (
        "2 systems solved all 8 tasks, so this suite cannot tell them apart. They are listed in no particular order, "
        "and a harder suite is needed to rank them.")}
    assert [(r["rank"], r["rank_text"], r["tied"], r["at_ceiling"]) for r in v["rows"]] == [
        (1, "=", True, True), (1, "=", True, True), (3, "3", False, False)]


def test_calibration_numbers_and_texts():
    lv = results.results_view(DATA)["studies"][0]["calibration"]["levels"]
    assert lv[0]["rate_text"] == "83.3%" and lv[0]["attempts_text"] == "5/6 attempts solved \u00b7 2 tasks"
    assert lv[0]["omit_text"] == "Omit one system \u00b7 75.0%\u2013100.0%" and lv[0]["bar_pct"] == "83.33%"
    assert [l["label"] for l in lv] == ["Level 1", "Level 2", "Level 3"]


def test_scores_rows_and_columns():
    s = results.results_view(DATA)["studies"][0]
    assert s["columns"][0] == {"name": "A", "tasks": 5, "label": "A /5", "abbr": None}
    assert s["total_label"] == "All /8" and s["tasks_text"] == "8 tasks"
    r = s["rows"][1]
    assert r["local"] is True and r["bar_pct"] == "50.0%" and r["scores"] == [{"value": 3, "zero": False}, {"value": 1, "zero": False}]
    assert s["rows"][2]["scores"][1] == {"value": 0, "zero": True}
    eng = copy.deepcopy(DATA); eng["studies"][0]["columns"][0][0] = "Integrated Engineering"
    c = results.results_view(eng)["studies"][0]["columns"][0]
    assert c["abbr"] == "Eng." and c["label_short"] == "Eng. /5"


def level(s, n, **values):
    s["calibration"]["levels"][n - 1].update(values)


def regroup(s):
    level(s, 1, tasks=3, passes=6, omit_min=3, omit_max=6)
    level(s, 2, tasks=3, passes=5, omit_min=2, omit_max=5)


@pytest.mark.parametrize("slip,message,edit", [
    ("total is not the sum", "Three", lambda s: s["rows"][2].update(total=2)),
    ("score above its column", "One", lambda s: s["rows"][0].update(scores=[3, 4])),
    ("score missing", "One", lambda s: s["rows"][0].update(scores=[7])),
    ("score a float", "One", lambda s: s["rows"][0].update(scores=[5.0, 2])),
    ("columns miss the task count", "add up to 8 tasks", lambda s: s.update(columns=[["A", 6], ["B", 3]])),
    ("unknown run", "run must be", lambda s: s["rows"][1].update(run="Local")),
    ("rows out of order", r"list One \(7\) above", lambda s: s["rows"].append(s["rows"].pop(0))),
    ("range too high", "Level 2", lambda s: level(s, 2, omit_max=7)),
    ("range too low", "Level 2", lambda s: level(s, 2, omit_min=1)),
    ("three groups in Level 1", "Level 1", regroup),
    ("old system count in the text", "must say", lambda s: s["calibration"].update(description="Eight tasks across two published systems.")),
    ("panel size changed", "Recalibrate difficulty", lambda s: s["calibration"].update(systems=4)),
    ("row newer than the page", "updated", lambda s: s["rows"][2].update(added="2026-01-03")),
    ("half an emoji", "surrogates", lambda s: s["notes"].append("\ud83d")),
])
def test_slips_are_refused(slip, message, edit):
    data = copy.deepcopy(DATA)
    edit(data["studies"][0])
    with pytest.raises(ValueError, match=message):
        results.results_view(data)


def test_results_file_reloads_and_reports(tmp_path):
    p = tmp_path / "results.json"
    f = results.ResultsFile(p)
    assert f.get()[0] is None and "unavailable" in f.get()[1]
    p.write_text(json.dumps(DATA))
    v, e = f.get()
    assert e is None and v["studies"][0]["id"] == "demo"
    bad = copy.deepcopy(DATA); bad["studies"][0]["rows"][2]["total"] = 9
    p.write_text(json.dumps(bad))
    import os
    os.utime(p, (1, 1))
    v, e = f.get()
    assert v is None and "Three" in e
    p.write_text("{not json")
    os.utime(p, (2, 2))
    assert f.get()[0] is None


def test_results_page_serves_every_word_of_the_data(client):
    r = client.get("/results")
    assert r.status_code == 200
    import html, re
    text = html.unescape(re.sub(r"<[^>]+>", " ", r.text))
    text = re.sub(r"\s+", " ", text)
    d = committed()
    for s in d["studies"]:
        for piece in (s["title"], s["summary"], s["kicker"], *s["notes"], s["calibration"]["description"], s["calibration"]["method"],
                      *(t for t, _ in s["links"])):
            assert re.sub(r"\s+", " ", piece) in text, piece[:60]
        for _, u in s["links"]:
            assert 'href="%s"' % html.escape(u) in r.text or u in html.unescape(r.text)
        for row in s["rows"]:
            assert row["system"] in text
    assert d["updated"] in text
    if any(sum(1 for r in s["rows"] if r["total"] == s["tasks"]) >= 2 for s in d["studies"]):
        assert "Saturated at the top." in text
