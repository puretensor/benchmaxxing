import math

import pytest

from benchmaxxing import charts


def test_scales():
    s = charts.linear_scale((0, 100), (10, 210))
    assert (s(0), s(50), s(100)) == (10, 110, 210) and s.invert(110) == 50
    g = charts.log2_scale((1, 64), (0, 600))
    assert g(1) == 0 and g(64) == 600 and g(8) == 300 and g(32) == 500   # even steps per doubling
    assert g.invert(300) == pytest.approx(8)
    inv = charts.linear_scale((0, 10), (100, 0))  # y axes grow upwards
    assert inv(0) == 100 and inv(10) == 0
    assert charts.linear_scale((5, 5), (0, 10))(5) == 5  # a flat domain does not divide by zero
    with pytest.raises(ValueError):
        charts.log2_scale((0, 8), (0, 1))
    with pytest.raises(ValueError):
        charts.Scale(0, 1, 0, 1, "sqrt")


@pytest.mark.parametrize("lo,hi,count", [(0, 5037, 5), (0.3, 0.9, 5), (12, 13, 4), (-3, 7, 5), (0, 1, 5), (100, 100, 5), (0, 0.004, 4),
                                         (1e6, 9e6, 5), (5, 1, 5)])
def test_nice_ticks_cover_the_range_with_round_steps(lo, hi, count):
    t = charts.nice_ticks(lo, hi, count)
    a, b = min(lo, hi), max(lo, hi)
    assert t[0] <= a + 1e-9 and t[-1] >= b - 1e-9 and len(t) >= 2
    steps = {round(y - x, 9) for x, y in zip(t, t[1:])}
    assert len(steps) == 1
    step = steps.pop()
    mant = step / 10 ** math.floor(math.log10(step))
    assert any(abs(mant - m) < 1e-6 for m in (1, 2, 5, 10))
    assert len(t) <= count * 2 + 2


def test_nice_domain_anchors_at_zero():
    lo, hi, ticks = charts.nice_domain(120, 5037, 5, zero=True)
    assert lo == 0 and hi >= 5037 and ticks[0] == 0
    lo, hi, _ = charts.nice_domain(4100, 5037, 5, zero=False)
    assert lo > 0


def test_compact_labels():
    assert [charts.compact(v) for v in (0, 3, 250, 1000, 1200, 5000, 12500, 0.25, 0.5, 2.5, 99.5)] == \
        ["0", "3", "250", "1k", "1.2k", "5k", "12.5k", "0.25", "0.5", "2.5", "99.5"]
    assert charts.compact(None) == ""


def test_gaps_are_never_bridged():
    segs = charts.segments([(0, 1.0), (1, 2.0), (2, None), (3, 5.0), (4, None), (5, None), (6, 7.0), (7, 8.0)])
    assert segs == [[(0, 1.0), (1, 2.0)], [(3, 5.0)], [(6, 7.0), (7, 8.0)]]
    assert charts.path_d(segs) == "M0.0 1.0 L1.0 2.0 M6.0 7.0 L7.0 8.0"   # a lone point has no line
    assert charts.lone_points(segs) == [(3, 5.0)]
    assert charts.segments([(0, None), (1, float("nan"))]) == [] and charts.path_d([]) == ""
    assert charts.segments([(0, 1.0), (1, 2.0)]) == [[(0, 1.0), (1, 2.0)]]


def overlaps(ys, gap):
    s = sorted(ys)
    return any(b - a < gap - 1e-9 for a, b in zip(s, s[1:]))


@pytest.mark.parametrize("targets", [[10, 12, 14, 200], [50, 50, 50], [0, 1, 2, 3, 4, 5], [300, 299, 298], [10], [], [5, 100, 195],
                                     [190, 192, 195, 199, 200]])
def test_label_placement_avoids_collisions(targets):
    lo, hi, gap = 0, 200, 14
    out = charts.place_labels(targets, gap, lo, hi)
    assert len(out) == len(targets)
    assert not overlaps(out, gap) and all(lo - 1e-9 <= y <= hi + 1e-9 for y in out)
    order = sorted(range(len(targets)), key=lambda i: (targets[i], i))
    assert [out[i] for i in order] == sorted(out)           # nudging never swaps two labels
    for i, (t, y) in enumerate(zip(targets, out)):          # labels that already have room stay put
        if not any(abs(t - u) < gap for j, u in enumerate(targets) if j != i) and lo <= t <= hi:
            assert y == pytest.approx(t)


def test_label_placement_moves_as_little_as_needed():
    out = charts.place_labels([100, 100], 10, 0, 200)
    assert out == [pytest.approx(95), pytest.approx(105)]
    assert charts.place_labels([0, 0], 10, 0, 200) == [0, 10] and charts.place_labels([200, 200], 10, 0, 200) == [190, 200]
    with pytest.raises(ValueError):
        charts.place_labels([1, 2, 3, 4], 100, 0, 200)


def sample_series():
    return [{"series": 0, "label": "a", "points": {1: 800, 8: 2000, 16: 2600, 32: 3300, 64: 4100}},
            {"series": 1, "label": "b", "points": {1: 100, 8: 400, 16: None, 32: 900, 64: 910}},
            {"series": 2, "label": "c", "points": {1: None, 8: None, 16: None, 32: None, 64: 905}}]


def test_line_chart_geometry():
    c = charts.line_chart(sample_series(), [1, 8, 16, 32, 64], "agg_tps", width=700, height=300)
    p = c["plot"]
    assert p["left"] < p["right"] and p["top"] < p["bottom"] and p["right"] <= 700 and p["bottom"] <= 300
    assert [t["value"] for t in c["x_ticks"]] == [1, 8, 16, 32, 64]
    xs = [t["x"] for t in c["x_ticks"]]
    assert xs[0] == p["left"] and xs[-1] == p["right"]
    assert c["y_ticks"][0]["value"] == 0 and c["domain"]["y"][1] >= 4100
    a, b, only = c["series"]
    assert a["d"].count("M") == 1 and a["d"].count("L") == 4
    assert b["d"].count("M") == 2 and len(b["segments"]) == 2   # the missing c16 splits the line, nothing drawn across it
    assert only["d"] == "" and only["lone"] and len(only["dots"]) == 1
    # a value maps to the same pixel as the tick for the same value
    t = {x["value"]: x["y"] for x in c["y_ticks"]}
    mid = next(tt for tt in c["y_ticks"] if tt["value"] == 2000)
    assert mid["y"] == t[2000]
    ends = [s["end"]["y"] for s in c["series"] if s["end"]]
    assert not overlaps(ends, 16)   # b (910) and c (905) end 5 units apart and get pushed apart
    assert any(s["end"]["nudged"] for s in c["series"] if s["end"])
    assert c["empty"] is False


def test_line_chart_with_no_data():
    c = charts.line_chart([{"series": 0, "label": "x", "points": {1: None, 8: None}}], [1, 8], "agg_tps")
    assert c["empty"] is True and c["series"][0]["end"] is None and c["series"][0]["d"] == ""
    assert charts.line_chart([], [1, 8], "agg_tps")["series"] == []


def test_line_chart_single_point_and_flat_values():
    c = charts.line_chart([{"series": 0, "label": "x", "points": {64: 5}}], [1, 8, 16, 32, 64], "m")
    assert c["series"][0]["lone"] and c["domain"]["y"][1] >= 5
    flat = charts.line_chart([{"series": 0, "label": "x", "points": {1: 7, 8: 7}}], [1, 8], "m", zero=False)
    assert flat["series"][0]["d"]


def test_line_chart_has_no_styling():
    c = charts.line_chart(sample_series(), [1, 8, 16, 32, 64], "agg_tps")
    text = repr(c).lower()
    for word in ("color", "colour", "stroke", "fill", "#", "font", "px"):
        assert word not in text
