"""The board page markup: what the JS in site/js/board.js relies on, and what a visitor without JS sees."""
import re

import pytest

from support import seed


@pytest.fixture
def seeded(ctx):
    seed(ctx.db, [
        dict(id="r1", handle="ann", hf_id="o/model-a", quant="FP8", engine="vllm", gpu_name="G1", created=1,
             scenes={"c1": {"agg_tps": 100.0}, "c8": {"agg_tps": 400.0}, "c64": {"agg_tps": 800.0, "tok_per_joule": 2.0}}),
        dict(id="r2", handle="bob", hf_id="o/model-b", quant="Q4", engine="sglang", gpu_name="G2", created=2,
             scenes={"c1": {"agg_tps": 90.0}, "c64": {"agg_tps": 700.0}, "ctx32k": {"agg_tps": 300.0}}),
    ])
    return ctx


def test_ruler_has_seven_stops_one_current_and_real_links(client, seeded):
    h = client.get("/board?scene=c8").text
    stops = re.findall(r'<a class="stop" href="([^"]+)" data-scene="(\w+)"([^>]*)>', h)
    assert [s[1] for s in stops] == ["c1", "c8", "c16", "c32", "c64", "ctx32k", "ctx128k"]
    assert [s[1] for s in stops if "aria-current" in s[2]] == ["c8"]
    assert all(s[0].startswith("/board?") or s[0] == "/board" for s in stops)
    assert '--at-n:0.1111' in h


def test_readings_are_links_that_choose_the_metric(client, seeded):
    h = client.get("/board?sort=ttft").text
    reads = re.findall(r'<a class="reading" href="([^"]+)" data-metric="(\w+)"( aria-current="true")?', h)
    assert [r[1] for r in reads] == ["agg_tps", "per_agent_tps", "ttft"]
    assert [r[1] for r in reads if r[2]] == ["ttft"]
    assert 'data-metric="ttft_median_s"' in h            # the chart follows the sort
    assert 'data-metric="tok_per_joule"' in client.get("/board?sort=efficiency").text
    assert 'data-metric="agg_tps"' in client.get("/board?sort=ttft&m=agg_tps").text   # unless the URL says otherwise


def test_filters_are_a_get_form_with_a_no_js_apply_button(client, seeded):
    h = client.get("/board").text
    form = re.search(r'<form class="filters" method="get" action="/board".*?</form>', h, re.S).group(0)
    for name in ("scene", "q", "model", "gpu", "engine", "sort", "verified", "all"):
        assert 'name="%s"' % name in form
    assert 'type="submit"' in form
    assert 'action="/"' in client.get("/").text


def test_rows_are_keyed_ranked_and_carry_rank_at_each_load(client, seeded):
    h = client.get("/board").text
    rows = re.findall(r'<tr data-run="(\w+)" data-url="([^"]+)"(.*?)</tr>', h, re.S)
    assert [r[0] for r in rows] == ["r1", "r2"]
    assert len(set(r[0] for r in rows)) == len(rows)
    for _, _, body in rows:
        assert len(re.findall(r'class="rk[ "]', body)) == 7
        assert 'data-pick=' in body and 'class="cmp-link"' in body     # tick box with JS, Compare link without


def test_context_load_shows_bars_instead_of_the_curve(client, seeded):
    h = client.get("/board?scene=ctx32k").text
    assert '<ol class="bars">' in h and 'class="sc-svg' not in h and 'data-kind="context"' in h


def test_home_has_the_replay_with_data_attributes_and_board_does_not(client, seeded):
    home, board = client.get("/").text, client.get("/board").text
    assert re.search(r'<div id="replay" data-replay data-run="r\d" data-scene="c64" data-scenes="[^"]+"', home)
    assert "replay.css" in home and "replay.js" in home
    assert "data-replay" not in board and "replay.js" not in board and 'id="replay"' not in board
    assert "How a run is checked" in home and "How a run is checked" in board


def test_morph_regions_and_no_inline_behaviour(client, seeded):
    h = client.get("/").text
    assert 'id="board" data-morph' in h and 'id="replay-cap" data-morph' in h
    assert not re.search(r"<script(?![^>]*(src=|type=\"application/json\"))[^>]*>(?!\(function)", h)
    assert not re.search(r"\son\w+=", h) and "javascript:" not in h
    assert "\u2014" not in h and "!<" not in h


def test_show_more_link_uses_limit(client, ctx):
    seed(ctx.db, [dict(id="x%03d" % i, handle="u%d" % i, hf_id="o/m%d" % i, quant="Q", engine="e", gpu_name="G", created=i,
                       scenes={"c64": {"agg_tps": 100.0 + i}}) for i in range(60)])
    h = client.get("/board").text
    assert h.count("<tr data-run=") == 50 and "limit=100" in h and "Show 10 more" in h
    assert client.get("/board?limit=100").text.count("<tr data-run=") == 60
    assert client.get("/board?limit=zz").text.count("<tr data-run=") == 50
