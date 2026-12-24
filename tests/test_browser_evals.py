"""The model evaluations in a real browser: no errors, no sideways scroll at any width, links that land, the compare form without
JavaScript, and downloads that parse. Needs the system python3 with playwright (the venv has neither), so it skips where absent."""
import json
import subprocess
from pathlib import Path

import pytest

from benchmaxxing import evals
from test_browser import PY, have_browser, live  # noqa: F401  (the fixture starts the app)

HERE = Path(__file__).parent
DATA = HERE.parent / "site" / "evaluations"
pytestmark = pytest.mark.skipif(not have_browser(PY), reason="no python3 with playwright and a browser here")


@pytest.fixture(scope="module")
def seen(live):  # noqa: F811
    r = subprocess.run([PY, str(HERE / "browser" / "evals_checks.py"), live], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_no_console_errors_failed_requests_or_page_errors(seen):
    assert seen["errors"] == []


def test_no_page_scrolls_sideways_at_any_width(seen):
    over = seen["overflow"]
    assert len(over) == 4 * 7 and all(v <= 0 for v in over.values()), {k: v for k, v in over.items() if v > 0}


def test_contents_and_figure_links_all_land(seen):
    assert all(not v for v in seen["missing"].values()), seen["missing"]
    assert all(n >= 5 for p, n in seen["toc_counts"].items() if p != "/evaluations"), seen["toc_counts"]
    assert seen["toc_hash"] == "#limits" and seen["limits_in_view"] and seen["toc_current"] in ("#methods", "#limits")


def test_picking_a_system_marks_it_in_every_figure_and_lets_go(seen):
    assert seen["pin_is_button_in_th"] == 1 and seen["th_role"] is None   # a real button inside a header cell that keeps its role
    assert seen["pin_marked"] >= 2 and seen["pin_bar"] == 1 and seen["pin_cleared"] == 0 and seen["escape_cleared"] == 0


def test_the_names_are_one_tab_stop_and_clear_is_next(seen):
    assert seen["tab_stops"] == 1 and seen["tab_stops_other_figures"] == 0
    assert seen["clear_next"] == "Clear" and seen["bar_after_escape"] == 0
    assert seen["note_by_keyboard"].startswith("lvl-note: Shown at High") and len(seen["note_taps"]) == 2 and all(t.startswith("Shown at High") for t in seen["note_taps"])


def test_matrix_headers_keep_their_role_and_cells_work_by_keyboard_and_touch(seen):
    assert all(r is None for r in seen["matrix_roles"]) and len(seen["matrix_roles"]) == len(evals.build(DATA)["studies"]["workday-3"]["systems"])
    assert seen["matrix_tabstops"] == 1 and seen["focus_tip"].count(":") >= 2
    assert seen["tap_tip"].count(":") >= 2
    assert seen["phone_matrix_buttons"] == 0      # too narrow to be a target: the names in Figure 1 do the job
    assert set(seen["cell_sr"]) <= {"solved", "delivered, at least one check failed", "no usable answer", "ran out of context", "stopped at the output limit"}


def test_short_screens_do_not_lose_the_viewport_to_sticky_parts(seen):
    assert seen["short_sticky"] == "static" and seen["short_toc"] == [True, "auto"]


def test_the_same_system_twice_asks_for_two_different_ones(seen):
    text, a, b = seen["same"]
    assert "Choose two different systems." in text and a == b == "hydra-1-flash"


def test_matrix_cells_have_a_tooltip(seen):
    assert seen["tip"].count(":") >= 2


def test_the_compare_form_works_without_javascript(seen):
    for sid, c in seen["compare"].items():
        assert c["url"].split("#")[0].endswith(f"/evaluations/{sid}?a={c['a_id']}&b={c['b_id']}"), (sid, c["url"])
        assert c["sel_a"] == c["a_id"] and c["sel_b"] == c["b_id"], sid
        assert c["a"] in c["verdict"] and c["b"] in c["verdict"] and ("They differ after adjustment" in c["verdict"] or "cannot separate" in c["verdict"]), sid
    assert seen["nojs_figures"] == len(evals.build(DATA)["studies"]["clients"]["figures"]) + 1   # and the run-conditions table


def test_downloads_parse_and_match_the_data(seen):
    built = evals.build(DATA)
    assert set(seen["downloads"]) == set(evals.ORDER)
    for sid, d in seen["downloads"].items():
        assert d["study"] == sid and d["json_type"] == "application/json" and "attachment" in d["csv_disposition"], sid
        v = built["studies"][sid]
        extra = 2 * v["facts"]["placement_n"] if sid == "checkpoint-update" else 0   # the placement tasks are rows of the CSV but not counted as attempts
        assert d["csv_rows"] == v["attempts"] + extra and len(d["csv_cols"]) >= 5, sid


def test_every_scale_lines_up_with_its_rows_at_every_width(seen):
    """The 100% tick against the ceiling line, and every tick against the gridlines, within a pixel, from a phone to a wide screen."""
    assert {k.split("/")[0] for k in seen["axis"]} == {"320", "390", "480", "600", "768", "1024", "1440"}
    checked = 0
    for k, rows in seen["axis"].items():
        for r in rows:
            assert r["matched"] >= 2, (k, r)
            assert r["worst"] <= 1.0 and r["dx"] <= 1.0 and abs(r["axis_w"] - r["row_w"]) <= 1.0, (k, r)
            checked += 1
    assert checked > 100


def test_every_figure_has_its_title_above_the_key_and_the_caption_below(seen):
    n = 0
    for path, figs in seen["figures"].items():
        for f in figs:
            assert f["first"] == "fig-title" and f["last"] == "FIGCAPTION" and f["named"], (path, f)
            assert f["title"].startswith("Figure ") and f["title_y"] < f["body_y"], (path, f)
            n += 1
    assert n >= 12


def test_the_plot_gets_room_on_a_tablet(seen):
    wide = [r["row_w"] for k, rows in seen["axis"].items() if k.split("/")[0] in ("768", "1024") for r in rows if r["table"].startswith("forest")]
    assert wide and min(wide) >= 280, min(wide, default=0)
