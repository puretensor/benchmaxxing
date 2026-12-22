#!/usr/bin/env python3
"""Render site/og.png (1200x630, the link-preview image) from the board's real numbers.

    python3 tool/make_og.py --base http://127.0.0.1:8000 [--out site/og.png]

It reads the public JSON API of a running server (best run per setup at every load), draws the same ruler and
total-tok/s chart the board uses, in the site's own fonts, and screenshots it with Playwright (pip install playwright;
playwright install chromium). Run it again whenever the leader changes. Nothing else in the project needs Playwright.
"""
import argparse
import html
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOADS = [("c1", 1), ("c8", 8), ("c16", 16), ("c32", 32), ("c64", 64)]
INK, BG, GREY, MUTE, ACC, LINE = "#15171a", "#f4f4f1", "#7f858c", "#5f656c", "#d6411c", "#dcddd8"


def get(base, path):
    with urllib.request.urlopen(base.rstrip("/") + path, timeout=20) as r:
        return json.load(r)


def collect(base):
    board = get(base, "/api/board")["rows"]  # best run per setup at 64 agents, in rank order
    series = []
    for row in board:
        scenes = get(base, "/api/runs/" + row["id"])["scenes"]
        pts = {n: scenes[s]["agg_tps"] for s, n in LOADS if s in scenes and scenes[s].get("agg_tps")}
        series.append({"name": row["hf_id"].split("/")[-1], "quant": row["quant"], "pts": pts})
    return series


def build(series):
    W, H = 1200, 630
    x0, x1, yt, yb = 72, 870, 392, 560      # plot box
    xs = lambda n: x0 + (n - 1) / 63 * (x1 - x0)
    top = max(max(s["pts"].values()) for s in series if s["pts"]) * 1.06
    ys = lambda v: yb - v / top * (yb - yt)
    lead = series[0]
    out = []
    # wordmark: five-tick ruler above the name, as in the site header
    ticks = "".join(f'<line x1="{72 + i * 8}" x2="{72 + i * 8}" y1="{40 if i % 4 == 0 else 46}" y2="52" stroke="{INK}"/>' for i in range(25))
    out.append(ticks)
    out.append(f'<text x="72" y="84" class="wm">Benchmaxxing</text>')
    # ruler across the top of the chart, linear in agents like the board's
    ry = 340
    out.append(f'<line x1="{x0}" x2="{x1}" y1="{ry}" y2="{ry}" stroke="{INK}" stroke-width="1.5"/>')
    for n in range(1, 65):
        long_ = n in (1, 8, 16, 32, 64)
        out.append(f'<line x1="{xs(n):.1f}" x2="{xs(n):.1f}" y1="{ry}" y2="{ry + (18 if long_ else 8)}" stroke="{INK if long_ else GREY}" stroke-width="{2 if long_ else 1}"/>')
    for n in (1, 8, 16, 32, 64):
        anchor = "start" if n == 1 else "middle"
        out.append(f'<text x="{xs(n):.1f}" y="{ry - 14}" text-anchor="{anchor}" class="tick{" acc" if n == 64 else ""}">{n}</text>')
    out.append(f'<text x="{x1 + 40}" y="{ry - 14}" class="tick">agents at once</text>')
    # grid
    for frac in (0.5, 1.0):
        v = top * frac // 1000 * 1000 if frac < 1 else None
    step = 2000 if top > 4000 else 1000
    v = step
    while v < top:
        out.append(f'<line x1="{x0}" x2="{x1}" y1="{ys(v):.1f}" y2="{ys(v):.1f}" stroke="{LINE}"/>')
        out.append(f'<text x="{x0 - 10}" y="{ys(v) + 5:.1f}" text-anchor="end" class="yt">{v // 1000}k</text>')
        v += step
    out.append(f'<line x1="{x0}" x2="{x1}" y1="{yb}" y2="{yb}" stroke="{GREY}"/>')
    # lines: grey first, leader last so it sits on top
    for s in reversed(series):
        pts = sorted(s["pts"].items())
        if len(pts) < 2:
            continue
        d = " ".join(("M" if i == 0 else "L") + f"{xs(n):.1f},{ys(v):.1f}" for i, (n, v) in enumerate(pts))
        first = s is lead
        out.append(f'<path d="{d}" fill="none" stroke="{INK if first else GREY}" stroke-width="{4 if first else 1.5}" stroke-linejoin="round" stroke-linecap="round"/>')
        if first:
            for n, v in pts:
                out.append(f'<circle cx="{xs(n):.1f}" cy="{ys(v):.1f}" r="5" fill="{INK}"/>')
    # reading line at 64 agents
    out.append(f'<line x1="{xs(64)}" x2="{xs(64)}" y1="{ry}" y2="{yb}" stroke="{ACC}" stroke-width="3"/>')
    peak = lead["pts"].get(64)
    if peak:
        out.append(f'<text x="{x1 + 16}" y="{ys(peak) - 6:.1f}" class="lead">{peak:,.0f} tok/s</text>')
        out.append(f'<text x="{x1 + 16}" y="{ys(peak) + 18:.1f}" class="leadn">{html.escape(lead["name"])}</text>')
    caption = "Total tokens per second against agents at once, one line per setup."   # no counts: they go stale
    out.append(f'<text x="72" y="600" class="cap">{caption}</text>')
    head = ["Open speed tests of local LLM servers,", "from 1 to 64 agents at once."]
    out.append(f'<text x="72" y="190" class="h">{head[0]}</text><text x="72" y="254" class="h">{head[1]}</text>')
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">{"".join(out)}</svg>'
    fonts = ROOT / "site" / "fonts"
    css = f"""@font-face{{font-family:"Hanken Grotesk";src:url("file://{fonts}/hanken-grotesk-var.woff2");font-weight:100 900}}
body{{margin:0;background:{BG}}} svg{{display:block;font-family:"Hanken Grotesk",sans-serif;font-variant-numeric:tabular-nums lining-nums}}
.wm{{font-size:30px;font-weight:680;letter-spacing:-.6px;fill:{INK}}} .h{{font-size:54px;font-weight:360;letter-spacing:-1.2px;fill:{INK}}}
.tick{{font-size:20px;font-weight:520;fill:{MUTE}}} .tick.acc{{fill:#b0300d;font-weight:700}} .yt{{font-size:16px;fill:{MUTE}}}
.lead{{font-size:30px;font-weight:700;fill:{INK}}} .leadn{{font-size:17px;fill:{MUTE}}} .cap{{font-size:19px;fill:{MUTE}}}"""
    return f"<!doctype html><meta charset=utf-8><style>{css}</style>{svg}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--out", default=str(ROOT / "site" / "og.png"))
    a = ap.parse_args()
    a.out = str(Path(a.out).resolve())
    page = build(collect(a.base))
    tmp = Path(a.out).with_suffix(".html")
    tmp.write_text(page, encoding="utf-8")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1200, "height": 630})
        pg.goto("file://" + str(tmp))
        pg.evaluate("document.fonts.ready")
        pg.wait_for_timeout(300)
        pg.screenshot(path=a.out, clip={"x": 0, "y": 0, "width": 1200, "height": 630})
        b.close()
    tmp.unlink()
    print("wrote", a.out)


if __name__ == "__main__":
    main()
