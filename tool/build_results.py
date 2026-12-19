#!/usr/bin/env python3
"""Bake site/results.json into site/results.html, so the page needs no script to show its tables."""
import html, json, pathlib

SITE = pathlib.Path(__file__).resolve().parent.parent / "site"
BEGIN, END = "<!-- results:begin -->", "<!-- results:end -->"
esc = lambda s: html.escape(str(s), quote=True)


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
    out = ['<div class="calibration">',
           f'<h3>{esc(c["category"])} <span class="tag">Provisional levels</span></h3>',
           f'<p>{esc(c["description"])}</p>', '<div class="bands">']
    previous = 1
    for n, v in enumerate(levels, 1):
        count, passed = v["tasks"], v["passes"]
        total, reduced = systems * count, (systems - 1) * count
        rate = passed / total
        low, high = v["omit_min"] / reduced, v["omit_max"] / reduced
        if count % size or not (0 <= low <= rate <= high <= 1 and rate <= previous):
            raise ValueError("Invalid calibration")
        previous = rate
        out.append(f'<div class="band"><b>Level {n}</b><strong>{rate:.1%}</strong>'
                   f'<span class="bar" aria-hidden="true"><i style="width:{rate:.2%}"></i></span>'
                   f'<div>{passed}/{total} solved · {count} tasks</div>'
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
        local = '<span class="tag">local</span>' if r["run"] == "local" else ""
        cells = "".join(f'<td{"" if v else " class=zero"}>{v}</td>' for v in r["scores"])
        out.append(f'      <tr{" class=sat" if mx else ""}><td class="rank">{"=" if mx else rank}</td><th class="l" scope="row">{esc(r["system"])}{local}</th>{cells}'
                   f'<td><span class="score"><span class="bar" aria-hidden="true"><i style="width:{100 * r["total"] / s["tasks"]:.1f}%"></i></span>{"<span class=max>max</span>" if mx else ""}{r["total"]}</span></td></tr>')
    out += ["      </tbody></table>", "    </div>",
            '    <div class="notes muted">' + "".join(f"<p>{esc(n)}</p>" for n in s["notes"]) + "</div>"]
    out.append(difficulty(s))
    if s["links"]:
        out.append('    <div class="links">' + "".join(f'<a href="{esc(u)}">{esc(t)}</a>' for t, u in s["links"]) + "</div>")
    return "\n".join(out + ["  </section>"])


def main():
    d = json.loads((SITE / "results.json").read_text(encoding="utf-8"))
    body = "\n".join(study(s) for s in d["studies"]) + (
        f'\n  <p class="muted" style="margin-top:40px">Updated {esc(d["updated"])}. Tied systems share a rank; "=" marks systems at the maximum score, which the suite cannot order. '
        '"Local" means the model ran on our own GPUs.</p>')
    p = SITE / "results.html"
    t = p.read_text(encoding="utf-8")
    a, b = t.index(BEGIN) + len(BEGIN), t.index(END)
    p.write_text(t[:a] + "\n" + body + "\n  " + t[b:], encoding="utf-8")


if __name__ == "__main__":
    main()
