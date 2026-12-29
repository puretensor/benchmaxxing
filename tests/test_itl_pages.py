"""Inter-token latency is separate from the wait for the first token, including at zero and when unavailable."""
import re

from benchmaxxing.db import LATENCY_VERSION
from support import seed


def examples(ctx):
    seed(ctx.db, [
        dict(id="one", handle="ann", hf_id="lab/model", scenes={
            "c1": {"generated": 500}, "c8": {"generated": 8000}, "c64": {"token_timing": "chunk"},
        }),
        dict(id="two", handle="bob", hf_id="lab/other", scenes={
            "c8": {"generated": 8000}, "c64": {"generated": 64000},
        }),
    ])
    with ctx.db.tx() as c:
        c.executemany(
            "INSERT INTO scene_latency(run_id, scene, itl_p95_ms, itl_p99_ms, itl_intervals, version) VALUES(?,?,?,?,?,?)",
            [("one", "c1", 0.0, 1.3, 499, LATENCY_VERSION), ("one", "c8", 27.5, 39.0, 7992, LATENCY_VERSION),
             ("two", "c8", 33.1, 38.4, 7992, LATENCY_VERSION), ("two", "c64", 38.6, 64.1, 63936, LATENCY_VERSION)],
        )


def test_run_token_latency_for_each_load(client, ctx):
    examples(ctx)
    page = client.get("/run/one?scene=c8").text
    top = page.split('id="run-top"', 1)[1].split('class="rn-curves"', 1)[0]
    assert 'href="/method#itl"' in top and "Lower is better" in top and "7,992" in top
    assert "27.5 ms" in top and "39.0 ms" in top
    loads = page.split('id="run-loads"', 1)[1].split("</table>", 1)[0]
    assert "0.0 ms" in loads and "1.3 ms" in loads and "27.5 ms" in loads and "39.0 ms" in loads
    missing = client.get("/run/one?scene=c64").text.split('id="run-top"', 1)[1].split('class="rn-curves"', 1)[0]
    assert "Unavailable" in missing and "27.5 ms" not in missing
    assert "/method#itl" not in client.get("/run/one?capture=1").text


def test_compare_token_latency_defaults_to_visible_and_lower_is_better(client, ctx):
    examples(ctx)
    page = client.get("/compare?runs=one,two").text
    assert 'href="/method#itl"' in page
    for key, best in (("P95", "27.5"), ("P99", "38.4")):
        row = re.search(r'<tr class="m">\s*<th scope="row">Inter-token ' + key + r'\s*<span class="u">ms</span>.*?</tr>',
                        page.split('id="s-c8"')[1], re.S)
        assert row and f'<b>{best}</b> <span class="best">best</span>' in row.group()
    only_one = page.split('id="s-c64"')[1].split("</tbody>")[0]
    assert "38.6" in only_one and "64.1" in only_one
    assert "<b>38.6</b>" not in only_one and "<b>64.1</b>" not in only_one
