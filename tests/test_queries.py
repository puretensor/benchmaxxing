"""The views behind the pages, against a small synthetic board with ties, gaps, flags and a hidden run."""
import pytest

from benchmaxxing import queries, scoring
from benchmaxxing import suite as su
from support import seed


@pytest.fixture
def board(ctx):
    seed(ctx.db, [
        # setup A (ann, o/a): r1 has c1 and c64, r2 is a faster rerun with c64 only, so r1 and r2 share a setup
        dict(id="r1", handle="ann", hf_id="o/a", quant="Q", engine="vllm", gpu_name="G1", created=1,
             scenes={"c1": {"agg_tps": 100.0, "per_agent_tps": 100.0}, "c8": {"agg_tps": 400.0}, "c64": {"agg_tps": 800.0, "tok_per_joule": 2.0}}),
        dict(id="r2", handle="ann", hf_id="o/a", quant="Q", engine="vllm", gpu_name="G1", created=2, scenes={"c64": {"agg_tps": 900.0}}),
        # setup B ties setup A's first run on c1
        dict(id="r3", handle="bob", hf_id="o/b", quant="Q", engine="sglang", gpu_name="G2", created=3,
             scenes={"c1": {"agg_tps": 100.0}, "c64": {"agg_tps": 700.0, "ttft_median_s": 0.2}}, scene_status="flagged"),
        # setup C has c1, c64 and a gap at c8 and c16
        dict(id="r4", handle="cy", hf_id="o/c", quant=None, engine="llama.cpp", gpu_name="G3", created=4,
             scenes={"c1": {"agg_tps": 50.0}, "c32": {"agg_tps": 60.0}, "c64": {"agg_tps": 55.0}, "ctx128k": {"agg_tps": 30.0}}),
        dict(id="rh", handle="cy", hf_id="o/c", quant=None, engine="llama.cpp", gpu_name="G3", created=5, hidden=1,
             scenes={"c64": {"agg_tps": 5000.0}}),
    ])
    return ctx.snapshot.get()


def ids(view):
    return [r["id"] for r in view["rows"]]


def test_best_per_setup_ranks_and_ties(board):
    v = queries.board_view(board, "c64")
    assert ids(v) == ["r2", "r3", "r4"] and [r["rank"] for r in v["rows"]] == [1, 2, 3]
    assert v["rows"][0]["runs_in_setup"] == 2 and v["rows"][0]["bar"] == 1.0
    assert v["rows"][1]["bar"] == pytest.approx(700 / 900)
    assert v["totals"] == {"runs": 4, "submitters": 3, "tokens": 10 * 1000, "setups": 3}  # the hidden run counts for nothing
    all_runs = queries.board_view(board, "c64", best=False)
    assert ids(all_runs) == ["r2", "r1", "r3", "r4"] and all_runs["row_count"] == 4
    c1 = queries.board_view(board, "c1", best=False)
    assert [(r["id"], r["rank"], r["tied"]) for r in c1["rows"]] == [("r1", 1, True), ("r3", 1, True), ("r4", 3, False)]


def test_sort_directions_and_missing_values(board):
    v = queries.board_view(board, "c64", sort="ttft", best=False)
    assert ids(v)[0] == "r3"  # seeded rows have 0.5 s, r3 has 0.2 s: the fastest first token leads
    eff = queries.board_view(board, "c64", sort="efficiency", best=False)
    assert ids(eff)[0] == "r1"  # the only run with tok/J
    assert [r["rank"] for r in eff["rows"]] == [1, None, None, None]  # no value, no rank


def test_filters_search_and_facets_with_counts(board):
    v = queries.board_view(board, "c64", filters={"engine": "vllm"})
    assert ids(v) == ["r2"] and v["filters"]["engine"] == "vllm"
    eng = {o["value"]: o for o in v["facets"]["engine"]}
    assert eng["vllm"]["selected"] and eng["vllm"]["count"] == 1
    assert eng["sglang"]["count"] == 1 and eng["llama.cpp"]["count"] == 1  # an engine facet ignores its own filter
    model = {o["value"]: o["count"] for o in v["facets"]["model"]}
    assert model == {"o/a": 1, "o/b": 0, "o/c": 0}  # counts honour the other filters
    assert queries.board_view(board, "c64", q="LLAMA")["rows"][0]["id"] == "r4"
    assert ids(queries.board_view(board, "c64", q="ann g1")) == ["r2"]
    assert queries.board_view(board, "c64", q="nothing-matches")["empty"] is True
    assert ids(queries.board_view(board, "c64", filters={"status": "verified"})) == ["r2", "r4"]  # r3's c64 is flagged
    assert [o["url"] for o in v["facets"]["engine"] if o["selected"]] == ["/board"]  # selecting again clears it


def test_load_control_counts_and_urls(board):
    v = queries.board_view(board, "c8", sort="per_agent_tps", filters={"gpu": "G1"}, q="x")
    byid = {s["id"]: s for s in v["scenes"]}
    assert [s["id"] for s in v["scenes"]] == su.CORE_SCENES
    assert byid["c8"]["active"] and byid["c64"]["url"] == "/board?sort=per_agent_tps&gpu=G1&q=x"
    v = queries.board_view(board, "c64", filters={"gpu": "G1"})
    assert {s["id"]: s["count"] for s in v["scenes"]} == {"c1": 1, "c8": 1, "c16": 0, "c32": 0, "c64": 1, "ctx32k": 0, "ctx128k": 0}
    assert queries.board_url("/", scene="c8", best=False, verified=True) == "/?scene=c8&verified=1&all=1"
    assert queries.board_url() == "/board"


def test_curves_have_gaps_not_interpolation(board):
    row = next(r for r in queries.board_view(board, "c64")["rows"] if r["id"] == "r4")
    pres = {c["scene"]: c["present"] for c in row["curve"]}
    assert pres == {"c1": True, "c8": False, "c16": False, "c32": True, "c64": True, "ctx32k": False, "ctx128k": True}
    assert row["curve"][1]["agg_tps"] is None and row["scenes_missing"] == ["c8", "c16", "ctx32k"]
    assert [c["scene"] for c in row["curve"]] == su.CORE_SCENES


def test_chart_series_are_the_leaders(board):
    v = queries.board_view(board, "c64")
    assert [s["run_id"] for s in v["chart_series"]] == ["r2", "r3", "r4"] and v["leader"]["run_id"] == "r2"
    assert v["leader"]["trace_url"] == "/api/runs/r2/trace/c64"


def test_run_view_ranks_matrix_and_neighbours(board, ctx):
    with ctx.db.read() as c:
        v = queries.run_view(board, c, "r1", "c64")
        assert queries.run_view(board, c, "rh") is None and queries.run_view(board, c, "../x") is None
        assert queries.run_view(board, c, "nope") is None
        unknown = queries.run_view(board, c, "r4", "zz")  # a scene the view does not know falls back
    assert v["scene"]["id"] == "c64" and unknown["scene"]["id"] == "c64"
    c64 = v["ranks"]["c64"]
    assert (c64["rank"], c64["of"], c64["on_board"], c64["board_rank"], c64["board_of"]) == (2, 4, False, None, 3)
    assert v["ranks"]["c1"]["rank"] == 1 and v["ranks"]["c1"]["tied"] and v["ranks"]["c1"]["of"] == 3
    assert [s["id"] for s in v["scenes"]] == ["c1", "c8", "c64"]
    assert [m["id"] for m in v["missing_scenes"]] == ["c16", "c32", "ctx32k", "ctx128k"]
    chk = v["checks"]
    assert chk["scenes"] == ["c1", "c8", "c64"] and chk["rows"][0]["label"] == "Sent together"
    assert chk["rows"][0]["cells"]["c8"]["ok"] is True and chk["failed"] == 0 and chk["total"] == 3
    assert [n["run_id"] for n in v["neighbours"]] == ["r2", "r3", "r4"]
    assert "r1" not in [n["run_id"] for n in v["neighbours"]]
    assert v["chart_series"][0]["is_self"] and v["chart_series"][0]["run_id"] == "r1"
    assert v["downloads"]["traces"]["c8"] == "/api/runs/r1/trace/c8" and v["compare_url"] == "/compare?runs=r1"
    assert v["run"]["reproduce_command"].startswith("python3 bmx.py run --base http://127.0.0.1:8000 --hf-id o/a --quant Q")
    assert "--scenes c1,c8,c64" in v["run"]["reproduce_command"]
    # r1 is not the best run of its setup at c64 (r2 is), so the view names it; at c1 r1 is the only run of the setup that has it
    assert v["setup_best"]["run_id"] == "r2" and v["setup_best"]["url"] == "/run/r2?scene=c64" and v["setup_best"]["value"] == 900.0
    with ctx.db.read() as c:
        assert queries.run_view(board, c, "r1", "c1")["setup_best"] is None
        assert queries.run_view(board, c, "r2", "c64")["setup_best"] is None
    assert chk["rows"][0]["text"] and chk["rows"][0]["text"].startswith("all agents")


def test_run_view_picks_an_available_scene(board, ctx):
    with ctx.db.read() as c:
        assert queries.run_view(board, c, "r4", "c8")["scene"]["id"] == "c64"
        assert queries.run_view(board, c, "r2", None)["scene"]["id"] == "c64"


def test_check_matrix_regroups_and_keeps_unknown_checks():
    checks = [{"name": "c1: all agents sent together", "ok": True, "detail": "d1"},
              {"name": "c8: all agents sent together", "ok": False, "detail": "d2"},
              {"name": "c8: agents ran concurrently", "ok": True, "detail": ""},
              {"name": "c8: a check from the future", "ok": True, "detail": ""},
              {"name": "no scene prefix", "ok": False, "detail": "x"}]
    m = queries.check_matrix(checks, ["c1", "c8"])
    assert [r["label"] for r in m["rows"]] == ["Sent together", "Ran together", "a check from the future", "no scene prefix"]
    assert m["rows"][0]["cells"] == {"c1": {"ok": True, "detail": "d1", "name": "c1: all agents sent together"},
                                     "c8": {"ok": False, "detail": "d2", "name": "c8: all agents sent together"}}
    assert m["rows"][1]["cells"]["c1"] is None and m["failed"] == 2 and m["passed"] == 3
    assert [f["name"] for f in m["failures"]] == ["c8: all agents sent together", "no scene prefix"]


def test_compare_view_best_marks_and_bad_ids(board, ctx):
    with ctx.db.read() as c:
        v = queries.compare_view(board, c, ["r1", "r3", "zz", "../etc", "r1", "rh", "r4", "r2"])
    # unknown, malformed, hidden and repeated ids are reported or dropped; none takes one of the four places
    assert v["missing"] == ["zz", "../etc", "rh"] and v["truncated"] is False and v["count"] == 4
    assert [r["id"] for r in v["runs"]] == ["r1", "r3", "r4", "r2"]
    sc = {s["id"]: s for s in v["scenes"]}
    assert [s["id"] for s in v["scenes"]] == ["c1", "c8", "c32", "c64", "ctx128k"]
    row = next(r for r in sc["c64"]["rows"] if r["key"] == "agg_tps")
    ids_ = [r["id"] for r in v["runs"]]
    assert row["best"] == [ids_.index("r2")] and row["values"][ids_.index("r1")] == 800.0
    ttft = next(r for r in sc["c64"]["rows"] if r["key"] == "ttft_median_s")
    assert ttft["direction"] == "low" and ttft["best"] == [ids_.index("r3")]
    assert sc["c8"]["present"][ids_.index("r3")] is False
    power = next(r for r in sc["c64"]["rows"] if r["key"] == "avg_power_w")
    assert power["best"] == []  # no "best" where better has no meaning
    with ctx.db.read() as c:
        assert queries.compare_view(board, c, [])["empty"] is True


def test_compare_is_capped_at_four(ctx):
    seed(ctx.db, [dict(id="q%d" % i, handle="u", hf_id="o/a", engine="e", gpu_name="G", scenes={"c64": {"agg_tps": 10.0 + i}})
                  for i in range(6)])
    data = ctx.snapshot.get()
    with ctx.db.read() as c:
        v = queries.compare_view(data, c, ["q%d" % i for i in range(6)])
    assert v["count"] == 4 and v["truncated"] is True and v["remove_urls"]["q0"] == "/compare?runs=q1,q2,q3"


def test_compare_best_needs_two_values(board, ctx):
    with ctx.db.read() as c:
        v = queries.compare_view(board, c, ["r4"])
    assert all(r["best"] == [] for s in v["scenes"] for r in s["rows"])


def test_competition_ranks():
    assert queries.competition_ranks([10, 10, 5, None, 7]) == [1, 1, 4, None, 3]
    assert queries.competition_ranks([1.0, 2.0, 2.0], higher_is_better=False) == [1, 2, 2]


def test_search_is_literal_not_a_pattern(board):
    for q in ("(", ".*", "%", "'; DROP TABLE runs;--", "\\"):
        queries.board_view(board, "c64", q=q)


def test_method_and_submit_views(ctx):
    m = queries.method_view(ctx.suite, ctx.settings)
    assert m["check_counts"] == {"per_scene": 7, "per_single_agent_scene": 6, "total": 47}
    assert [c["name"] for c in m["hard_checks"]] == ["One-time challenge", "Exact suite prompts", "Well-formed traces"]
    assert m["limits"] == {"runs_per_day": 30, "keys_per_ip_per_day": 5, "bundle_mb": 12, "challenge_hours": 12}
    assert any(c["id"] == "checks" for c in m["contents"])
    s = queries.submit_view(ctx.suite, ctx.settings, {"hf_id": "org/model", "quant": "FP8", "scenes": ["c1", "c8"],
                                                      "gpu_name": "RTX 5090", "gpu_count": 2, "vram_gb": 32})
    cmd = s["builder"]["command_text"]
    assert cmd.splitlines()[0] == "export BMX_KEY=bmx_..."
    assert "--hf-id org/model --quant FP8" in cmd and "--gpu-name 'RTX 5090' --gpu-count 2 --vram-gb 32" in cmd
    assert "--scenes c1,c8" in cmd and cmd.endswith("--submit")
    assert "--scenes" not in queries.submit_command(hf_id="a/b")


def test_submit_command_quotes_hostile_input():
    cmd = queries.submit_command(hf_id="a/b", command="vllm serve x; rm -rf /", gpu_name="$(whoami)")
    assert "'vllm serve x; rm -rf /'" in cmd and "'$(whoami)'" in cmd


def test_valid_id():
    assert scoring.valid_id("abcDEF123") and not scoring.valid_id("a.b") and not scoring.valid_id("") and not scoring.valid_id("a\n")
    assert not scoring.valid_id("x" * 33) and not scoring.valid_id(None) and not scoring.valid_id("../x")


def test_short_labels_grow_only_as_far_as_needed():
    r = lambda id, hf, q, e, hw, h="ann": dict(id=id, hf_id=hf, quant=q, engine=e, hardware=hw, handle=h)
    runs = [r("1", "o/Alpha", "FP8", "vllm", "1x G"), r("2", "o/Beta", "FP8", "vllm", "1x G"),
            r("3", "o/Gamma", "FP8", "vllm", "1x G"), r("4", "o/Gamma", "Q4", "vllm", "1x G"),
            r("5", "o/Delta", "FP8", "vllm", "1x G"), r("6", "o/Delta", "FP8", "sglang", "1x G"),
            r("7", "o/Eps", "FP8", "vllm", "1x G"), r("8", "o/Eps", "FP8", "vllm", "2x G")]
    out = queries.short_labels(runs)
    assert out["1"] == "Alpha" and out["2"] == "Beta"
    # one model on two engines: the engine tells them apart first; the quant only when the engine is not enough
    assert out["3"] == "Gamma \u00b7 vllm \u00b7 FP8" and out["4"] == "Gamma \u00b7 vllm \u00b7 Q4"
    assert out["5"] == "Delta \u00b7 vllm" and out["6"] == "Delta \u00b7 sglang"
    assert out["7"] == "Eps \u00b7 vllm \u00b7 FP8 \u00b7 1\u00d7 G" and out["8"] == "Eps \u00b7 vllm \u00b7 FP8 \u00b7 2\u00d7 G"
    # two runs of one setup (the All runs view) must still read differently: the date, then the time, then the id
    day = lambda id, t: {**r(id, "o/X", "Q", "e", "h"), "created": t}
    out = queries.short_labels([day("a", 1797000000), day("b", 1797200000), day("c", 1797200100)])
    assert out["a"].startswith("X \u00b7 ") and len(set(out.values())) == 3
    assert queries.short_labels([day("a", 1797000000), r("z", "o/Y", "Q", "e", "h")])["z"] == "Y"
    assert len(set(queries.short_labels([{**day("a1xy", 1797000000)}, {**day("a1xz", 1797000000)}]).values())) == 2


def test_best_per_engine_version(ctx):
    seed(ctx.db, [
        dict(id=rid, handle="ann", hf_id="o/a", engine="flare", engine_version=version,
             scenes={"c64": {"agg_tps": speed}})
        for rid, version, speed in [("old", "main-abc", 900), ("new", "0.8.0", 800), ("retry", "0.8.0", 700)]
    ])
    data = ctx.snapshot.get()
    view = queries.board_view(data, "c64")
    assert ids(view) == ["old", "new"]
    assert [r["runs_in_setup"] for r in view["rows"]] == [1, 2]
    assert len({r["setup"] for r in view["rows"]}) == 2
    assert all(r["engine_version"] in r["short_label"] for r in view["rows"])
    assert ids(queries.board_view(data, "c64", best=False)) == ["old", "new", "retry"]
    with ctx.db.read() as c:
        assert queries.run_view(data, c, "new", "c64")["setup_best"] is None
        assert queries.run_view(data, c, "retry", "c64")["setup_best"]["run_id"] == "new"
