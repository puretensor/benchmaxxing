"""The scoring contract: metrics, check names and details, timing modes, cold allowance, gpu names."""
import copy

import pytest

from benchmaxxing import scoring
from benchmaxxing.suite import Suite
from support import bmx, make_bundle, make_scene


@pytest.fixture
def suite(settings):
    return Suite(settings)


CH = {"id": "ch1", "user_id": 1, "nonce": "nonce0123456789a", "scenes": "[]", "created": 1000.0, "used": 0}
USER = {"id": 1}


def check(b, suite, ch=CH, **kw):
    return scoring.check_bundle(b, USER, ch, suite, now=1000.0 + 60, **kw)


def bundle(scenes=("c1", "c8"), **kw):
    return make_bundle("ch1", CH["nonce"], scenes, **kw)


def test_valid_bundle_names_and_details(suite):
    hard, checks = check(bundle(("c1", "c8")), suite)
    assert hard == []
    assert [c["name"] for c in checks] == [
        "c1: all agents sent together", "c1: prompts were cold", "c1: outputs are distinct",
        "c1: characters per token plausible", "c1: per-agent speed plausible", "c1: token timing from the server",
        "c8: all agents sent together", "c8: agents ran concurrently", "c8: prompts were cold", "c8: outputs are distinct",
        "c8: characters per token plausible", "c8: per-agent speed plausible", "c8: token timing from the server"]
    by = {c["name"]: c for c in checks}
    assert all(c["ok"] for c in checks)
    assert by["c8: all agents sent together"]["detail"] == "spread 0.07 s"
    assert by["c8: agents ran concurrently"]["detail"] == "8 of 8 running at once"
    assert by["c8: prompts were cold"]["detail"] == "no cached prompt tokens"
    assert by["c8: outputs are distinct"]["detail"] == "8 distinct of 8"
    assert by["c1: characters per token plausible"]["detail"].endswith(" chars/token")
    assert by["c1: per-agent speed plausible"]["detail"] == "50 tok/s"
    assert by["c1: token timing from the server"]["detail"] == "exact per-chunk counts"
    assert [n for n, _ in scoring.SCENE_CHECKS][0] == "all agents sent together"


def test_metrics_are_computed_from_the_trace(suite):
    sc = make_scene("c8", "n", tokens=100, tps=50.0, ttft=0.5)
    m = scoring.scene_metrics(sc, bmx.SCENES["c8"])
    t0, t1 = min(s["start"] for s in sc["streams"]), max(s["end"] for s in sc["streams"])
    assert m["agents"] == 8 and m["generated"] == 800 and m["wall_s"] == round(t1 - t0, 3)
    assert m["agg_tps"] == round(800 / (t1 - t0), 1)
    assert m["per_agent_tps"] == 50.0 or abs(m["per_agent_tps"] - 50.0) < 1.0
    assert m["ttft_median_s"] == 0.5 and m["ttft_p90_s"] == 0.5 and m["ttft_max_s"] == 0.5
    assert m["prompt_tokens"] == 8 * 40 and m["peak_prefill_tps"] == round(320 / 0.5) and m["prefill_source"] == "estimate"
    assert m["token_timing"] == "exact" and "tok_per_joule" not in m and "avg_power_w" not in m
    assert list(m)[:4] == ["agents", "generated", "prompt_tokens", "wall_s"]


def test_percentiles_and_peak_prefill_from_counters():
    sc = make_scene("c8", "n", tokens=50)
    for i, s in enumerate(sc["streams"]):
        s["ttft"] = 0.1 * (i + 1)
    sc["telemetry"]["engine"] = [[0.0, 0, 0], [0.5, 0, 100], [1.5, 0, 700], [2.5, 0, 800]]
    m = scoring.scene_metrics(sc, bmx.SCENES["c8"])
    assert m["ttft_median_s"] == round((0.4 + 0.5) / 2, 4) and m["ttft_p90_s"] == 0.7 and m["ttft_max_s"] == 0.8
    assert m["prefill_source"] == "engine counter" and m["peak_prefill_tps"] == 600  # (700-100)/(1.5-0.5)


def test_energy_needs_five_seconds_and_four_samples():
    sc = make_scene("c1", "n", tokens=1000, tps=100.0)  # ~10 s
    t0 = sc["streams"][0]["start"]
    sc["telemetry"]["gpu"] = [[t0 + i * 0.5, [100.0, 100.0], [0, 0]] for i in range(-1, 22)]
    m = scoring.scene_metrics(sc, bmx.SCENES["c1"])
    assert m["avg_power_w"] == 200 and m["tok_per_joule"] == pytest.approx(1000 / (200 * m["wall_s"]), rel=0.02)
    short = make_scene("c1", "n", tokens=100, tps=100.0)  # about 1 s: never reported
    short["telemetry"]["gpu"] = sc["telemetry"]["gpu"]
    assert "tok_per_joule" not in scoring.scene_metrics(short, bmx.SCENES["c1"])


def test_timing_modes():
    base = make_scene("c1", "n", tokens=100)
    assert scoring.timing_mode(base) == ("exact", 0, 100)
    est = copy.deepcopy(base); est["token_timing"] = "chunk"
    for s in est["streams"]:
        s["usage_final"] = False
    assert scoring.timing_mode(est)[0] == "chunk"
    one = copy.deepcopy(base); one["token_timing"] = "chunk"      # llama.cpp: server count agrees with chunk count
    assert scoring.timing_mode(one) == ("one per chunk", 0, 100)
    paired = copy.deepcopy(one); paired["streams"][0]["completion_tokens"] = 102; paired["streams"][0]["events"] = paired["streams"][0]["events"][:100]
    assert scoring.timing_mode(paired) == ("one per chunk", 2, 102)   # 2 of 102 is within the 2% allowance
    many = copy.deepcopy(one); many["streams"][0]["completion_tokens"] = 130
    assert scoring.timing_mode(many)[0] == "chunk"
    old = copy.deepcopy(one)                                      # bundles from before usage_final: usage iff prompt_tokens
    for s in old["streams"]:
        del s["usage_final"]
    assert scoring.timing_mode(old)[0] == "one per chunk"
    old["streams"][0]["prompt_tokens"] = 0
    assert scoring.timing_mode(old)[0] == "chunk"
    assert scoring.timing_mode({"streams": []}) == ("chunk", 0, 0)


def test_timing_check_details(suite):
    b = bundle(("c1",))
    sc = b["scenes"][0]; sc["token_timing"] = "chunk"
    _, checks = check(b, suite)
    assert checks[-1] == {"name": "c1: token timing from the server", "ok": True,
                          "detail": "one token per chunk, checked against the server's own token count"}
    for s in sc["streams"]:
        s["usage_final"] = False
    _, checks = check(b, suite)
    assert checks[-1]["ok"] is False and checks[-1]["detail"] == "estimated from chunk count"


def test_cold_allowance_and_cold_check(suite):
    # template tokens + the shared head ("[bmx <nonce> c8 "), or 2% of a long prompt
    head = len(bmx.shared_head("c8", CH["nonce"]))
    assert scoring.cold_allowance("c8", CH["nonce"], 100) == 32 + head
    assert scoring.cold_allowance("ctx32k", CH["nonce"], 100000) == 2000
    b = bundle(("c8",), cached=32 + head, prompt_tokens=40)
    ok = {c["name"]: c for c in check(b, suite)[1]}["c8: prompts were cold"]
    assert ok["ok"] and ok["detail"] == "8 of 8 streams reused only the shared template and run tag (at most %d tokens)" % (32 + head)
    b = bundle(("c8",), cached=32 + head + 1, prompt_tokens=40)
    bad = {c["name"]: c for c in check(b, suite)[1]}["c8: prompts were cold"]
    assert not bad["ok"] and bad["detail"] == "8 of 8 streams report cached prompt tokens beyond the shared template and run tag"


def test_soft_checks_flag_without_rejecting(suite):
    b = bundle(("c8",))
    for i, s in enumerate(b["scenes"][0]["streams"]):
        s["start"] += i * 0.5; s["end"] += i * 0.5
        for e in s["events"]:
            e[0] = round(e[0] + i * 0.5, 4)
    hard, checks = check(b, suite)
    assert hard == [] and {c["name"] for c in checks if not c["ok"]} == {"c8: all agents sent together"}
    assert {c["name"]: c["detail"] for c in checks}["c8: all agents sent together"] == "spread 3.57 s"
    b = bundle(("c8",), text=lambda i, k: "same ")
    failed = {c["name"] for c in check(b, suite)[1] if not c["ok"]}
    assert "c8: outputs are distinct" in failed
    b = bundle(("c1",), text=lambda i, k: "x")
    assert {c["name"] for c in check(b, suite)[1] if not c["ok"]} == {"c1: characters per token plausible"}
    b = bundle(("c1",), tps=20000.0)
    assert {c["name"] for c in check(b, suite)[1] if not c["ok"]} == {"c1: per-agent speed plausible"}


def test_hard_rules_in_order(suite):
    b = bundle(); b["format"] = "x"
    assert check(b, suite) == (["unknown bundle format"], [])
    b = bundle(); b["suite"] = "bmx-suite-0"
    assert check(b, suite)[0] == ["suite 'bmx-suite-0' is not bmx-suite-1; download the current bmx.py"]
    assert "challenge missing or not yours: run bmx with --key so it fetches one" in check(bundle(), suite, ch=None)[0]
    assert "challenge already used: each run needs a fresh one" in check(bundle(), suite, ch={**CH, "used": 1})[0]
    assert check(bundle(), suite, ch={**CH, "used": 1}, rescore=True)[0] == []     # a re-check may use a used challenge
    assert check(bundle(), suite, ch={**CH, "created": 0.0}, rescore=True)[0] == []  # and an old one
    assert "challenge expired (runs must be submitted within 12 hours)" in scoring.check_bundle(bundle(), USER, CH, suite, now=1000 + 12 * 3600 + 1)[0]
    assert scoring.check_bundle(bundle(), USER, CH, suite, now=1000 + 12 * 3600)[0] == []
    dup = bundle(); dup["scenes"].append(copy.deepcopy(dup["scenes"][0]))
    assert check(dup, suite)[0][0].startswith("scenes must be distinct members of c1,c8,c16,c32,c64,ctx32k,ctx128k")
    two = bundle(); two["scenes"][1]["streams"].pop()
    assert check(two, suite)[0] == ["c8: expected 8 streams, got 7"]
    only = {**CH, "scenes": '["c1"]'}
    assert check(bundle(), suite, ch=only)[0] == ["scenes differ from the ones the challenge was issued for"]
    assert scoring.valid_id("abc") and not scoring.valid_id("a b")


def test_context_scene_uses_the_corpus(suite):
    b = bundle(("ctx128k",), prompt_tokens=125000)
    hard, checks = check(b, suite)
    assert hard == [] and len(checks) == 6
    b["scenes"][0]["streams"][0]["prompt_sha256"] = "0" * 64
    assert check(b, suite)[0] == ["ctx128k stream 0: prompt is not the suite prompt"]


@pytest.mark.parametrize("raw,short", [
    ("NVIDIA RTX PRO 6000 Blackwell Max-Q Workstation Edition", "RTX PRO 6000 Blackwell Max-Q Workstation Edition"),
    ("AMD Radeon AI PRO R9700", "Radeon AI PRO R9700"), ("Intel(R) Arc(TM) B580 Graphics", "Arc B580 Graphics"),
    ("AMD GPU 0x1586", "AMD GPU 0x1586"), ("  NVIDIA   CMP 170HX ", "CMP 170HX"), ("", ""), (None, ""), ("Something Else", "Something Else")])
def test_gpu_short(raw, short):
    assert scoring.gpu_short(raw) == short


def test_clean_and_numbers():
    assert scoring.clean("  a\x00b\x1fc  ") == "abc" and scoring.clean("x" * 500, 5) == "xxxxx" and scoring.clean(None) is None
    assert scoring.clean("   ") is None and scoring.clean(12) == "12"
    assert scoring.number_or_none(3) == 3 and scoring.number_or_none(float("nan")) is None and scoring.number_or_none("3") is None
    assert scoring.number_or_none(True) is None


def test_replay_merges_same_instant_events():
    sc = make_scene("c1", "n", tokens=3)
    s = sc["streams"][0]
    s["events"] = [[10.0, "a", 1], [10.0, "b", 2], [10.5, "c", 3]]
    s["start"], s["end"], s["ttft"] = 9.0, 11.0, 1.0
    r = scoring.replay(sc)
    assert r["streams"][0]["ev"] == [[1.0, "ab", 2], [1.5, "c", 3]] and r["streams"][0]["start"] == 0.0
    assert set(r) == {"streams", "tel", "gpu"}


def test_shape_problems_catch_what_the_checks_miss():
    b = bundle(("c1",))
    assert scoring.shape_problems(b) == []
    b["scenes"][0]["streams"][0]["events"][5][0] = float("nan")
    assert "finite" in scoring.shape_problems(b)[0]
