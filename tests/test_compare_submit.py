"""Compare and submit pages: every shape of compare, the exact command the submit builder writes (shell quoting, flags the
tool accepts, JS and Python agreeing), run through a real shell and the tool's own argument parser."""
import json
import re
import shutil
import subprocess
import sys

import pytest

import support
from benchmaxxing import queries
from support import seed

SITE_JS = support.REPO / "site" / "js"


@pytest.fixture
def runs(ctx):
    long = "x" * 90
    seed(ctx.db, [
        dict(id="r1", handle="ann", hf_id="o/model-a", quant="FP8", engine="vllm", gpu_name="G1", created=1,
             scenes={"c1": {"agg_tps": 100.0}, "c8": {"agg_tps": 400.0}, "c64": {"agg_tps": 800.0, "tok_per_joule": 2.0}}),
        dict(id="r2", handle="bob", hf_id="o/model-a", quant="Q4", engine="sglang", gpu_name="G2", created=2,
             scenes={"c1": {"agg_tps": 90.0}, "c64": {"agg_tps": 700.0}}),
        dict(id="r3", handle="cy", hf_id="o/" + long, quant="FP8", engine="vllm", gpu_name="G3", created=3,
             scenes={"ctx128k": {"agg_tps": 50.0}}),   # no scene in common with the others
        dict(id="r4", handle="di", hf_id="o/model-d", quant="NVFP4", engine="flare", gpu_name="G4", created=4,
             scenes={"c1": {"agg_tps": 120.0}, "c64": {"agg_tps": 900.0}}),
        dict(id="r5", handle="ed", hf_id="o/model-e", quant="FP8", engine="vllm", gpu_name="G5", created=5,
             scenes={"c1": {"agg_tps": 10.0}}),
    ])
    return ctx


@pytest.mark.parametrize("q,n", [("", 0), ("r1", 1), ("r1,r2", 2), ("r1,r2,r3", 3), ("r1,r2,r3,r4", 4), ("r1,r2,r3,r4,r5", 4),
                                 ("r1,nope,r1,../x,r2", 2), ("nope", 0), ("r3", 1)])
def test_compare_renders_every_count(client, runs, q, n):
    r = client.get("/compare", params={"runs": q} if q else None)
    assert r.status_code == 200
    assert len(re.findall(r'<li class="cr" data-run=', r.text)) == n
    assert ("Pick runs to compare" in r.text) == (n == 0)
    assert r.text.count('class="cr-line s') == 2 * n or n == 0   # one swatch in the key, one in the table head
    if n:
        assert len(re.findall(r'<th scope="col" data-n=', r.text)) == n


def test_compare_marks_best_in_words_and_disjoint_scenes_in_words(client, runs):
    t = client.get("/compare?runs=r1,r2,r3").text
    assert '<span class="best">best</span>' in t           # best is a word, not only weight
    assert "Not run" in t                                    # r3 has none of the loads r1 and r2 share
    assert t.count("<b>") >= 1
    one = client.get("/compare?runs=r1").text
    assert "best</span>" not in one and "Add a second run" in one


def test_compare_missing_and_truncated_notices(client, runs):
    t = client.get("/compare?runs=r1,zz9,r2").text
    assert "No run has the id" in t and "zz9" in t and "The rest are shown" in t
    t = client.get("/compare?runs=r1,r2,r3,r4,r5").text
    assert "Only the first 4 runs are shown" in t
    assert "<script>" not in client.get("/compare?runs=%3Cscript%3E,r1").text.replace('<script>(function', '')   # not an id, dropped silently


def test_compare_choices_and_pairs(runs, ctx):
    data = ctx.snapshot.get()
    choices, pairs = queries.compare_choices(data)
    assert len(choices) == 5 and {c["id"] for c in choices} == {"r1", "r2", "r3", "r4", "r5"}
    assert pairs[0]["ids"] == ["r4", "r1"]                    # the two fastest at 64 agents
    assert pairs[1]["ids"] == ["r1", "r2"] and "vllm" in pairs[1]["labels"][0] and "sglang" in pairs[1]["labels"][1]
    with ctx.db.read() as c:
        v = queries.compare_view(data, c, ["r1", "r2"])
    assert "r1" not in {x["id"] for x in v["choices"]} and len(v["choices"]) == 3


def test_compare_add_links_keep_the_chosen_runs(client, runs):
    t = client.get("/compare?runs=r1,r2").text
    assert 'href="/compare?runs=r1%2Cr2%2Cr4"' in t
    full = client.get("/compare?runs=r1,r2,r3,r4").text
    assert 'id="cmp-add"' not in full                         # four is the most: nothing to add


# ----------------------------------------------------------------------------------------------------- the builder
HOSTILE = ["plain", "has space", "it's", 'say "hi"', "$HOME $(id) `id`", "a;b|c&d", "back\\slash", "tab\tnew", "-leading",
           "--also-leading", "-5", "é ü 漢字", "{*}", "~/x", "100%", "a=b", "", "'", "''"]


def run_shell(line):
    """The words a real shell makes of a command line, as the tool's own parser sees them."""
    script = "python3 -c 'import sys,json;print(json.dumps(sys.argv[1:]))' " + line.split("run", 1)[1].rsplit(" --submit", 1)[0]
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def parse_with_tool(words):
    import bmx
    captured = {}
    old_argv, old_run = sys.argv, bmx.cmd_run
    bmx.cmd_run = lambda a: captured.update(vars(a))
    sys.argv = ["bmx", "run"] + words + ["--submit"]
    try:
        bmx.main()
    finally:
        sys.argv, bmx.cmd_run = old_argv, old_run
    return captured


@pytest.mark.parametrize("v", [x for x in HOSTILE if x and "\t" not in x])
def test_command_roundtrips_through_bash_and_the_tools_parser(v):
    text = queries.submit_command(base="http://127.0.0.1:8000", hf_id="o/m", quant="FP8", engine="vllm", command=v,
                                  gpu_name=v or "g", gpu_count=2, vram_gb=24, scenes=["c1", "c8"])
    line = text.split("\n", 1)[1]
    got = parse_with_tool(run_shell(line))
    assert got["command"] == (v or None) and got["gpu_name"] == (v or "g")
    assert got["base"] == "http://127.0.0.1:8000" and got["hf_id"] == "o/m" and got["quant"] == "FP8" and got["engine"] == "vllm"
    assert got["gpu_count"] == 2 and got["vram_gb"] == 24 and got["scenes"] == "c1,c8" and got["submit"] is True


def test_every_flag_the_builder_writes_is_one_the_tool_has():
    import bmx
    text = queries.submit_command(base="https://h:1", hf_id="o/m", quant="q", engine="vllm", command="c", gpu_name="g",
                                  gpu_count=1, vram_gb=1, scenes=["c1"])
    flags = set(re.findall(r"(?<= )--[a-z-]+", text))
    tool = support.REPO / "tool" / "bmx.py"
    src = tool.read_text()
    for f in flags:
        assert 'add_argument("%s"' % f in src or "add_argument('%s'" % f in src or ('"%s"' % f in src), f
    assert {"--base", "--hf-id", "--quant", "--engine", "--command", "--gpu-name", "--gpu-count", "--vram-gb", "--scenes", "--submit"} <= flags


def test_builder_query_params_fill_the_command(client):
    r = client.get("/submit", params=[("hf_id", "o/m"), ("scenes", "c1"), ("scenes", "c64"), ("quant", "FP8")])
    assert "--scenes c1,c64" in r.text and "--hf-id o/m" in r.text
    # checkboxes post one value each; the comma form keeps working
    assert "--scenes c1,c8" in client.get("/submit?scenes=c1,c8").text
    # a value that starts with a dash is attached to its flag so the tool does not read it as an option
    assert "--quant=-x" in client.get("/submit?quant=-x").text


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_js_builder_writes_the_same_command_as_the_server(tmp_path):
    states = []
    for v in HOSTILE:
        if v == "" or "\t" in v:
            continue
        states.append(dict(base="https://box:8000/x", hf_id="o/m", quant="FP8", engine="flare", command=v, gpu_name=v,
                           gpu_count=3, vram_gb=96, scenes=["c1", "c32", "ctx128k"]))
    states += [dict(), dict(hf_id="a/b"), dict(gpu_name="G"), dict(scenes=["c1", "c8", "c16", "c32", "c64", "ctx32k", "ctx128k"]),
               dict(scenes=["c1", "c64", "c128", "c256", "c512", "c1024"], engine="ember"),
               dict(scenes=["c64"], quant="Q4_K_M", engine="llama.cpp"), dict(quant="-x", gpu_name="-y", gpu_count=0)]
    stub = tmp_path / "run.mjs"
    stub.write_text("""
const noop = () => {};
globalThis.document = { documentElement: { dataset: {} }, querySelector: () => null, querySelectorAll: () => [], getElementById: () => null,
  addEventListener: noop, body: { append: noop } };
globalThis.matchMedia = () => ({ matches: false, addEventListener: noop });
globalThis.localStorage = { getItem: () => null, setItem: noop };
globalThis.CustomEvent = class {};
const m = await import(process.argv[2]);
const states = JSON.parse(process.argv[3]);
console.log(JSON.stringify(states.map((s) => m.buildCommand(s))));
""")
    p = subprocess.run(["node", str(stub), (SITE_JS / "submit.js").as_uri(), json.dumps(states)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    got = json.loads(p.stdout)
    for s, text in zip(states, got):
        want = queries.submit_command(**{**dict(scenes=list(queries.su.CORE_SCENES)), **s})
        assert text == want, (s, text, want)
