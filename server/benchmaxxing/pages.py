"""HTML routes. Every query parameter is read leniently: a bad value falls back to the default and the page still
renders. The templates receive plain dicts from queries.py plus server-drawn chart geometry from charts.py."""
import hashlib
import re
import time
from pathlib import Path
from urllib.parse import urlencode

import jinja2
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from markupsafe import Markup, escape

from . import __version__, charts, content, eval_charts, evals, fmt, frontier, queries, scoring
from . import suite as su
from .web import cached

router = APIRouter()

THEME_FILE = "theme_inline.js"
CHART_METRICS = ("agg_tps", "per_agent_tps", "ttft_median_s", "tok_per_joule")
# The header menu, in order. The 404 page lists the same entries with the same names.
NAV = [("Speed board", "/board", "board"), ("Model evaluations", "/evaluations", "evaluations"), ("Method", "/method", "method"),
       ("Submit a run", "/submit", "submit"), ("GitHub", content.REPO_URL, "")]
LEGACY = {"/index.html": "/", "/board.html": "/board", "/method.html": "/method", "/submit.html": "/submit",
          "/results": "/evaluations", "/results.html": "/evaluations", "/run.html": "/board"}


# ---------------------------------------------------------------- templates
ASSET_DIRS = ("css", "js", "fonts", "img")


class Assets:
    """asset('js/site.js') -> '/static/v-<8 hex>/js/site.js'. The 8 hex digits are a digest over the names and bytes of every
    file under site/css, js, fonts and img, so any change to any asset gives every asset a new URL. Relative imports in
    modules and relative url()s in stylesheets resolve under the same versioned prefix, so a CDN can never pair a new page
    with a stale module. The digest is re-checked at most once a second, from file size and mtime."""

    def __init__(self, root):
        self.root = Path(root)
        self._stamp, self._digest, self._checked = None, "", 0.0

    def _files(self):
        for d in ASSET_DIRS:
            base = self.root / d
            if base.is_dir():
                yield from sorted(p for p in base.rglob("*") if p.is_file())

    def version(self):
        now = time.monotonic()
        if self._stamp is not None and now - self._checked < 1.0:
            return self._digest
        self._checked = now
        files = list(self._files())
        try:
            stamp = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in files)
        except OSError:
            return self._digest
        if stamp != self._stamp:
            h = hashlib.sha256()
            for p in files:
                h.update(p.relative_to(self.root).as_posix().encode() + b"\0" + p.read_bytes() + b"\0")
            self._stamp, self._digest = stamp, h.hexdigest()[:8]
        return self._digest

    def __call__(self, name):
        name = str(name).lstrip("/")
        try:
            p = (self.root / name).resolve()
            if self.root.resolve() not in p.parents or not p.is_file():
                return "/static/" + name
        except OSError:
            return "/static/" + name
        return "/static/v-%s/%s" % (self.version(), name)


def qs(base, **params):
    """base + '?' + the params that are set (not None, '' or False); True becomes 1."""
    p = [(k, "1" if v is True else v) for k, v in params.items() if v not in (None, "", False)]
    return base + ("?" + urlencode(p) if p else "")


def flag_code(text):
    """Escaped text with every --option in a no-break <code>, so a flag is never split across two lines."""
    return Markup(re.sub(r"(--[a-z][a-z0-9-]*)", r'<code class="nb">\1</code>', str(escape(text))))


def no_break(text):
    """Escaped text in which a hyphenated name that must stay whole (Max-Q) never breaks at its hyphen."""
    return Markup(str(escape(text)).replace("Max-Q", '<span class="nb">Max-Q</span>'))


def make_env(settings, assets):
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(settings.templates)), autoescape=True,
                             undefined=jinja2.StrictUndefined, auto_reload=settings.dev, trim_blocks=True, lstrip_blocks=True)
    theme = (settings.templates / THEME_FILE).read_text(encoding="utf-8").strip()
    env.globals.update(asset=assets, theme_script=Markup(theme), site_url=settings.site_url, version=__version__,
                       nav=NAV, ev=eval_charts, qs=qs, scene_order=su.SCENE_ORDER, scene_short=su.SCENE_SHORT,
                       stop_pos=su.stop_pos)
    env.filters.update(num=fmt.num, metric=lambda v, key: fmt.metric(key, v),
                       metric_unit=lambda v, key: fmt.metric_with_unit(key, v), ago=fmt.ago, date=fmt.date,
                       iso=fmt.iso, compact=charts.compact, shown=lambda v, key: fmt.short_value(key, v), gpu=fmt.gpu_display, flagcode=flag_code, nb=no_break, pct=lambda v, d=0: "–" if v is None else f"{v * 100:.{d}f}%")
    return env, "sha256-" + __import__("base64").b64encode(hashlib.sha256(theme.encode()).digest()).decode()


def csp(theme_hash):
    return "; ".join([
        "default-src 'self'", "script-src 'self' '%s'" % theme_hash, "style-src 'self'", "style-src-attr 'unsafe-inline'",
        "img-src 'self' data:", "font-src 'self'", "connect-src 'self'", "media-src 'self'", "object-src 'none'",
        "base-uri 'none'", "form-action 'self'", "frame-ancestors 'none'"])


class SecurityHeaders:
    """ASGI middleware: nosniff on everything, the full set and the content security policy on HTML."""

    def __init__(self, app, policy):
        self.app, self.policy = app, policy

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def wrapped(message):
            if message["type"] == "http.response.start":
                h = message.setdefault("headers", [])
                names = {k.lower() for k, _ in h}
                add = [(b"x-content-type-options", b"nosniff")]
                if any(k.lower() == b"content-type" and v.startswith(b"text/html") for k, v in h):
                    add += [(b"content-security-policy", self.policy.encode()),
                            (b"referrer-policy", b"strict-origin-when-cross-origin"), (b"x-frame-options", b"DENY"),
                            (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), interest-cohort=()"),
                            (b"cross-origin-opener-policy", b"same-origin")]
                h.extend(x for x in add if x[0] not in names)
            await send(message)
        await self.app(scope, receive, wrapped)


# ---------------------------------------------------------------- lenient parameters
def param(req, name, maxlen=200):
    v = req.query_params.get(name)
    return re.sub(r"[\x00-\x1f\x7f]", "", v).strip()[:maxlen] if isinstance(v, str) else ""


def pick(v, allowed, default):
    return v if v in allowed else default


def flag_param(req, name):
    return param(req, name, 8).lower() in ("1", "true", "yes", "on")


def page_meta(req, ctx, title, description, path, nav=None, og_title=None, robots=None, params=None):
    canonical = ctx.settings.site_url + qs(path, **(params or {}))
    return {"title": title, "description": description, "canonical": canonical, "nav": nav, "robots": robots,
            "og": {"type": "website", "title": og_title or title, "description": description, "url": canonical,
                   "image": ctx.settings.site_url + "/og.png"}, "twitter_card": "summary_large_image"}


def respond(req, name, context, status=200, max_age=None):
    ctx = req.app.state.ctx
    snap = ctx.snapshot.get()
    context.setdefault("site_stats", {"runs": len(snap.runs), "tokens": snap.tokens, "submitters": snap.submitters})
    body = req.app.state.jinja.get_template(name).render(**context)
    resp = HTMLResponse(body, status_code=status)
    if status != 200:
        resp.headers["Cache-Control"] = "no-store"
        return resp
    return cached(req, resp, ctx.settings.page_max_age if max_age is None else max_age)


# ---------------------------------------------------------------- chart builders
def points_of(series_item, key):
    return {c["agents"]: c[key] for c in series_item["curve"] if c["agents"] and c["scene"] in su.AGENT_SCENES}


BOARD_LINES = 60        # lines on the board chart: the leaders are named (queries.CHART_SERIES of them), the rest are hairlines
RUN_CHART_H = 180       # plot height of the three small charts on a run page (CSS px; the template stretches it)
BOARD_PAGE = 50         # table rows before "Show more"
SORT_METRIC = queries.SORT_FIELDS
LOG_METRICS = ("per_agent_tps", "ttft_median_s")


def scaling_chart(series, key, lines=BOARD_LINES, labelled=queries.CHART_SERIES, height=300, agent_scenes=None):
    """Stretchable geometry for the template macro scale_chart: the same lines drawn in a 1000 x `height` box (height = the plot height in CSS pixels on desktop) with no
    margins, so the SVG can be stretched over a plot area of any width (ruler and chart stay aligned, type is HTML and
    never scales). Returns {linear, ordinal}: x proportional to agents (linear up to 64, log2 when high-concurrency loads
    are shown) and all stops evenly spaced (phones). y is log for the per-agent and first-token metrics, linear from 0
    otherwise. `series` are {series, run_id, label, title, curve, is_self?} as in view.chart_series; only the first
    `labelled` get spread labels."""
    series = series[:lines]
    items = [{"series": s["series"], "label": s["label"], "points": points_of(s, key)} for s in series]
    xs = sorted({su.SCENES[s]["streams"] for s in (agent_scenes or su.CORE_AGENT_SCENES)})
    desktop_kind = "log2" if max(xs) > 64 else "linear"
    kw = dict(width=1000, height=height, margin={"left": 0, "right": 0, "top": 10, "bottom": 10}, label_room=0,
              label_gap=17, y_kind="log" if key in LOG_METRICS else "linear", label_limit=labelled)
    out = {}
    for slot, kind in (("linear", desktop_kind), ("ordinal", "ordinal")):
        c = charts.line_chart(items, xs, key, x_kind=kind, **kw)
        for o, s in zip(c["series"], series):
            o["run_id"], o["title"], o["is_self"] = s["run_id"], s["title"], s.get("is_self", False)
        c["label"] = queries.CHART_METRICS[key]
        out[slot] = c
    return out


def board_chart(rows, key, agent_scenes=None):
    return scaling_chart([{"series": i, "run_id": r["id"], "label": r["short_label"], "title": r["label"], "curve": r["curve"]}
                          for i, r in enumerate(rows[:BOARD_LINES])], key, agent_scenes=agent_scenes)


def rank_cells(rows, field, higher, scenes=None):
    """For each row, its rank on `field` at every shown load among the rows shown: {scene: rank or None}, competition ranking."""
    sids = scenes or su.SCENE_ORDER
    cols = {}
    for sid in sids:
        vals = [next((c[field] for c in r["curve"] if c["scene"] == sid and c["present"]), None) for r in rows]
        cols[sid] = queries.competition_ranks(vals, higher)
    for i, r in enumerate(rows):
        r["ranks"] = {sid: cols[sid][i] for sid in sids}
        r["ranks"][r["scene"]] = r["rank"]


# ---------------------------------------------------------------- pages
def board_page(req, home):
    ctx = req.app.state.ctx
    data = ctx.snapshot.get()
    scene = pick(param(req, "scene", 12), su.SCENES, queries.DEFAULT_SCENE)
    sort = pick(param(req, "sort", 20), queries.SORT_ORDER, queries.DEFAULT_SORT)
    m = pick(param(req, "m", 20), queries.CURVE_KEYS, SORT_METRIC[sort])   # the chart follows the sort unless asked otherwise
    asked = {"model": param(req, "model"), "gpu": param(req, "gpu"), "engine": param(req, "engine")}
    f = {"model": pick(asked["model"], data.facet_values("hf_id"), ""),
         "gpu": pick(asked["gpu"], data.facet_values("gpu_name"), ""),
         "engine": pick(asked["engine"], data.facet_values("engine"), ""),
         "status": "verified" if flag_param(req, "verified") else ""}
    # a filter value no run has is not applied; say so rather than showing everything under an "Any" select
    unknown = [{"name": k, "value": v[:60]} for k, v in asked.items() if v and not f[k]]
    q = param(req, "q", 100)
    best = not flag_param(req, "all")
    path = "/" if home else "/board"
    view = queries.board_view(data, scene, sort, f, best, q, m, path=path)
    # No filter is set but this load has no runs (a data set with only c1 and c8, say): show the busiest load that has
    # some, and say so, rather than an empty board that blames filters nobody set.
    fallback = elsewhere = None
    if view["empty"] and not (f["model"] or f["gpu"] or f["engine"] or f["status"] or q):
        have = [sid for sid in su.SCENE_ORDER if data.scene_rows[sid]]
        if have:
            alt = max(have, key=lambda sid: (sid in su.AGENT_SCENES, su.SCENES[sid]["streams"]))
            if param(req, "scene") in su.SCENES:   # asked for by name: honour it, and point at what there is
                elsewhere = {"asked": su.scene_info(scene), "shown": su.scene_info(alt),
                             "url": queries.board_url(path, scene=alt, sort=sort, best=best, m=m)}
            else:
                fallback = {"asked": su.scene_info(scene), "shown": su.scene_info(alt)}
                scene = alt
                view = queries.board_view(data, scene, sort, f, best, q, m, path=path)
    lim = param(req, "limit", 4)
    limit = min(500, max(BOARD_PAGE, int(lim))) if lim.isascii() and lim.isdigit() else BOARD_PAGE
    rows = view["rows"]
    if m in queries.ITL_KEYS:
        rows = [r for r in rows if r["metrics"][m] is not None]
    bchart = board_chart(rows, m, view["agent_scenes"])
    rank_cells(view["rows"], view["sort"]["field"], view["sort"]["higher_is_better"], [s["id"] for s in view["scenes"]])
    mv = queries.method_view(ctx.suite, ctx.settings)
    selected_agents = su.SCENES[scene]["streams"] if scene in su.AGENT_SCENES else None
    title = ("Benchmaxxing \u00b7 Open inference benchmarks" if home else "Leaderboard \u00b7 Benchmaxxing")
    desc = ("Compare LLM inference performance across hardware. Replay public token traces for up to 1,024 simultaneous agents."
            if home else "Inference leaderboard: total and per-agent throughput, first-token latency, long-context reading "
                         "and energy, computed from full token traces.")
    page = page_meta(req, ctx, title, desc, path, "board",
                     params={"scene": scene if scene != queries.DEFAULT_SCENE else None})
    # The home page says that the evaluations exist. The first main study is the newest. A broken data file only drops the strip.
    ev = ctx.evals.get()[0] if home else None
    return respond(req, "board.html", {"page": page, "view": view, "is_home": home, "study": ev["index"]["main"][0] if ev else None,
                                       "study_count": len(ev["studies"]) if ev else 0, "board_chart": bchart, "labelled": queries.CHART_SERIES,
                                       "sort_metric": SORT_METRIC, "itl_keys": queries.ITL_KEYS,
                                       "at_agents": selected_agents, "fallback": fallback, "elsewhere": elsewhere, "unknown_filters": unknown,
                                       "limit": limit, "page_size": BOARD_PAGE, "replay": view["leader"] if home else None, "capture": False,
                                       "how_checked": {"intro": mv["checks_intro"], "hard": mv["hard_checks"],
                                                       "soft": mv["soft_checks"], "cannot": mv["cannot"]}})


@router.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def home(req: Request):
    if req.app.state.ctx.settings.frontier_sha256:
        # Keep existing filtered speed-board bookmarks and incoming campaign links working.
        speed = {"scene", "sort", "m", "model", "gpu", "engine", "verified", "q", "all", "limit"}
        if speed.intersection(req.query_params):
            return RedirectResponse("/board?" + req.url.query, status_code=307)
        return evaluations(req)
    return board_page(req, True)


@router.api_route("/board", methods=["GET", "HEAD"], include_in_schema=False)
def board(req: Request):
    return board_page(req, False)


@router.api_route("/run/{rid}", methods=["GET", "HEAD"], include_in_schema=False)
def run_page(req: Request, rid: str):
    ctx = req.app.state.ctx
    data = ctx.snapshot.get()
    scene = param(req, "scene", 12)
    with ctx.db.read() as conn:
        view = queries.run_view(data, conn, rid, scene if scene in su.SCENES else None)
    if view is None:
        return not_found(req)
    r, sel, headline = view["run"], view["scene"]["id"], view["headline"]
    top = {h["key"]: h for h in headline}
    desc = "%s's run of %s%s on %s with %s." % (r["handle"], r["hf_id"], " (%s)" % r["quant"] if r["quant"] else "",
                                                 r["hardware_text"], r["engine"] or "an unnamed engine")
    if "agg_tps" in top and top["agg_tps"]["value"] is not None:
        desc += " At %s: %s total, %s per agent, first token %s." % (
            view["scene"]["title"], top["agg_tps"]["text_with_unit"], top["per_agent_tps"]["text_with_unit"],
            top["ttft_median_s"]["text_with_unit"])
    title = "%s%s on %s \u00b7 Benchmaxxing" % (r["model_name"], " " + r["quant"] if r["quant"] else "", r["hardware_full"])
    page = page_meta(req, ctx, title, desc, "/run/" + rid, "run", og_title=title,
                     params={"scene": sel if sel != queries.DEFAULT_SCENE else None})
    page["og"]["type"] = "article"
    capture = flag_param(req, "capture")
    sc = {k: scaling_chart(view["chart_series"], k, height=RUN_CHART_H, labelled=0, agent_scenes=view["chart_agent_scenes"])
          for k in ("agg_tps", "per_agent_tps", "ttft_median_s")}
    at = su.SCENES[sel]["streams"] if sel in su.AGENT_SCENES else None
    return respond(req, "run.html", {"page": page, "view": view, "sc": sc, "at_agents": at, "capture": capture})


@router.api_route("/compare", methods=["GET", "HEAD"], include_in_schema=False)
def compare(req: Request):
    ctx = req.app.state.ctx
    ids = [i for i in (x.strip() for x in param(req, "runs", 400).split(",")) if scoring.valid_id(i)]
    data = ctx.snapshot.get()
    with ctx.db.read() as conn:
        view = queries.compare_view(data, conn, ids)
    page = page_meta(req, ctx, "Compare runs \u00b7 Benchmaxxing",
                     "Overlaid scaling curves and a side-by-side table for up to four runs.", "/compare", "compare",
                     params={"runs": ",".join(h["id"] for h in view["runs"])})
    sc = {k: scaling_chart(view["chart_series"], k, height=210, labelled=4, agent_scenes=view["chart_agent_scenes"]) for k in CHART_METRICS}
    return respond(req, "compare.html", {"page": page, "view": view, "sc": sc, "capture": False})


@router.api_route("/submit", methods=["GET", "HEAD"], include_in_schema=False)
def submit(req: Request):
    ctx = req.app.state.ctx
    b = {}
    base = param(req, "base", 200)
    if re.fullmatch(r"https?://[A-Za-z0-9._:\[\]-]+(/[A-Za-z0-9._~%/-]*)?", base):
        b["base"] = base.rstrip("/")
    hf = param(req, "hf_id", 200)
    if scoring.HF_ID.match(hf):
        b["hf_id"] = hf
    quant = param(req, "quant", 40)
    if re.fullmatch(r"[A-Za-z0-9._+ -]{1,40}", quant):
        b["quant"] = quant
    engine = param(req, "engine", 20)
    if engine in {e["id"] for e in queries.content.ENGINES}:
        b["engine"] = engine
    raw_scenes = ",".join(re.sub(r"[\x00-\x1f\x7f]", "", v)[:100] for v in req.query_params.getlist("scenes")[:12])   # ?scenes=c1,c8 or one per checkbox
    b["scenes"] = queries.parse_scene_list(raw_scenes[:200])
    cmd = param(req, "command", 300)
    if cmd:
        b["command"] = cmd
    gpu = param(req, "gpu_name", 80)
    if gpu:
        b["gpu_name"] = gpu
        for k in ("gpu_count", "vram_gb"):
            v = param(req, k, 5)
            b[k] = int(v) if v.isascii() and v.isdigit() and 0 < int(v) <= 1024 else 0
    view = queries.submit_view(ctx.suite, ctx.settings, b)
    page = page_meta(req, ctx, "Submit a run \u00b7 Benchmaxxing",
                     "Run the Benchmaxxing suite on your own inference server and put the result on the leaderboard.",
                     "/submit", "submit")
    return respond(req, "submit.html", {"page": page, "view": view, "capture": False})


@router.api_route("/method", methods=["GET", "HEAD"], include_in_schema=False)
def method(req: Request):
    ctx = req.app.state.ctx
    page = page_meta(req, ctx, "Method \u00b7 Benchmaxxing", "How Benchmaxxing runs are recorded, checked and scored.",
                     "/method", "method")
    return respond(req, "method.html", {"page": page, "view": queries.method_view(ctx.suite, ctx.settings), "capture": False})


def evals_or_503(req):
    view, error = req.app.state.ctx.evals.get()
    if error:
        resp = Response("Model evaluations are not available: %s\n" % error, status_code=503, media_type="text/plain; charset=utf-8")
        resp.headers["Cache-Control"] = "no-store"
        return None, resp
    return view, None


def frontier_view(ctx):
    try:
        return frontier.load(ctx.settings)
    except (OSError, ValueError, TypeError, RecursionError):
        return None


@router.api_route("/evaluations", methods=["GET", "HEAD"], include_in_schema=False)
def evaluations(req: Request):
    ctx = req.app.state.ctx
    board = frontier_view(ctx)
    if ctx.settings.frontier_sha256 and board is None:
        return Response("Frontier data could not be verified.", status_code=503, headers={"Cache-Control": "no-store"})
    if req.query_params.get("download") == "csv":
        if not board:
            return not_found(req, 404, "No Frontier data available.")
        return Response(frontier.export_csv(board), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="frontier.csv"', "Cache-Control": "no-store"})
    view, err = evals_or_503(req)
    if err and not board:
        return err
    page = page_meta(req, ctx, "Model evaluations · Benchmaxxing",
                     "Explore first-pass accuracy, output limits and results by domain across two PTBench Frontier tests."
                     if board else "Explore Benchmaxxing model evaluations, methods and study data.",
                     "/" if board else "/evaluations", "evaluations")
    return respond(req, "eval_index.html", {"page": page, "view": view["index"] if view else None,
                                           "board": board, "capture": False})


@router.api_route("/evaluations/{name}", methods=["GET", "HEAD"], include_in_schema=False)
def evaluation(req: Request, name: str):
    ctx = req.app.state.ctx
    view, err = evals_or_503(req)
    if err:
        return err
    sid, dot, ext = name.partition(".")
    if sid not in view["studies"] or (dot and ext not in ("json", "csv")):
        return not_found(req)
    if ext == "json":
        return cached(req, Response(view["raw"][sid], media_type="application/json"), ctx.settings.page_max_age)
    if ext == "csv":
        return cached(req, Response(view["csv"][sid].encode("utf-8"), media_type="text/csv; charset=utf-8"), ctx.settings.page_max_age,
                      {"Content-Disposition": 'attachment; filename="%s.csv"' % sid})
    study = view["studies"][sid]
    cmp = evals.compare(study, param(req, "a", 80), param(req, "b", 80)) if study["compare"] else None
    page = page_meta(req, ctx, study["title"], study["description"], study["path"], "evaluations")
    page["og"]["type"] = "article"
    return respond(req, "eval_study.html", {"page": page, "study": study, "cmp": cmp, "capture": False})


def legacy(target):
    def go(req: Request):
        return RedirectResponse(target + (("?" + req.url.query) if req.url.query else ""), status_code=301)
    return go


for _old, _new in LEGACY.items():
    router.add_api_route(_old, legacy(_new), methods=["GET", "HEAD"], include_in_schema=False)


def not_found(req, status=404, message=None):
    ctx = req.app.state.ctx
    page = page_meta(req, ctx, "Page not found \u00b7 Benchmaxxing", "That page does not exist.", "/", None, robots="noindex")
    page["canonical"] = None
    data = ctx.snapshot.get()
    recent = [queries.run_head(r) for r in data.runs[:3]]
    return respond(req, "404.html", {"page": page, "status": status, "message": message or "That page does not exist.",
                                     "recent_runs": recent, "capture": False,
                                     "links": [{"text": t, "url": u} for t, u, _ in NAV]}, status=status)
