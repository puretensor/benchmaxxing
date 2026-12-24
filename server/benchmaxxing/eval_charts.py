"""SVG for the figures of the model evaluations, as markup the templates print. Horizontal positions are percentages of
the figure width and vertical ones are pixels, with no viewBox, so a figure follows its column and its text stays at the
size set in CSS (12px or more) at every width. No colours here: the classes are styled in site/css/evals.css."""
from markupsafe import Markup, escape

TICKS = (0, .25, .5, .75, 1)


def pc(x):
    return "%.2f%%" % (x * 100)


def forest_svg(s, boot=True):
    """The plot cell of one system in an interval plot: grid lines, the ceiling, the 95% interval as a thick line, the
    group-resampling interval (when there is one) as a thin line below it, and the score as a circle (our own GPUs), an
    open square (a vendor's client) or an open diamond (a vendor's API). `s` is a system of a study view."""
    h = 28 if boot else 22
    y = 9 if boot else 11
    out = ['<svg class="fp" width="100%%" height="%d" aria-hidden="true" focusable="false">' % h]
    out += ['<line class="g" x1="%s" x2="%s" y1="0" y2="%d"/>' % (pc(t), pc(t), h) for t in TICKS[:-1]]
    out.append('<line class="ceil" x1="100%%" x2="100%%" y1="0" y2="%d"/>' % h)
    out.append('<line class="w" x1="%s" x2="%s" y1="%d" y2="%d"/>' % (pc(s["lo"]), pc(s["hi"]), y, y))
    out += ['<line class="wc" x1="%s" x2="%s" y1="%d" y2="%d"/>' % (pc(x), pc(x), y - 4, y + 4) for x in (s["lo"], s["hi"])]
    if boot and s.get("bootstrap"):
        b = s["bootstrap"]
        out.append('<line class="b" x1="%s" x2="%s" y1="%d" y2="%d"/>' % (pc(b["lo"]), pc(b["hi"]), y + 11, y + 11))
        out += ['<line class="bc" x1="%s" x2="%s" y1="%d" y2="%d"/>' % (pc(x), pc(x), y + 8, y + 14) for x in (b["lo"], b["hi"])]
    shape = {"local": '<circle r="5.5"/>', "api": '<path d="M0 -6.5 6.5 0 0 6.5 -6.5 0Z"/>'}.get(s["run"], '<rect x="-4.75" y="-4.75" width="9.5" height="9.5"/>')
    out.append('<svg class="pt pt-%s" x="%s" y="%d" overflow="visible">%s</svg>' % (escape(s["run"]), pc(s["rate"]), y, shape))
    out.append("</svg>")
    return Markup("".join(out))


def axis_svg(ticks=None):
    """The scale above a plot, with a tick under every label. `ticks` is a list of (position 0..1, label); the default is 0 to 100%."""
    out = ['<svg class="ax" width="100%" height="22" aria-hidden="true" focusable="false">']
    for t, label in ticks or [(t, "%d%%" % (t * 100)) for t in TICKS]:
        anchor = "start" if t == 0 else "end" if t == 1 else "middle"
        out.append('<text x="%s" y="12" text-anchor="%s">%s</text><line x1="%s" x2="%s" y1="16" y2="22"/>' % (pc(t), anchor, escape(label), pc(t), pc(t)))
    out.append("</svg>")
    return Markup("".join(out))


def count_ticks(top, step):
    """Axis ticks for counts from 0 to `top` every `step`, as (position, label)."""
    return [(i * step / top, str(i * step)) for i in range(top // step + 1)]


def grid(ticks, h):
    return "".join('<line class="g" x1="%s" x2="%s" y1="0" y2="%d"/>' % (pc(t), pc(t), h) for t in ticks)


def dots_svg(items, ticks=TICKS[:-1]):
    """One plot cell with a line for each of `items` (rate, lo, hi, new): the score as a circle with its 95% interval beside it,
    open and thin for the first (older) item and filled and thick for the second."""
    h = 8 + 20 * len(items)
    out = ['<svg class="fp dp-s" width="100%%" height="%d" aria-hidden="true" focusable="false">' % h, grid(ticks, h)]
    for i, (rate, lo, hi, new) in enumerate(items):
        y = 12 + 20 * i
        out.append('<line class="%s" x1="%s" x2="%s" y1="%d" y2="%d"/>' % ("w" if new else "b", pc(lo), pc(hi), y, y))
        out.append('<svg class="pt pt-%s" x="%s" y="%d" overflow="visible"><circle r="%s"/></svg>' % ("new" if new else "old", pc(rate), y, "5.5" if new else "5"))
    out.append("</svg>")
    return Markup("".join(out))


def bars_svg(gained, lost, top, ticks):
    """Gains to the right of a centre line (filled) and losses to the left (outlined), on a scale of `top` each way. `ticks` are positions 0..1 of the whole width."""
    h, y, bh = 26, 4, 18
    out = ['<svg class="fp dp-s" width="100%%" height="%d" aria-hidden="true" focusable="false">' % h, grid(ticks, h)]
    if lost:
        out.append('<rect class="lo" x="%s" y="%d" width="%s" height="%d"/>' % (pc(.5 - lost / top / 2), y, pc(lost / top / 2), bh))
    if gained:
        out.append('<rect class="ga" x="50%%" y="%d" width="%s" height="%d"/>' % (y, pc(gained / top / 2), bh))
    out.append('<line class="zero" x1="50%%" x2="50%%" y1="0" y2="%d"/></svg>' % h)
    return Markup("".join(out))


def bar_scale(top):
    """The scale for `bars_svg` that holds `top`: (step, extent, axis ticks, grid positions)."""
    step = 10 if top > 25 else 5 if top > 10 else 2
    ext = -(-top // step) * step
    pos = [i * step for i in range(-(ext // step), ext // step + 1)]
    every = 1 if len(pos) <= 7 else 2
    return {"top": ext, "ticks": [(.5 + v / ext / 2, str(abs(v))) for v in pos if v // step % every == 0], "grid": [.5 + v / ext / 2 for v in pos if v]}


def dumbbell_svg(a, b, ticks=TICKS[:-1]):
    """Two scores on one line: `a` (older) as an open circle, `b` (newer) as a filled one, joined by a line. Both are shares 0..1."""
    h, y = 26, 13
    out = ['<svg class="fp dp-s" width="100%%" height="%d" aria-hidden="true" focusable="false">' % h, grid(ticks, h),
           '<line class="w" x1="%s" x2="%s" y1="%d" y2="%d"/>' % (pc(a), pc(b), y, y)]
    out.append('<svg class="pt pt-old" x="%s" y="%d" overflow="visible"><circle r="6"/></svg>' % (pc(a), y))
    out.append('<svg class="pt pt-new" x="%s" y="%d" overflow="visible"><circle r="4.5"/></svg></svg>' % (pc(b), y))
    return Markup("".join(out))


def lollipop_svg(base, v, ticks):
    """A score on a scale of tasks, with a dashed line at the baseline score and a thick line from the baseline to the score."""
    h, y = 26, 13
    out = ['<svg class="fp dp-s" width="100%%" height="%d" aria-hidden="true" focusable="false">' % h, grid(ticks, h),
           '<line class="ceil" x1="%s" x2="%s" y1="0" y2="%d"/>' % (pc(base), pc(base), h)]
    if v != base:
        out.append('<line class="w" x1="%s" x2="%s" y1="%d" y2="%d"/>' % (pc(min(base, v)), pc(max(base, v)), y, y))
    out.append('<svg class="pt pt-new" x="%s" y="%d" overflow="visible"><circle r="5.5"/></svg></svg>' % (pc(v), y))
    return Markup("".join(out))


def histogram_svg(bins, systems, unit="tasks"):
    """Bars of how many tasks were solved by 0, 1, ... `systems` systems. Bars for tasks that some systems solved and others
    missed are filled; those nobody or everybody solved are open."""
    n, top = len(bins), max([b["tasks"] for b in bins] + [1])
    h, base, room = 188, 160, 118
    slot = 100 / n
    label = "; ".join("%d %s solved by %d" % (b["tasks"], unit, b["solved_by"]) for b in bins if b["tasks"])
    out = ['<svg class="hist" width="100%%" height="%d" role="img" aria-label="%s">' % (h, escape("Bar chart. " + label))]
    out.append('<line class="axis" x1="0" x2="100%%" y1="%d" y2="%d"/>' % (base, base))
    for i, b in enumerate(bins):
        cx = (i + .5) * slot
        bh = b["tasks"] / top * room
        edge = "open" if b["solved_by"] in (0, systems) else "fill"
        out.append('<rect class="bar %s" x="%.2f%%" width="%.2f%%" y="%.1f" height="%.1f"/>' % (edge, cx - slot * .32, slot * .64, base - bh, bh))
        out.append('<text class="cnt%s" x="%.2f%%" y="%.1f" text-anchor="middle">%d</text>' % (" zero" if not b["tasks"] else "", cx, base - bh - 6, b["tasks"]))
        out.append('<text class="tick" x="%.2f%%" y="%d" text-anchor="middle">%d</text>' % (cx, base + 18, b["solved_by"]))
    out.append("</svg>")
    return Markup("".join(out))


def category_table(study):
    """Rows and columns for the table of scores by category (Workday 3)."""
    cols = [{"label": c["name"], "sub": "of %d" % c["tasks"]} for c in study["categories"]]
    rows = [{"id": s["id"], "name": s["name"], "level": s["level"], "level_note": s["level_note"], "total": s["k"], "cells": [{"text": str(c["k"]), "step": check_step(c["k"], c["n"])} for c in s["by_category"]]} for s in study["systems"]]
    return cols, rows


def group_table(study):
    """Rows and columns for the table of programs solved by group (Scheduling)."""
    cols = [{"label": g["id"], "sub": "level %d" % g["level"]} for g in study["groups"]]
    rows = [{"id": s["id"], "name": s["name"], "total": s["k"], "cells": [{"text": str(g["k"]), "step": check_step(g["k"], g["n"])} for g in s["by_group"]]} for s in study["systems"]]
    return cols, rows


def check_step(checks, total):
    """The shading step (0 to 4) of a program that passed `checks` of `total` checks: 4 only when every check passed."""
    return 4 if checks >= total else min(3, int(checks / total * 4)) if checks else 0
