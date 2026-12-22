"""Geometry for server-drawn SVG charts. Pure functions: numbers in, numbers and path strings out. No colours, no
fonts, no class names: a template decides how it looks."""
import math


# ---------------------------------------------------------------- scales
class Scale:
    """Maps a data value to a pixel position. kind 'linear' or 'log2'. Values outside the domain extrapolate."""

    def __init__(self, d0, d1, r0, r1, kind="linear"):
        if kind not in ("linear", "log2"):
            raise ValueError("kind must be linear or log2")
        if kind == "log2" and (d0 <= 0 or d1 <= 0):
            raise ValueError("a log2 scale needs a positive domain")
        self.d0, self.d1, self.r0, self.r1, self.kind = d0, d1, r0, r1, kind

    def _t(self, v):
        return math.log2(v) if self.kind == "log2" else v

    def __call__(self, v):
        a, b = self._t(self.d0), self._t(self.d1)
        if b == a:
            return (self.r0 + self.r1) / 2
        return self.r0 + (self._t(v) - a) / (b - a) * (self.r1 - self.r0)

    def invert(self, px):
        a, b = self._t(self.d0), self._t(self.d1)
        t = a + (px - self.r0) / (self.r1 - self.r0) * (b - a) if self.r1 != self.r0 else a
        return 2 ** t if self.kind == "log2" else t


def linear_scale(domain, rng):
    return Scale(domain[0], domain[1], rng[0], rng[1], "linear")


def log2_scale(domain, rng):
    return Scale(domain[0], domain[1], rng[0], rng[1], "log2")


# ---------------------------------------------------------------- ticks
def nice_step(span, count):
    """A step of 1, 2 or 5 times a power of ten that gives about `count` intervals across `span`."""
    if span <= 0 or count < 1:
        return 1.0
    raw = span / count
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 5, 10):
        if raw <= m * mag * 1.0000001:
            return m * mag
    return 10 * mag


def nice_ticks(lo, hi, count=5):
    """Round tick values covering [lo, hi]: the first is <= lo and the last >= hi. A flat range still gets a few ticks."""
    if hi < lo:
        lo, hi = hi, lo
    if hi == lo:
        pad = abs(lo) * 0.1 or 1.0
        lo, hi = lo - pad, hi + pad
    step = nice_step(hi - lo, count)
    start = math.floor(lo / step + 1e-9) * step
    n = int(math.ceil((hi - start) / step - 1e-9))
    ticks = [start + i * step for i in range(n + 1)]
    digits = max(0, -int(math.floor(math.log10(step)))) if step < 1 else 0
    return [round(t, digits + 2) for t in ticks]


def nice_domain(lo, hi, count=5, zero=True):
    """(domain_lo, domain_hi, ticks) for a y axis. zero=True anchors a positive-only series at 0."""
    ticks = nice_ticks(0 if zero and lo >= 0 else lo, hi, count)
    return ticks[0], ticks[-1], ticks


def log2_ticks(values):
    """Ticks for an agents axis: exactly the values the suite measures, sorted, de-duplicated."""
    return sorted({v for v in values if v > 0})


def log_ticks(lo, hi):
    """Ticks for a log axis at 1, 2 and 5 times a power of ten, from the one at or below `lo` to the one at or above `hi`."""
    if not (lo > 0 and hi > 0):
        raise ValueError("a log axis needs positive values")
    lo, hi = min(lo, hi), max(lo, hi)
    cands = sorted({round(m * 10.0 ** e, 9) for e in range(math.floor(math.log10(lo)) - 1, math.ceil(math.log10(hi)) + 2)
                    for m in (1, 2, 5)})
    a = max(t for t in cands if t <= lo * (1 + 1e-9))
    b = min(t for t in cands if t >= hi * (1 - 1e-9))
    ticks = [t for t in cands if a <= t <= b]
    return ticks if len(ticks) >= 2 else [a, a * 2]


class Ordinal:
    """The agents axis with the measured values evenly spaced (for narrow screens): each stop gets an equal step."""

    def __init__(self, values, r0, r1):
        self.values, self.r0, self.r1 = list(values), r0, r1

    def __call__(self, v):
        n = len(self.values)
        return (self.r0 + self.r1) / 2 if n < 2 else self.r0 + self.values.index(v) / (n - 1) * (self.r1 - self.r0)


def compact(v):
    """A short label for a tick: 1200 -> '1.2k', 0.25 -> '0.25', 3 -> '3'."""
    if v is None:
        return ""
    a = abs(v)
    if a >= 1000:
        s = "%.1f" % (v / 1000)
        return s[:-2] + "k" if s.endswith(".0") else s + "k"
    if a >= 100 or float(v).is_integer():
        return "%d" % round(v)
    return ("%.2f" % v).rstrip("0").rstrip(".") if a < 10 else ("%.1f" % v).rstrip("0").rstrip(".")


def y_text(metric, v):
    """A y tick label. First-token axes are in seconds, but a fast server answers in milliseconds, so a tick under one
    second reads '2 ms', not '0.002'."""
    if str(metric).startswith("ttft") and v is not None:
        if v < 1:
            return "%s ms" % compact(round(v * 1000, 3))
        return "%s s" % compact(v)
    return compact(v)


# ---------------------------------------------------------------- lines
def segments(points):
    """Split [(x, y or None), ...] into runs of consecutive real points. A missing y ends the run: no line is ever drawn
    across a gap. Returns a list of lists of (x, y)."""
    out, cur = [], []
    for x, y in points:
        if y is None or x is None or (isinstance(y, float) and not math.isfinite(y)):
            if cur:
                out.append(cur); cur = []
        else:
            cur.append((x, y))
    if cur:
        out.append(cur)
    return out


def path_d(segs, digits=1):
    """SVG path data for the segments with two or more points ('M x y L x y ...'); a lone point has no line."""
    f = "%%.%df" % digits
    parts = []
    for s in segs:
        if len(s) >= 2:
            parts.append("M" + " L".join((f + " " + f) % p for p in s))
    return " ".join(parts)


def lone_points(segs):
    """Points that stand alone between gaps (a one-point segment), so a template can mark them."""
    return [s[0] for s in segs if len(s) == 1]


# ---------------------------------------------------------------- labels
def place_labels(targets, min_gap, lo, hi):
    """Vertical positions for end-of-line labels. `targets` are the wanted y of each label (any order). Returns one y per
    target, in the same order, with every pair at least `min_gap` apart and all within [lo, hi], moved as little as
    possible from where they wanted to be. Raises ValueError when the labels cannot fit."""
    n = len(targets)
    if n == 0:
        return []
    if n > 1 and (n - 1) * min_gap > hi - lo + 1e-9:
        raise ValueError("labels do not fit")
    order = sorted(range(n), key=lambda i: (targets[i], i))
    # pool-adjacent-violators on the "gap-removed" coordinates: minimises total squared displacement
    z = [targets[i] - k * min_gap for k, i in enumerate(order)]
    blocks = []  # [sum, count]
    for v in z:
        blocks.append([v, 1])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            s, c = blocks.pop()
            blocks[-1][0] += s; blocks[-1][1] += c
    flat = []
    for s, c in blocks:
        flat += [s / c] * c
    lo_z, hi_z = lo, hi - (n - 1) * min_gap
    flat = [min(max(v, lo_z), hi_z) for v in flat]
    out = [0.0] * n
    for k, i in enumerate(order):
        out[i] = flat[k] + k * min_gap
    return out


# ---------------------------------------------------------------- a whole line chart
def line_chart(series, x_values, metric, width=720, height=360, margin=None, x_kind="log2", y_count=5, label_gap=16,
               zero=True, label_room=140, y_kind="linear", label_limit=None):
    """Geometry for one multi-line chart.

    x_kind   : 'log2', 'linear' or 'ordinal' (the measured values evenly spaced)
    y_kind   : 'linear' (from zero when `zero`) or 'log' (ticks at 1, 2, 5 times a power of ten; values must be positive,
               others are treated as gaps)
    label_limit : only the first N series with an end get their label spread apart; the rest keep y_wanted
    series   : [{"series": int, "label": str, "points": {x: y or None}}]  (x in x_values; a missing x or None is a gap)
    x_values : the x positions measured, e.g. [1, 8, 16, 32, 64]
    Returns plot box, x and y ticks (value, pixel, text), and per series: the path `d`, its `segments`, `dots` (every real
    point with its pixel and value), `lone` points, and the end label with its wanted and nudged y."""
    m = {"top": 16, "right": label_room, "bottom": 36, "left": 52}
    m.update(margin or {})
    x0, x1, y0, y1 = m["left"], width - m["right"], height - m["bottom"], m["top"]
    xs = sorted(set(x_values))
    if x_kind == "ordinal":
        xscale = Ordinal(xs, x0, x1)
    else:
        xscale = (log2_scale if x_kind == "log2" else linear_scale)((xs[0], xs[-1]), (x0, x1))
    if y_kind == "log":
        series = [{**s, "points": {k: (v if v is not None and v > 0 else None) for k, v in s["points"].items()}} for s in series]
    vals = [v for s in series for v in s["points"].values() if v is not None and math.isfinite(v)]
    lo, hi = (min(vals), max(vals)) if vals else (0, 1)
    if y_kind == "log" and vals:
        yticks = log_ticks(lo, hi)
        d0, d1 = yticks[0], yticks[-1]
        yscale = log2_scale((d0, d1), (y0, y1))
    else:
        d0, d1, yticks = nice_domain(lo, hi, y_count, zero)
        yscale = linear_scale((d0, d1), (y0, y1))
    out = []
    for s in series:
        pts = [(xscale(x), yscale(s["points"][x]) if s["points"].get(x) is not None else None) for x in xs]
        segs = segments(pts)
        dots = [{"x": round(xscale(x), 1), "y": round(yscale(s["points"][x]), 1), "value": s["points"][x], "at": x}
                for x in xs if s["points"].get(x) is not None]
        last = dots[-1] if dots else None
        out.append({"series": s["series"], "label": s["label"], "d": path_d(segs), "segments": [[(round(a, 1), round(b, 1)) for a, b in sg] for sg in segs],
                    "dots": dots, "lone": [(round(a, 1), round(b, 1)) for a, b in lone_points(segs)],
                    "end": ({"x": last["x"], "y_wanted": last["y"], "value": last["value"]} if last else None)})
    ends = [o for o in out if o["end"]]
    for o in ends[label_limit:] if label_limit is not None else []:
        o["end"]["y"], o["end"]["nudged"] = o["end"]["y_wanted"], False
    ends = ends[:label_limit] if label_limit is not None else ends
    if ends:
        gap = min(label_gap, (y0 - y1) / max(1, len(ends) - 1)) if len(ends) > 1 else label_gap
        try:
            ys = place_labels([o["end"]["y_wanted"] for o in ends], gap, y1, y0)
        except ValueError:
            ys = [o["end"]["y_wanted"] for o in ends]
        for o, y in zip(ends, ys):
            o["end"]["y"] = round(y, 1)
            o["end"]["nudged"] = abs(y - o["end"]["y_wanted"]) > 0.05
    return {"width": width, "height": height, "metric": metric,
            "plot": {"left": x0, "right": x1, "top": y1, "bottom": y0, "width": x1 - x0, "height": y0 - y1},
            "x_ticks": [{"value": x, "x": round(xscale(x), 1), "text": compact(x)} for x in xs],
            "y_ticks": [{"value": t, "y": round(yscale(t), 1), "text": y_text(metric, t)} for t in yticks],
            "domain": {"y": [d0, d1], "x": [xs[0], xs[-1]], "x_kind": x_kind, "y_kind": y_kind}, "series": out, "empty": not vals}
