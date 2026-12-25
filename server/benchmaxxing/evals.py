"""The model evaluations: site/evaluations/*.json is loaded, validated and turned into plain dicts and lists for the
templates. Every number on the pages is computed here from the data files; the words come from evals_content.py. Data
that contradicts itself is refused with a ValueError that names the study and the row, and nothing is published."""
import csv
import io
import json
import re
import threading
from datetime import date
from itertools import combinations

from . import evals_content as C
from . import evals_stats as S

ORDER = ("workday-3", "workday-100", "scheduling", "checkpoint-update", "clients", "wording")
PROGRAM_CHECKS = 24
RUNS = {"local": "Our own GPUs", "client": "A vendor's client", "api": "A vendor's API"}
PAIRED = ("workday-3", "workday-100", "scheduling")   # studies with the two-system comparison
DATE = re.compile(r"\d{4}-\d{2}-\d{2}$")
NEAR = 18   # checks passed, of 24, that the text calls close
STATES = {"1": "solved", "0": "failed", "X": "unusable", "T": "unusable", "L": "context", "M": "limit"}
MONTHS = "January February March April May June July August September October November December".split()
PAST = 128_000   # the smallest output limit any system had, in tokens


# ---------------------------------------------------------------- small helpers
def pct(x, d=1):
    return f"{x * 100:.{d}f}%"


def score(k, n, interval=True):
    out = {"k": k, "n": n, "rate": k / n, "text": pct(k / n), "of": f"{k} of {n}"}
    if interval:
        lo, hi = S.wilson(k, n)
        out.update(lo=lo, hi=hi, ci_text=f"{pct(lo)} to {pct(hi)}")
    return out


def interval(b):
    return None if b is None else {"lo": b[0], "hi": b[1], "text": f"{pct(b[0])} to {pct(b[1])}"}


def ranks(values):
    """Competition ranks, highest first: 1, 1, 3."""
    return [1 + sum(v > x for v in values) for x in values]


def fail(study, msg):
    raise ValueError(f"{study}: {msg}")


def need(study, cond, msg):
    if not cond:
        fail(study, msg)


def is_date(s):
    if not (isinstance(s, str) and DATE.match(s)):
        return False
    try:
        return bool(date.fromisoformat(s))
    except ValueError:
        return False


def signed(x, spec="d"):
    """+3 or −3, with a real minus sign."""
    return format(x, "+" + spec).replace("-", "\u2212")


def added_text(dates):
    """When the runs shown were added, and how many each time: "18 December 2026 (ten) and 19 December (three)"."""
    out, year = [], None
    for x in sorted(set(dates)):
        d, n = date.fromisoformat(x), dates.count(x)
        out.append(f'{d.day} {MONTHS[d.month - 1]}{"" if d.year == year else f" {d.year}"} ({WORDS[n] if n < len(WORDS) else n})')
        year = d.year
    return names_text(out)


def names_text(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def resample(study, sizes, vectors):
    need(study, len(set(sizes)) == 1, "every group of related tasks must have the same number of tasks")
    return S.bootstrap(sizes, vectors)


def check_codes(study, d):
    codes = d.get("codes")
    need(study, isinstance(codes, dict) and codes.get("1") and all(isinstance(v, str) for v in codes.values()),
         'codes must map each outcome letter to words and include "1"')
    return codes


def check_string(study, who, s, n, alphabet):
    need(study, isinstance(s, str) and len(s) == n, f"{who}: expected {n} outcomes, found {len(s) if isinstance(s, str) else s!r}")
    bad = sorted(set(s) - set(alphabet))
    if bad:
        fail(study, f"{who}: unknown outcome {bad[0]!r} (known: {''.join(sorted(alphabet))})")


def unique(study, what, items):
    ids = [i["id"] for i in items]
    need(study, len(set(ids)) == len(ids), f"{what} ids must be unique")


def check_systems(study, systems, kind=True):
    need(study, isinstance(systems, list) and systems, "systems must be a list")
    unique(study, "system", systems)
    for s in systems:
        need(study, isinstance(s.get("name"), str) and s["name"], f'{s.get("id")}: a system needs a name')
        if kind:
            need(study, s.get("run") in RUNS, f'{s["name"]}: run must be "local", "client" or "api", not {s.get("run")!r}')
            need(study, is_date(s.get("added")), f'{s["name"]}: added must be a date like 2026-12-18')


def thinking(study, systems):
    """For a study whose data states the thinking level of its runs: {system id: (what the page shows, whether that is the system's highest level)}.
    None for the other studies. A run counts as being at the highest level only when `highest_level` names that level and where it was checked,
    whatever the level is called. Any other run must be at "high", because the page has words for no other case."""
    if not any("thinking_level" in s for s in systems):
        return None
    out = {}
    for s in systems:
        level, top = s.get("thinking_level"), s.get("highest_level")
        need(study, isinstance(level, str) and level, f'{s["name"]}: thinking_level is missing')
        need(study, top is None or isinstance(top, dict) and set(top) == {"level", "source"} and all(isinstance(v, str) and v for v in top.values()),
             f'{s["name"]}: highest_level needs a level and its source')
        highest = top is not None and top["level"] == level
        need(study, highest or level == "high", f'{s["name"]}: thinking_level {level!r} is neither "high" nor shown to be the highest (highest_level)')
        out[s["id"]] = ("High" if not highest else "Max" if level == "max" else f'Max ({"High" if level == "high" else level})', highest)
    return out


def run_rows(study, systems, content, levels=None):
    rows = content["run_rows"]
    missing = [s["name"] for s in systems if s["id"] not in rows]
    need(study, not missing, f"no run conditions written for {missing[0] if missing else ''}")
    out = [{"id": s["id"], "name": s["name"], "run": s.get("run"), "run_label": RUNS.get(s.get("run")),
            "added": s.get("added"), "level": levels[s["id"]][0] if levels else "", **rows[s["id"]]} for s in systems]
    how = lambda r: tuple(r[k] for k in ("where", "level", "software", "weights", "decoding", "note"))
    first = [how(r) for r in out]
    return sorted(out, key=lambda r: first.index(how(r)))   # systems run the same way stand together, so the table can merge them


# ---------------------------------------------------------------- paired comparison of systems on the same tasks
def pairwise(systems, solved, refs):
    """All pairs of `systems` (id, name) over the same tasks. solved[i][t] is a bool. Returns the pair list, the lookup
    matrix and the default pair for the comparison control."""
    pairs, ps = [], []
    for i, j in combinations(range(len(systems)), 2):
        only_a = [refs[t] for t in range(len(refs)) if solved[i][t] and not solved[j][t]]
        only_b = [refs[t] for t in range(len(refs)) if solved[j][t] and not solved[i][t]]
        both = sum(1 for t in range(len(refs)) if solved[i][t] and solved[j][t])
        p = S.mcnemar(len(only_a), len(only_b))
        ps.append(p)
        pairs.append({"a": systems[i][0], "b": systems[j][0], "a_name": systems[i][1], "b_name": systems[j][1],
                      "only_a": only_a, "only_b": only_b, "n_a": len(only_a), "n_b": len(only_b), "both": both,
                      "neither": len(refs) - both - len(only_a) - len(only_b), "p": p, "p_text": S.p_text(p)})
    for pr, adj in zip(pairs, S.holm(ps)):
        pr["p_adj"], pr["p_adj_text"], pr["differ"] = adj, S.p_text(adj), adj < 0.05
    key = {(p["a"], p["b"]): p for p in pairs}
    matrix = []
    for i, (ida, name) in enumerate(systems):
        row = []
        for j, (idb, _) in enumerate(systems):
            if i == j:
                row.append(None)
                continue
            p = key[(ida, idb)] if i < j else key[(idb, ida)]
            first = i < j
            row.append({"row": ida, "col": idb, "won": p["n_a"] if first else p["n_b"], "lost": p["n_b"] if first else p["n_a"],
                        "p_adj": p["p_adj"], "p_adj_text": p["p_adj_text"], "differ": p["differ"]})
        matrix.append(row)
    totals = [sum(r) for r in solved]
    default = next(((p["a"], p["b"]) for p in pairs if totals[[s[0] for s in systems].index(p["a"])] ==
                    totals[[s[0] for s in systems].index(p["b"])] and p["n_a"] and p["n_b"]), (systems[0][0], systems[1][0]))
    top = 1
    for k in range(2, len(systems) + 1):   # the longest top of the ranking in which no pair differs
        ids = {s[0] for s in systems[:k]}
        if any(p["differ"] for p in pairs if p["a"] in ids and p["b"] in ids):
            break
        top = k
    return {"pairs": pairs, "matrix": matrix, "systems": [{"id": i, "name": n} for i, n in systems], "default": list(default),
            "count": len(pairs), "differ_count": sum(p["differ"] for p in pairs), "top_indistinct": top}


def compare(view, a=None, b=None):
    """The two-system comparison of a study view for ?a= and ?b=. Unknown ids fall back to the default pair. The same
    system twice is not a comparison: `same` is True, the choice is kept and there are no pair numbers."""
    block = view["pairwise"]
    ids = [s["id"] for s in block["systems"]]
    names = {s["id"]: s["name"] for s in block["systems"]}
    if a == b and a in ids:
        return {"a": a, "b": b, "a_name": names[a], "b_name": names[b], "same": True, "is_default": False, "options": block["systems"]}
    default = a not in ids or b not in ids
    a, b = block["default"] if default else (a, b)
    flip = ids.index(a) > ids.index(b)
    p = next(x for x in block["pairs"] if (x["a"], x["b"]) == ((b, a) if flip else (a, b)))
    only_a, only_b = (p["only_b"], p["only_a"]) if flip else (p["only_a"], p["only_b"])
    return {"a": a, "b": b, "a_name": names[a], "b_name": names[b], "only_a": only_a, "only_b": only_b, "n_a": len(only_a),
            "n_b": len(only_b), "both": p["both"], "neither": p["neither"], "p": p["p"], "p_text": p["p_text"],
            "p_adj": p["p_adj"], "p_adj_text": p["p_adj_text"], "differ": p["differ"], "same": False, "is_default": default,
            "options": block["systems"]}


def paired(a, b):
    """Gains and losses of b against a over the same tasks (lists of bool), with the exact McNemar p."""
    g = sum(y and not x for x, y in zip(a, b))
    l = sum(x and not y for x, y in zip(a, b))
    p = S.mcnemar(l, g)
    n = len(a)
    return {"gained": g, "lost": l, "net": g - l, "net_text": signed(g - l), "change": (g - l) / n, "change_text": signed((g - l) / n * 100, ".1f") + " points",
            "n": n, "p": p, "p_text": S.p_text(p)}


def level_view(groups, vectors):
    out = S.levels(groups, vectors)
    for lv in out:
        lo, hi = pct(lv["omit_low"]), pct(lv["omit_high"])
        lv.update(rate_text=pct(lv["rate"]), omit_text=lo if lo == hi else f"{lo} to {hi}",      # every system solved the group: one share, no range
                  attempts_text=f'{lv["passes"]} of {lv["attempts"]} attempts solved')
    return out


def difficulty(solved, refs, runs):
    """How many systems solved each task, the distribution, and the informative tasks (some solved, some not)."""
    n = len(solved)
    by = [sum(s[t] for s in solved) for t in range(len(refs))]
    bins = [{"solved_by": k, "tasks": by.count(k), "ids": [refs[t]["id"] for t in range(len(refs)) if by[t] == k]} for k in range(n + 1)]
    subsets = {}
    for kind in ("client", "api", "local"):
        idx = [i for i, r in enumerate(runs) if r == kind]
        if idx:
            subsets[kind] = {"systems": len(idx), "missed_any": sum(1 for t in range(len(refs)) if not all(solved[i][t] for i in idx)),
                             "missed_all": sum(1 for t in range(len(refs)) if not any(solved[i][t] for i in idx))}
    return {"systems": n, "tasks": [{**refs[t], "solved_by": by[t]} for t in range(len(refs))], "bins": bins,
            "informative": sum(0 < x < n for x in by), "solved_by_all": by.count(n), "solved_by_none": by.count(0), "by_run": subsets}


# ---------------------------------------------------------------- Workday 3 and Workday 100
def workday(d, c):
    """Tasks in categories and levels, one outcome letter per system and task. The groups that are resampled are the pairs at one
    level of one category, or whole categories when the study says `"group_by": "category"`."""
    st = d["study"]
    codes = check_codes(st, d)
    group = (lambda t: (t["category"],)) if c.get("group_by") == "category" else (lambda t: (t["category"], t["level"]))
    tasks, systems = d["tasks"], d["systems"]
    need(st, isinstance(tasks, list) and tasks, "tasks must be a list")
    unique(st, "task", tasks)
    for t in tasks:
        need(st, t.get("category") in c["categories"] and type(t.get("level")) is int and t["level"] >= 1, f'{t.get("id")}: needs a known category and a level')
    check_systems(st, systems)
    levels = thinking(st, systems)
    for s in systems:
        check_string(st, s["name"], s["outcomes"], len(tasks), codes)
    tot = [s["outcomes"].count("1") for s in systems]
    for a, b, x, y in zip(systems, systems[1:], tot, tot[1:]):
        need(st, x >= y, f'list {b["name"]} ({y}) above {a["name"]} ({x})')
    N, T = len(systems), len(tasks)
    cats = list(c["categories"])
    refs = [{"id": t["id"], "label": f'{t["id"]}, {c["categories"][t["category"]]}, level {t["level"]}', "category": t["category"], "level": t["level"]} for t in tasks]
    solved = [[o == "1" for o in s["outcomes"]] for s in systems]
    gkeys = list(dict.fromkeys(group(t) for t in tasks))
    gsize = [sum(1 for t in tasks if group(t) == k) for k in gkeys]
    gvec = [[sum(solved[i][t] for t in range(T) if group(tasks[t]) == k) for k in gkeys] for i in range(N)]
    boots = resample(st, gsize, gvec)
    rk = ranks(tot)
    sysv = []
    for i, s in enumerate(systems):
        row = {"id": s["id"], "name": s["name"], "run": s["run"], "run_label": RUNS[s["run"]], "added": s["added"], "rank": rk[i],
               "level": levels[s["id"]][0] if levels else None, "level_note": c.get("level_notes", {}).get(s["id"]), "tied": rk.count(rk[i]) > 1, "at_ceiling": tot[i] == T, **score(tot[i], T),
               "bootstrap": interval(boots[i]), "bootstrap_text": "none" if boots[i] is None else interval(boots[i])["text"],
               "by_category": [], "counts": {k: s["outcomes"].count(k) for k in codes}}
        for cat in cats:
            idx = [t for t in range(T) if tasks[t]["category"] == cat]
            row["by_category"].append({"category": cat, "name": c["categories"][cat], **score(sum(solved[i][t] for t in idx), len(idx), False)})
        sysv.append(row)
    categories = []
    for cat in cats:
        idx = [t for t in range(T) if tasks[t]["category"] == cat]
        lv = sorted({tasks[t]["level"] for t in idx})
        categories.append({"id": cat, "name": c["categories"][cat], "tasks": len(idx), "levels": len(lv), "task_ids": [tasks[t]["id"] for t in idx]})
    matrix = {"systems": [{"id": s["id"], "name": s["name"], "run": s["run"]} for s in systems],
              "legend": [{"code": k, "state": STATES[k], "text": v} for k, v in codes.items()],
              "categories": [{"id": cat["id"], "name": cat["name"], "levels": cat["levels"], "rows": [
                  {**refs[t], "solved_by": sum(solved[i][t] for i in range(N)),
                   "cells": [{"code": systems[i]["outcomes"][t], "state": STATES[systems[i]["outcomes"][t]]} for i in range(N)]}
                  for t in range(T) if tasks[t]["category"] == cat["id"]]} for cat in categories]}
    pw = pairwise([(s["id"], s["name"]) for s in systems], solved, refs)
    dif = difficulty(solved, refs, [s["run"] for s in systems])
    lv = []
    for cat in categories:
        keys = [k for k in gkeys if k[0] == cat["id"]]
        if len(keys) >= 5:
            lv.append({"category": cat["id"], "name": cat["name"], "levels": level_view(
                [(f'{cat["name"]} {k[1]}', gsize[gkeys.index(k)]) for k in keys], [[g[gkeys.index(k)] for k in keys] for g in gvec])})
    da, db = (next(i for i, s in enumerate(systems) if s["id"] == x) for x in pw["default"])
    perfect = sum(1 for x in tot if x == T)
    facts = {"n_tasks": T, "n_systems": N, "attempts": N * T, "n_perfect": perfect, "n_groups": len(gkeys), "pairs_total": pw["count"],
             "pairs_differ": pw["differ_count"], "top_indistinct": pw["top_indistinct"], "informative": dif["informative"],
             "leaders": names_text([s["name"] for s, k in zip(systems, tot) if k == tot[0]]), "n_rest": sum(k < tot[0] for k in tot),
             "next_k": next((k for k in tot if k < tot[0]), tot[0]),
             "top_missed": sum(1 for t in range(T) if not all(solved[i][t] for i in range(pw["top_indistinct"]))), "pair_a": systems[da]["name"], "pair_b": systems[db]["name"],
             "pair_a_k": tot[da], "pair_b_k": tot[db],
             "best_k": tot[0], "worst_k": tot[-1], "added": added_text([s["added"] for s in systems]), "at_limit": {s["id"]: s["outcomes"].count("M") for s in systems}}
    dpair = next(p for p in pw["pairs"] if (p["a"], p["b"]) == tuple(pw["default"]))
    if {"engineering", "planning"} <= set(cats):          # what the systems that solved all of planning did in engineering
        plan, eng = cats.index("planning"), cats.index("engineering")
        full = [r["by_category"][eng]["k"] for r in sysv if r["by_category"][plan]["k"] == r["by_category"][plan]["n"]]
        facts.update(n_planners=len(full), planners_lo=min(full, default=0), planners_hi=max(full, default=0))
    facts.update(pair_only=f'{dpair["n_a"]} task{"" if dpair["n_a"] == 1 else "s"}', pair_only_a=dpair["n_a"], pair_only_b=dpair["n_b"], pair_p_adj=dpair["p_adj_text"],
                 cat_n={c["id"]: c["tasks"] for c in categories}, cat_k={c["id"]: {r["id"]: r["by_category"][j]["k"] for r in sysv} for j, c in enumerate(categories)},
                 cat_lo={c["id"]: min(r["by_category"][j]["k"] for r in sysv) for j, c in enumerate(categories)},
                 cat_hi={c["id"]: max(r["by_category"][j]["k"] for r in sysv) for j, c in enumerate(categories)})
    w = max(categories, key=lambda c: (facts["cat_hi"][c["id"]] - facts["cat_lo"][c["id"]]) / c["tasks"])          # the category in which the shares solved lie furthest apart
    facts.update(widest=w["name"], widest_lo=facts["cat_lo"][w["id"]], widest_hi=facts["cat_hi"][w["id"]], widest_n=w["tasks"])
    side = claude_runs(st, d, T)
    if side:
        facts.update(claude={r["id"]: {"plain": r["plain_k"], "python": r["python_k"], "plain_inside": r["plain_inside"], "python_inside": r["python_inside"]} for r in side["rows"]}, n_claude=len(side["rows"]))
    return {"claude": side, "systems": sysv, "categories": categories, "ceiling": {"tasks": T, "systems": perfect}, "matrix": matrix, "pairwise": pw,
            "difficulty": dif, "levels": lv, "codes": [{"code": k, "state": STATES[k], "text": v} for k, v in codes.items()],
            "groups": {"count": len(gkeys), "size": gsize[0] if len(set(gsize)) == 1 else None},
            "run_rows": run_rows(st, systems, c, levels), "facts": facts, "attempts": N * T,
            "max_line": C.MAX_LINE if levels and all(levels[s["id"]][1] for s in systems if s["run"] == "local") else None,
            "updated": max([s["added"] for s in systems] + ([side["added"]] if side else []))}


def claude_runs(st, d, n):
    """A side run of Workday 3: Claude models at their highest thinking level, told their token limit, without tools and with Python.
    The published rows were not told a limit, so none of this enters a score, a rank, an interval or a test."""
    x = d.get("claude_at_highest_level")
    if not x:
        return None
    need(st, is_date(x["added"]) and is_date(x["run"]), "claude_at_highest_level: added and run must be dates")
    unique(st, "claude_at_highest_level", x["systems"])
    rows = []
    for s in x["systems"]:
        need(st, s["thinking_level"] in C.CLAUDE_LEVELS, f'{s["name"]}: unknown thinking level {s["thinking_level"]!r}')
        need(st, type(s["token_limit"]) is int and s["token_limit"] > 0, f'{s["name"]}: token_limit must be a number of tokens')
        for k in ("no_tools", "python"):
            check_string(st, f'{s["name"]}, {k}', s[k], n, "".join(x["codes"]))
            need(st, type(s["answer_inside"][k]) is int and s[k].count("1") <= s["answer_inside"][k] <= s[k].count("1") + s[k].count("0"), f'{s["name"]}: answer_inside does not fit {k}')
        rows.append({"plain_inside": s["answer_inside"]["no_tools"], "python_inside": s["answer_inside"]["python"], "id": s["id"], "name": s["name"], "level": C.CLAUDE_LEVELS[s["thinking_level"]], "n": n, "limit_text": f'{s["token_limit"]:,}',
                     "plain_k": s["no_tools"].count("1"), "plain_cut": s["no_tools"].count("M"), "python_k": s["python"].count("1"), "python_cut": s["python"].count("M")})
    for a, b in zip(rows, rows[1:]):
        need(st, a["plain_k"] >= b["plain_k"], f'claude_at_highest_level: list {b["name"]} above {a["name"]}')
    return {"added": x["added"], "rows": rows}


def claude_max(st, d, n):
    """A side run of Workday 100: Claude models at Max, told their limits. All tasks with Python. Without tools some models tried only a part,
    so those counts are no scores. None of this enters a score, a rank, an interval or a test."""
    x = d.get("claude_max")
    if not x:
        return None
    need(st, is_date(x["added"]) and is_date(x["run"]), "claude_max: added and run must be dates")
    unique(st, "claude_max", x["systems"])
    rows = []
    for s in x["systems"]:
        need(st, s["thinking_level"] == "max", f'{s["name"]}: claude_max holds runs at max only')
        need(st, type(s["token_limit"]) is int and s["token_limit"] > 0, f'{s["name"]}: token_limit must be a number of tokens')
        need(st, type(s["python_median_output_tokens"]) is int and s["python_median_output_tokens"] > 0, f'{s["name"]}: python_median_output_tokens must be a number of tokens')
        check_string(st, s["name"] + ", python", s["python"], n, "10M")
        check_string(st, s["name"] + ", no_tools", s["no_tools"], n, "".join(x["codes"]))
        p, o = s["python"], s["no_tools"]
        need(st, len(o.replace("-", "")) > 0, f'{s["name"]}: no task tried without tools')
        rows.append({"id": s["id"], "name": s["name"], "n": n, "limit_text": f'{s["token_limit"]:,}', "python_k": p.count("1"), "python_wrong": p.count("0"), "python_cut": p.count("M"),
                     "median_text": f'{s["python_median_output_tokens"]:,}', "plain_tried": n - o.count("-"), "plain_k": o.count("1"), "plain_wrong": o.count("0"), "plain_cut": o.count("M")})
    for a, b in zip(rows, rows[1:]):
        need(st, a["python_k"] >= b["python_k"], f'claude_max: list {b["name"]} above {a["name"]}')
    return {"added": x["added"], "rows": rows}


def workday_100(d, c):
    """Workday 3's numbers, and how the attempts ended against the output limit of each system."""
    st = d["study"]
    out = workday(d, c)
    rows = []
    for s in d["systems"]:
        o, cap, med, past = s["outcomes"], s["output_limit"], s["median_output_tokens"], s["solved_past_128k"]
        need(st, cap is None or type(cap) is int and cap > 0, f'{s["name"]}: output_limit must be a number of tokens or null')
        need(st, type(med) is int and 0 < med <= (cap or med), f'{s["name"]}: median_output_tokens does not fit the output limit')
        need(st, type(past) is int and 0 <= past <= o.count("1") and (not past or not cap or cap > PAST), f'{s["name"]}: solved_past_128k does not fit its outcomes and limit')
        rows.append({"id": s["id"], "name": s["name"], "k": o.count("1"), "wrong": o.count("0"), "limit": o.count("M"), "cap_text": f"{cap:,}" if cap else "not known",
                     "median_text": f"{med:,}", "past": past})
    f, (a, b) = out["facts"], out["systems"][:2]
    pair = next(p for p in out["pairwise"]["pairs"] if (p["a"], p["b"]) == (a["id"], b["id"]))
    f.update(first=a["name"], second=b["name"], first_k=a["k"], second_k=b["k"], p12_n=pair["n_a"] + pair["n_b"], p12_a=pair["n_a"], p12_b=pair["n_b"], p12_p=pair["p_adj_text"], p12_differ=pair["differ"],
             **{key: {r["id"]: r[src] for r in rows} for key, src in (("k", "k"), ("wrong", "wrong"), ("limit", "limit"), ("past", "past"), ("median", "median_text"))},
             missed={r["id"]: r["wrong"] + r["limit"] for r in rows}, n_kinds=len(out["categories"]), kind_size=out["groups"]["size"], nobody=out["difficulty"]["solved_by_none"])
    # A side run: the same tasks with Python allowed, for some of the systems. It never enters a score, an interval or a test above.
    side, n, plain = [], len(d["tasks"]), {s["id"]: s for s in d["systems"]}
    for w in d["with_code"]:
        need(st, w["id"] in plain, f'with_code: {w["id"]} is not a system of this study')
        check_string(st, plain[w["id"]]["name"] + " with code", w["outcomes"], n, "10L")
        need(st, type(w["median_output_tokens"]) is int and w["median_output_tokens"] > 0, "with_code: median_output_tokens must be a number of tokens")
        o = w["outcomes"]
        side.append({"id": w["id"], "name": plain[w["id"]]["name"], "plain": plain[w["id"]]["outcomes"].count("1"), "k": o.count("1"), "wrong": o.count("0"), "limit": o.count("L"),
                     "n": n, "median_text": f'{w["median_output_tokens"]:,}', "plain_median_text": f["median"][w["id"]]})
    unique(st, "with_code", side)
    f.update(code_k={r["id"]: r["k"] for r in side}, code_plain={r["id"]: r["plain"] for r in side}, code_limit={r["id"]: r["limit"] for r in side}, n_code=len(side), n_not_code=len(rows) - len(side))
    cl = claude_max(st, d, n)
    if cl:
        f.update(cmax={r["id"]: r for r in cl["rows"]}, cmax_lo=min(r["python_k"] for r in cl["rows"]), cmax_hi=max(r["python_k"] for r in cl["rows"]), n_cmax=len(cl["rows"]))
        out["updated"] = max(out["updated"], cl["added"])
    return {**out, "endings": rows, "with_code": side, "claude_max": cl}


# ---------------------------------------------------------------- Scheduling
def scheduling(d, c):
    st = "scheduling"
    ends = d.get("ends")
    need(st, isinstance(ends, dict) and "ran" in ends, 'ends must describe how a program ended, including "ran"')
    tasks, systems = d["tasks"], d["systems"]
    unique(st, "task", tasks)
    for t in tasks:
        need(st, all(k in t for k in ("group", "kind", "level", "stage")), f'{t.get("id")}: needs group, kind, level and stage')
    gkeys = list(dict.fromkeys(t["group"] for t in tasks))
    for g in gkeys:
        need(st, len({(t["kind"], t["level"], t["stage"]) for t in tasks if t["group"] == g}) == 1, f"group {g}: kind, level and stage must agree")
    check_systems(st, systems)
    T, N, K = len(tasks), len(systems), PROGRAM_CHECKS
    for s in systems:
        need(st, len(s["checks"]) == T and len(s["ends"]) == T, f'{s["name"]}: expected {T} programs')
        for i, (x, e) in enumerate(zip(s["checks"], s["ends"])):
            need(st, type(x) is int and 0 <= x <= K, f'{s["name"]}, {tasks[i]["id"]}: checks must be a whole number from 0 to {K}, not {x!r}')
            need(st, e in ends, f'{s["name"]}, {tasks[i]["id"]}: unknown ending {e!r}')
            need(st, x < K or e == "ran", f'{s["name"]}, {tasks[i]["id"]}: all {K} checks passed but the program is recorded as {e!r}')
    solved = [[x == K and e == "ran" for x, e in zip(s["checks"], s["ends"])] for s in systems]
    tot = [sum(r) for r in solved]
    for a, b, x, y in zip(systems, systems[1:], tot, tot[1:]):
        need(st, x >= y, f'list {b["name"]} ({y}) above {a["name"]} ({x})')
    refs = [{"id": t["id"], "label": f'{t["id"]}, group {t["group"]}, level {t["level"]}', "group": t["group"], "level": t["level"], "kind": t["kind"], "stage": t["stage"]} for t in tasks]
    gsize = [sum(1 for t in tasks if t["group"] == g) for g in gkeys]
    gvec = [[sum(solved[i][t] for t in range(T) if tasks[t]["group"] == g) for g in gkeys] for i in range(N)]
    boots = resample(st, gsize, gvec)
    rk = ranks(tot)
    chk = [sum(s["checks"]) for s in systems]
    fails = []
    kinds = [("partly", "ran, some checks right"), ("none", "ran, no check right"), ("error", ends.get("error", "error")),
             ("timeout", ends.get("timeout", "timeout")), ("context", ends.get("context", "out of context"))]
    sysv = []
    for i, s in enumerate(systems):
        cnt = dict.fromkeys((k for k, _ in kinds), 0)
        for t in range(T):
            if solved[i][t]:
                continue
            e, x = s["ends"][t], s["checks"][t]
            cnt[("partly" if x else "none") if e == "ran" else e] += 1
        fails.append({"system": s["id"], "name": s["name"], "failed": T - tot[i], "kinds": [{"id": k, "label": lab, "count": cnt[k]} for k, lab in kinds]})
        sysv.append({"id": s["id"], "name": s["name"], "run": s["run"], "run_label": RUNS[s["run"]], "added": s["added"], "rank": rk[i],
                     "tied": rk.count(rk[i]) > 1, "at_ceiling": tot[i] == T, **score(tot[i], T), "bootstrap": interval(boots[i]),
                     "bootstrap_text": "none" if boots[i] is None else interval(boots[i])["text"],
                     "checks": score(chk[i], T * K), "failed": T - tot[i],
                     "by_group": [{"group": g, **score(gvec[i][j], gsize[j], False)} for j, g in enumerate(gkeys)],
                     "by_stage": {st_: score(sum(solved[i][t] for t in range(T) if tasks[t]["stage"] == st_),
                                             sum(1 for t in tasks if t["stage"] == st_), False) for st_ in dict.fromkeys(t["stage"] for t in tasks)}})
    groups = [{"id": g, "kind": next(t["kind"] for t in tasks if t["group"] == g), "level": next(t["level"] for t in tasks if t["group"] == g),
               "stage": next(t["stage"] for t in tasks if t["group"] == g), "tasks": gsize[j], "task_ids": [t["id"] for t in tasks if t["group"] == g],
               "solved": [gvec[i][j] for i in range(N)]} for j, g in enumerate(gkeys)]
    matrix = {"systems": [{"id": s["id"], "name": s["name"], "run": s["run"]} for s in systems], "checks": K,
              "legend": [{"code": k, "text": v} for k, v in ends.items()],
              "groups": [{**{k: g[k] for k in ("id", "kind", "level", "stage")}, "rows": [
                  {**refs[t], "solved_by": sum(solved[i][t] for i in range(N)),
                   "cells": [{"checks": systems[i]["checks"][t], "end": systems[i]["ends"][t], "solved": solved[i][t],
                              "share": systems[i]["checks"][t] / K} for i in range(N)]}
                  for t in range(T) if tasks[t]["group"] == g["id"]]} for g in groups]}
    pw = pairwise([(s["id"], s["name"]) for s in systems], solved, refs)
    dif = difficulty(solved, refs, [s["run"] for s in systems])
    lv = [{"category": "scheduling", "name": "Scheduling", "levels": level_view([(g["id"], g["tasks"]) for g in groups], gvec)}]
    facts = {"n_tasks": T, "n_systems": N, "attempts": N * T, "n_groups": len(gkeys), "group_size": gsize[0], "program_checks": K,
             "checks_total": T * K, "top_name": systems[0]["name"], "top_k": tot[0], "top_checks": chk[0], "last_name": systems[-1]["name"],
             "last_k": tot[-1], "last_checks": chk[-1], "pairs_total": pw["count"], "pairs_differ": pw["differ_count"],
             "informative": dif["informative"], "confirm": sum(1 for t in tasks if t["stage"] == "confirm"),
             "escalation": sum(1 for t in tasks if t["stage"] == "escalation")}
    pair = lambda i, j: next(p for p in pw["pairs"] if (p["a"], p["b"]) == (systems[i]["id"], systems[j]["id"]))
    p12, p34 = pair(0, 1), pair(2, 3)
    hard = max(x["level"] for x in tasks)
    top = [dict(zip(("name", "k", "checks"), (systems[i]["name"], tot[i], chk[i]))) for i in range(N)]
    facts.update(second_name=top[1]["name"], second_k=top[1]["k"], third_name=top[2]["name"], third_k=top[2]["k"],
                 p12_n=p12["n_a"] + p12["n_b"], p12_a=p12["n_a"], p12_b=p12["n_b"], p12_p=p12["p_adj_text"],
                 p34_a=p34["n_a"], p34_b=p34["n_b"], p34_p=p34["p_text"], p34_adj=p34["p_adj_text"], p34_differ=p34["differ"],
                 hard_level=hard, hard_n=sum(x["level"] == hard for x in tasks),
                 hard_top=[sum(solved[i][k] for k in range(T) if tasks[k]["level"] == hard) for i in range(N)],
                 last_failed=T - tot[-1], last_partly=next(k["count"] for k in fails[-1]["kinds"] if k["id"] == "partly"),
                 last_near=sum(NEAR <= x < K for x in systems[-1]["checks"]), near_at=NEAR)
    return {"systems": sysv, "groups": groups, "ceiling": {"tasks": T, "systems": sum(1 for x in tot if x == T)}, "matrix": matrix,
            "pairwise": pw, "difficulty": dif, "levels": lv, "failures": fails,
            "run_rows": run_rows(st, systems, c), "facts": facts, "attempts": N * T, "updated": max(s["added"] for s in systems)}


# ---------------------------------------------------------------- Checkpoint update
def checkpoint(d, c):
    st = "checkpoint-update"
    codes = check_codes(st, d)
    tasks, systems = d["tasks"], d["systems"]
    unique(st, "task", tasks)
    need(st, len(systems) == 2, "exactly two checkpoints are compared")
    check_systems(st, systems, False)
    T = len(tasks)
    need(st, {t["group"] for t in tasks} == {"retained", "fresh"}, 'groups must be "retained" and "fresh"')
    for s in systems:
        check_string(st, s["name"], s["outcomes"], T, codes)
    sol = [[o == "1" for o in s["outcomes"]] for s in systems]
    ctx = [[o == "L" for o in s["outcomes"]] for s in systems]
    grp = {g: [t for t in range(T) if tasks[t]["group"] == g] for g in ("retained", "fresh")}
    fin = [t for t in range(T) if not ctx[0][t] and not ctx[1][t]]
    out = {}
    for name, idx in (("all", list(range(T))), ("retained", grp["retained"]), ("fresh", grp["fresh"]), ("finished", fin)):
        out[name] = {"n": len(idx), "scores": [score(sum(sol[i][t] for t in idx), len(idx)) for i in range(2)],
                     "context": [sum(ctx[i][t] for t in idx) for i in range(2)],
                     "change": paired([sol[0][t] for t in idx], [sol[1][t] for t in idx])}
    fc = d["fresh_by_category"]
    need(st, sum(r[1] for r in fc) == len(grp["fresh"]) and [sum(r[2 + i] for r in fc) for i in range(2)] == [out["fresh"]["scores"][i]["k"] for i in range(2)],
         "fresh_by_category does not add up to the fresh tasks and their scores")
    cats = [{"name": r[0], "n": r[1], "scores": [score(r[2], r[1], False), score(r[3], r[1], False)], "net": r[3] - r[2],
             "net_text": signed(r[3] - r[2])} for r in fc]
    pl = d["placement"]
    for s in systems:
        check_string(st, s["name"] + " placement", pl["outcomes"][s["id"]], len(pl["tasks"]), codes)
    placed = [pl["outcomes"][s["id"]].count("1") for s in systems]
    names = [s["name"] for s in systems]
    facts = {"a": names[0], "b": names[1], "n_tasks": T, "k_a": out["all"]["scores"][0]["k"], "k_b": out["all"]["scores"][1]["k"],
             "gained": out["all"]["change"]["gained"], "lost": out["all"]["change"]["lost"], "p": out["all"]["change"]["p_text"],
             "retained_n": out["retained"]["n"], "retained_a": out["retained"]["scores"][0]["k"], "retained_b": out["retained"]["scores"][1]["k"],
             "fresh_n": out["fresh"]["n"], "fresh_a": out["fresh"]["scores"][0]["k"], "fresh_b": out["fresh"]["scores"][1]["k"],
             "context_a": out["all"]["context"][0], "context_b": out["all"]["context"][1], "finished_n": out["finished"]["n"],
             "finished_a": out["finished"]["scores"][0]["k"], "finished_b": out["finished"]["scores"][1]["k"],
             "fresh_p": out["fresh"]["change"]["p_text"], "retained_p": out["retained"]["change"]["p_text"],
             "n_systems": 2, "attempts": 2 * T, "mail_net": next((x["net"] for x in cats if x["name"] == "Mail"), 0),
             "levels": out["fresh"]["n"] // 2,
             "retained_gained": out["retained"]["change"]["gained"], "retained_lost": out["retained"]["change"]["lost"],
             "fresh_gained": out["fresh"]["change"]["gained"], "fresh_lost": out["fresh"]["change"]["lost"],
             "cat_n": {x["name"].lower(): x["n"] for x in cats}, "cat_k": {x["name"].lower(): [x["scores"][0]["k"], x["scores"][1]["k"]] for x in cats},
             "placement_n": len(pl["tasks"]), "placement_a": placed[0], "placement_b": placed[1]}
    return {"systems": [{"id": s["id"], "name": s["name"]} for s in systems], "sets": out, "categories": cats,
            "codes": [{"code": k, "state": STATES[k], "text": v} for k, v in codes.items()],
            "run_rows": run_rows(st, systems, c), "facts": facts, "attempts": 2 * T, "updated": None}


# ---------------------------------------------------------------- Clients
def clients(d, c):
    st = "clients"
    codes = check_codes(st, d)
    tasks, cps, cls = d["tasks"], d["checkpoints"], d["clients"]
    unique(st, "task", tasks)
    unique(st, "checkpoint", cps)
    unique(st, "client", cls)
    T = len(tasks)
    base_id = c["baseline"]
    need(st, any(x["id"] == base_id for x in cls), f"the baseline client {base_id!r} is missing")
    for cl in cls:
        for cp in cps:
            need(st, cp["id"] in cl["outcomes"], f'{cl["name"]}: no outcomes for {cp["name"]}')
            check_string(st, f'{cl["name"]}, {cp["name"]}', cl["outcomes"][cp["id"]], T, codes)
    sol = {(cl["id"], cp["id"]): [o == "1" for o in cl["outcomes"][cp["id"]]] for cl in cls for cp in cps}
    base = {cp["id"]: sol[(base_id, cp["id"])] for cp in cps}
    eng = [t for t in range(T) if tasks[t]["category"] == c["tools_category"]]
    rows = []
    for cl in cls:
        cells = []
        for cp in cps:
            o = cl["outcomes"][cp["id"]]
            cells.append({"checkpoint": cp["id"], "name": cp["name"], **score(sum(sol[(cl["id"], cp["id"])]), T),
                          "outcomes": o, "counts": {k: o.count(k) for k in codes},
                          "vs_baseline": None if cl["id"] == base_id else paired(base[cp["id"]], sol[(cl["id"], cp["id"])]),
                          "tools": score(sum(sol[(cl["id"], cp["id"])][t] for t in eng), len(eng), False)})
        rows.append({"id": cl["id"], "name": cl["name"], "baseline": cl["id"] == base_id, "cells": cells,
                     "unusable": sum(x["counts"].get("T", 0) for x in cells),
                     "checkpoint_change": paired(sol[(cl["id"], cps[0]["id"])], sol[(cl["id"], cps[1]["id"])])})
    notools = [t for t in range(T) if t not in eng]
    facts = {"a": cps[0]["name"], "b": cps[1]["name"], "n_other": len(cls) - 1, "cat_n": {k: sum(1 for t in tasks if t["category"] == k) for k in dict.fromkeys(t["category"] for t in tasks)},
             "n_tasks": T, "n_clients": len(cls), "n_checkpoints": len(cps), "n_tools": len(eng), "n_notools": len(notools), "attempts": T * len(cls) * len(cps),
             "n_systems": len(cps)}
    for r in rows:
        facts["unusable_" + r["id"]] = r["unusable"]
        facts["k_" + r["id"]] = [x["k"] for x in r["cells"]]
    facts["unusable_all"] = sum(r["unusable"] for r in rows)
    facts["unusable_notools_n"] = len(notools) * len(cps)
    return {"checkpoints": [{"id": x["id"], "name": x["name"]} for x in cps], "baseline": base_id, "clients": rows,
            "tasks": {"n": T, "tools": len(eng), "no_tools": len(notools), "by_category": {k: sum(1 for t in tasks if t["category"] == k) for k in dict.fromkeys(t["category"] for t in tasks)}},
            "codes": [{"code": k, "state": STATES[k], "text": v} for k, v in codes.items()], "run_rows": run_rows(st, cls, c),
            "facts": facts, "attempts": T * len(cls) * len(cps), "updated": None}


# ---------------------------------------------------------------- Wording
def wording(d, c):
    st = "wording"
    systems, conds, ck = d["systems"], d["conditions"], d["checks"]
    check_systems(st, systems, False)
    unique(st, "condition", conds)
    need(st, conds and conds[0]["id"] == c["baseline"], f'the first condition must be {c["baseline"]!r}')
    allowed = "01"
    base_tasks = conds[0]["tasks"]
    for cd in conds:
        n = len(cd["tasks"])
        need(st, set(cd["tasks"]) <= set(base_tasks), f'{cd["name"]}: has tasks that are not in the original submission')
        for s in systems:
            r = cd["results"][s["id"]]
            who = f'{cd["name"]}, {s["name"]}'
            check_string(st, who + " solved", r["solved"], n, allowed)
            check_string(st, who + " ran", r["ran"], n, allowed)
            need(st, len(r["inputs"]) == n and len(r["replays"]) == n, f"{who}: inputs and replays need one number per task")
            for i in range(n):
                need(st, 0 <= r["inputs"][i] <= ck["inputs"] and 0 <= r["replays"][i] <= ck["replays"], f'{who}, {cd["tasks"][i]}: checks out of range')
                full = r["inputs"][i] == ck["inputs"] and r["replays"][i] == ck["replays"] and r["ran"][i] == "1"
                need(st, (r["solved"][i] == "1") == full, f'{who}, {cd["tasks"][i]}: solved must mean every input and replay passed')
    fu = d["follow_up"]
    need(st, set(fu["tasks"]) <= set(base_tasks), "follow_up has tasks that are not in the original submission")
    for name, k, n in fu["results"]:
        need(st, n == len(fu["tasks"]) and 0 <= k <= n, f"follow_up {name}: {k} of {n} does not fit {len(fu['tasks'])} tasks")
    N0 = len(base_tasks)
    sol = {(cd["id"], s["id"]): {t: r == "1" for t, r in zip(cd["tasks"], cd["results"][s["id"]]["solved"])} for cd in conds for s in systems}
    cells = []
    for cd in conds:
        row = {"condition": cd["id"], "name": cd["name"], "n": len(cd["tasks"]), "tasks": cd["tasks"], "systems": []}
        for s in systems:
            r, mine = cd["results"][s["id"]], sol[(cd["id"], s["id"])]
            b = sol[(conds[0]["id"], s["id"])]
            same = [t for t in cd["tasks"]]
            row["systems"].append({"system": s["id"], **score(sum(mine.values()), len(mine)), "ran": r["ran"].count("1"),
                                   "change": None if cd is conds[0] else paired([b[t] for t in same], [mine[t] for t in same]),
                                   "solved": r["solved"], "inputs_passed": sum(r["inputs"]), "replays_passed": sum(r["replays"])})
        cells.append(row)
    follow = {"system": fu["system"], "name": fu["name"], "date": fu["date"], "tasks": fu["tasks"],
              "results": [{"name": n, "k": k, "n": m, "text": f"{k} of {m}"} for n, k, m in fu["results"]]}
    tasks = [{"id": t, "cells": [{"condition": cd["id"], "systems": [sol[(cd["id"], s["id"])].get(t) for s in systems]} for cd in conds]} for t in base_tasks]
    base_k = [cells[0]["systems"][i]["k"] for i in range(len(systems))]
    facts = {"n_tasks": N0, "n_systems": len(systems), "n_conditions": len(conds), "attempts": sum(len(cd["tasks"]) for cd in conds) * len(systems),
             "a": systems[0]["name"], "b": systems[1]["name"], "follow_name": follow["name"], "follow_n": len(fu["tasks"]),
             "base_a": base_k[0], "base_b": base_k[1], "inputs": ck["inputs"], "replays": ck["replays"]}
    for row in cells:
        for j, s in enumerate(row["systems"]):
            x, ch = f'{row["condition"]}_{"ab"[j]}', s["change"]
            facts[x] = s["k"]
            if ch:
                facts.update({x + "_gain": ch["gained"], x + "_lost": ch["lost"], x + "_lost_txt": str(ch["lost"] or "none"), x + "_flips": ch["gained"] + ch["lost"], x + "_p": ch["p_text"]})
    for r in follow["results"]:
        facts["follow_" + str(follow["results"].index(r))] = r["k"]
    return {"systems": [{"id": s["id"], "name": s["name"]} for s in systems], "conditions": cells, "tasks": tasks, "follow_up": follow,
            "checks": ck, "run_rows": run_rows(st, systems, c), "facts": facts, "attempts": facts["attempts"], "updated": follow["date"]}


BUILD = {"workday-3": workday, "workday-100": workday_100, "scheduling": scheduling, "checkpoint-update": checkpoint, "clients": clients, "wording": wording}


# ---------------------------------------------------------------- CSV
def csv_text(study, d):
    header = list(C.CSV_COLUMNS[study])
    rows = []
    if study in ("workday-3", "workday-100"):
        for s in d["systems"]:
            for t, o in zip(d["tasks"], s["outcomes"]):
                rows.append([s["name"], s["run"], t["id"], t["category"], t["level"], o, d["codes"][o], int(o == "1")] + ([s["thinking_level"]] if "thinking_level" in header else []))
    elif study == "scheduling":
        for s in d["systems"]:
            for t, x, e in zip(d["tasks"], s["checks"], s["ends"]):
                rows.append([s["name"], s["run"], t["id"], t["group"], t["kind"], t["level"], t["stage"], x, PROGRAM_CHECKS, e, int(x == PROGRAM_CHECKS and e == "ran")])
    elif study == "checkpoint-update":
        for s in d["systems"]:
            for t, o in zip(d["tasks"], s["outcomes"]):
                rows.append([s["name"], t["id"], t["group"], t["draw"], o, d["codes"][o], int(o == "1")])
            for t, o in zip(d["placement"]["tasks"], d["placement"]["outcomes"][s["id"]]):
                rows.append([s["name"], t["id"], "placement", t["mode"], o, d["codes"][o], int(o == "1")])
    elif study == "clients":
        cat = {t["id"]: t["category"] for t in d["tasks"]}
        for cl in d["clients"]:
            for cp in d["checkpoints"]:
                for t, o in zip(d["tasks"], cl["outcomes"][cp["id"]]):
                    rows.append([cp["name"], cl["name"], t["id"], cat[t["id"]], o, d["codes"][o], int(o == "1")])
    elif study == "wording":
        for cd in d["conditions"]:
            for s in d["systems"]:
                r = cd["results"][s["id"]]
                for i, t in enumerate(cd["tasks"]):
                    rows.append([cd["name"], s["name"], t, int(r["solved"][i]), int(r["ran"][i]), r["inputs"][i], d["checks"]["inputs"], r["replays"][i], d["checks"]["replays"]])
    else:
        fail(study, "no CSV is defined for this study")
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


# ---------------------------------------------------------------- assembling
WORDS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()


class Facts(dict):
    """The facts of a study for format_map. `{n_perfect_w}` is the whole number written out ("four"), `{n_perfect_W}` the same
    with a capital, for any whole number from 0 to 20."""

    def __missing__(self, key):
        base, _, form = key.rpartition("_")
        n = self.get(base)
        if form in ("w", "W") and type(n) is int and 0 <= n <= 20:
            return WORDS[n].capitalize() if form == "W" else WORDS[n]
        raise KeyError(key)


def fill(text, facts, where):
    try:
        return text.format_map(Facts(facts))
    except (KeyError, IndexError, ValueError) as e:
        raise ValueError(f"{where}: the text {text[:50]!r} uses {e}, which the data does not give") from None


def study_view(sid, d, built):
    c = C.STUDIES[sid]
    f = built["facts"]
    paper = C.PAPER if sid == "workday-3" else None
    m = c.get("measures")        # what the test does and does not show, set above the summary
    view = {"id": sid, "caution": c.get("caution"), "path": "/evaluations/" + sid, "name": c["name"], "kind": c["kind"], "question": c["question"],
            "finding": fill(c["finding"], f, sid + " finding"), "description": fill(c["description"], f, sid + " description"), "title": c["title"], "unit": d["unit"],
            "facts_row": [{"label": lab, "value": fill(val, {**f, "date": c["date"], "version": c["version"], "updated": built["updated"] or c["date"]}, sid + " facts")}
                          for lab, val in c["facts_row"]],
            "date": c["date"], "version": c["version"], "updated": built["updated"] or c["date"],
            "measures": m and {"lead": fill(m["lead"], f, sid + " measures"), "rows": [{"term": x["term"], "text": fill(x["text"], f, sid + " measures")} for x in m["rows"]]},
            "summary": [{"text": fill(x["text"], f, sid + " finding"), "figure": x["figure"]} for x in c["findings"]],
            "figures": [{"id": x["id"], "kind": x["kind"], "number": x["number"], "label": f'{"Figure" if x["kind"] == "figure" else "Table"} {x["number"]}',
                         "title": fill(x["title"], f, sid + " figure"), "caption": fill(x["caption"], f, sid + " figure")} for x in c["figures"]],
            "task_design": {"intro": fill(c["tasks"]["intro"], f, sid + " tasks"), "items": c["tasks"]["items"]},
            "setup": [fill(x, f, sid + " conditions") for x in c["conditions"]], "grading": [fill(x, f, sid + " grading") for x in c["grading"]],
            "limits": [fill(x, f, sid + " limits") for x in c["limits"]], "methods": [{**x, "text": fill(x["text"], f, sid + " methods")} for x in c["methods"]],
            "statistics": [C.STATISTICS[k] for k in c["statistics"]], "toc": c["toc"], "compare": sid in PAIRED,
            "related": c.get("related"), "downloads": {"json": f"/evaluations/{sid}.json", "csv": f"/evaluations/{sid}.csv", "paper": paper["pdf"] if paper else None,
                          "paper_data": paper["data"] if paper else None, "post": C.MUSE_POST if sid == "wording" else None},
            "paper": paper, "csv_columns": [{"name": k, "text": v} for k, v in C.CSV_COLUMNS[sid].items()],
            "cite": cite(c, sid, fill(c["title_short"], f, sid + " citation")), "versions": c["versions"], **{k: v for k, v in built.items() if k not in ("facts", "updated")}, "facts": f}
    return view


def cite(c, sid, title):
    year = c["date"][:4]
    url = f"{C.SITE}/evaluations/{sid}"
    text = f'PureTensor ({year}). {title}. Model evaluations, version {c["version"]}. {url}'
    key = "puretensor" + year + sid.replace("-", "")
    return {"text": text, "bibtex": "@misc{%s,\n  author = {{PureTensor}},\n  title = {%s},\n  year = {%s},\n  note = {Model evaluations, version %s},\n  url = {%s}\n}" % (key, title, year, c["version"], url)}


def index_view(studies):
    def card(sid):
        v = studies[sid]
        return {"id": sid, "path": v["path"], "name": v["name"], "question": v["question"], "finding": v["finding"], "caution": v["caution"], "max_line": v.get("max_line"),
                "design": [x for x in v["facts_row"]], "systems": v.get("systems"), "ceiling": v.get("ceiling"), "anchor": sid}
    ix = C.INDEX
    return {"title": ix["title"], "intro": ix["intro"], "difference": ix["difference"], "main": [card(s) for s in ix["main"]],
            "supporting": [card(s) for s in ix["supporting"]], "how_to_read": ix["how_to_read"], "versions": ix["versions"]}


def build(directory):
    """Load every study from `directory` (site/evaluations). Returns {"studies": {id: view}, "index": view, "raw": {id: bytes},
    "csv": {id: text}}. ValueError for anything that does not hold together."""
    out, raw, tables = {}, {}, {}
    for sid in ORDER:
        p = directory / (sid + ".json")
        try:
            raw[sid] = p.read_bytes()
            d = json.loads(raw[sid])
        except OSError as e:
            raise ValueError(f"{sid}: cannot read {p.name}: {e.strerror}") from None
        except ValueError as e:
            raise ValueError(f"{sid}: {p.name} is not valid JSON: {e}") from None
        need(sid, isinstance(d, dict) and d.get("study") == sid, f'the file says study {d.get("study") if isinstance(d, dict) else d!r}')
        try:
            out[sid] = study_view(sid, d, BUILD[sid](d, C.STUDIES[sid]))
            tables[sid] = csv_text(sid, d)
        except (KeyError, TypeError, IndexError, AttributeError, ZeroDivisionError) as e:
            raise ValueError(f"{sid}: the data is malformed ({type(e).__name__}: {e})") from None
    view = {"studies": out, "index": index_view(out), "raw": raw, "csv": tables}
    json.dumps({k: view[k] for k in ("studies", "index")}, ensure_ascii=False).encode("utf-8")   # a lone surrogate would cut a page off
    return view


class EvalStore:
    """The evaluations, built once and again when any data file changes. Shared by every instance in the process, so a
    fresh app in a test does not pay for the bootstrap again."""
    _cache, _lock = {}, threading.Lock()

    def __init__(self, directory):
        self.dir = directory

    def get(self):
        """(view, error): exactly one of them is None."""
        with self._lock:
            try:
                key = tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in (self.dir / (s + ".json") for s in ORDER))
            except OSError as e:
                return None, "evaluations unavailable: %s" % e.strerror
            hit = self._cache.get(self.dir)
            if not hit or hit[0] != key:
                try:
                    hit = (key, build(self.dir), None)
                except ValueError as e:
                    hit = (key, None, str(e))
                self._cache[self.dir] = hit
            return hit[1], hit[2]
