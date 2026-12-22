import pytest

from benchmaxxing import charts, pages


def test_log_ticks_are_1_2_5_and_cover_the_range():
    assert charts.log_ticks(27.5, 869.3) == [20, 50, 100, 200, 500, 1000]
    assert charts.log_ticks(0.0273, 0.61) == [0.02, 0.05, 0.1, 0.2, 0.5, 1]
    assert charts.log_ticks(100, 100)[0] <= 100 <= charts.log_ticks(100, 100)[-1]
    with pytest.raises(ValueError):
        charts.log_ticks(0, 5)


def series(vals, n=0):
    return {"series": n, "label": "s%d" % n, "points": dict(zip([1, 8, 16, 32, 64], vals))}


def test_log_y_and_ordinal_x():
    c = charts.line_chart([series([800, 300, 150, 90, 40])], [1, 8, 16, 32, 64], "per_agent_tps", width=1000, height=340,
                          margin={"left": 0, "right": 0, "top": 10, "bottom": 10}, label_room=0, x_kind="ordinal", y_kind="log")
    assert [t["x"] for t in c["x_ticks"]] == [0, 250, 500, 750, 1000]
    ys = [t["y"] for t in c["y_ticks"]]
    assert ys[0] == 330 and ys[-1] == 10 and c["domain"]["y_kind"] == "log"
    d = c["series"][0]["dots"]
    assert 10 <= min(x["y"] for x in d) and max(x["y"] for x in d) <= 330 and d[0]["y"] < d[-1]["y"]


def test_linear_x_is_proportional_and_gaps_stay_gaps():
    c = charts.line_chart([series([800, None, 150, 90, 40])], [1, 8, 16, 32, 64], "agg_tps", width=1000, height=340,
                          margin={"left": 0, "right": 0, "top": 10, "bottom": 10}, label_room=0, x_kind="linear")
    assert [round(t["x"]) for t in c["x_ticks"]] == [0, 111, 238, 492, 1000]
    assert c["series"][0]["d"].count("M") == 1 and c["series"][0]["lone"] == [(0.0, c["series"][0]["lone"][0][1])]


def test_label_limit_keeps_extra_series_unspread():
    s = [series([5, 5, 5, 5, 5 + i * 0.001], i) for i in range(12)]
    c = charts.line_chart(s, [1, 8, 16, 32, 64], "agg_tps", width=1000, height=340, label_room=0, label_limit=8)
    assert all(o["end"]["nudged"] is False for o in c["series"][8:])
