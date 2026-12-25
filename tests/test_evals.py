"""The model evaluations: the committed data produces the published numbers, bad data is refused, and the routes serve
pages, the data files and generated CSV."""
import copy
import csv
import html
import io
import json
import re
import time
from pathlib import Path

import pytest

from benchmaxxing import evals, evals_content, evals_stats as S

SITE = Path(__file__).resolve().parent.parent / "site"
DATA = SITE / "evaluations"
PRIVATE = ("/ho" + "me/", "/mn" + "t/")
WD3 = json.loads((Path(__file__).parent / "workday_3_expected.json").read_text(encoding="utf-8"))      # Workday 3, worked out apart from the site's code
WORDS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()


@pytest.fixture(scope="module")
def built():
    return evals.build(DATA)


def raw(study):
    return json.loads((DATA / (study + ".json")).read_text(encoding="utf-8"))


def named(view, name):
    return next(s for s in view["systems"] if s["name"] == name)


# ---------------------------------------------------------------- statistics
def test_wilson_mcnemar_and_holm():
    lo, hi = S.wilson(46, 52)
    assert (round(lo * 100, 1), round(hi * 100, 1)) == (77.0, 94.6)
    assert S.wilson(0, 10)[0] == 0 and S.wilson(10, 10)[1] == 1
    assert round(S.mcnemar(5, 3), 2) == 0.73 and round(S.mcnemar(10, 2), 3) == 0.039 and S.mcnemar(0, 0) == 1
    assert S.mcnemar(7, 0) == pytest.approx(2 / 128)
    assert S.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert S.p_text(0.0001) == "below 0.001" and S.p_text(0.038) == "0.038" and S.p_text(0.73) == "0.73"
    assert S.p_text(0.0498001) == "0.0498" and S.p_text(0.0502) == "0.0502" and S.p_text(0.0625) == "0.063" and S.p_text(1.0) == "1.00"


def test_bootstrap_is_deterministic_and_perfect_scores_have_no_interval():
    vec = [[2] * 6, [2, 2, 2, 1, 2, 0], [0] * 6]
    a = S.bootstrap([2] * 6, vec)
    assert a == S.bootstrap([2] * 6, vec)
    assert a[0] is None and a[2] is None and a[1][0] < 10 / 12 < a[1][1]
    with pytest.raises(ValueError):
        S.bootstrap([2], [[2]])


def test_levels_rank_groups_and_keep_file_order_on_ties():
    groups = [(c, 2) for c in "abcde"]
    out = S.levels(groups, [[2, 2, 1, 1, 0], [2, 1, 1, 1, 0]])
    assert [l["groups"] for l in out] == [["a", "b"], ["c"], ["d", "e"]]
    assert [(l["tasks"], l["passes"]) for l in out] == [(4, 7), (2, 2), (4, 2)] and out[0]["omit_min"] == 3 and out[0]["omit_max"] == 4
    tie = S.levels([(c, 1) for c in "abcde"], [[1, 1, 1, 1, 1], [1, 1, 1, 1, 1]])   # equal shares: the file order decides
    assert [l["groups"] for l in tie] == [["a", "b"], ["c"], ["d", "e"]]
    with pytest.raises(ValueError):
        S.levels(groups[:4], [[1, 1, 1, 1], [1, 1, 1, 1]])


# ---------------------------------------------------------------- the numbers the studies must give
def test_workday_3_numbers(built):
    """Against tests/workday_3_expected.json, which holds the numbers worked out apart from this code."""
    v, x = built["studies"]["workday-3"], WD3
    f, d, count = v["facts"], v["difficulty"], lambda c: sum(s["counts"].get(c, 0) for s in v["systems"])
    assert [(s["id"], s["name"], s["level"], s["k"], s["rank"], [round(s["lo"] * 100, 1), round(s["hi"] * 100, 1)]) for s in v["systems"]] == \
           [(s["id"], s["name"], s["level"], s["k"], s["rank"], s["ci"]) for s in x["systems"]]
    assert {s["id"]: s["outcomes"] for s in raw("workday-3")["systems"]} == {s["id"]: s["outcomes"] for s in x["systems"]}          # letter for letter
    assert (f["pairs_total"], f["pairs_differ"], f["top_indistinct"], f["informative"], d["by_run"]["client"]["missed_any"]) == (x["pairs"], x["differ"], x["top"], x["informative"], x["client_missed"])
    assert f["n_perfect"] == x["perfect"] and v["ceiling"] == {"tasks": 52, "systems": x["perfect"]}
    assert (count("X"), count("L"), count("M")) == (x["unusable"], x["out_of_context"], x["at_output_limit"])
    assert v["pairwise"]["default"] == x["default_pair"]
    c = evals.compare(v, *x["default_pair"])
    assert c["n_a"] == c["n_b"] == x["pair_only"] > 0 and c["neither"] == x["pair_neither"] and c["a_name"] == next(s["name"] for s in x["systems"] if s["id"] == x["default_pair"][0])
    assert len(d["bins"]) == len(x["systems"]) + 1 and sum(b["tasks"] for b in d["bins"]) == 52 and (d["solved_by_all"], d["solved_by_none"]) == (x["solved_by_all"], x["solved_by_none"])
    for s in v["systems"]:
        assert (s["bootstrap"] is None) == (s["bootstrap_text"] == "none") == (s["k"] == 52) and s["ci_text"] == f"{s['lo'] * 100:.1f}% to {s['hi'] * 100:.1f}%"
        assert s["k"] == 52 or s["bootstrap"]["lo"] < s["rate"] <= s["bootstrap"]["hi"]


def test_workday_3_levels_reproduce_the_published_ones(built):
    eng = next(x for x in built["studies"]["workday-3"]["levels"] if x["category"] == "engineering")["levels"]
    assert [[l["passes"], l["attempts"], l["omit_min"], l["omit_max"]] for l in eng] == WD3["engineering_bands"]


def test_every_row_says_its_thinking_level(client, built):
    v, d = built["studies"]["workday-3"], raw("workday-3")
    high = [s["name"] for s in d["systems"] if s.get("highest_level", {}).get("level") != s["thinking_level"]]
    assert [s["name"] for s in v["systems"] if s["level"] == "High"] == high == [r["name"] for r in sorted(v["run_rows"], key=lambda r: [s["id"] for s in d["systems"]].index(r["id"])) if r["level"] == "High"]
    page, index = client.get("/evaluations/workday-3").text, client.get("/evaluations").text
    levels = [s["level"] for s in v["systems"]]
    cells = lambda html, td: [re.sub(r'<span class="sr">.*?</span>|<[^>]+>', "", x) for x in re.findall(td + r"(.*?)</td>", html)]
    assert cells(page, '<td class="c-lvl">') == cells(page, '<td class="lvl" data-l="Thinking level">') == cells(index, '<td class="c-lvl">') == levels
    text = re.sub(r"\s+", " ", page).lower()
    assert "at its high reasoning setting" not in text and "every answer from every system" not in text       # untrue once one row holds a later run
    assert {x["thinking_level"] for x in csv.DictReader(io.StringIO(client.get("/evaluations/workday-3.csv").text))} == {s["thinking_level"] for s in d["systems"]}
    assert all(s["level"] is None for s in built["studies"]["workday-100"]["systems"]) and "Thinking level" not in client.get("/evaluations/workday-100").text


def test_the_note_at_a_thinking_level_is_true_and_reachable(client, built):
    notes, rows = evals_content.STUDIES["workday-3"]["level_notes"], {s["id"]: s for s in built["studies"]["workday-3"]["systems"]}
    assert list(notes) == ["deepseek-v4-1-flash-1214"] and [i for i, s in rows.items() if s["level_note"]] == list(notes)
    note, s = notes["deepseek-v4-1-flash-1214"], rows["deepseek-v4-1-flash-1214"]
    assert f'Shown at {s["level"]}, where it solved {s["k"]} of {s["n"]}.' in note
    page = client.get("/evaluations/workday-3").text
    assert page.count(f'<button type="button" class="lvl-note" data-tip="{note}">High<span class="sr">. {note}</span></button>') == 2      # Figure 1 and Table 1


def test_a_row_counts_as_max_only_when_that_is_verified():
    c = evals_content.STUDIES["workday-3"]
    d = raw("workday-3")
    for s in d["systems"]:
        s["thinking_level"], s["highest_level"] = "max", {"level": "max", "source": "test"}
    d["systems"][0].update(thinking_level="high", highest_level={"level": "high", "source": "test"})
    d["systems"][1].update(thinking_level="xhigh", highest_level={"level": "xhigh", "source": "test"})
    v = evals.workday(d, c)
    assert [s["level"] for s in v["systems"][:3]] == ["Max (High)", "Max (xhigh)", "Max"] and v["max_line"] == evals_content.MAX_LINE
    next(s for s in d["systems"] if s["run"] == "local")["thinking_level"] = "high"
    assert evals.workday(d, c)["max_line"] is None                         # one local run below its highest level: the line is gone
    d["systems"][0]["highest_level"]["level"] = "max"                      # ran at high, and max is offered: a vendor's system does not count
    v = evals.workday(d, c)
    assert d["systems"][0]["run"] == "client" and v["systems"][0]["level"] == "High"


def test_the_dates_of_the_runs_shown():
    assert evals.added_text(["2026-12-18"] * 9 + ["2026-12-24", "2026-12-19"] + ["2027-01-02"] * 2) == "18 December 2026 (nine), 19 December (one), 24 December (one) and 2 January 2027 (two)"


def test_glm_5_4_is_described_as_it_ran(built):
    v = built["studies"]["workday-3"]
    s = next((s for s in v["systems"] if s["id"] == "glm-5-4-3bit"), None)
    said = " ".join(v["setup"])
    if s is None:
        assert "GLM" not in said + v["finding"]
        return
    row = next(r for r in v["run_rows"] if r["id"] == s["id"])
    assert "our 3-bit build" in s["name"] and "47 of its 75 expert layers at 3 bits" in row["weights"] and "not the model as released" in row["note"] and "122,880 tokens in a context of 131,072" in row["note"]
    assert 'own limit of 64,000 tokens, which no answer reached' in said
    assert f'except 122,880 tokens for GLM-5.4, which reached it on {s["counts"].get("M", 0)} of its 52 answers' in said and "1,048,576 tokens, or 131,072 for GLM-5.4" in said and "no limit on output length." not in said


def test_scheduling_numbers(built):
    v = built["studies"]["scheduling"]
    assert [s["k"] for s in v["systems"]] == [33, 31, 18, 10] and [s["checks"]["k"] for s in v["systems"]] == [806, 801, 466, 448]
    assert v["facts"]["checks_total"] == 864
    pw = {(p["a"], p["b"]): p for p in v["pairwise"]["pairs"]}
    p = pw[("deepseek-v4-1-flash-1214", "muse-glimmer-1-5-30b-bf16")]
    assert (p["n_a"], p["n_b"], round(p["p"], 2), p["differ"]) == (5, 3, 0.73, False)
    p = pw[("deepseek-v4-1-flash-1214", "deepseek-v4-1-flash-1017")]
    assert (p["n_a"], p["n_b"]) == (16, 1) and p["differ"]
    assert (pw[("muse-glimmer-1-5-30b-bf16", "deepseek-v4-1-flash-1017")]["n_a"], pw[("muse-glimmer-1-5-30b-bf16", "deepseek-v4-1-flash-1017")]["n_b"]) == (14, 1)
    p = pw[("deepseek-v4-1-flash-1017", "hydra-1-flash")]
    assert (p["n_a"], p["n_b"], round(p["p"], 3)) == (10, 2, 0.039)
    lv = v["levels"][0]["levels"]
    assert [(l["passes"], l["attempts"], l["omit_min"], l["omit_max"]) for l in lv] == [(40, 48, 28, 34), (29, 48, 18, 27), (23, 48, 13, 21)]
    kinds = {f["name"]: {k["id"]: k["count"] for k in f["kinds"]} for f in v["failures"]}
    assert kinds["DeepSeek V4.1 Flash 1214"] == {"partly": 1, "none": 2, "error": 0, "timeout": 0, "context": 0}
    assert kinds["Muse Glimmer 1.5 30B BF16"]["partly"] == 5 and sum(kinds["Muse Glimmer 1.5 30B BF16"].values()) == 5
    assert kinds["DeepSeek V4.1 Flash 1017"] == {"partly": 9, "none": 4, "error": 1, "timeout": 2, "context": 2}
    assert kinds["Hydra 1 Flash"] == {"partly": 21, "none": 2, "error": 0, "timeout": 0, "context": 3}
    assert named(v, "DeepSeek V4.1 Flash 1214")["by_stage"]["escalation"]["n"] == 12


def test_checkpoint_update_numbers(built):
    v = built["studies"]["checkpoint-update"]["sets"]
    assert [s["k"] for s in v["all"]["scores"]] == [204, 221] and v["all"]["n"] == 258
    assert [s["k"] for s in v["retained"]["scores"]] == [103, 112] and v["retained"]["n"] == 116
    assert [s["k"] for s in v["fresh"]["scores"]] == [101, 109] and v["fresh"]["n"] == 142
    assert v["all"]["context"] == [9, 14] and v["finished"]["n"] == 237 and [s["k"] for s in v["finished"]["scores"]] == [193, 214]
    ch = v["all"]["change"]
    assert ch["gained"] - ch["lost"] == 17 and ch["n"] == 258
    cats = {c["name"]: [s["k"] for s in c["scores"]] for c in built["studies"]["checkpoint-update"]["categories"]}
    assert cats == {"Engineering": [32, 33], "Evidence": [46, 58], "Mail": [23, 18]}


def test_clients_numbers(built):
    v = built["studies"]["clients"]
    ks = {c["name"]: [x["k"] for x in c["cells"]] for c in v["clients"]}
    assert ks == {"Our own runner": [20, 24], "DeepSeek Harness": [27, 30], "Claude Code": [27, 31], "Codex CLI": [14, 17], "hal-omp": [14, 25]}
    assert [c["unusable"] for c in v["clients"]] == [0, 3, 0, 35, 21]
    assert v["clients"][0]["cells"][0]["vs_baseline"] is None
    c = v["clients"][1]["cells"][0]["vs_baseline"]
    assert c["net"] == 7 and c["n"] == 40
    assert v["tasks"]["no_tools"] * 2 == 56


def test_wording_numbers(built):
    v = built["studies"]["wording"]
    k = {c["condition"]: [s["k"] for s in c["systems"]] for c in v["conditions"]}
    assert k == {"base": [12, 5], "raw": [11, 3], "clarified": [13, 10], "revise": [11, 8], "direct": [12, 8], "repeat": [2, 0]}
    assert [r["k"] for r in v["follow_up"]["results"]] == [0, 0, 7] and v["follow_up"]["results"][0]["n"] == 7
    assert [c["n"] for c in v["conditions"]] == [14, 14, 14, 14, 14, 3]
    ch = v["conditions"][2]["systems"][1]["change"]
    assert ch["net"] == 5 and ch["gained"] >= 5


def test_every_system_has_run_conditions_and_every_finding_resolves(built):
    for sid, v in built["studies"].items():
        names = {r["name"] for r in v["run_rows"]}
        assert names, sid
        assert all(r["software"] for r in v["run_rows"]), sid
        assert [f["id"] for f in v["figures"]] and all(f["figure"] in {x["id"] for x in v["figures"]} for f in v["summary"]), sid
    assert {r["run_label"] for r in built["studies"]["workday-3"]["run_rows"]} == {"Our own GPUs", "A vendor's client"}


def test_build_is_fast_and_deterministic():
    t = time.time()
    a = evals.build(DATA)
    assert time.time() - t < 1.0
    assert json.dumps(a["studies"], sort_keys=True) == json.dumps(evals.build(DATA)["studies"], sort_keys=True)


def test_no_em_dashes_or_private_paths_in_the_view_and_content(built):
    text = json.dumps({"s": built["studies"], "i": built["index"]}, ensure_ascii=False) + "".join(built["csv"].values())
    assert "\u2014" not in text and PRIVATE[0] not in text and PRIVATE[1] not in text


def test_workday_100_claims_hold_in_the_data(built):
    v, d = built["studies"]["workday-100"], raw("workday-100")
    f, old = v["facts"], {s["id"]: s["k"] for s in built["studies"]["workday-3"]["systems"]}
    assert [t["id"] for t in d["tasks"]] == [f"C{i}" for i in range(53, 101)] and len(d["systems"]) == 6 and f["attempts"] == 288
    assert v["groups"] == {"count": 8, "size": 6} and v["levels"] == [] and v["ceiling"]["systems"] == 0          # nobody solved them all
    assert f["k"]["claude-opus-5-6"] == 33 and f["k"]["gemini-4-neon-high"] == 31 and f["k"]["gpt-6-3-astra"] == 2 and f["k"]["deepseek-v4-1-flash-1214"] == 0
    assert (f["first"], f["second"], f["p12_a"], f["p12_b"], f["p12_differ"]) == ("Claude Opus 5.6", "Gemini 4 Neon High", 7, 5, False)
    assert f["nobody"] == sum(all(s["outcomes"][t] != "1" for s in d["systems"]) for t in range(48))
    assert all(old[i] == 52 for i in ("gpt-6-3-astra", "gemini-4-neon-high", "claude-fable-5-2")) or "solved every task there at High" in v["summary"][3]["text"]      # what the summary says of Workday 3
    assert [x["id"] for x in v["toc"]][:2] == ["measures", "summary"] and "not of intelligence" in v["measures"]["lead"]      # said before any score
    assert "not a ranking of intelligence" in v["figures"][0]["caption"] and "not a ranking of intelligence" in v["caution"]     # and next to both charts
    assert f["limit"]["claude-fable-5-2"] > f["wrong"]["claude-fable-5-2"]                                       # "mostly ran out of room"
    fable = next(s for s in d["systems"] if s["id"] == "claude-fable-5-2")["outcomes"]
    assert f["k"]["claude-fable-5-2"] + 3 == 17 and all(fable[i - 53] == "M" for i in (61, 73, 77))               # right only after its limit, so not counted
    assert all(s["outcomes"][61 - 53] != "1" for s in d["systems"])                                              # C61 is one of the tasks solved by none
    caps = {s["id"]: s["output_limit"] for s in d["systems"]}
    assert caps["gemini-4-neon-high"] > 3 * caps["claude-opus-5-6"] == 3 * caps["claude-fable-5-2"] == 384_000
    assert all(set(w) == {"id", "outcomes", "median_output_tokens"} for w in d["with_code"])
    assert all(f["code_k"][i] > 40 and f["k"][i] == 0 for i in ("deepseek-v4-1-flash-1214", "grok-4-7"))            # "solved none on their own", "most of the failures go away"
    assert all("1" in {w["outcomes"][t] for w in d["with_code"]} for t in range(48))                             # "every task was solved by at least one of the two"
    assert set(d) == {"study", "unit", "codes", "tasks", "systems", "with_code", "with_code_codes", "claude_max"} and all(set(t) == {"id", "category", "level"} for t in d["tasks"])   # nothing of the private tasks


def test_the_top_p_of_the_deepseek_checkpoints_is_stated_as_it_ran(built):
    """Their server fixes top-p at 1.0 whatever a request asks for. Every other system on our own GPUs had 0.95."""
    v = built["studies"]["workday-3"]
    assert "except for the two DeepSeek checkpoints" in v["setup"][0] and "fixes it at 1.0" in v["setup"][0]
    said = {"workday-3": "except for the two DeepSeek checkpoints", "workday-100": "ran on our own GPUs with temperature 0.7, top-p 1.0",
            "scheduling": "Top-p was 1.0 for the two DeepSeek checkpoints", "wording": "top-p 1.0 for DeepSeek V4.1 Flash 1214 and 0.95 for the others"}
    for sid, words in said.items():
        v = built["studies"][sid]
        assert words in " ".join(v["setup"]) and v["version"] == v["versions"][0]["version"], sid
        assert any("top-p 1.0, not 0.95" in x["text"] for x in v["versions"]), sid


def test_the_run_dates_of_scheduling_are_stated_as_they_ran(built):
    v = built["studies"]["scheduling"]
    assert "Hydra 1 Flash overnight from 18 to 19 December" in " ".join(v["setup"]) and v["version"] == v["versions"][0]["version"] == "1.2"


def test_the_settings_of_the_first_runner_are_stated_as_they_ran(built):
    """It sent temperature 0.2 for a direct answer and 1.0 with a shell, never 0.7, and the server fixed top-p at 1.0."""
    for sid in ("checkpoint-update", "clients"):
        v = built["studies"][sid]
        setup = " ".join(v["setup"])
        assert "top-p 1.0" in setup and "0.2 for" in setup and "emperature" in setup and "1.0 for tasks" in setup, sid
        assert "0.95" not in setup and "0.7" not in setup, sid
        assert v["version"] == v["versions"][0]["version"] and "not at 0.95 and 0.7" in v["versions"][0]["text"], sid


# ---------------------------------------------------------------- bad data
def write(tmp_path, study, edit):
    for p in DATA.glob("*.json"):
        (tmp_path / p.name).write_bytes(p.read_bytes())
    d = raw(study)
    edit(d)
    (tmp_path / (study + ".json")).write_text(json.dumps(d), encoding="utf-8")
    return tmp_path


def set_(path, value):
    def edit(d):
        o = d
        for k in path[:-1]:
            o = o[k]
        o[path[-1]] = value
    return edit


BAD = [
    ("workday-3", set_(["systems", 0, "outcomes"], "1" * 51), "expected 52 outcomes"),
    ("workday-3", set_(["systems", 0, "outcomes"], "1" * 51 + "Q"), "unknown outcome 'Q'"),
    ("workday-3", set_(["systems", 0, "run"], "Local"), 'run must be "local", "client" or "api"'),
    ("workday-3", set_(["systems", 0, "added"], "18 Dec"), "added must be a date"),
    ("workday-3", lambda d: d["systems"].append(d["systems"].pop(0)), "above"),
    ("workday-3", lambda d: d["systems"][1].update(id=d["systems"][0]["id"]), "ids must be unique"),
    ("workday-3", set_(["tasks", 3, "category"], "cooking"), "known category"),
    ("workday-3", lambda d: d["systems"][0].pop("thinking_level"), "thinking_level is missing"),
    ("workday-3", lambda d: (d["systems"][0].update(thinking_level="max"), d["systems"][0].pop("highest_level", None)), "nor shown to be the highest"),
    ("workday-3", set_(["systems", 0, "highest_level"], {"level": "high"}), "needs a level and its source"),
    ("workday-3", set_(["study"], "scheduling"), "the file says study 'scheduling'"),
    ("workday-3", lambda d: d["systems"][0].update(name="\ud83d"), "surrogates|cannot|encode"),
    ("workday-100", set_(["systems", 0, "outcomes"], "1" * 47), "expected 48 outcomes"),
    ("workday-100", set_(["systems", 0, "outcomes"], "X" * 48), "unknown outcome 'X'"),
    ("workday-100", set_(["systems", 0, "output_limit"], 1000), "median_output_tokens does not fit"),
    ("workday-100", set_(["systems", 0, "solved_past_128k"], 49), "solved_past_128k does not fit"),
    ("workday-100", set_(["with_code", 0, "outcomes"], "1" * 47), "expected 48 outcomes"),
    ("workday-100", set_(["with_code", 0, "outcomes"], "M" * 48), "unknown outcome 'M'"),
    ("workday-100", set_(["with_code", 0, "id"], "someone-else"), "is not a system of this study"),
    ("scheduling", set_(["systems", 0, "checks", 0], 25), "0 to 24"),
    ("scheduling", set_(["systems", 0, "checks", 0], 24.0), "0 to 24"),
    ("scheduling", set_(["systems", 0, "ends", 0], "crashed"), "unknown ending"),
    ("scheduling", set_(["systems", 0, "ends", 0], "timeout"), "all 24 checks passed"),
    ("scheduling", set_(["tasks", 0, "level"], 3), "must agree"),
    ("scheduling", set_(["systems", 1, "checks"], [24] * 35), "expected 36 programs"),
    ("checkpoint-update", set_(["fresh_by_category", 0, 2], 31), "does not add up"),
    ("checkpoint-update", lambda d: d["systems"].pop(), "exactly two"),
    ("checkpoint-update", set_(["systems", 0, "outcomes"], "1" * 257), "expected 258"),
    ("clients", set_(["clients", 1, "outcomes", "deepseek-v4-1-flash-1017"], "1" * 39), "expected 40"),
    ("clients", lambda d: d["clients"].pop(0), "baseline client"),
    ("wording", set_(["conditions", 1, "results", "deepseek-v4-1-flash-1214", "solved"], "1" * 14), "solved must mean every input"),
    ("wording", set_(["conditions", 0, "results", "deepseek-v4-1-flash-1214", "inputs", 0], 13), "out of range"),
    ("wording", set_(["follow_up", "results", 0, 1], 9), "does not fit"),
    ("wording", set_(["conditions", 5, "tasks", 0], "Z99"), "not in the original"),
]


def test_the_run_with_code_is_shown_but_enters_no_score(client):
    d = raw("workday-100")
    for w in d["with_code"]:
        w["outcomes"] = "0" * 48
    import benchmaxxing.evals as E
    import benchmaxxing.evals_content as C
    a, b = E.workday_100(raw("workday-100"), C.STUDIES["workday-100"]), E.workday_100(d, C.STUDIES["workday-100"])
    assert {k: v for k, v in a.items() if k not in ("with_code", "facts")} == {k: v for k, v in b.items() if k not in ("with_code", "facts")}
    assert [r["k"] for r in b["with_code"]] == [0] * len(d["with_code"])
    page = client.get("/evaluations/workday-100").text
    assert 'id="tab-3"' in page and "count in no score, chart or test above" in page


@pytest.mark.parametrize("study,edit,message", BAD, ids=[f"{b[0]}-{i}" for i, b in enumerate(BAD)])
def test_bad_data_is_refused_with_a_clear_error(tmp_path, study, edit, message):
    d = write(tmp_path, study, edit)
    with pytest.raises((ValueError, UnicodeEncodeError), match=message):
        evals.build(d)


def test_missing_and_broken_files_are_reported(tmp_path):
    write(tmp_path, "wording", lambda d: None)
    (tmp_path / "clients.json").write_text("{not json")
    with pytest.raises(ValueError, match="clients.*not valid JSON"):
        evals.build(tmp_path)
    (tmp_path / "clients.json").unlink()
    with pytest.raises(ValueError, match="clients"):
        evals.build(tmp_path)


def test_store_reloads_when_a_file_changes_and_reports_errors(tmp_path):
    import os
    write(tmp_path, "wording", lambda d: None)
    store = evals.EvalStore(tmp_path)
    v, e = store.get()
    assert e is None and "workday-3" in v["studies"]
    p = tmp_path / "workday-3.json"
    d = json.loads(p.read_text())
    d["systems"][0]["outcomes"] = "1" * 51
    p.write_text(json.dumps(d))
    os.utime(p, (5, 5))
    v, e = store.get()
    assert v is None and "expected 52 outcomes" in e
    assert evals.EvalStore(tmp_path / "nowhere").get()[0] is None


def test_prose_cannot_use_a_number_the_data_does_not_give():
    with pytest.raises(ValueError, match="uses 'nope'"):
        evals.fill("{nope} tasks", {"a": 1}, "demo")


# ---------------------------------------------------------------- routes
STUDIES = list(evals.ORDER)


def test_index_and_study_pages_render(client):
    r = client.get("/evaluations")
    assert r.status_code == 200 and "<title>Model evaluations" in r.text and 'id="workday-3"' in r.text and 'id="hard-engineering"' in r.text
    assert 'rel="canonical" href="https://benchmaxxing.io/evaluations"' in r.text
    for sid in STUDIES:
        r = client.get("/evaluations/" + sid)
        assert r.status_code == 200 and f'rel="canonical" href="https://benchmaxxing.io/evaluations/{sid}"' in r.text, sid
        assert 'property="og:title"' in r.text and re.search(r'name="description" content="[^"]{20,}"', r.text)
        assert "\u2014" not in r.text and PRIVATE[0] not in r.text
        assert client.head("/evaluations/" + sid).headers["etag"] == r.headers["etag"]


def test_nav_and_footer_names(client):
    t = client.get("/evaluations").text
    assert t.count(">Model evaluations<") >= 3 and ">Speed board<" in t and ">Results<" not in t and "/results" not in t
    assert 'aria-current="page"' in t


def test_old_addresses_redirect(client):
    for old in ("/results", "/results.html"):
        r = client.get(old, follow_redirects=False)
        assert r.status_code == 301 and r.headers["location"] == "/evaluations"


def test_unknown_names_are_the_sites_404(client):
    for p in ("/evaluations/nothing", "/evaluations/workday-3.xml", "/evaluations/nothing.json", "/evaluations/workday-3.csv.gz", "/evaluations/.json"):
        r = client.get(p)
        assert r.status_code == 404 and "Error 404" in r.text, p


def test_json_is_the_file_unchanged(client):
    for sid in STUDIES:
        r = client.get(f"/evaluations/{sid}.json")
        assert r.status_code == 200 and r.content == (DATA / f"{sid}.json").read_bytes() and r.headers["content-type"].startswith("application/json")
        assert client.get(f"/evaluations/{sid}.json", headers={"if-none-match": r.headers["etag"]}).status_code == 304


def test_csv_has_one_row_per_attempt_and_downloads(client):
    expect = {"workday-3": 52 * len(WD3["systems"]), "workday-100": 288, "scheduling": 144, "checkpoint-update": 516 + 16, "clients": 400, "wording": 146}
    for sid, n in expect.items():
        r = client.get(f"/evaluations/{sid}.csv")
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
        assert r.headers["content-disposition"] == f'attachment; filename="{sid}.csv"' and r.headers["etag"]
        rows = list(csv.reader(io.StringIO(r.text)))
        assert rows[0] == list(evals_content.CSV_COLUMNS[sid]) and len(rows) - 1 == n, sid
        assert all(len(x) == len(rows[0]) for x in rows)
    rows = list(csv.DictReader(io.StringIO(client.get("/evaluations/workday-3.csv").text)))
    assert all(sum(int(x["solved"]) for x in rows if x["system"] == s["name"]) == s["k"] for s in WD3["systems"])
    assert client.get("/evaluations/scheduling.csv", headers={"if-none-match": client.get("/evaluations/scheduling.csv").headers["etag"]}).status_code == 304


def test_compare_choice_by_query(client):
    base = client.get("/evaluations/workday-3").text
    r = client.get("/evaluations/workday-3?a=hydra-1-flash&b=qwen4-35b-a3b-mxfp8")
    assert r.status_code == 200 and 'canonical" href="https://benchmaxxing.io/evaluations/workday-3"' in r.text and r.text != base
    assert client.get("/evaluations/workday-3?a=nobody&b=nobody").text == base
    assert client.get("/evaluations/scheduling?a=hydra-1-flash").status_code == 200
    assert client.get("/evaluations/clients?a=x&b=y").status_code == 200


def test_compare_view_falls_back_and_flips(built):
    v = built["studies"]["workday-3"]
    d = evals.compare(v)
    assert d["is_default"] and [d["a"], d["b"]] == v["pairwise"]["default"]
    assert evals.compare(v, "x", "claude-opus-5-5")["is_default"] and evals.compare(v, "x", "x")["is_default"]
    twice = evals.compare(v, "hydra-1-flash", "hydra-1-flash")   # the choice is kept and no other pair is shown in its place
    assert twice["same"] and twice["a"] == twice["b"] == "hydra-1-flash" and "p_adj" not in twice
    ab = evals.compare(v, "claude-opus-5-5", "hydra-1-flash")
    ba = evals.compare(v, "hydra-1-flash", "claude-opus-5-5")
    assert not ab["is_default"] and ab["only_a"] == ba["only_b"] and ab["only_b"] == ba["only_a"] and ab["p_adj"] == ba["p_adj"]
    assert ab["n_a"] > ab["n_b"]


def test_a_broken_data_file_is_a_503_not_a_wrong_page(settings, tmp_path):
    from benchmaxxing.app import create_app
    from fastapi.testclient import TestClient
    site = tmp_path / "site"
    site.mkdir()
    (site / "evaluations").mkdir()
    for p in (SITE).iterdir():
        if p.name != "evaluations":
            (site / p.name).symlink_to(p)
    write(site / "evaluations", "scheduling", set_(["systems", 0, "checks", 0], 99))
    settings.site = site
    c = TestClient(create_app(settings), raise_server_exceptions=False)
    r = c.get("/evaluations")
    assert r.status_code == 503 and "0 to 24" in r.text and r.headers["cache-control"] == "no-store"
    home = c.get("/")
    assert home.status_code == 200 and "study-in" not in home.text and 'id="board"' in home.text      # the speed board does not go down with it
    assert c.get("/board").status_code == 200


def test_no_reference_to_the_old_results_files():
    root = SITE.parent
    for p in list(root.rglob("*.py")) + list(root.rglob("*.html")) + list(root.rglob("*.md")) + list(root.rglob("*.js")):
        if "venv" in p.parts or p.name == "test_evals.py" or "__pycache__" in p.parts:
            continue
        t = p.read_text(encoding="utf-8", errors="ignore")
        assert "results.json" not in t and "results.html" not in t.replace("/results.html", "") and "benchmaxxing.results" not in t, p
    assert not (SITE / "results.json").exists() and not (root / "server" / "templates" / "results.html").exists()


# ---------------------------------------------------------------- the pages
def test_group_bootstrap_is_exact_and_matches_an_independent_run(built):
    tasks, runs = raw("workday-3")["tasks"], ("1111111111111111111110111111101111011111111111111111", "1111111000000011111111011011111111000011111111111111")   # Claude Opus 5.5 and Muse Glimmer 1.5 at High
    groups = list(dict.fromkeys((t["category"], t["level"]) for t in tasks))
    got = S.bootstrap([2] * len(groups), [[sum(o == "1" for o, t in zip(r, tasks) if (t["category"], t["level"]) == g) for g in groups] for r in runs])
    assert [tuple(round(x, 4) for x in b) for b in got] == [(0.8846, 1.0), (0.5962, 0.8846)]   # from 200,000 independent draws, to the task
    assert S.bootstrap([2] * 6, [[2, 2, 2, 2, 2, 1]]) == S.bootstrap([2] * 6, [[2, 2, 2, 2, 2, 1]])
    with pytest.raises(ValueError):
        S.bootstrap([2, 3, 2], [[1, 1, 1]])


def test_forest_axis_and_histogram_svg(built):
    from benchmaxxing import eval_charts as ec
    v = built["studies"]["workday-3"]
    short = next(s for s in v["systems"] if s["run"] == "local" and s["k"] < 52)
    local, client = ec.forest_svg(short), ec.forest_svg(next(s for s in v["systems"] if s["run"] == "client" and s["k"] == 52))
    assert "pt-local" in local and "<circle" in local and "pt-client" in client and "<rect" in client and 'class="b"' in local and 'class="b"' not in client
    assert ec.forest_svg(short, boot=False).count("<line") < local.count("<line")
    assert ec.axis_svg().count("<text") == 5
    h = ec.histogram_svg(v["difficulty"]["bins"], v["difficulty"]["systems"])
    n = len(WD3["systems"])
    assert h.count('class="bar open"') == 2 and h.count('class="bar fill"') == n - 1 and (f'{WD3["solved_by_all"]} task{"" if WD3["solved_by_all"] == 1 else "s"} solved by {n}' in h) == (WD3["solved_by_all"] > 0)


def test_study_pages_carry_the_figures_the_summary_points_to(client):
    for sid in ("workday-3", "workday-100", "scheduling"):
        t = client.get("/evaluations/" + sid).text
        for fid in re.findall(r'<a class="figref" href="#([a-z0-9-]+)"', t):
            assert f'id="{fid}"' in t, (sid, fid)
        for needle in ('id="compare"', 'id="methods"', 'id="limits"', 'id="data"', 'class="forest"', 'class="pm', "tab-run", "BibTeX", f"{sid}.csv"):
            assert needle in t, (sid, needle)
        assert "<script>" not in t.split("</head>")[1] and 'class="toc ev-toc"' in t
    t = client.get("/evaluations/workday-3").text
    assert 'id="matrix-t"' in t and t.count('class="cell s-solved') + t.count('class="cell s-failed') + t.count('class="cell s-unusable') + t.count('class="cell s-context') + t.count('class="cell s-limit') == 52 * len(WD3["systems"])
    bands = t.split('id="tab-2"')[1]
    assert "Provisional difficulty bands" in t and all(f"{a} of {b}" in bands for a, b, _, _ in WD3["engineering_bands"])
    t = client.get("/evaluations/scheduling").text
    assert 'id="checks-t"' in t and "fb-seg" in t


def test_page_wording_follows_the_statistics_rules(client):
    t = client.get("/evaluations/workday-3").text
    assert f'each solved {WD3["pair_only"]} task{"" if WD3["pair_only"] == 1 else "s"} the other missed' in t and "each solved every task the other missed" not in t
    s = client.get("/evaluations/scheduling").text
    assert "adjusted p is 0.077, so this test cannot separate them" in s and "significantly" not in s + t
    sec = client.get("/evaluations/scheduling?a=deepseek-v4-1-flash-1017&b=hydra-1-flash").text
    assert "Exact p 0.039, adjusted for all 6 pairs 0.077" in re.sub(r"\s+", " ", sec) and "This test cannot separate them." in sec
    assert "100.0% to 100.0%" not in t
    assert "Provisional difficulty bands" in t and "Provisional difficulty bands" in s and "Provisional difficulty levels" not in t + s


def test_a_range_with_one_value_is_shown_once():
    groups = [(f"G{i}", 2) for i in range(5)]
    top, middle, low = evals.level_view(groups, [[2, 2, 1, 1, 0], [2, 2, 2, 0, 0], [2, 2, 1, 0, 1]])
    assert top["omit_text"] == "100.0%" and " to " in middle["omit_text"] and low["omit_text"] == "12.5% to 25.0%"


def test_evals_assets_exist_and_have_no_inline_script():
    css = (SITE / "css" / "evals.css").read_text(encoding="utf-8")
    js = (SITE / "js" / "evals.js").read_text(encoding="utf-8")
    assert css.lstrip().startswith("/*") and "@layer pages" in css and "@media print" in css and "\u2014" not in css + js
    assert "import './doc.js'" in js and "innerHTML" not in js


def test_supporting_pages_carry_their_figures_and_the_approved_sentences(client, built):
    for sid in ("checkpoint-update", "clients", "wording"):
        r = client.get("/evaluations/" + sid)
        t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", r.text)))
        v = built["studies"][sid]
        assert r.status_code == 200 and f'/evaluations/{sid}.csv' in r.text, sid
        for f in v["figures"]:
            assert f'id="{f["id"]}"' in r.text and f["caption"] in t, (sid, f["id"])
        for fid in re.findall(r'<a class="figref" href="#([a-z0-9-]+)"', r.text):
            assert f'id="{fid}"' in r.text, (sid, fid)
        assert "eval_results_none" not in r.text and 'class="ev-figlist"' not in r.text and "\u2014" not in r.text
    for sid, sentence in (("checkpoint-update", "only just outside what luck would give (p = 0.0498)"), ("checkpoint-update", "that row flatters it"), ("checkpoint-update", "On new mail tasks it solved 18 of 34, against 23."),
                          ("clients", "returned tool-call markup instead of an answer 35 times out of 56, and hal-omp did so 21 times. Claude Code never did."),
                          ("clients", "solved 31 of 40 tasks in Claude Code, 30 in DeepSeek Harness, 25 in hal-omp (our own coding client), 24 in our own runner and 17 in Codex CLI"),
                          ("wording", "solved 5 more tasks and lost none"), ("wording", "with 3 and 6 individual tasks changing outcome"),
                          ("wording", "turned seven failures into seven passes")):
        assert sentence in re.sub(r"\s+", " ", html.unescape(client.get("/evaluations/" + sid).text)), (sid, sentence)


def test_what_the_supporting_summaries_claim_holds_in_the_data(built):
    cl = built["studies"]["clients"]
    ps = [x["vs_baseline"]["p"] for c in cl["clients"] for x in c["cells"] if x["vs_baseline"]]
    assert len(ps) == 8 and min(ps) > 0.05          # no client differs from the runner even before adjusting
    assert {c["id"]: c["unusable"] for c in cl["clients"]} == {"runner": 0, "dsh": 3, "claude": 0, "codex": 35, "omp": 21}
    w = built["studies"]["wording"]
    assert [r["k"] for r in w["follow_up"]["results"]] == [0, 0, 7] and w["follow_up"]["results"][0]["n"] == 7
    cu = built["studies"]["checkpoint-update"]
    assert cu["sets"]["all"]["change"]["p"] < 0.05 < cu["sets"]["fresh"]["change"]["p"]


def test_index_lists_every_supporting_study_with_its_question_and_facts(client, built):
    t = client.get("/evaluations").text
    for sid in evals_content.INDEX["supporting"]:
        v = built["studies"][sid]
        assert f'id="{sid}"' in t and f'href="/evaluations/{sid}"' in t and v["question"] in t and v["finding"] in t, sid


def test_no_count_of_systems_goes_stale_when_one_is_removed(tmp_path):
    for f in DATA.glob("*.json"):
        (tmp_path / f.name).write_bytes(f.read_bytes())
    d = raw("workday-3")
    d["systems"].remove([s for s in d["systems"] if s["id"] != "glm-5-4-3bit"][-1])        # the settings name GLM-5.4
    (tmp_path / "workday-3.json").write_text(json.dumps(d), encoding="utf-8")
    v = evals.build(tmp_path)["studies"]["workday-3"]
    words = " ".join([v["description"], v["cite"]["text"], v["cite"]["bibtex"], v["finding"]] + [x["text"] for x in v["summary"]] + [x["caption"] for x in v["figures"]])
    n = len(WD3["systems"])
    assert WORDS[n - 1][1:] in words and WORDS[n] not in words.lower() and f'{WD3["pairs"]} pairs' not in words and f"{(n - 1) * (n - 2) // 2} pairs" in words


def test_a_group_of_another_size_and_an_impossible_date_are_refused_by_name(tmp_path):
    for f in DATA.glob("*.json"):
        (tmp_path / f.name).write_bytes(f.read_bytes())
    d = raw("workday-3")
    d["tasks"].append({**d["tasks"][-1], "id": "C99"})
    for s in d["systems"]:
        s["outcomes"] += "1"
    (tmp_path / "workday-3.json").write_text(json.dumps(d), encoding="utf-8")
    with pytest.raises(ValueError, match="workday-3: every group of related tasks"):
        evals.build(tmp_path)
    d = raw("workday-3")
    d["systems"][0]["added"] = "2026-13-45"
    (tmp_path / "workday-3.json").write_text(json.dumps(d), encoding="utf-8")
    with pytest.raises(ValueError, match="added must be a date"):
        evals.build(tmp_path)


def test_the_claims_in_the_main_summaries_hold_in_the_data(built):
    w, s = built["studies"]["workday-3"], built["studies"]["scheduling"]
    top = {x["id"] for x in w["systems"][:WD3["top"]]}
    assert w["facts"]["top_indistinct"] == WD3["top"] and not any(p["differ"] and {p["a"], p["b"]} <= top for p in w["pairwise"]["pairs"])
    d = raw("workday-3")
    assert w["facts"]["top_missed"] == sum(any(x["outcomes"][t] != "1" for x in d["systems"][:WD3["top"]]) for t in range(52)) == WD3["top_missed"] < 26        # "most tasks were too easy"
    spread = {c: (w["facts"]["cat_hi"][c] - w["facts"]["cat_lo"][c]) / n for c, n in w["facts"]["cat_n"].items()}
    assert [c for c in spread if spread[c] == max(spread.values())] == [WD3["widest"]] and w["facts"]["widest"].lower() == WD3["widest"]
    k = w["facts"]["cat_k"]
    planners = [k["engineering"][i] for i, n in k["planning"].items() if n == 12]
    assert [w["facts"][x] for x in ("n_planners", "planners_lo", "planners_hi")] == [len(planners), min(planners), max(planners)] == WD3["planners"] and WD3["perfect"] >= 2      # "solved all tasks, so this test cannot rank them"
    r = raw("scheduling")
    by = {lv: [sum(x == 24 for x, t in zip(y["checks"], r["tasks"]) if t["level"] == lv) for y in r["systems"]] for lv in (1, 4, 5, 6)}
    n = {lv: sum(t["level"] == lv for t in r["tasks"]) for lv in by}
    assert s["facts"]["hard_level"] == 6 == min(by, key=lambda lv: sum(by[lv]) / n[lv])                     # the hardest level
    assert max(by, key=lambda lv: (sum(by[lv][:2]) - sum(by[lv][2:])) / n[lv]) == 6                         # and the widest gap
    assert s["facts"]["last_near"] == sum(18 <= x < 24 for x in r["systems"][-1]["checks"]) == 6


# ---------------------------------------------------------------- the Claude side run of Workday 3
CLAUDE = {"claude-sonnet-5-6": (52, 52, 0, 0), "claude-opus-5-6": (51, 52, 0, 0), "claude-opus-5-5": (47, 51, 3, 0), "claude-sonnet-5-5": (41, 49, 11, 2),
          "claude-haiku-5-5": (24, 35, 27, 9), "claude-opus-4-5": (9, 22, 7, 0), "claude-haiku-4-5": (8, 6, 2, 0)}      # counted apart, from the grader's own files


def test_the_claude_runs_are_shown_and_enter_no_score(client, built):
    v, d = built["studies"]["workday-3"], raw("workday-3")
    assert {r["id"]: (r["plain_k"], r["python_k"], r["plain_cut"], r["python_cut"]) for r in v["claude"]["rows"]} == CLAUDE
    assert {r["id"]: (r["plain_inside"], r["python_inside"]) for r in v["claude"]["rows"] if (r["plain_inside"], r["python_inside"]) != (r["plain_k"], r["python_k"])} == \
           {"claude-sonnet-5-5": (41, 50), "claude-opus-4-5": (24, 33), "claude-haiku-4-5": (8, 16)}                # graded again from the answer inside the reply
    page = client.get("/evaluations/workday-3").text
    assert "Opus 4.5 would have solved 24 without tools and 33 with Python, Haiku 4.5 8 and 16, and Sonnet 5.5 50 with Python" in page
    table = page[page.index('aria-labelledby="tab-3-t"'):]
    table = table[:table.index("</table>")]
    assert [(m, int(a), int(b)) for m, a, b in re.findall(r'data-l="Model">([^<]+)</th>.*?without tools"><b>(\d+)</b>.*?with Python"><b>(\d+)</b>', table, re.S)] == \
           [(r["name"], *CLAUDE[r["id"]][:2]) for r in v["claude"]["rows"]]
    del d["claude_at_highest_level"]
    without = evals.workday(d, evals_content.STUDIES["workday-3"])
    assert without["claude"] is None and all(without[k] == v[k] for k in ("systems", "pairwise", "difficulty", "levels", "matrix"))


@pytest.mark.parametrize("change, says", [
    (lambda x: x["systems"][0].update(python="1" * 51), "expected 52 outcomes"),
    (lambda x: x["systems"][0].update(no_tools="1" * 51 + "Q"), "unknown outcome 'Q'"),
    (lambda x: x["systems"][0].update(thinking_level="huge"), "unknown thinking level"),
    (lambda x: x["systems"][5]["answer_inside"].update(python=3), "answer_inside does not fit"),
    (lambda x: x["systems"].reverse(), "above"),
])
def test_bad_claude_runs_are_refused(change, says):
    d = raw("workday-3")
    change(d["claude_at_highest_level"])
    with pytest.raises(ValueError, match=says):
        evals.workday(d, evals_content.STUDIES["workday-3"])


# ---------------------------------------------------------------- the Claude side run of Workday 100
CLAUDE_MAX = {"claude-sonnet-5-6": (48, 0, 6, 0, 6), "claude-opus-5-6": (48, 0, 15, 3, 12), "claude-haiku-5-5": (48, 0, 48, 0, 24), "claude-opus-5-5": (46, 2, 6, 0, 6)}      # counted apart, from the raw answers


def test_the_claude_runs_of_workday_100_are_shown_and_enter_no_score(client, built):
    v, d = built["studies"]["workday-100"], raw("workday-100")
    assert {r["id"]: (r["python_k"], r["python_wrong"], r["plain_tried"], r["plain_k"], r["plain_cut"]) for r in v["claude_max"]["rows"]} == CLAUDE_MAX
    runs = {s["id"]: s for s in d["claude_max"]["systems"]}
    high = next(s for s in d["systems"] if s["id"] == "claude-opus-5-6")["outcomes"]
    assert [a != "1" for a in high] == [b != "-" for b in runs["claude-opus-5-6"]["no_tools"]]                       # it tried exactly the tasks it had missed at High
    assert runs["claude-sonnet-5-6"]["no_tools"] == runs["claude-opus-5-5"]["no_tools"]                             # "the same six tasks"
    page = client.get("/evaluations/workday-100").text
    table = page[page.index('aria-labelledby="tab-4-t"'):]
    table = table[:table.index("</table>")]
    assert [(m, int(a), int(b)) for m, a, b in re.findall(r'data-l="Model">([^<]+)</th>.*?with Python"><b>(\d+)</b>.*?data-l="Tried without tools">(\d+)<', table, re.S)] == \
           [(r["name"], CLAUDE_MAX[r["id"]][0], CLAUDE_MAX[r["id"]][2]) for r in v["claude_max"]["rows"]]
    d["claude_max"]["systems"] = [{**s, "python": "0" * 48, "no_tools": "0" * 48} for s in d["claude_max"]["systems"]]
    other = evals.workday_100(d, evals_content.STUDIES["workday-100"])
    assert all(other[k] == v[k] for k in ("systems", "pairwise", "difficulty", "matrix", "endings", "with_code"))


@pytest.mark.parametrize("change, says", [
    (lambda x: x["systems"][0].update(python="1" * 47), "expected 48 outcomes"),
    (lambda x: x["systems"][0].update(python="1" * 47 + "-"), "unknown outcome '-'"),
    (lambda x: x["systems"][0].update(no_tools="-" * 48), "no task tried"),
    (lambda x: x["systems"][0].update(thinking_level="high"), "at max only"),
    (lambda x: x["systems"].reverse(), "above"),
])
def test_bad_claude_runs_of_workday_100_are_refused(change, says):
    d = raw("workday-100")
    change(d["claude_max"])
    with pytest.raises(ValueError, match=says):
        evals.workday_100(d, evals_content.STUDIES["workday-100"])
