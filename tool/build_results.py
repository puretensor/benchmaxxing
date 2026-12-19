#!/usr/bin/env python3
"""Bake site/results.json into site/results.html, so the page needs no script to show its tables."""
import html, json, pathlib

SITE = pathlib.Path(__file__).resolve().parent.parent / "site"
BEGIN, END = "<!-- results:begin -->", "<!-- results:end -->"
esc = lambda s: html.escape(str(s), quote=True)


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
           + "".join(f"<th>{esc(c[0])} /{c[1]}</th>" for c in s["columns"])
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
