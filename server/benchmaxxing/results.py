"""The published task-suite scores (site/results.json): validation, ranks, ties, ceiling and difficulty levels.
Everything the page shows is computed here, so a template can only lay it out. Inconsistent data is refused with a
ValueError that names the study and the row; nothing is published from data that contradicts itself."""
import json
import threading

WORDS = "zero one two three four five six seven eight nine ten".split()


def check_study(s):
    """Refuse rows that contradict themselves, their columns or their order."""
    most, rows = [n for _, n in s["columns"]], s["rows"]
    if sum(most) != s["tasks"]:
        raise ValueError(f'{s["title"]}: the columns {most} do not add up to {s["tasks"]} tasks')
    for r in rows:
        v = r["scores"]
        if (len(v) != len(most) or any(type(x) is not int or not 0 <= x <= n for x, n in zip(v, most))
                or sum(v) != r["total"]):
            raise ValueError(f'{s["title"]}, {r["system"]}: the scores {v} must be one whole number per column, '
                             f'no higher than {most}, and add up to the total of {r["total"]}')
        if r["run"] not in ("local", "client"):
            raise ValueError(f'{s["title"]}, {r["system"]}: run must be "local" or "client", not {r["run"]!r}')
    for a, b in zip(rows, rows[1:]):  # a rank is a row's position
        if a["total"] < b["total"]:
            raise ValueError(f'{s["title"]}: list {b["system"]} ({b["total"]}) above {a["system"]} ({a["total"]})')


def difficulty(s):
    c = s["calibration"]
    systems, size = c["systems"], c["group_size"]
    levels = c["levels"]
    integrated = s["id"] == "workday-3"
    tasks = s["columns"][0][1] if integrated else s["tasks"]
    scores = [r["scores"][0] if integrated else r["total"] for r in s["rows"]]
    if (len(levels) != 3 or systems != len(scores) or sum(v["tasks"] for v in levels) != tasks
            or sum(v["passes"] for v in levels) != sum(scores)):
        raise ValueError("Recalibrate difficulty against this panel before publishing")
    if not any(f" {n} published " in c["description"] for n in (systems, *WORDS[systems:systems + 1])):
        raise ValueError(f'{c["category"]}: the description must say "{systems} published", like the panel')
    out, previous = [], 1
    for n, v in enumerate(levels, 1):
        count, passed = v["tasks"], v["passes"]
        total, reduced = systems * count, (systems - 1) * count
        rate = passed / total
        low, high = v["omit_min"] / reduced, v["omit_max"] / reduced
        # Levels 1 and 3 hold two groups each, and leaving one system out takes 0 to count passes off a level
        if (count % size or (n != 2 and count != 2 * size)
                or not (0 <= low <= rate <= high <= 1 and rate <= previous)
                or not passed - count <= v["omit_min"] <= v["omit_max"] <= passed):
            raise ValueError(f'{c["category"]}, Level {n}: invalid calibration')
        previous = rate
        out.append({"level": n, "label": f"Level {n}", "tasks": count, "passes": passed, "attempts": total,
                    "rate": rate, "rate_text": f"{rate:.1%}", "bar_pct": f"{rate:.2%}",
                    "attempts_text": f"{passed}/{total} attempts solved \u00b7 {count} tasks",
                    "omit_min": v["omit_min"], "omit_max": v["omit_max"], "omit_low": low, "omit_high": high,
                    "omit_text": f"Omit one system \u00b7 {low:.1%}\u2013{high:.1%}"})
    return {"category": c["category"], "tag": "Provisional levels", "description": c["description"],
            "method": c["method"], "method_title": "How we estimate difficulty", "systems": systems,
            "group_size": size, "levels": out}


def column(name, count):
    d = {"name": name, "tasks": count, "label": f"{name} /{count}", "abbr": None}
    if name == "Integrated Engineering":
        d["abbr"] = "Eng."
        d["label_short"] = f"Eng. /{count}"
    return d


def study_view(s):
    check_study(s)
    rows = s["rows"]
    top = [r for r in rows if r["total"] == s["tasks"]]
    sat = len(top) >= 2  # several perfect scores: the suite has hit its ceiling and cannot order them
    out_rows = []
    for r in rows:
        rank = next(i for i, x in enumerate(rows) if x["total"] == r["total"]) + 1
        at_ceiling = sat and r["total"] == s["tasks"]
        out_rows.append({"rank": rank, "rank_text": "=" if at_ceiling else str(rank), "at_ceiling": at_ceiling,
                         "tied": sum(1 for x in rows if x["total"] == r["total"]) > 1,
                         "system": r["system"], "run": r["run"], "local": r["run"] == "local", "added": r["added"],
                         "scores": [{"value": v, "zero": not v} for v in r["scores"]], "total": r["total"],
                         "bar_pct": f"{100 * r['total'] / s['tasks']:.1f}%"})
    return {"id": s["id"], "kicker": s["kicker"], "title": s["title"], "tasks": s["tasks"],
            "tasks_text": f'{s["tasks"]} tasks', "summary": s["summary"],
            "columns": [column(n, c) for n, c in s["columns"]], "total_label": f'All /{s["tasks"]}',
            "saturated": sat, "top_count": len(top),
            "ceiling_notice": ({"lead": "Saturated at the top.",
                                "text": f'{len(top)} systems solved all {s["tasks"]} tasks, so this suite cannot tell them apart. '
                                        'They are listed in no particular order, and a harder suite is needed to rank them.'}
                               if sat else None),
            "rows": out_rows, "notes": list(s["notes"]), "calibration": difficulty(s),
            "links": [{"text": t, "url": u} for t, u in s["links"]]}


def results_view(data):
    """The whole Results page from the parsed JSON. Raises ValueError on inconsistent data."""
    if any(r["added"] > data["updated"] for s in data["studies"] for r in s["rows"]):
        raise ValueError('Set "updated" to the date of the newest row before publishing')
    view = {"updated": data["updated"], "studies": [study_view(s) for s in data["studies"]],
            "footnote": f'Updated {data["updated"]}. Tied systems share a rank; "=" marks systems at the maximum score, '
                        'which the suite cannot order. "Local" means the model ran on our own GPUs.'}
    json.dumps(view, ensure_ascii=False).encode("utf-8")  # a lone surrogate would cut the page off: refuse it here
    return view


class ResultsFile:
    """results.json, validated, re-read when the file changes."""

    def __init__(self, path):
        self.path, self._key, self._view, self._error, self._lock = path, None, None, None, threading.Lock()

    def get(self):
        """(view, error): exactly one of them is None."""
        with self._lock:
            try:
                st = self.path.stat()
                key = (st.st_mtime_ns, st.st_size)
            except OSError as e:
                return None, "results unavailable: %s" % e.strerror
            if key != self._key:
                self._key = key
                try:
                    self._view, self._error = results_view(json.loads(self.path.read_text(encoding="utf-8"))), None
                except (ValueError, KeyError, TypeError, IndexError, ZeroDivisionError) as e:
                    self._view, self._error = None, str(e) if isinstance(e, ValueError) else "results.json is malformed: %r" % e
            return self._view, self._error
