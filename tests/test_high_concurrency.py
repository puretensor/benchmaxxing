"""High-concurrency scenes (c128, c256, c512, c1024): prompt stability, uniqueness, bundle budget,
adaptive log2 ruler/chart scaling, Ember counter detection, and submit/run/compare integration."""
import json
import math
import re

import pytest

from benchmaxxing import charts, pages, queries, scoring
from benchmaxxing import suite as su
from support import bmx, gz, make_bundle, seed


def test_core_prompts_0_to_63_are_byte_identical_to_legacy_suite():
    nonce = "deadbeef12345678"
    for i in range(64):
        expected = "[bmx %s c64 %d]\nWrite %s in %s. Production quality: types, error handling, and unit tests. Output the code with brief comments, no long preamble." % (
            nonce, i, bmx.TASKS[i % 16], bmx.LANGS[(i // 16) % 4]
        )
        assert bmx.build_prompt("c64", i, nonce) == expected


def test_c1024_generates_1024_distinct_deterministic_prompts():
    nonce = "0123456789abcdef"
    prompts = [bmx.build_prompt("c1024", i, nonce) for i in range(1024)]
    # Strip the unique opening tag to verify the task instructions themselves are 1,024 distinct prompts.
    bodies = [p.split("\n", 1)[1] for p in prompts]
    assert len(set(bodies)) == 1024
    assert bmx.build_prompt("c1024", 1023, nonce) == prompts[1023]


def test_expand_scenes_presets_and_dedup():
    assert bmx.expand_scenes("default") == su.CORE_SCENES
    assert bmx.expand_scenes("high") == ["c1", "c8", "c16", "c32", "c64", "c128", "c256", "c512", "c1024"]
    assert bmx.expand_scenes("all") == su.SCENE_ORDER
    assert bmx.expand_scenes("c1,c64,c1024,c64") == ["c1", "c64", "c1024"]


def test_ember_prometheus_counters_parsed():
    sample = (
        'ember_decode_tokens_total{rank="0"} 12345\n'
        'ember_prefill_tokens_total{rank="0"} 98765\n'
    )
    assert bmx.read_counters(sample, "ember") == [12345.0, 98765.0]


def test_c128_and_c1024_bundles_ingest_verified_within_raw_budget(client, api, settings):
    key = api.key("ember_test")
    ch = api.challenge(key, ["c128", "c1024"])
    b = make_bundle(ch["id"], ch["nonce"], ("c128", "c1024"), engine="ember", tokens=24, tps=60.0, stagger=0.0005)
    raw_bytes = json.dumps(b, separators=(",", ":")).encode()
    assert len(raw_bytes) < settings.max_raw
    r = api.submit(key, gz(b))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "verified"
    rid = body["id"]
    run = client.get("/api/runs/" + rid).json()
    assert run["scenes"]["c128"]["agents"] == 128
    assert run["scenes"]["c1024"]["agents"] == 1024
    assert run["scenes"]["c1024"]["itl_p95_ms"] is not None
    # Trace downloads cleanly and carries all 1,024 streams.
    tr = client.get(f"/api/runs/{rid}/trace/c1024")
    assert tr.status_code == 200
    assert len(tr.json()["streams"]) == 1024


def test_full_c1024_cap_bundle_stays_under_raw_limit(settings):
    # Realistic worst-case size estimate for c1024 at full 120-token cap stays comfortably below 12 MiB.
    b = make_bundle("ch0", "0123456789abcdef", ("c1024",), tokens=120, tps=80.0, text=lambda i, k: "tok ")
    raw_len = len(json.dumps(b, separators=(",", ":")).encode())
    assert raw_len < 4 * 1024 * 1024, f"c1024 raw size {raw_len} too large"


def test_c128_fault_detection_rejects_wrong_stream_count_and_tampered_prompt(client, api):
    key = api.key("faulty_hi")
    ch = api.challenge(key, ["c128"])
    b = make_bundle(ch["id"], ch["nonce"], ("c128",), tokens=10)
    b["scenes"][0]["streams"].pop()
    r = api.submit(key, gz(b))
    assert r.status_code == 422 and "expected 128 streams, got 127" in r.text

    b2 = make_bundle(ch["id"], ch["nonce"], ("c128",), tokens=10)
    b2["scenes"][0]["streams"][100]["prompt_sha256"] = "0" * 64
    r2 = api.submit(key, gz(b2))
    assert r2.status_code == 422 and "c128 stream 100: prompt is not the suite prompt" in r2.text


def test_adaptive_ruler_and_log2_chart_expand_only_when_high_concurrency_present(client, ctx):
    seed(ctx.db, [
        dict(id="core1", handle="ann", hf_id="o/model-a", quant="MXFP4", engine="flare", gpu_name="G1", created=1,
             scenes={"c1": {"agg_tps": 809.0}, "c64": {"agg_tps": 5105.0}}),
    ])
    # Without high-concurrency runs: board stays on 7-stop linear 1..64 scale.
    h0 = client.get("/board?scene=c64").text
    stops0 = re.findall(r'<a class="stop" href="[^"]+" data-scene="(\w+)"', h0)
    assert stops0 == ["c1", "c8", "c16", "c32", "c64", "ctx32k", "ctx128k"]
    assert "log x-axis" not in h0

    # Navigating directly to c1024 still works cleanly even before any c1024 run exists.
    h_empty = client.get("/board?scene=c1024").text
    assert "No run includes 1,024 agents yet." in h_empty

    # Add a high-concurrency run (Ember-style): board expands automatically to log2 1..1024.
    seed(ctx.db, [
        dict(id="hi1", handle="ember", hf_id="o/model-a", quant="MXFP4", engine="ember", gpu_name="G1", created=2,
             scenes={"c1": {"agg_tps": 582.5}, "c64": {"agg_tps": 4392.2}, "c128": {"agg_tps": 6844.6},
                     "c256": {"agg_tps": 9606.9}, "c512": {"agg_tps": 11993.8}, "c1024": {"agg_tps": 14670.7}}),
    ])
    ctx.snapshot.invalidate()
    h1 = client.get("/board?scene=c1024").text
    stops1 = re.findall(r'<a class="stop" href="[^"]+" data-scene="(\w+)"', h1)
    assert stops1 == ["c1", "c8", "c16", "c32", "c64", "c128", "c256", "c512", "c1024", "ctx32k", "ctx128k"]
    assert "log x-axis" in h1
    assert "14,671" in h1
    assert 'class="c-loads is-wide"' in h1

    # Verify stop_pos matches log2_scale exactly across 1..1024.
    assert su.stop_pos(1, 1024) == 0.0
    assert su.stop_pos(64, 1024) == pytest.approx(0.6)
    assert su.stop_pos(128, 1024) == pytest.approx(0.7)
    assert su.stop_pos(1024, 1024) == 1.0

    # Core run page keeps the clean 7-stop ruler (doesn't clutter with missing 128..1K),
    # while high-concurrency run page shows all its high-concurrency loads.
    r_core = client.get("/run/core1").text
    assert 'data-scene="c1024"' not in r_core
    r_hi = client.get("/run/hi1?scene=c1024").text
    assert 'data-scene="c1024"' in r_hi and "1,024 agents at once" in r_hi
    assert "--scenes c1,c64,c128,c256,c512,c1024" in r_hi

    # Compare page mixes a c1..c64 run and a c1..c1024 run cleanly on log2 1..1,024.
    cmp_html = client.get("/compare?runs=core1,hi1").text
    assert "from 1 to 1,024 (log scale)" in cmp_html
    assert "1,024 agents at once" in cmp_html


def test_submit_page_offers_high_concurrency_and_ember(client):
    html = client.get("/submit").text
    assert "High concurrency (optional)" in html
    assert '<option value="ember">Ember</option>' in html
    # High-concurrency boxes are unchecked by default so default command stays clean.
    assert '<input type="checkbox" name="scenes" value="c1024">' in html
    assert "--scenes" not in re.search(r'<pre id="cmd-main">.*?</pre>', html, re.S).group(0)
    # Selecting c1024 emits --scenes with c1024.
    html2 = client.get("/submit?scenes=c1,c64,c128,c1024&engine=ember").text
    assert "--engine ember" in html2 and "--scenes c1,c64,c128,c1024" in html2
