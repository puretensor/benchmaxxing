"""Read side: every view the pages need as plain dicts (no HTML, no SVG, no colours), and the board rows the JSON API
serves. All of it reads one in-memory Snapshot of the visible runs, rebuilt whenever the database file changes, so a
page costs a few dict walks and no SQL beyond the run being shown."""
import hashlib
import json
import shlex
from bisect import bisect_left, bisect_right
import threading
import time
from urllib.parse import urlencode

from . import content, fmt, scoring
from .db import LATENCY_VERSION
from . import suite as su

DEFAULT_SCENE = "c64"
DEFAULT_SORT = "agg_tps"
ITL_KEYS = ("itl_p95_ms", "itl_p99_ms")
LATENCY_FIELDS = (*ITL_KEYS, "itl_intervals")
SORT_FIELDS = {"agg_tps": "agg_tps", "per_agent_tps": "per_agent_tps", "ttft": "ttft_median_s", "efficiency": "tok_per_joule",
               **{k: k for k in ITL_KEYS}}
SORT_LABELS = {"agg_tps": "Total", "per_agent_tps": "Each agent", "ttft": "First token",
               "efficiency": "Per joule", **{k: fmt.METRIC_FORMATS[k][0] for k in ITL_KEYS}}
SORT_ORDER = list(SORT_FIELDS)
CURVE_KEYS = tuple(SORT_FIELDS.values())
CHART_METRICS = {"agg_tps": "Total", "per_agent_tps": "Each agent", "ttft_median_s": "First token",
                 "tok_per_joule": "Per joule", **{k: SORT_LABELS[k] for k in ITL_KEYS}}
BOARD_LIMIT = 500
CHART_SERIES = 12     # setups that get a name at the end of their line on the board chart: the leaders of the current board
NEIGHBOURS = 6
COMPARE_MAX = 4
COMPARE_ROWS = [  # metric key, better direction (None: no "best")
    ("agg_tps", "high"), ("per_agent_tps", "high"), ("ttft_median_s", "low"), ("ttft_p90_s", "low"),
    ("itl_p95_ms", "low"), ("itl_p99_ms", "low"),
    ("ttft_max_s", "low"), ("peak_prefill_tps", "high"), ("tok_per_joule", "high"), ("avg_power_w", None),
    ("wall_s", None), ("generated", None),
]
# the board's column names for the compare table (the unit is printed once, after the name, where there is one)
COMPARE_LABELS = {"agg_tps": "Total", "per_agent_tps": "Each agent", "ttft_median_s": "First token",
                  "ttft_p90_s": "First token, 90% within", "ttft_max_s": "First token, slowest", "peak_prefill_tps": "Input read",
                  "tok_per_joule": "Per joule"}
STATUSES = ("verified", "flagged")
METRIC_KEYS = ("agents", "generated", "prompt_tokens", "wall_s", "agg_tps", "per_agent_tps", "ttft_median_s", "ttft_p90_s",
               "ttft_max_s", "peak_prefill_tps", "prefill_source", "token_timing", "avg_power_w", "tok_per_joule", *LATENCY_FIELDS)


# Latency is derived separately from immutable bundles. Never rewrite the stored suite metrics.
SCENE_READ = ("SELECT s.run_id, s.scene, s.metrics, s.status, l.itl_p95_ms, l.itl_p99_ms, l.itl_intervals "
              "FROM scenes s LEFT JOIN scene_latency l ON l.run_id=s.run_id AND l.scene=s.scene AND l.version=? ")


def scene_metrics(row):
    metrics = json.loads(row["metrics"])
    if row["itl_intervals"] is not None:
        metrics.update({k: row[k] for k in LATENCY_FIELDS})
    return metrics


def run_scenes(conn, rid, titles=False):
    result = {}
    for row in conn.execute(SCENE_READ + "WHERE s.run_id=?", (LATENCY_VERSION, rid)):
        sid = row["scene"]
        if titles and sid not in su.SCENES:
            continue
        result[sid] = scene_metrics(row) | {"status": row["status"]}
        if titles:
            result[sid]["title"] = su.SCENES[sid]["title"]
    return result


def norm_metrics(m):
    """Every metric key present, None where the scene did not produce it (power and tok/J are missing under 5 s)."""
    return {**{k: None for k in METRIC_KEYS}, **m}


# ---------------------------------------------------------------- snapshot
class Data:
    """An immutable-by-convention picture of every visible run and its scenes."""

    def __init__(self, runs, scene_rows, submitters, tokens):
        self.runs = runs                  # visible runs, newest first
        self.by_id = {r["id"]: r for r in runs}
        self.scene_rows = scene_rows      # scene -> [(run, entry)] in scenes-table order
        self.submitters = submitters
        self.tokens = tokens

    def facet_values(self, field):
        return sorted({r[field] for r in self.runs if r[field] is not None})


class Snapshot:
    def __init__(self, db):
        self.db = db
        self._lock = threading.Lock()
        self._stamp, self._data = None, None

    def invalidate(self):
        with self._lock:
            self._stamp = None

    def get(self):
        stamp = self.db.stamp()
        with self._lock:
            if self._data is None or stamp != self._stamp or stamp == (None, None):
                self._data, self._stamp = self._load(), stamp
            return self._data

    def _load(self):
        with self.db.read() as c:
            rs = c.execute("SELECT r.id, r.user_id, r.created, r.status, r.hf_id, r.quant, r.engine, r.engine_version, "
                           "r.hardware, r.gpu_name, r.gpu_count, u.handle, u.verified_org FROM runs r "
                           "JOIN users u ON u.id=r.user_id WHERE r.hidden=0 ORDER BY r.created DESC").fetchall()
            ss = c.execute(SCENE_READ + "JOIN runs r ON r.id=s.run_id WHERE r.hidden=0 ORDER BY s.rowid",
                           (LATENCY_VERSION,)).fetchall()
            # failed checks per load, read only for runs that have a flagged load (the checks are a JSON column)
            cs = c.execute("SELECT id, checks FROM runs WHERE hidden=0 AND (status!='verified' OR id IN "
                           "(SELECT run_id FROM scenes WHERE status!='verified'))").fetchall()
        runs = []
        for r in rs:
            d = {k: r[k] for k in r.keys()}
            d["scenes"] = {}
            runs.append(d)
        by_id = {r["id"]: r for r in runs}
        scene_rows = {s: [] for s in su.SCENE_ORDER}
        failed = {}
        for row in cs:
            for chk in json.loads(row["checks"]):
                if not chk.get("ok"):
                    sid = chk.get("name", "").partition(": ")[0]
                    failed[(row["id"], sid)] = failed.get((row["id"], sid), 0) + 1
        tokens = 0
        for s in ss:
            run = by_id.get(s["run_id"])
            if run is None or s["scene"] not in scene_rows:
                continue
            entry = {"scene": s["scene"], "metrics": scene_metrics(s), "status": s["status"],
                     "failed_checks": failed.get((s["run_id"], s["scene"]), 0)}
            run["scenes"][s["scene"]] = entry
            scene_rows[s["scene"]].append((run, entry))
            tokens += entry["metrics"].get("generated", 0)
        return Data(runs, scene_rows, len({r["user_id"] for r in runs}), tokens)


# ---------------------------------------------------------------- shared small pieces
def setup_key(run):
    return (run["handle"], run["hf_id"], run["hardware"], run["engine"], run.get("engine_version") or "", run["quant"])


def setup_id(run):
    """A short stable name for a setup, for the page to match a run to its setup without sending the parts."""
    return hashlib.sha1("\x1f".join(str(x) for x in setup_key(run)).encode()).hexdigest()[:10]


def model_parts(hf_id):
    org, _, name = (hf_id or "").partition("/")
    return (org, name) if name else ("", org)


def run_label(run):
    """One line that names a setup: model, quant, engine, hardware."""
    _, name = model_parts(run["hf_id"])
    bits = [name, run["quant"], run["engine"], run.get("engine_version")]
    return " \u00b7 ".join(b for b in bits if b) + " on " + (fmt.hardware(run.get("gpu_count"), run.get("gpu_name"), run.get("hardware"))[0] or "unspecified")


def short_labels(runs):
    """A short name per run for chart labels: the model name, then as many of engine, version, quant, hardware and submitter as it
    takes to tell it apart from the other runs in `runs` (the engine first: it is what readers ask about). Returns {run id: label}."""
    def parts(r):
        return [model_parts(r["hf_id"])[1], r["engine"], r.get("engine_version"), r["quant"], fmt.hardware(r.get("gpu_count"), r.get("gpu_name"), r.get("hardware"))[0], r["handle"]]
    out = {}
    for r in runs:
        p = parts(r)
        for level in range(1, len(p) + 1):
            label = " \u00b7 ".join(x for x in p[:level] if x)
            if not any(o is not r and " \u00b7 ".join(x for x in parts(o)[:level] if x) == label and setup_key(o) != setup_key(r)
                       for o in runs):
                break
        out[r["id"]] = label
    # Several runs of one setup (the "All runs" view) share every part above: tell them apart by when they were made.
    base = dict(out)
    for n in range(3):
        seen = {}
        for r in runs:
            seen.setdefault(out[r["id"]], []).append(r)
        dup = [r for rs in seen.values() if len(rs) > 1 for r in rs]
        if not dup:
            break
        for r in dup:
            t = time.gmtime(r.get("created") or 0)
            out[r["id"]] = base[r["id"]] + " \u00b7 " + (time.strftime("%-d %b", t), time.strftime("%-d %b %H:%M", t), r["id"][:4])[n]
    return out


def run_head(run):
    org, name = model_parts(run["hf_id"])
    hw, hw_full = fmt.hardware(run.get("gpu_count"), run.get("gpu_name"), run.get("hardware"))
    return {"id": run["id"], "setup": setup_id(run), "url": "/run/" + run["id"], "handle": run["handle"], "verified_org": run.get("verified_org"),
            "created": run["created"], "created_iso": fmt.iso(run["created"]), "created_date": fmt.date(run["created"]),
            "status": run["status"], "hf_id": run["hf_id"], "model_org": org, "model_name": name, "quant": run["quant"],
            "engine": run["engine"], "engine_version": run["engine_version"], "hardware": run["hardware"],
            "hardware_text": hw, "hardware_full": hw_full,
            "gpu_name": run["gpu_name"], "gpu_count": run["gpu_count"], "label": run_label(run)}


def curve_of(run, scenes=None):
    """The run's curve over `scenes` (default: core scenes plus any high-concurrency scenes the run includes), in suite
    order. A scene the run lacks is present=False with empty metrics; never filled in."""
    order = scenes if scenes is not None else su.visible_scenes(run["scenes"])
    out = []
    for sid in order:
        e = run["scenes"].get(sid)
        m = e["metrics"] if e else {}
        out.append({"scene": sid, "short": su.SCENE_SHORT[sid], "agents": su.SCENES[sid]["streams"], "present": bool(e),
                    "status": e["status"] if e else None, **{k: m.get(k) for k in CURVE_KEYS}})
    return out


def competition_ranks(values, higher_is_better=True):
    """Rank = 1 + how many values are strictly better; equal values share a rank. None values get no rank."""
    real = sorted(v for v in values if v is not None)
    n = len(real)
    return [None if v is None else (n - bisect_right(real, v) + 1 if higher_is_better else bisect_left(real, v) + 1)
            for v in values]


SORT_CHART_METRIC = SORT_FIELDS


def board_url(path="/board", scene=DEFAULT_SCENE, sort=DEFAULT_SORT, model="", gpu="", engine="", verified=False,
              best=True, q="", m="agg_tps", **extra):
    """The URL of a board state, leaving out every parameter at its default."""
    p = []
    if scene != DEFAULT_SCENE:
        p.append(("scene", scene))
    if sort != DEFAULT_SORT:
        p.append(("sort", sort))
    for k, v in (("model", model), ("gpu", gpu), ("engine", engine)):
        if v:
            p.append((k, v))
    if verified:
        p.append(("verified", "1"))
    if not best:
        p.append(("all", "1"))
    if q:
        p.append(("q", q))
    if m != SORT_CHART_METRIC.get(sort, "agg_tps"):   # the chart follows the sort unless a URL says otherwise
        p.append(("m", m))
    p += [(k, v) for k, v in extra.items() if v]
    return path + ("?" + urlencode(p) if p else "")


# ---------------------------------------------------------------- API board (strict, unchanged semantics)
def api_sort_key(sort):
    return SORT_FIELDS.get(sort, "agg_tps")


def sorted_scene_rows(data, scene, model="", gpu="", engine="", status="", sort="agg_tps", best=True, text=None):
    """[(run, entry)] for a scene in board order. Same rules the API has always had: exact-match filters, a scene status
    filter, a stable sort on the metric with missing values last, then (when best) the first row of each setup."""
    out = []
    for run, e in data.scene_rows[scene]:
        if model and run["hf_id"] != model or gpu and run["gpu_name"] != gpu or engine and run["engine"] != engine:
            continue
        if status and e["status"] != status:
            continue
        if text and not text(run):
            continue
        out.append((run, e))
    key = api_sort_key(sort)
    rev = fmt.METRIC_FORMATS[key][3]
    out.sort(key=lambda t: (t[1]["metrics"].get(key) is None,
                            -(t[1]["metrics"].get(key) or 0) if rev else (t[1]["metrics"].get(key) or 0)))
    if best:
        seen, keep = set(), []
        for run, e in out:
            k = setup_key(run)
            if k not in seen:
                seen.add(k); keep.append((run, e))
        out = keep
    return out


def api_row(run, e=None):
    d = {"id": run["id"], "created": run["created"], "status": run["status"], "hf_id": run["hf_id"], "quant": run["quant"],
         "engine": run["engine"], "engine_version": run["engine_version"], "hardware": run["hardware"],
         "gpu_name": run["gpu_name"], "gpu_count": run["gpu_count"], "handle": run["handle"]}
    if e is not None:
        d["status"] = e["status"]; d["scene"] = e["scene"]; d["metrics"] = e["metrics"]
    return d


def api_board(data, scene, model, gpu, engine, sort, status, best, limit, latency=False):
    rows = sorted_scene_rows(data, scene, model, gpu, engine, status, sort, bool(best))
    result = [api_row(r, e) for r, e in rows[:max(1, min(limit, 500))]]
    # Keep the original board response stable unless latency is explicitly requested.
    if not latency and sort not in ITL_KEYS:
        for row in result:
            row["metrics"] = {k: v for k, v in row["metrics"].items() if k not in LATENCY_FIELDS}
    return {"scene": scene, "rows": result}


# ---------------------------------------------------------------- board view
def search_text(run):
    return " ".join(str(x) for x in (run["hf_id"], run["handle"], run["gpu_name"], run["engine"], run["engine_version"],
                                     run["quant"], run["hardware"]) if x).lower()


def board_view(data, scene=DEFAULT_SCENE, sort=DEFAULT_SORT, filters=None, best=True, q="", chart_metric=None,
               limit=BOARD_LIMIT, path="/board"):
    """The board for one scene: ranked rows (each with its whole curve), the load control with counts, facets with counts
    under the other filters, totals and the series for the scaling chart. Arguments must already be valid."""
    chart_metric = chart_metric or SORT_CHART_METRIC[sort]
    f = {"model": "", "gpu": "", "engine": "", "status": ""}
    f.update({k: v for k, v in (filters or {}).items() if k in f and v})
    terms = (q or "").lower().split()

    def text(run):
        h = search_text(run)
        return all(t in h for t in terms)

    def matching(sc, skip=None):
        flt = {k: ("" if k == skip else v) for k, v in f.items()}
        return sorted_scene_rows(data, sc, flt["model"], flt["gpu"], flt["engine"], flt["status"], sort, best, text)

    present_high = {s for s in su.HIGH_SCENES if data.scene_rows[s]}
    visible = su.visible_scenes(present_high, selected=scene)
    agent_scenes = [s for s in visible if "ctx_chars" not in su.SCENES[s]]
    max_agents = max(su.SCENES[s]["streams"] for s in agent_scenes)

    rows = matching(scene)
    key = api_sort_key(sort)
    higher = fmt.METRIC_FORMATS[key][3]
    ranks = competition_ranks([e["metrics"].get(key) for _, e in rows], higher)
    lead = rows[0][1]["metrics"].get(key) if rows else None
    setups_in = {}
    for run, _ in data.scene_rows[scene]:
        setups_in[setup_key(run)] = setups_in.get(setup_key(run), 0) + 1
    out_rows = []
    shorts = short_labels([run for run, _ in rows[:CHART_SERIES]])
    for i, ((run, e), rank) in enumerate(zip(rows[:limit], ranks)):
        v = e["metrics"].get(key)
        bar = None if v is None or lead is None else (1.0 if v == lead else v / lead if higher else lead / v)
        d = run_head(run)
        d.update({"rank": rank, "tied": rank is not None and ranks.count(rank) > 1, "position": i + 1,
                  "scene": scene, "scene_status": e["status"], "flagged": e["status"] != "verified",
                  "failed_checks": e["failed_checks"],
                  "metrics": norm_metrics(e["metrics"]), "value": v, "value_text": fmt.metric(key, v), "bar": bar,
                  "url": "/run/%s?scene=%s" % (run["id"], scene), "compare_url": "/compare?runs=" + run["id"],
                  "runs_in_setup": setups_in.get(setup_key(run), 1),
                  "scenes_present": [s for s in su.SCENE_ORDER if s in run["scenes"]],
                  "scenes_missing": [s for s in visible if s not in run["scenes"]],
                  "curve": curve_of(run, visible), "series": i, "short_label": shorts.get(run["id"], model_parts(run["hf_id"])[1])})
        out_rows.append(d)
    state = dict(sort=sort, model=f["model"], gpu=f["gpu"], engine=f["engine"], verified=f["status"] == "verified",
                 best=best, q=q, m=chart_metric)

    def url(**change):
        return board_url(path, **{"scene": scene, **state, **change})

    facets = {}
    for name, field, fkey in (("model", "hf_id", "model"), ("gpu", "gpu_name", "gpu"), ("engine", "engine", "engine")):
        counts = {}
        for run, _ in matching(scene, skip=fkey):
            counts[run[field]] = counts.get(run[field], 0) + 1
        facets[name] = sorted(({"value": v, "count": counts.get(v, 0), "selected": f[fkey] == v,
                                "url": url(**{fkey: "" if f[fkey] == v else v})} for v in data.facet_values(field)),
                              key=lambda o: (-o["count"], o["value"]))
    scenes = []
    for sid in visible:
        n = len(matching(sid))
        scenes.append({**su.scene_info(sid), "count": n, "active": sid == scene, "url": url(scene=sid)})
    sorts = [{"key": k, "label": SORT_LABELS[k], "active": k == sort, "url": url(sort=k)} for k in SORT_ORDER]
    leader = None
    if out_rows:
        top = out_rows[0]
        leader = {"run_id": top["id"], "label": top["label"], "scene": scene, "agents": su.SCENES[scene]["streams"],
                  "url": top["url"], "trace_url": "/api/runs/%s/trace/%s" % (top["id"], scene)}
    return {"scene": su.scene_info(scene), "scenes": scenes, "agent_scenes": agent_scenes,
            "agent_scene_count": len(agent_scenes), "max_agents": max_agents,
            "sort": {"key": sort, "label": SORT_LABELS[sort], "field": key,
            "higher_is_better": higher, "options": sorts},
            "filters": {**f, "verified": f["status"] == "verified", "best": best, "q": q}, "facets": facets,
            "totals": {"runs": len(data.runs), "submitters": data.submitters, "tokens": data.tokens,
                       "setups": len({setup_key(r) for r in data.runs})},
            "rows": out_rows, "row_count": len(rows), "shown": len(out_rows), "truncated": len(rows) > len(out_rows),
            "chart_metric": {"key": chart_metric, "label": CHART_METRICS[chart_metric], "options": [
                {"key": k, "label": v, "active": k == chart_metric, "url": url(m=k)} for k, v in CHART_METRICS.items()]},
            "chart_series": [{"series": r["series"], "run_id": r["id"], "label": r["short_label"], "title": r["label"],
                              "curve": r["curve"]} for r in out_rows[:CHART_SERIES]],
            "leader": leader, "urls": {"reset": board_url(path, scene=scene), "all_runs": url(best=False),
                                       "best_only": url(best=True), "verified": url(verified=True),
                                       "any_status": url(verified=False), "current": url()},
            "empty": not out_rows}


# ---------------------------------------------------------------- run view
def load_run_detail(conn, rid):
    r = conn.execute("SELECT meta, checks FROM runs WHERE id=?", (rid,)).fetchone()
    flags = conn.execute("SELECT COUNT(*) FROM flags WHERE run_id=?", (rid,)).fetchone()[0]
    return json.loads(r["meta"]), json.loads(r["checks"]), flags


def check_matrix(checks, scenes):
    """The stored checks regrouped: one row per kind of check, one column per scene. Cells are {ok, detail, name}."""
    known = {c["key"]: c for c in content.SOFT_CHECKS}
    order = [c["key"] for c in content.SOFT_CHECKS]
    cells, extra = {}, []
    for c in checks:
        sid, _, kind = c["name"].partition(": ")
        if kind == "" or sid not in su.SCENES:
            sid, kind = "", c["name"]
        cells.setdefault(kind, {})[sid] = {"ok": c["ok"], "detail": c.get("detail", ""), "name": c["name"]}
        if kind not in known and kind not in extra:
            extra.append(kind)
    rows = []
    for kind in [k for k in order if k in cells] + extra:
        meta = known.get(kind, {})
        rows.append({"key": kind, "id": meta.get("id", kind), "label": meta.get("short", kind), "text": meta.get("text"),
                     "cells": {s: cells[kind].get(s) for s in scenes}, "scene_less": cells[kind].get("")})
    bad = [c for c in checks if not c["ok"]]
    return {"scenes": scenes, "rows": rows, "total": len(checks), "passed": len(checks) - len(bad), "failed": len(bad),
            "failures": [{"name": c["name"], "detail": c.get("detail", "")} for c in bad]}


def reproduce_command(meta, scenes):
    """The bmx.py command that approximately repeats this run: the model, quant, engine, loads and (for a remote server) the
    hardware the bundle recorded. A local run's GPUs are detected again by the tool, so they are not flags."""
    m, g = meta.get("model") or {}, ((meta.get("system") or {}).get("gpus") or [])
    parts = ["python3", "bmx.py", "run", "--base", "http://127.0.0.1:8000"]
    if m.get("hf_id"):
        parts += ["--hf-id", m["hf_id"]]
    if m.get("quant"):
        parts += ["--quant", m["quant"]]
    eng = ((meta.get("engine") or {}).get("name") or "").strip()
    if eng and eng != "unknown":   # a server that is not detected would otherwise be recorded as "unknown"
        parts += ["--engine", eng]
    if scenes and list(scenes) != su.CORE_SCENES:
        parts += ["--scenes", ",".join(scenes)]
    if not meta.get("gpu_local") and g:
        parts += ["--gpu-name", g[0].get("name") or "", "--gpu-count", str(len(g))]
        if g[0].get("vram_gb"):
            parts += ["--vram-gb", str(int(g[0]["vram_gb"]))]
    parts.append("--submit")
    return " ".join(shlex.quote(p) for p in parts)


def run_view(data, conn, rid, scene=None):
    """Everything the run page shows, or None for a run that does not exist or is hidden."""
    run = data.by_id.get(rid) if scoring.valid_id(rid) else None
    if run is None:
        return None
    meta, checks, flags = load_run_detail(conn, rid)
    present = [s for s in su.SCENE_ORDER if s in run["scenes"]]
    if scene not in run["scenes"]:
        scene = DEFAULT_SCENE if DEFAULT_SCENE in run["scenes"] else (present[0] if present else DEFAULT_SCENE)
    ranks = {}
    for sid in present:
        everyone = sorted_scene_rows(data, sid, best=False)
        mine = run["scenes"][sid]["metrics"].get("agg_tps")
        board = sorted_scene_rows(data, sid, best=True)
        board_ids = [r["id"] for r, _ in board]
        entry = {"metric": "agg_tps", "value": mine, "of": len(everyone), "tied": False, "board_of": len(board),
                 "on_board": rid in board_ids, "board_rank": None}
        vals = [e["metrics"].get("agg_tps") for _, e in everyone]
        entry["rank"] = competition_ranks(vals)[[r["id"] for r, _ in everyone].index(rid)]
        entry["tied"] = entry["rank"] is not None and vals.count(mine) > 1
        if entry["on_board"]:
            bv = [e["metrics"].get("agg_tps") for _, e in board]
            entry["board_rank"] = competition_ranks(bv)[board_ids.index(rid)]
        ranks[sid] = entry
    scenes = []
    for sid in present:
        e = run["scenes"][sid]
        failing = [c for c in checks if c["name"].startswith(sid + ":") and not c["ok"]]
        scenes.append({**su.scene_info(sid), "metrics": norm_metrics(e["metrics"]), "status": e["status"], "selected": sid == scene,
                       "url": "/run/%s?scene=%s" % (rid, sid), "rank": ranks[sid], "failed_checks": len(failing),
                       "trace_url": "/api/runs/%s/trace/%s" % (rid, sid)})
    sel = run["scenes"].get(scene, {"metrics": {}})["metrics"]
    headline = [{"key": k, "label": fmt.METRIC_FORMATS[k][0], "unit": fmt.METRIC_FORMATS[k][1], "value": sel.get(k),
                 "text": fmt.metric(k, sel.get(k)), "text_with_unit": fmt.metric_with_unit(k, sel.get(k))}
                for k in ("agg_tps", "per_agent_tps", "ttft_median_s", "ttft_p90_s", "peak_prefill_tps", "tok_per_joule",
                          "avg_power_w", "wall_s", "generated") if sel.get(k) is not None or k in ("agg_tps", "per_agent_tps", "ttft_median_s")]
    board = sorted_scene_rows(data, scene, best=True)
    brank = competition_ranks([e["metrics"].get("agg_tps") for _, e in board])
    neigh = [(abs(rk - (ranks.get(scene, {}).get("rank") or 1)), rk, r) for (r, e), rk in zip(board, brank)
             if r["id"] != rid and rk is not None]
    neigh.sort(key=lambda t: (t[0], t[1]))
    pick = neigh[:NEIGHBOURS]
    mine = setup_key(run)
    best_run = next((r for r, _ in board if setup_key(r) == mine), None)
    setup_best = None
    if best_run is not None and best_run["id"] != rid:   # another run of this setup is better at this load
        setup_best = {"run_id": best_run["id"], "url": "/run/%s?scene=%s" % (best_run["id"], scene),
                      "value": run_value(best_run, scene), "created_date": fmt.date(best_run["created"])}
    if board and board[0][0]["id"] != rid and all(t[2]["id"] != board[0][0]["id"] for t in pick):
        pick = pick[:NEIGHBOURS - 1] + [t for t in neigh if t[2]["id"] == board[0][0]["id"]]
    neighbours = [{"run_id": r["id"], "url": "/run/%s?scene=%s" % (r["id"], scene), "label": run_label(r), "rank": rk,
                   "is_leader": rk == 1, "same_setup": setup_key(r) == setup_key(run),
                   "value": run_value(r, scene), "curve": curve_of(r)}
                  for _, rk, r in sorted(pick, key=lambda t: t[1])]
    head = run_head(run)
    sys_ = meta.get("system") or {}
    shorts = short_labels([run] + [r for _, _, r in pick])
    ruler_scenes = su.visible_scenes(present, selected=scene)
    series_scenes = set(present) | {sid for _, _, r in pick for sid in r["scenes"]}
    chart_agent_scenes = [s for s in su.visible_scenes(series_scenes, selected=scene) if "ctx_chars" not in su.SCENES[s]]
    return {
        "run": {**head, "flags": flags, "meta": meta, "model": meta.get("model"), "engine_info": meta.get("engine"),
                "system": sys_, "tool": meta.get("tool"), "gpu_local": meta.get("gpu_local"),
                "server_command": (meta.get("engine") or {}).get("command"), "notes": (meta.get("engine") or {}).get("notes"),
                "reproduce_command": reproduce_command(meta, present)},
        "scene": su.scene_info(scene), "scenes": scenes, "ruler_scenes": ruler_scenes,
        "chart_agent_scenes": chart_agent_scenes, "max_agents": max(su.SCENES[s]["streams"] for s in chart_agent_scenes),
        "missing_scenes": [su.scene_info(s) for s in su.CORE_SCENES if s not in run["scenes"]],
        "headline": headline, "ranks": ranks, "setup_best": setup_best, "curve": curve_of(run), "neighbours": neighbours,
        "chart_series": [{"series": 0, "run_id": rid, "label": shorts[rid], "title": head["label"], "is_self": True,
                          "curve": curve_of(run)}] +
                        [{"series": i + 1, "run_id": n["run_id"], "label": shorts[n["run_id"]], "title": n["label"],
                          "is_self": False, "curve": n["curve"]} for i, n in enumerate(neighbours)],
        "checks": check_matrix(checks, present),
        "downloads": {"bundle": "/api/runs/%s/bundle" % rid, "bundle_name": rid + ".bmx.gz",
                      "json": "/api/runs/" + rid, "traces": {s: "/api/runs/%s/trace/%s" % (rid, s) for s in present}},
        "compare_url": "/compare?runs=" + rid, "board_url": board_url("/board", scene=scene),
        "replay": {"run_id": rid, "scene": scene, "agents": su.SCENES[scene]["streams"],
                   "trace_url": "/api/runs/%s/trace/%s" % (rid, scene), "capture_url": "/run/%s?capture=1&scene=%s" % (rid, scene)},
        "flag_url": "/api/runs/%s/flag" % rid,
    }


def run_value(run, scene):
    e = run["scenes"].get(scene)
    return e["metrics"].get("agg_tps") if e else None


# ---------------------------------------------------------------- compare view
COMPARE_CHOICES = 60


def compare_choices(data):
    """What the compare page offers to add: the best run of each setup (fastest at the default load first, setups that did
    not run it after), and up to two pairs worth comparing: the two fastest setups, and one model on two engines."""
    ordered = [r for r, _ in sorted_scene_rows(data, DEFAULT_SCENE)]
    seen = {setup_key(r) for r in ordered}
    for r in data.runs:
        if setup_key(r) not in seen:
            seen.add(setup_key(r))
            ordered.append(r)
    ordered = ordered[:COMPARE_CHOICES]
    labels = short_labels(ordered)
    choices = [{"id": r["id"], "label": labels[r["id"]], "hardware": fmt.hardware(r["gpu_count"], r["gpu_name"], r["hardware"])[0], "handle": r["handle"]} for r in ordered]
    pairs = []
    if len(ordered) >= 2:
        a, b = ordered[:2]
        pairs.append({"title": "The two fastest at 64 agents", "ids": [a["id"], b["id"]], "labels": [labels[a["id"]], labels[b["id"]]],
                      "url": "/compare?runs=%s,%s" % (a["id"], b["id"])})
    by_model = {}
    for r in ordered:
        by_model.setdefault(r["hf_id"], []).append(r)
    for hf, rs in by_model.items():
        engines = []
        for r in rs:
            if r["engine"] and r["engine"] not in [e["engine"] for e in engines]:
                engines.append(r)
        if len(engines) >= 2:
            a, b = engines[:2]
            name = model_parts(hf)[1]
            pairs.append({"title": "One model on two engines", "ids": [a["id"], b["id"]],
                          "labels": ["%s on %s" % (name, a["engine"]), "%s on %s" % (name, b["engine"])],
                          "url": "/compare?runs=%s,%s" % (a["id"], b["id"])})
            break
    return choices, pairs


def compare_view(data, conn, ids):
    """Up to four runs side by side. Unknown, hidden or malformed ids are listed in `missing` and left out."""
    runs, missing, seen = [], [], set()
    for i in ids:
        if i in seen:
            continue
        seen.add(i)
        r = data.by_id.get(i) if scoring.valid_id(i) else None
        (runs.append(r) if r else missing.append(i))
    truncated = len(runs) > COMPARE_MAX
    runs = runs[:COMPARE_MAX]
    heads = []
    shorts = short_labels(runs)
    for n, r in enumerate(runs):
        meta, _, _ = load_run_detail(conn, r["id"])
        heads.append({**run_head(r), "series": n, "short_label": shorts[r["id"]], "meta": meta, "curve": curve_of(r),
                      "scenes_present": [s for s in su.SCENE_ORDER if s in r["scenes"]],
                      "tool": meta.get("tool"), "server_command": (meta.get("engine") or {}).get("command")})
    setup_rows = []
    for key, label in (("hf_id", "Model"), ("quant", "Quant"), ("engine", "Engine"), ("engine_version", "Engine version"),
                       ("hardware", "Hardware"), ("handle", "Submitted by"), ("status", "Status"), ("created_date", "Date")):
        vk = "hardware_text" if key == "hardware" else key
        setup_rows.append({"key": key, "label": label, "values": [h.get(vk) for h in heads],
                           "differs": len({h.get(vk) for h in heads}) > 1})
    scenes = []
    for sid in su.SCENE_ORDER:
        if not any(sid in r["scenes"] for r in runs):
            continue
        rows = []
        for mk, direction in COMPARE_ROWS:
            vals = [(r["scenes"][sid]["metrics"].get(mk) if sid in r["scenes"] else None) for r in runs]
            shown = [None if v is None else fmt.display_value(mk, v) for v in vals]   # best is judged on what is printed
            real = [v for v in shown if v is not None]
            best = []
            if direction and len(real) >= 2:
                target = max(real) if direction == "high" else min(real)
                best = [i for i, v in enumerate(shown) if v == target]
            rows.append({"key": mk, "label": COMPARE_LABELS.get(mk, fmt.METRIC_FORMATS[mk][0]), "unit": fmt.METRIC_FORMATS[mk][1],
                         "direction": direction, "values": vals, "texts": [fmt.metric(mk, v) for v in vals], "best": best})
        scenes.append({**su.scene_info(sid), "rows": rows, "present": [sid in r["scenes"] for r in runs],
                       "statuses": [r["scenes"][sid]["status"] if sid in r["scenes"] else None for r in runs]})
    choices, pairs = compare_choices(data)
    cmp_present = {sid for r in runs for sid in r["scenes"]}
    chart_agent_scenes = [s for s in su.visible_scenes(cmp_present) if "ctx_chars" not in su.SCENES[s]]
    return {"runs": heads, "missing": missing, "truncated": truncated, "max": COMPARE_MAX, "count": len(heads),
            "choices": [c for c in choices if c["id"] not in {h["id"] for h in heads}], "pairs": pairs,
            "setup_rows": setup_rows, "scenes": scenes, "empty": not heads,
            "chart_agent_scenes": chart_agent_scenes, "max_agents": max(su.SCENES[s]["streams"] for s in chart_agent_scenes),
            "chart_series": [{"series": h["series"], "run_id": h["id"], "label": h["short_label"], "title": h["label"],
                              "curve": h["curve"]} for h in heads],
            "url": "/compare?runs=" + ",".join(h["id"] for h in heads),
            "remove_urls": {h["id"]: "/compare?runs=" + ",".join(x["id"] for x in heads if x is not h) for h in heads}}


# ---------------------------------------------------------------- static pages
def suite_block(suite):
    info = suite.info()
    return {"version": info["version"], "scenes": [su.scene_info(s) for s in su.SCENE_ORDER],
            "corpus_url": info["corpus_url"], "corpus_sha256": info["corpus_sha256"], "corpus_bytes": info["corpus_bytes"],
            "tool_url": info["tool_url"], "tool_version": info["tool_version"], "tool_sha256": info["tool_sha256"]}


def limits_block(settings):
    return {"runs_per_day": 30, "keys_per_ip_per_day": 5, "bundle_mb": settings.max_raw // (1024 * 1024),
            "challenge_hours": scoring.CHALLENGE_TTL_S // 3600}


def method_view(suite, settings):
    soft = []
    for c in content.SOFT_CHECKS:
        soft.append({k: c[k] for k in ("id", "name", "short", "text")} | {"multi_agent_only": c.get("multi_agent_only", False)})
    n_multi = sum(1 for s in su.CORE_SCENES if su.SCENES[s]["streams"] > 1)
    per_scene = len(content.SOFT_CHECKS)
    return {
        "intro": content.METHOD_INTRO, "suite": suite_block(suite), "suite_text": content.SUITE_TEXT,
        "metrics": content.METRICS, "checks_intro": content.CHECKS_INTRO,
        "hard_checks": content.HARD_CHECKS, "soft_checks": soft, "cannot": content.CANNOT,
        "check_counts": {"per_scene": per_scene, "per_single_agent_scene": per_scene - 1,
                         "total": n_multi * per_scene + (len(su.CORE_SCENES) - n_multi) * (per_scene - 1)},
        "limits": limits_block(settings),
        "contents": [{"id": "suite", "title": "The suite"}, {"id": "metrics", "title": "What each number means"},
                     {"id": "checks", "title": "What the server checks"}, {"id": "limits", "title": "What checks can't do"}],
        "issues_url": content.ISSUES_URL, "repo_url": content.REPO_URL,
    }


def parse_scene_list(s, default=None):
    out = [x for x in (s or "").split(",") if x in su.SCENES]
    return [x for x in su.SCENE_ORDER if x in out] or (default if default is not None else list(su.CORE_SCENES))


def submit_command(base="http://127.0.0.1:8000", hf_id="", quant="", scenes=None, engine="", command="", gpu_name="",
                   gpu_count=0, vram_gb=0):
    """The exact bmx.py command for these choices (what the page's builder shows and the copy button copies)."""
    p = ["python3", "bmx.py", "run"]

    def flag(name, value):
        # a value that starts with a dash would be read as another option, so it goes in the --name=value form
        p.extend(["%s=%s" % (name, value)] if str(value).startswith("-") else [name, str(value)])
    flag("--base", base)
    flag("--hf-id", hf_id or "ORG/MODEL")
    if quant:
        flag("--quant", quant)
    if engine:
        flag("--engine", engine)
    if command:
        flag("--command", command)
    if gpu_name:
        flag("--gpu-name", gpu_name)
        flag("--gpu-count", gpu_count or 1)
        if vram_gb:
            flag("--vram-gb", vram_gb)
    if scenes and list(scenes) != su.CORE_SCENES:
        flag("--scenes", ",".join(scenes))
    p.append("--submit")
    return "export BMX_KEY=bmx_...\n" + " ".join(shlex.quote(x) for x in p)


def submit_view(suite, settings, builder=None):
    b = {"base": "http://127.0.0.1:8000", "hf_id": "", "quant": "", "scenes": list(su.CORE_SCENES), "engine": "",
         "command": "", "gpu_name": "", "gpu_count": 0, "vram_gb": 0}
    b.update(builder or {})
    info = suite.info()
    return {"intro": content.SUBMIT_INTRO, "steps": content.SUBMIT_STEPS, "suite": suite_block(suite),
            "key_form": {"endpoint": "/api/keys", "handle_pattern": scoring.HANDLE.pattern, "handle_min": 3, "handle_max": 24,
                         "handle_rule": "3 to 24 characters, a-z 0-9 _ -, starting with a letter or digit",
                         "contact_max": 120},
            "tool": {"url": info["tool_url"], "version": info["tool_version"], "sha256": info["tool_sha256"],
                     "python": "3.9+", "requires": "aiohttp", "install": ["curl -O %s/bmx.py" % settings.site_url,
                                                                       "pip install aiohttp"],
                     "check_hash": "sha256sum bmx.py"},
            "builder": {**b, "engines": content.ENGINES, "scenes_all": [su.scene_info(s) for s in su.SCENE_ORDER],
                        "command_text": submit_command(**{k: b[k] for k in ("base", "hf_id", "quant", "engine", "command",
                                                                              "gpu_name", "gpu_count", "vram_gb")},
                                                       scenes=b["scenes"]),
                        "quick_text": submit_command(scenes=["c1", "c8", "c64"], hf_id="ORG/MODEL"),
                        "high_text": "export BMX_KEY=bmx_...\npython3 bmx.py run --base http://127.0.0.1:8000 --hf-id ORG/MODEL --scenes high --submit",
                        "remote_text": submit_command(base="https://my-box:8000", gpu_name="RTX 5090", gpu_count=2, vram_gb=32)},
            "notes": content.CLEAN_RUN_NOTES, "limits": limits_block(settings), "api_examples": content.API_EXAMPLES,
            "issues_url": content.ISSUES_URL, "repo_url": content.REPO_URL}
