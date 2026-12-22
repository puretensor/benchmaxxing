"""The run page: what it says for a verified run, a flagged one, one with missing loads, no GPU list, hostile text, and in capture mode."""
import json
import re

import pytest

from support import seed


def runs(ctx, extra=()):
    seed(ctx.db, [
        dict(id="r1", handle="ann", hf_id="o/model-a", quant="FP8", engine="vllm", gpu_name="G1", created=1,
             scenes={"c1": {"agg_tps": 100.0}, "c8": {"agg_tps": 400.0}, "c64": {"agg_tps": 800.0}}),
        dict(id="r2", handle="ann", hf_id="o/model-a", quant="FP8", engine="vllm", gpu_name="G1", created=2,
             scenes={"c64": {"agg_tps": 900.0}}),
        dict(id="r3", handle="bob", hf_id="o/model-b", quant="Q4", engine="sglang", gpu_name="G2", created=3,
             scenes={"c1": {"agg_tps": 90.0}, "c64": {"agg_tps": 700.0}}),
        *extra,
    ])


def patch(ctx, rid, meta=None, checks=None, status=None):
    with ctx.db.tx() as c:
        row = c.execute("SELECT meta, checks FROM runs WHERE id=?", (rid,)).fetchone()
        m = json.loads(row["meta"])
        if meta:
            m.update(meta)
        c.execute("UPDATE runs SET meta=?, checks=?, status=COALESCE(?, status) WHERE id=?",
                  (json.dumps(m), json.dumps(checks if checks is not None else json.loads(row["checks"])), status, rid))
        c.execute("UPDATE scenes SET status='flagged' WHERE run_id=? AND scene='c64'", (rid,)) if status == "flagged" else None


def test_verified_run_answers_for_the_chosen_load(client, ctx):
    runs(ctx)
    html = client.get("/run/r1?scene=c8").text
    assert "With 8 agents at once, this run" in html and "Verified: 3 of 3 checks passed" in html
    assert html.count('class="sc sc-compact"') == 3 and 'id="c-agg"' in html and 'id="c-ttft"' in html
    assert 'class="stop" href="/run/r1?scene=c64"' in html and 'data-scene="c8"' in html and 'aria-current="true"' in html
    assert re.search(r'id="replay" data-run="r1" data-scene="c8" data-agents="8" data-scenes="c1,c8,c64"', html)
    assert 'data-morph' in html and 'id="run-top"' in html
    assert "Flagged" not in html
    assert len(re.findall(r"<script(?![^>]*src=)[^>]*>", html)) == 1   # only the theme snippet; nothing inline
    assert "onclick" not in html


def test_not_the_best_run_of_its_setup_links_the_best(client, ctx):
    runs(ctx)
    page = client.get("/run/r1?scene=c64").text
    assert "not the best run of its setup" in page and 'href="/run/r2?scene=c64"' in page
    best = client.get("/run/r2?scene=c64").text
    assert "not the best run of its setup" not in best and "of 2 setups on the board" in best


def test_flagged_run_says_which_check_failed_where_and_what_was_measured(client, ctx):
    runs(ctx)
    checks = [{"name": "c1: all agents sent together", "ok": True, "detail": "spread 0.00 s"},
              {"name": "c8: agents ran concurrently", "ok": False, "detail": "5 of 8 running at once"},
              {"name": "c64: agents ran concurrently", "ok": False, "detail": "40 of 64 running at once"}]
    patch(ctx, "r1", checks=checks, status="flagged")
    page = client.get("/run/r1?scene=c64").text
    assert "Flagged: 2 of 3 checks failed" in page and "2 checks failed" in page
    assert "Ran together" in page and "with 8 agents at once" in page and "5 of 8 running at once" in page and "40 of 64 running at once" in page
    assert page.count('class="g bad"') == 2 and 'id="chk-' in page
    assert "1 failed" in page and "this load" in page            # the table marks the load, the answer says it for this load
    assert "Flagged" not in client.get("/run/r3").text


def test_missing_loads_are_shown_as_not_run_and_never_filled(client, ctx):
    runs(ctx)
    page = client.get("/run/r2").text      # only c64
    assert page.count(">Not run<") == 6 and "Not run, so not checked: 1, 8, 16, 32, 32K x16, 125K." in page
    assert 'class="stop is-missing"' in page and "<tr class=\"is-missing\">" in page


def test_no_gpu_list_and_sparse_metadata(client, ctx):
    runs(ctx)
    patch(ctx, "r1", meta={"system": {}, "model": {}, "engine": {}})
    page = client.get("/run/r1")
    assert page.status_code == 200 and "Not recorded" in page.text


def test_hostile_text_is_escaped_and_long_notes_fold_away(client, ctx):
    runs(ctx)
    patch(ctx, "r1", meta={"engine": {"name": "vllm", "command": "x" * 500, "notes": "<script>alert(1)</script>\n" + "word " * 200}})
    page = client.get("/run/r1").text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert '<details><summary>Notes from the submitter' in page


def test_capture_mode_is_the_replay_alone(client, ctx):
    runs(ctx)
    page = client.get("/run/r1?capture=1&scene=c8").text
    assert '<body class="capture">' in page and "<header" not in page and "<footer" not in page
    assert 'id="replay"' in page and 'data-scene="c8"' in page and 'data-label="' in page
    assert "Every load" not in page and 'id="run-top"' not in page and "js/run.js" in page


@pytest.mark.parametrize("scene", ["c1", "c8", "c64", "zz", "ctx128k"])
def test_every_scene_param_renders(client, ctx, scene):
    runs(ctx)
    assert client.get("/run/r1?scene=" + scene).status_code == 200
