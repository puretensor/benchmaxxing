"""The JSON API. Paths, methods, parameters, status codes, messages and JSON shapes are the public contract."""
import asyncio
import hashlib
import json
import secrets
import sqlite3
import time

import anyio
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from . import __version__, bundles, queries, scoring
from .scoring import HANDLE, bmx, clean
from .web import cached_json, in_thread, not_modified, read_body, read_json

router = APIRouter()


def ctx_of(req: Request):
    return req.app.state.ctx


def client_ip(req):
    """The caller's address. nginx must set X-Real-IP to $remote_addr (overwrite, never append) and the app must listen
    on 127.0.0.1 only; BMX_TRUSTED_PROXIES (comma-separated peers) makes the app ignore the header from anyone else."""
    peer = req.client.host if req.client else "?"
    trusted = ctx_of(req).settings.trusted_proxies
    if trusted and peer not in trusted:
        return peer
    return req.headers.get("x-real-ip") or peer


def limit(req, key, n, window):
    if not ctx_of(req).limiter.allow(key, n, window):
        raise HTTPException(429, "too many requests, try again later")


def user_from(req):
    """Blocking (reads the database): async handlers call `await auth(req)`."""
    h = req.headers.get("authorization", "")
    if not h.startswith("Bearer bmx_"):
        raise HTTPException(401, "missing or malformed key: get one at https://benchmaxxing.io/submit")
    kh = hashlib.sha256(h[7:].strip().encode()).hexdigest()
    with ctx_of(req).db.read() as c:
        u = c.execute("SELECT * FROM users WHERE key_hash=?", (kh,)).fetchone()
    if not u:
        raise HTTPException(401, "unknown key")
    if u["banned"]:
        raise HTTPException(403, "this key is disabled")
    return u


async def auth(req):
    return await in_thread(user_from, req)


@router.api_route("/api/health", methods=["GET", "HEAD"])
def health(req: Request):
    ctx = ctx_of(req)
    try:
        with ctx.db.read() as c:
            runs = c.execute("SELECT COUNT(*) FROM runs WHERE hidden=0").fetchone()[0]
        ok = True
    except sqlite3.Error:
        runs, ok = None, False
    return JSONResponse({"ok": ok, "version": __version__, "suite": bmx.SUITE, "runs": runs},
                        status_code=200 if ok else 503, headers={"Cache-Control": "no-store"})


@router.get("/api/suite")
def get_suite(req: Request):
    return cached_json(req, ctx_of(req).suite.info(), 300)


@router.post("/api/keys")
async def new_key(req: Request):
    ctx = ctx_of(req)
    ip = client_ip(req)
    limit(req, "keytries:" + ip, 60, 86400)   # a generous ceiling on attempts, so typos and taken handles are free
    limit(req, "keys:" + ip, 5, 86400)        # five keys per address per day: only a key actually issued keeps its hit
    try:
        return await _new_key(req, ctx, ip)
    except HTTPException as e:
        if e.status_code in (400, 409, 413):
            ctx.limiter.refund("keys:" + ip)
        raise


async def _new_key(req, ctx, ip):
    body = await read_json(req, ctx.settings.max_json_body)
    h = body.get("handle")
    handle = (h if isinstance(h, str) else "").strip().lower()
    if not HANDLE.match(handle):
        raise HTTPException(400, "handle: 3 to 24 characters, a-z 0-9 _ -, starting with a letter or digit")
    key = "bmx_" + secrets.token_hex(20)
    row = (handle, hashlib.sha256(key.encode()).hexdigest(), time.time(), ctx.ip_hash(ip),
           clean(body.get("contact"), 120))

    def insert():
        with ctx.db.tx() as c:
            c.execute("INSERT INTO users(handle,key_hash,created,ip_hash,contact) VALUES(?,?,?,?,?)", row)
    try:
        await in_thread(insert)
    except sqlite3.IntegrityError:
        raise HTTPException(409, "that handle is taken")
    return {"handle": handle, "key": key}


@router.post("/api/challenge")
async def challenge(req: Request):
    ctx = ctx_of(req)
    u = await auth(req)
    limit(req, "ch:%d" % u["id"], 60, 86400)
    body = await read_json(req, ctx.settings.max_json_body, empty_ok=True)
    raw = body.get("scenes") or []
    if not isinstance(raw, list):
        raise HTTPException(400, "scenes must be a list")
    scenes = [s for s in raw if isinstance(s, str) and s in bmx.SCENES]
    cid, nonce = secrets.token_hex(8), secrets.token_hex(8)
    def insert():
        with ctx.db.tx() as c:
            c.execute("INSERT INTO challenges VALUES(?,?,?,?,?,0)", (cid, u["id"], nonce, json.dumps(scenes), time.time()))
    await in_thread(insert)
    return {"id": cid, "nonce": nonce, "expires_in_s": 12 * 3600}


def busy():
    return HTTPException(503, "the server is busy checking other runs, try again shortly", headers={"Retry-After": "30"})


@router.post("/api/runs")
async def submit(req: Request):
    ctx = ctx_of(req)
    u = await auth(req)
    s = ctx.settings
    key = "run:%d" % u["id"]
    limit(req, key, 30, 86400)
    # A turned-away request did no work, so it does not use up the day's allowance, and it is turned away before any
    # body is buffered: at most `body_slots` bundles are being received and `ingest_waiting_max` are queued.
    if ctx.ingest_waiting >= s.ingest_waiting_max or ctx.bodies_reading >= s.body_slots:
        ctx.limiter.refund(key)
        raise busy()
    ctx.bodies_reading += 1
    try:
        with anyio.fail_after(s.body_deadline_s):
            raw = await read_body(req, s.max_gz)
    except TimeoutError:
        raise HTTPException(408, "the request body took too long to arrive")
    finally:
        ctx.bodies_reading -= 1
    if ctx.ingest_lock is None:
        ctx.ingest_lock = asyncio.Lock()
    if ctx.ingest_waiting >= s.ingest_waiting_max:
        ctx.limiter.refund(key)
        raise busy()
    ctx.ingest_waiting += 1
    try:
        async with ctx.ingest_lock:  # one bundle in memory at a time: the process has a 400 MB budget
            try:
                return await anyio.to_thread.run_sync(bundles.ingest, ctx, u, raw)
            except bundles.BundleError as e:
                if e.body is not None:
                    return JSONResponse(e.body, status_code=e.status)
                raise HTTPException(e.status, e.detail, headers={"Retry-After": "30"} if e.status == 503 else None)
    finally:
        ctx.ingest_waiting -= 1


@router.get("/api/board")
def board(req: Request, scene: str = "c64", model: str = "", gpu: str = "", engine: str = "", sort: str = "agg_tps",
          status: str = "", best: int = 1, limit: int = 100):
    if scene not in bmx.SCENES:
        raise HTTPException(400, "unknown scene")
    data = ctx_of(req).snapshot.get()
    return cached_json(req, queries.api_board(data, scene, model, gpu, engine, sort, status, best, limit),
                       ctx_of(req).settings.api_max_age)


@router.get("/api/facets")
def facets(req: Request):
    with ctx_of(req).db.read() as c:
        f = {k: [r[0] for r in c.execute("SELECT DISTINCT %s FROM runs WHERE hidden=0 AND %s IS NOT NULL ORDER BY 1" % (k, k))]
             for k in ("hf_id", "gpu_name", "engine")}
        f["runs"] = c.execute("SELECT COUNT(*) FROM runs WHERE hidden=0").fetchone()[0]
        f["submitters"] = c.execute("SELECT COUNT(DISTINCT user_id) FROM runs WHERE hidden=0").fetchone()[0]
        f["tokens"] = sum(json.loads(r[0]).get("generated", 0) for r in
                          c.execute("SELECT s.metrics FROM scenes s JOIN runs r ON r.id=s.run_id WHERE r.hidden=0"))
    return cached_json(req, f, ctx_of(req).settings.api_max_age)


@router.get("/api/runs")
def recent(req: Request, limit: int = 20):
    with ctx_of(req).db.read() as c:
        rs = c.execute("SELECT r.*, u.handle FROM runs r JOIN users u ON u.id=r.user_id WHERE r.hidden=0 "
                       "ORDER BY r.created DESC LIMIT ?", (max(1, min(limit, 100)),)).fetchall()
        out = []
        for r in rs:
            d = queries.api_row(r)
            d["scenes"] = {s["scene"]: json.loads(s["metrics"]) | {"status": s["status"]}
                           for s in c.execute("SELECT * FROM scenes WHERE run_id=?", (r["id"],))}
            out.append(d)
    return cached_json(req, {"runs": out}, ctx_of(req).settings.api_max_age)


@router.get("/api/runs/{rid}")
def get_run(req: Request, rid: str):
    if not scoring.valid_id(rid):
        raise HTTPException(404, "no such run")
    with ctx_of(req).db.read() as c:
        r = c.execute("SELECT r.*, u.handle FROM runs r JOIN users u ON u.id=r.user_id WHERE r.id=?", (rid,)).fetchone()
        if not r or r["hidden"]:
            raise HTTPException(404, "no such run")
        d = queries.api_row(r)
        d["meta"] = json.loads(r["meta"]); d["checks"] = json.loads(r["checks"])
        d["scenes"] = {s["scene"]: json.loads(s["metrics"]) | {"status": s["status"], "title": bmx.SCENES[s["scene"]]["title"]}
                       for s in c.execute("SELECT * FROM scenes WHERE run_id=?", (rid,)) if s["scene"] in bmx.SCENES}
        d["flags"] = c.execute("SELECT COUNT(*) FROM flags WHERE run_id=?", (rid,)).fetchone()[0]
    return cached_json(req, d, ctx_of(req).settings.api_max_age)


def visible(ctx, rid):
    """A hidden run serves nothing: not its page data, its traces or its bundle."""
    if not scoring.valid_id(rid):
        return False
    with ctx.db.read() as c:
        r = c.execute("SELECT hidden FROM runs WHERE id=?", (rid,)).fetchone()
    return bool(r) and not r["hidden"]


def file_response(req, path, media_type, headers):
    """Serve a stored file with an ETag taken from its size and modification time (no hashing), or 304."""
    try:
        st = path.stat()
    except OSError:
        raise HTTPException(404)
    etag = '"%x-%x"' % (st.st_size, st.st_mtime_ns)
    headers = {**headers, "ETag": etag}
    if not_modified(req, etag):
        return Response(status_code=304, headers=headers)
    try:
        body = path.read_bytes()
    except OSError:
        raise HTTPException(404)
    return Response(body, media_type=media_type, headers=headers)


@router.get("/api/runs/{rid}/trace/{scene}")
def trace(req: Request, rid: str, scene: str):
    ctx = ctx_of(req)
    if not scoring.valid_id(rid) or scene not in bmx.SCENES or not visible(ctx, rid):
        raise HTTPException(404)
    return file_response(req, ctx.settings.traces_dir / ("%s.%s.json.gz" % (rid, scene)), "application/json",
                         {"Content-Encoding": "gzip", "Cache-Control": "public, max-age=31536000, immutable"})


@router.get("/api/runs/{rid}/bundle")
def bundle(req: Request, rid: str):
    ctx = ctx_of(req)
    if not scoring.valid_id(rid) or not visible(ctx, rid):
        raise HTTPException(404)
    return file_response(req, ctx.settings.bundles_dir / (rid + ".bmx.gz"), "application/gzip",
                         {"Content-Disposition": "attachment; filename=%s.bmx.gz" % rid,
                          "Cache-Control": "public, max-age=3600"})


@router.post("/api/runs/{rid}/flag")
async def flag(req: Request, rid: str):
    ctx = ctx_of(req)
    u = await auth(req)
    limit(req, "flag:%d" % u["id"], 20, 86400)
    body = await read_json(req, ctx.settings.max_json_body)
    reason = clean(body.get("reason"), 1000)

    def insert():
        if not visible(ctx, rid):
            raise HTTPException(404, "no such run")
        with ctx.db.tx() as c:
            c.execute("INSERT INTO flags VALUES(?,?,?,?)", (rid, u["id"], reason, time.time()))
    await in_thread(insert)
    return {"ok": True}
