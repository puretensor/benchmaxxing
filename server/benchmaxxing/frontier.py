"""Read a reviewed, aggregate-only Frontier snapshot. No input file is a web asset."""
import csv
from datetime import date
import hashlib
import io
import json
import re

PANELS = {"f1": 300, "f2": 96}
DOMAINS = (
    ("Language", "Language and instructions"), ("Facts", "Factual knowledge"),
    ("Quantitative", "Quantitative reasoning"), ("Abstract", "Abstract reasoning and learning"),
    ("Evidence", "Evidence and long context"), ("Science", "Science and experimental reasoning"),
    ("Code", "Programming and debugging"), ("Decisions", "Decisions and constraints"),
    ("Tables", "Tables and spreadsheets"), ("Everyday", "Physical and everyday reasoning"),
    ("Multilingual", "Multilingual comprehension"), ("Collaboration", "Collaboration and tool decisions"),
)
PROFILES = ("High", "Fixed", "Harmony High")


def require(ok):
    if not ok:
        raise ValueError("Invalid Frontier snapshot")


def fields(record, names):
    require(type(record) is dict and set(record) == set(names.split()))


def bounded(value, limit):
    return type(value) is int and 0 <= value <= limit


def result(item, n):
    fields(item, "correct length wrong invalid tokens ci domains repeats")
    counts = [item[k] for k in ("correct", "length", "wrong", "invalid")]
    require(all(bounded(v, n) for v in counts) and sum(counts) == n)
    require(bounded(item["tokens"], n * 32768) and item["tokens"] >= max(n, 32768 * item["length"]))
    ci = item["ci"]
    require(type(ci) is list and len(ci) == 2 and all(
        type(v) in (int, float) and 0 <= v <= 100 for v in ci))
    require(ci[0] <= round(100 * counts[0] / n, 2) <= ci[1])
    domains = item["domains"]
    require(type(domains) is list and len(domains) == len(DOMAINS))
    require(all(bounded(v, n // len(DOMAINS)) for v in domains) and sum(domains) == counts[0])
    repeats = item["repeats"]
    require(type(repeats) is list and len(repeats) <= 20 and all(bounded(v, n) for v in repeats))


def unique(pairs):
    item = dict(pairs)
    require(len(item) == len(pairs))
    return item


def load(settings):
    """Only an explicitly pinned snapshot can change the site. Fail closed on mismatches."""
    if not settings.frontier_sha256:
        return None
    path = settings.data / "frontier.json"
    require(not path.is_symlink() and path.stat().st_size <= 256_000)
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == settings.frontier_sha256)
    board = json.loads(data, object_pairs_hook=unique)
    fields(board, "version date rows")
    require(re.fullmatch(r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}", board["version"]))
    stamp = date.fromisoformat(board["date"])
    rows = board["rows"]
    require(type(rows) is list and 2 <= len(rows) <= 100)
    identities = set()
    for r in rows:
        fields(r, "name variant profile f1 f2")
        for key in ("name", "variant"):
            require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._+()/-]{0,59}", r[key]))
        require(r["profile"] in PROFILES)
        uid = (r["name"], r["variant"], r["profile"])
        require(uid not in identities)
        identities.add(uid)
        result(r["f1"], PANELS["f1"])
        if r["f2"] is not None:
            require(r["profile"] != "Harmony High")
            result(r["f2"], PANELS["f2"])
    paired = [r for r in rows if r["f2"]]
    require(len(paired) >= 2)
    return dict(board, stamp=stamp.strftime("%d %b %Y"), paired=len(paired), domains=DOMAINS,
                sizes=PANELS, attempts=len(rows)*PANELS["f1"] + len(paired)*PANELS["f2"])


def export_csv(board):
    """A single row per measured configuration and panel, never impute missing scores."""
    stream = io.StringIO(newline="")
    out = csv.writer(stream)
    out.writerow(["date", "ptbench", "panel", "configuration", "variant", "reasoning", "correct", "items",
                  "accuracy_pct", "low95_pct", "high95_pct", "cutoffs", "wrong", "invalid", "generated_tokens",
                  "repeat_correct", *[name + " (correct)" for _, name in DOMAINS]])
    for p, n in PANELS.items():
        for r in board["rows"]:
            s = r[p]
            if s:
                out.writerow([board["date"], board["version"], p.upper(), r["name"], r["variant"], r["profile"],
                              s["correct"], n, round(100*s["correct"]/n, 3), *s["ci"], s["length"], s["wrong"],
                              s["invalid"], s["tokens"], " / ".join(map(str, s["repeats"])), *s["domains"]])
    return stream.getvalue()
