#!/usr/bin/env python3
"""Bake site/results.json into site/results.html, so the page needs no script to show its tables."""
import html, json, pathlib

SITE = pathlib.Path(__file__).resolve().parent.parent / "site"
BEGIN, END = "<!-- results:begin -->", "<!-- results:end -->"
WORDS = "zero one two three four five six seven eight nine ten".split()
esc = lambda s: html.escape(str(s), quote=True)


def check(s):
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
    out = ['<div class="calibration">',
           f'<h3>{esc(c["category"])} <span class="tag">Provisional levels</span></h3>',
           f'<p>{esc(c["description"])}</p>', '<div class="bands">']
    previous = 1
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
        out.append(f'<div class="band"><b>Level {n}</b>&nbsp;<strong>{rate:.1%}</strong>'
                   f'<span class="bar" aria-hidden="true"><i style="width:{rate:.2%}"></i></span>'
                   f'<div>{passed}/{total} attempts solved · {count} tasks</div>'
                   f'<div class="muted">Omit one system · {low:.1%}–{high:.1%}</div></div>')
    out += ['</div>', '<details><summary>How we estimate difficulty</summary>',
            f'<p>{esc(c["method"])}</p></details></div>']
    return "\n".join(out)


def column_header(column):
    name, count = column
    if name == "Integrated Engineering":
        return (f'<th scope="col" aria-label="{esc(name)} /{count}">'
                f'<abbr title="{esc(name)}">Eng.</abbr> /{count}</th>')
    return f"<th>{esc(name)} /{count}</th>"


def study(s):
    check(s)
    rows = s["rows"]
    top = [r for r in rows if r["total"] == s["tasks"]]
    sat = len(top) >= 2  # several perfect scores: the suite has hit its ceiling and cannot order them
    out = [f'  <section style="margin-top:40px" id="{esc(s["id"])}">',
           f'    <div class="kicker">{esc(s["kicker"])}</div>',
           f'    <h2>{esc(s["title"])} <span class="tag">{s["tasks"]} tasks</span></h2>',
           f'    <p class="sub">{esc(s["summary"])}</p>',
           *([f'    <p class="ceiling"><b>Saturated at the top.</b> {len(top)} systems solved all {s["tasks"]} tasks, so this suite '
              'cannot tell them apart. They are listed in no particular order, and a harder suite is needed to rank them.</p>'] if sat else []),
           f'    <div class="tbl-wrap" tabindex="0" role="region" aria-label="{esc(s["title"])} results">',
           '      <table><thead><tr><th class="rank">#</th><th class="l">System</th>'
           + "".join(column_header(c) for c in s["columns"])
           + f'<th>All /{s["tasks"]}</th></tr></thead><tbody>']
    for r in rows:
        rank = next(i for i, x in enumerate(rows) if x["total"] == r["total"]) + 1
        mx = sat and r["total"] == s["tasks"]
        local = '&nbsp;<span class="tag">local</span>' if r["run"] == "local" else ""
        cells = "".join(f'<td{"" if v else " class=zero"}>{v}</td>' for v in r["scores"])
        out.append(f'      <tr{" class=sat" if mx else ""}><td class="rank">{"=" if mx else rank}</td><th class="l" scope="row">{esc(r["system"])}{local}</th>{cells}'
                   f'<td><span class="score"><span class="bar" aria-hidden="true"><i style="width:{100 * r["total"] / s["tasks"]:.1f}%"></i></span>{r["total"]}</span></td></tr>')
    out += ["      </tbody></table>", "    </div>",
            '    <div class="notes muted">' + "".join(f"<p>{esc(n)}</p>" for n in s["notes"]) + "</div>"]
    out.append(difficulty(s))
    if s["links"]:
        out.append('    <div class="links">' + "".join(f'<a href="{esc(u)}">{esc(t)}</a>' for t, u in s["links"]) + "</div>")
    return "\n".join(out + ["  </section>"])


def render():
    """The whole of results.html, with the tables between its markers built from results.json."""
    d = json.loads((SITE / "results.json").read_text(encoding="utf-8"))
    if any(r["added"] > d["updated"] for s in d["studies"] for r in s["rows"]):
        raise ValueError('Set "updated" to the date of the newest row before publishing')
    body = "\n".join(study(s) for s in d["studies"]) + (
        f'\n  <p class="muted" style="margin-top:40px">Updated {esc(d["updated"])}. Tied systems share a rank; "=" marks systems at the maximum score, which the suite cannot order. '
        '"Local" means the model ran on our own GPUs.</p>')
    t = (SITE / "results.html").read_text(encoding="utf-8")
    a = t.index(BEGIN) + len(BEGIN)
    return t[:a] + "\n" + body + "\n  " + t[t.index(END, a):]


def main():
    page, tmp = render().encode("utf-8"), SITE / "results.html.tmp"
    tmp.write_bytes(page)  # swapped in whole, so a failed write cannot leave the page cut off
    tmp.replace(SITE / "results.html")


if __name__ == "__main__":
    main()
