"""The Results page against its JSON, and the slips tool/build_results.py must refuse to publish.

Run: python3 -m unittest discover -s tests -v   (standard library only; writes nothing to site/)
"""
import copy
import html
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tool"))
import build_results  # noqa: E402

EMPTY = "<main>%s%s</main>\n" % (build_results.BEGIN, build_results.END)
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


def build(data):
    """Run the tool on a site of its own. Returns the page it leaves there and the error it stopped with."""
    with tempfile.TemporaryDirectory() as d:
        site, error = Path(d), None
        (site / "results.json").write_text(json.dumps(data), encoding="utf-8")
        (site / "results.html").write_text(EMPTY, encoding="utf-8")
        with mock.patch.object(build_results, "SITE", site):
            try:
                build_results.main()
            except ValueError as e:
                error = str(e)
        return (site / "results.html").read_text(encoding="utf-8"), error


class Results(unittest.TestCase):
    def test_page_matches_json(self):
        page = (build_results.SITE / "results.html").read_text(encoding="utf-8")
        self.assertEqual(page, build_results.render(),
                         "site/results.html is out of date. Its tables come from site/results.json: edit the JSON, "
                         "not the tables, then run: python3 tool/build_results.py")

    def test_sound_data_is_published(self):
        page, error = build(DATA)
        self.assertIsNone(error)
        text = html.unescape(re.sub("<[^>]+>", "", page))
        for s in ("Two\xa0local", "Level 1\xa083.3%", "5/6 attempts solved · 2 tasks", "75.0%–100.0%"):
            self.assertIn(s, text)

    def test_slips_are_refused(self):
        def level(s, n, **values): s["calibration"]["levels"][n - 1].update(values)

        def regroup(s):
            level(s, 1, tasks=3, passes=6, omit_min=3, omit_max=6)
            level(s, 2, tasks=3, passes=5, omit_min=2, omit_max=5)

        for slip, message, edit in (
                ("total is not the sum", "Three", lambda s: s["rows"][2].update(total=2)),
                ("score above its column", "One", lambda s: s["rows"][0].update(scores=[3, 4])),
                ("score missing", "One", lambda s: s["rows"][0].update(scores=[7])),
                ("columns miss the task count", "add up to 8 tasks", lambda s: s.update(columns=[["A", 6], ["B", 3]])),
                ("unknown run", "run must be", lambda s: s["rows"][1].update(run="Local")),
                ("rows out of order", r"list One \(7\) above", lambda s: s["rows"].append(s["rows"].pop(0))),
                ("range too high", "Level 2", lambda s: level(s, 2, omit_max=7)),
                ("range too low", "Level 2", lambda s: level(s, 2, omit_min=1)),
                ("three groups in Level 1", "Level 1", regroup),
                ("old system count in the text", "must say", lambda s: s["calibration"].update(
                    description="Eight tasks across two published systems.")),
                ("row newer than the page", "updated", lambda s: s["rows"][2].update(added="2026-01-03")),
                ("half an emoji", "surrogates", lambda s: s["notes"].append("\ud83d"))):
            with self.subTest(slip):
                data = copy.deepcopy(DATA)
                edit(data["studies"][0])
                page, error = build(data)
                self.assertRegex(error or "not refused", message)
                self.assertEqual(page, EMPTY, "a refused build must leave the page alone")


if __name__ == "__main__":
    unittest.main()
