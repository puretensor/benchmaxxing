"""Latency is additive, uses the selected load, and never ranks an unknown ahead of zero."""
import re

import pytest

from benchmaxxing import db
from support import seed


@pytest.fixture
def timings(ctx):
    seed(ctx.db, [
        dict(id=rid, handle="ann", hf_id="lab/" + name, hidden=rid == "private",
             scenes={"c64": {"agg_tps": rate}, "ctx32k": {"agg_tps": rate / 2}})
        for rid, name, rate in [("old", "blue", 100), ("fast", "blue", 105), ("other", "gold", 80),
                                ("absent", "grey", 200), ("private", "hidden", 220)]
    ])
    with ctx.db.tx() as c:
        c.executemany("INSERT INTO scene_latency VALUES (?,?,?,?,?,?)", [
            ("fast", "c64", 0.0, 27.2, 900, db.LATENCY_VERSION),
            ("old", "c64", 8.5, 13.4, 845, db.LATENCY_VERSION),
            ("other", "c64", 8.5, 11.3, 825, db.LATENCY_VERSION),
            ("other", "ctx32k", 12.3, 15.9, 420, db.LATENCY_VERSION),
            ("private", "c64", 1.0, 1.2, 930, db.LATENCY_VERSION),
            ("absent", "c64", 1.0, 1.2, 930, db.LATENCY_VERSION + 1),
        ])


def test_itl_board_preserves_default_json_and_uses_best_run_for_each_percentile(client, timings):
    def rows(query):
        return client.get("/api/board?" + query).json()["rows"]

    plain = rows("")
    assert [r["id"] for r in plain] == ["absent", "fast", "other"]
    assert all("itl_p95_ms" not in r["metrics"] for r in plain)
    assert rows("latency=1")[1]["metrics"]["itl_p95_ms"] == 0
    assert [r["id"] for r in rows("sort=itl_p95_ms")] == ["fast", "other", "absent"]
    by99 = rows("sort=itl_p99_ms")
    assert [r["id"] for r in by99] == ["other", "old", "absent"]
    assert by99[0]["metrics"]["itl_p99_ms"] == 11.3
    assert "itl_p99_ms" not in by99[2]["metrics"]
    assert [r["id"] for r in rows("sort=itl_p99_ms&best=0")] == ["other", "old", "fast", "absent"]
    assert rows("") == plain


def test_itl_run_api_and_speed_chart_use_the_same_scene(client, timings):
    runs = client.get("/api/runs").json()["runs"]
    assert "private" not in [r["id"] for r in runs]
    assert client.get("/api/runs/private").status_code == 404
    for rid in ("other", "fast", "absent"):
        scenes = client.get("/api/runs/" + rid).json()["scenes"]
        for value in scenes.values():
            value.pop("title")
        assert scenes == next(r["scenes"] for r in runs if r["id"] == rid)
    assert "itl_p95_ms" not in scenes["c64"]
    page = client.get("/board?sort=itl_p95_ms").text
    assert 'data-metric="itl_p95_ms"' in page and "Lower is better" in page
    assert 'aria-sort="ascending"' in page and "2 of 3 with complete timing" in page
    assert '0.0 <small>ms</small>' in page and 'href="/method#itl"' in page
    assert re.findall(r'<tr data-run="(.*?)"', page) == ["fast", "other", "absent"]
    assert 'id="itl"' in client.get("/method").text
    context = client.get("/board?scene=ctx32k&sort=itl_p99_ms").text
    assert '15.9 <small>ms</small>' in context and '1 of 3 with complete timing' in context
    empty = client.get("/board?sort=itl_p95_ms&q=grey").text
    assert 'No complete token timings' in empty and 'data-curve' not in empty
    assert ': incomplete token timing</span>' in empty and ': not run</span>' in empty
    assert 'No measured result' in empty and 'id="ruler"' in empty
