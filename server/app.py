"""benchmaxxing.io API. Accepts bmx run bundles, checks them, computes every metric from the raw token trace.

Run: BMX_DATA=./data BMX_SITE=../site BMX_ADMIN_TOKEN=<random secret> uvicorn app:app
"""
import gzip
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import statistics
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response

import bmx  # the public tool: suite definition and prompt builder, one source of truth

DATA = Path(os.environ.get("BMX_DATA", "./data"))
SITE = Path(os.environ.get("BMX_SITE", "../site"))
ADMIN = os.environ.get("BMX_ADMIN_TOKEN", "")
MAX_GZ = 30 * 1024 * 1024
MAX_RAW = 200 * 1024 * 1024
DATA.mkdir(parents=True, exist_ok=True)
(DATA / "bundles").mkdir(exist_ok=True)
(DATA / "traces").mkdir(exist_ok=True)
CORPUS_PATH = SITE / "suite" / "bmx-suite-1-corpus.txt"
TOOL_PATH = SITE / "bmx.py"
HANDLE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,23}$")
HF_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}/[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def db():
    c = sqlite3.connect(DATA / "bmx.sqlite3", timeout=30)
    c.row_factory = sqlite3.Row
    return c


with db() as c:
    c.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, handle TEXT UNIQUE, key_hash TEXT UNIQUE, created REAL,
        ip_hash TEXT, contact TEXT, banned INTEGER DEFAULT 0, verified_org TEXT);
    CREATE TABLE IF NOT EXISTS challenges(id TEXT PRIMARY KEY, user_id INTEGER, nonce TEXT, scenes TEXT, created REAL,
        used INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, user_id INTEGER, created REAL, status TEXT, hidden INTEGER DEFAULT 0,
        hf_id TEXT, quant TEXT, engine TEXT, engine_version TEXT, hardware TEXT, gpu_name TEXT, gpu_count INTEGER,
        meta TEXT, checks TEXT);
    CREATE TABLE IF NOT EXISTS scenes(run_id TEXT, scene TEXT, metrics TEXT, status TEXT, PRIMARY KEY(run_id, scene));
    CREATE TABLE IF NOT EXISTS flags(run_id TEXT, user_id INTEGER, reason TEXT, created REAL);
    CREATE INDEX IF NOT EXISTS scenes_scene ON scenes(scene);
    """)

_CORPUS = None


def corpus():
    global _CORPUS
    if _CORPUS is None:
        _CORPUS = CORPUS_PATH.read_text(encoding="utf-8")
    return _CORPUS


def fsha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


SUITE_INFO = None


def suite_info():
    global SUITE_INFO
    if SUITE_INFO is None:
        SUITE_INFO = {"version": bmx.SUITE, "scenes": bmx.SCENES, "corpus_url": "/suite/bmx-suite-1-corpus.txt",
                      "corpus_sha256": fsha(CORPUS_PATH), "corpus_bytes": CORPUS_PATH.stat().st_size,
                      "tool_url": "/bmx.py", "tool_version": bmx.VERSION,
                      "tool_sha256": fsha(TOOL_PATH) if TOOL_PATH.exists() else None}
    return SUITE_INFO


# ---------- small helpers ----------
_rate = defaultdict(deque)


def ratelimit(key, n, window):
    q = _rate[key]; now = time.time()
    while q and q[0] < now - window:
        q.popleft()
    if len(q) >= n:
        raise HTTPException(429, "too many requests, try again later")
    q.append(now)


def client_ip(req):
    return req.headers.get("x-real-ip") or (req.client.host if req.client else "?")


def ip_hash(req):
    # keyed with a server secret, so stored hashes can't be reversed by hashing all IPv4 addresses
    return hmac.new((os.environ.get("BMX_IP_SALT") or ADMIN or "dev").encode(), client_ip(req).encode(), "sha256").hexdigest()[:24]


def user_from(req):
    h = req.headers.get("authorization", "")
    if not h.startswith("Bearer bmx_"):
        raise HTTPException(401, "missing or malformed key: get one at https://benchmaxxing.io/submit")
    kh = hashlib.sha256(h[7:].strip().encode()).hexdigest()
    with db() as c:
        u = c.execute("SELECT * FROM users WHERE key_hash=?", (kh,)).fetchone()
    if not u:
        raise HTTPException(401, "unknown key")
    if u["banned"]:
        raise HTTPException(403, "this key is disabled")
    return u


def clean(s, n=200):
    if s is None:
        return None
    s = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(s)).strip()
    return s[:n] or None


def gpu_short(name):
    # "NVIDIA RTX PRO 6000 ..." -> "RTX PRO 6000 ...", "AMD Radeon AI PRO R9700" -> "Radeon AI PRO R9700",
    # "Intel(R) Arc(TM) B580 Graphics" -> "Arc B580 Graphics"
    name = re.sub(r"\((R|TM)\)", "", name or "")
    name = re.sub(r"\s+", " ", name).strip()
    short = re.sub(r"^(NVIDIA|AMD|Intel) ", "", name)
    return name if short.startswith("GPU ") else short  # keep the vendor on a bare "AMD GPU 0x1586"


# ---------- metrics and checks ----------
COLD_TEMPLATE_TOKENS = 32  # chat-template tokens ahead of the prompt that a prefix cache may share across streams


PAIRED_MAX = 0.02  # share of a scene's tokens that may arrive two to a chunk for "one per chunk" timing


def timing_mode(sc):
    """('exact' | 'one per chunk' | 'chunk', tokens that arrived paired, total tokens).
    'exact': the server reported a running token count with every chunk.
    'one per chunk': it did not (llama.cpp), but the server's own final count shows chunks carried one token each,
    apart from at most PAIRED_MAX of tokens that came two to a chunk (held back to finish a multi-byte character, for
    example). Chunk times are then token times to within one chunk. The headline numbers never depend on this: they use
    the server's token count and the stream timestamps.
    'chunk': token times are an estimate."""
    st = sc.get("streams") or []
    total = sum(s.get("completion_tokens") or 0 for s in st)
    if sc.get("token_timing") == "exact":
        return "exact", 0, total

    def from_server(s):  # bmx >= 1.0.2 says so; older bundles: usage arrived iff prompt_tokens was set
        return s["usage_final"] if "usage_final" in s else bool(s.get("prompt_tokens"))
    paired = sum((s.get("completion_tokens") or 0) - len(s.get("events") or []) for s in st)
    if st and total and all(from_server(s) and 0.95 * s["completion_tokens"] <= len(s.get("events") or []) <= s["completion_tokens"]
                            for s in st) and paired <= PAIRED_MAX * total:
        return "one per chunk", paired, total
    return "chunk", paired, total


def cold_allowance(scene, nonce, prompt_tokens):
    """Cached prompt tokens a stream may report and still count as cold: the chat template plus the run tag every
    stream of the scene shares (at most one token per character), or 2% of a long prompt."""
    return max(COLD_TEMPLATE_TOKENS + len(bmx.shared_head(scene, nonce)), 0.02 * prompt_tokens)


def scene_metrics(sc, spec):
    st = sc["streams"]
    t0 = min(s["start"] for s in st)
    t1 = max(s["end"] for s in st)
    wall = t1 - t0
    gen = sum(s["completion_tokens"] for s in st)
    per = []
    for s in st:
        dt = s["end"] - s["start"] - s["ttft"]
        if dt > 0 and s["completion_tokens"] > 1:
            per.append((s["completion_tokens"] - 1) / dt)
    ttfts = sorted(s["ttft"] for s in st)
    prompt = sum(s.get("prompt_tokens") or 0 for s in st)
    tel = sc.get("telemetry") or {}
    eng = tel.get("engine") or []
    peak_prefill, source = 0.0, "estimate"
    for i, a in enumerate(eng):
        for b in eng[i + 1:]:
            if b[0] - a[0] >= 1.0:
                peak_prefill = max(peak_prefill, (b[2] - a[2]) / (b[0] - a[0])); source = "engine counter"; break
    if source == "estimate":
        peak_prefill = prompt / max(ttfts[-1], 1e-3)
    m = {"agents": len(st), "generated": gen, "prompt_tokens": prompt, "wall_s": round(wall, 3),
         "agg_tps": round(gen / wall, 1) if wall > 0 else 0, "per_agent_tps": round(statistics.median(per), 1) if per else 0,
         "ttft_median_s": round(statistics.median(ttfts), 4), "ttft_p90_s": round(ttfts[int(0.9 * (len(ttfts) - 1))], 4),
         "ttft_max_s": round(ttfts[-1], 4), "peak_prefill_tps": round(peak_prefill), "prefill_source": source,
         "token_timing": timing_mode(sc)[0]}
    gpu = tel.get("gpu") or []
    burst = [g for g in gpu if t0 <= g[0] <= t1]
    if len(burst) >= 4 and wall >= 5.0:  # nvidia-smi averages power over ~1 s, so short scenes under-read
        joules = 0.0
        for a, b in zip(burst, burst[1:]):
            joules += (sum(a[1]) + sum(b[1])) / 2 * (b[0] - a[0])
        span = burst[-1][0] - burst[0][0]
        if span > 0.5 and joules > 0:
            joules *= wall / span  # extend to the whole burst
            m["avg_power_w"] = round(joules / wall)
            m["tok_per_joule"] = round(gen / joules, 3)
    return m


def check_bundle(b, user, rescore=False):
    """Returns (hard_errors, checks). A hard error rejects the bundle; a failed check flags the run.
    rescore=True re-checks a stored bundle: the challenge must still be the owner's and match the nonce, but it is
    allowed to be used and old."""
    hard, checks = [], []

    def chk(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    if b.get("format") != "bmx/1":
        return ["unknown bundle format"], checks
    if b.get("suite") != bmx.SUITE:
        return ["suite %r is not %s; download the current bmx.py" % (b.get("suite"), bmx.SUITE)], checks
    hf = ((b.get("model") or {}).get("hf_id") or "")
    if not HF_ID.match(hf):
        hard.append("model.hf_id must be a Hugging Face repo id like org/name")
    with db() as c:
        ch = c.execute("SELECT * FROM challenges WHERE id=?", (b.get("challenge") or "",)).fetchone()
    if not ch or ch["user_id"] != user["id"]:
        hard.append("challenge missing or not yours: run bmx with --key so it fetches one")
    elif ch["used"] and not rescore:
        hard.append("challenge already used: each run needs a fresh one")
    elif time.time() - ch["created"] > 12 * 3600 and not rescore:
        hard.append("challenge expired (runs must be submitted within 12 hours)")
    elif ch["nonce"] != b.get("nonce"):
        hard.append("nonce does not match the challenge")
    scenes = b.get("scenes") or []
    names = [s.get("scene") for s in scenes]
    if not scenes or len(set(names)) != len(names) or any(n not in bmx.SCENES for n in names):
        hard.append("scenes must be distinct members of %s" % ",".join(bmx.SCENES))
    if hard:
        return hard, checks
    allowed = set(json.loads(ch["scenes"] or "[]"))
    if allowed and not set(names) <= allowed:
        hard.append("scenes differ from the ones the challenge was issued for")
    for sc in scenes:
        n, spec = sc["scene"], bmx.SCENES[sc["scene"]]
        st = sc.get("streams") or []
        if len(st) != spec["streams"]:
            hard.append("%s: expected %d streams, got %d" % (n, spec["streams"], len(st))); continue
        for i, s in enumerate(sorted(st, key=lambda x: x.get("i", 0))):
            want = bmx.sha(bmx.build_prompt(n, i, b["nonce"], corpus()))
            if s.get("prompt_sha256") != want:
                hard.append("%s stream %d: prompt is not the suite prompt" % (n, i)); break
            ev = s.get("events") or []
            ct = s.get("completion_tokens")
            if not ev or not isinstance(ct, int) or ct < 1:
                hard.append("%s stream %d: no output" % (n, i)); break
            if ct > spec["max_tokens"] + 4:
                hard.append("%s stream %d: %d tokens exceeds the cap of %d" % (n, i, ct, spec["max_tokens"])); break
            if s.get("ttft") is None or not (0 <= s["start"] <= ev[0][0] <= s["end"]):
                hard.append("%s stream %d: timestamps out of order" % (n, i)); break
            for a_, b_ in zip(ev, ev[1:]):
                if b_[0] < a_[0] or b_[2] < a_[2]:
                    hard.append("%s stream %d: events not monotonic" % (n, i)); break
        if hard:
            continue
        starts = [s["start"] for s in st]
        chk("%s: all agents sent together" % n, max(starts) - min(starts) <= 2.0,
            "spread %.2f s" % (max(starts) - min(starts)))
        if len(st) > 1:
            first_end = min(s["end"] for s in st) - 0.01
            active = sum(1 for s in st if s["start"] <= first_end <= s["end"])
            chk("%s: agents ran concurrently" % n, active >= 0.9 * len(st), "%d of %d running at once" % (active, len(st)))
        cached = [(s.get("cached_tokens") or 0, s.get("prompt_tokens") or 0) for s in st]
        warm = [c_ for c_, p_ in cached if c_ > cold_allowance(n, b["nonce"], p_)]
        hits = sum(1 for c_, _ in cached if c_)
        chk("%s: prompts were cold" % n, not warm,
            "%d of %d streams report cached prompt tokens beyond the shared template and run tag" % (len(warm), len(st))
            if warm else ("no cached prompt tokens" if not hits else
                          "%d of %d streams reused only the shared template and run tag (at most %d tokens)"
                          % (hits, len(st), max(c_ for c_, _ in cached))))
        texts = ["".join(e[1] for e in s["events"]) for s in st]
        chk("%s: outputs are distinct" % n, len(set(texts)) >= 0.8 * len(texts), "%d distinct of %d" % (len(set(texts)), len(texts)))
        ratio = sum(len(t) for t in texts) / max(1, sum(s["completion_tokens"] for s in st))
        chk("%s: characters per token plausible" % n, 1.2 <= ratio <= 12, "%.2f chars/token" % ratio)
        m = scene_metrics(sc, spec)
        chk("%s: per-agent speed plausible" % n, m["per_agent_tps"] <= 4000, "%.0f tok/s" % m["per_agent_tps"])
        tm, paired, total = timing_mode(sc)
        chk("%s: token timing from the server" % n, tm != "chunk",
            "exact per-chunk counts" if tm == "exact" else
            ("one token per chunk, checked against the server's own token count" if not paired else
             "one token per chunk, checked against the server's own token count (%d of %d tokens arrived two to a chunk)"
             % (paired, total)) if tm == "one per chunk" else "estimated from chunk count")
    return hard, checks


def replay(sc):
    """Compact replay for the site: re-based times, merged same-instant events."""
    st = sc["streams"]
    t0 = min(s["start"] for s in st)
    out = []
    for s in sorted(st, key=lambda x: x.get("i", 0)):
        ev = []
        for t, txt, c in s["events"]:
            t = round(t - t0, 3)
            if ev and ev[-1][0] == t:
                ev[-1][1] += txt; ev[-1][2] = c
            else:
                ev.append([t, txt, c])
        out.append({"label": clean(s.get("label"), 80), "prompt": s.get("prompt_tokens") or 0,
                    "cached": s.get("cached_tokens") or 0, "start": round(s["start"] - t0, 3),
                    "ttft": round(s["ttft"], 3), "end": round(s["end"] - t0, 3), "tokens": s["completion_tokens"], "ev": ev})
    tel = sc.get("telemetry") or {}
    eng = [[round(r[0] - t0, 3), r[1], r[2]] for r in tel.get("engine") or []]
    gpu = [[round(r[0] - t0, 3), r[1], r[2]] for r in tel.get("gpu") or []]
    return {"streams": out, "tel": eng, "gpu": gpu}


def row(r, sc=None):
    meta = json.loads(r["meta"])
    d = {"id": r["id"], "created": r["created"], "status": r["status"], "hf_id": r["hf_id"], "quant": r["quant"],
         "engine": r["engine"], "engine_version": r["engine_version"], "hardware": r["hardware"],
         "gpu_name": r["gpu_name"], "gpu_count": r["gpu_count"], "handle": r["handle"]}
    if sc is not None:
        d["scene"] = sc["scene"]; d["metrics"] = json.loads(sc["metrics"])
    return d


# ---------- endpoints ----------
@app.get("/api/suite")
def get_suite():
    return suite_info()


@app.post("/api/keys")
async def new_key(req: Request):
    ratelimit("keys:" + client_ip(req), 5, 86400)
    body = await req.json()
    handle = (body.get("handle") or "").strip().lower()
    if not HANDLE.match(handle):
        raise HTTPException(400, "handle: 3 to 24 characters, a-z 0-9 _ -, starting with a letter or digit")
    key = "bmx_" + secrets.token_hex(20)
    try:
        with db() as c:
            c.execute("INSERT INTO users(handle,key_hash,created,ip_hash,contact) VALUES(?,?,?,?,?)",
                      (handle, hashlib.sha256(key.encode()).hexdigest(), time.time(), ip_hash(req),
                       clean(body.get("contact"), 120)))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "that handle is taken")
    return {"handle": handle, "key": key}


@app.post("/api/challenge")
async def challenge(req: Request):
    u = user_from(req)
    ratelimit("ch:%d" % u["id"], 60, 86400)
    body = await req.json() if await req.body() else {}
    scenes = [s for s in (body.get("scenes") or []) if s in bmx.SCENES]
    cid, nonce = secrets.token_hex(8), secrets.token_hex(8)
    with db() as c:
        c.execute("INSERT INTO challenges VALUES(?,?,?,?,?,0)", (cid, u["id"], nonce, json.dumps(scenes), time.time()))
    return {"id": cid, "nonce": nonce, "expires_in_s": 12 * 3600}


@app.post("/api/runs")
async def submit(req: Request):
    u = user_from(req)
    ratelimit("run:%d" % u["id"], 30, 86400)
    raw = await req.body()
    if len(raw) > MAX_GZ:
        raise HTTPException(413, "bundle too large")
    try:
        data = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
        if len(data) > MAX_RAW:
            raise HTTPException(413, "bundle too large")
        b = json.loads(data)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(400, "not a gzip JSON bundle")
    hard, checks = check_bundle(b, u)
    if hard:
        return JSONResponse({"error": "rejected", "reasons": hard[:20]}, status_code=422)
    status = "verified" if all(c["ok"] for c in checks) else "flagged"
    rid = secrets.token_urlsafe(9).replace("-", "a").replace("_", "b")
    sysd = b.get("system") or {}
    gpus = sysd.get("gpus") or []
    gname = gpu_short(clean(gpus[0].get("name"), 80)) if gpus else None
    gcount = len(gpus) or None
    hw = ("%dx %s" % (gcount, gname)) if gname else "unspecified"
    model, eng = b["model"], b.get("engine") or {}
    meta = {"model": {k: clean(model.get(k), 120) for k in ("served_name", "hf_id", "quant", "revision")},
            "engine": {"name": clean(eng.get("name"), 40), "version": clean(eng.get("version"), 60),
                       "command": clean(eng.get("command"), 1500), "notes": clean(eng.get("notes"), 2000)},
            "system": {"gpus": [{"name": clean(g.get("name"), 80), "vram_gb": g.get("vram_gb"),
                                 "power_limit_w": g.get("power_limit_w")} for g in gpus[:16]],
                       "cpu": clean(sysd.get("cpu"), 120), "ram_gb": sysd.get("ram_gb"), "os": clean(sysd.get("os"), 80),
                       "driver": clean(sysd.get("driver"), 60), "power_source": clean(sysd.get("power_source"), 60)},
            "tool": b.get("tool"), "gpu_local": bool(b.get("gpu_local")), "submitted_by": u["handle"],
            "scenes": [s["scene"] for s in b["scenes"]]}
    (DATA / "bundles" / (rid + ".bmx.gz")).write_bytes(raw if raw[:2] == b"\x1f\x8b" else gzip.compress(raw))
    with db() as c:
        c.execute("UPDATE challenges SET used=1 WHERE id=?", (b["challenge"],))
        c.execute("INSERT INTO runs(id,user_id,created,status,hf_id,quant,engine,engine_version,hardware,gpu_name,gpu_count,"
                  "meta,checks) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (rid, u["id"], time.time(), status, meta["model"]["hf_id"], meta["model"]["quant"], meta["engine"]["name"],
                   meta["engine"]["version"], hw, gname, gcount, json.dumps(meta), json.dumps(checks)))
        for sc in b["scenes"]:
            n = sc["scene"]
            m = scene_metrics(sc, bmx.SCENES[n])
            sst = "verified" if all(c_["ok"] for c_ in checks if c_["name"].startswith(n + ":")) else "flagged"
            c.execute("INSERT INTO scenes VALUES(?,?,?,?)", (rid, n, json.dumps(m), sst))
            (DATA / "traces" / ("%s.%s.json.gz" % (rid, n))).write_bytes(
                gzip.compress(json.dumps(replay(sc), separators=(",", ":")).encode()))
    return {"id": rid, "status": status, "checks": checks}


SORTS = {"agg_tps": "agg_tps", "per_agent_tps": "per_agent_tps", "ttft": "ttft_median_s", "efficiency": "tok_per_joule"}


@app.get("/api/board")
def board(scene: str = "c64", model: str = "", gpu: str = "", engine: str = "", sort: str = "agg_tps",
          status: str = "", best: int = 1, limit: int = 100):
    if scene not in bmx.SCENES:
        raise HTTPException(400, "unknown scene")
    q = ("SELECT r.*, u.handle, s.scene, s.metrics, s.status AS sstatus FROM scenes s JOIN runs r ON r.id=s.run_id "
         "JOIN users u ON u.id=r.user_id WHERE s.scene=? AND r.hidden=0")
    args = [scene]
    for col, v in (("r.hf_id", model), ("r.gpu_name", gpu), ("r.engine", engine)):
        if v:
            q += " AND %s=?" % col; args.append(v)
    if status:
        q += " AND s.status=?"; args.append(status)
    with db() as c:
        rows = c.execute(q, args).fetchall()
    out = []
    for r in rows:
        d = row(r, r); d["status"] = r["sstatus"]; out.append(d)
    key = SORTS.get(sort, "agg_tps")
    rev = key != "ttft_median_s"
    out.sort(key=lambda d: (d["metrics"].get(key) is None, -(d["metrics"].get(key) or 0) if rev else (d["metrics"].get(key) or 0)))
    if best:
        seen, keep = set(), []
        for d in out:
            k = (d["handle"], d["hf_id"], d["hardware"], d["engine"], d["quant"])
            if k not in seen:
                seen.add(k); keep.append(d)
        out = keep
    return {"scene": scene, "rows": out[:max(1, min(limit, 500))]}


@app.get("/api/facets")
def facets():
    with db() as c:
        f = {k: [r[0] for r in c.execute("SELECT DISTINCT %s FROM runs WHERE hidden=0 AND %s IS NOT NULL ORDER BY 1" % (k, k))]
             for k in ("hf_id", "gpu_name", "engine")}
        f["runs"] = c.execute("SELECT COUNT(*) FROM runs WHERE hidden=0").fetchone()[0]
        f["submitters"] = c.execute("SELECT COUNT(DISTINCT user_id) FROM runs WHERE hidden=0").fetchone()[0]
        f["tokens"] = sum(json.loads(r[0]).get("generated", 0) for r in
                          c.execute("SELECT s.metrics FROM scenes s JOIN runs r ON r.id=s.run_id WHERE r.hidden=0"))
    return f


@app.get("/api/runs")
def recent(limit: int = 20):
    with db() as c:
        rs = c.execute("SELECT r.*, u.handle FROM runs r JOIN users u ON u.id=r.user_id WHERE r.hidden=0 "
                       "ORDER BY r.created DESC LIMIT ?", (max(1, min(limit, 100)),)).fetchall()
        out = []
        for r in rs:
            d = row(r)
            d["scenes"] = {s["scene"]: json.loads(s["metrics"]) | {"status": s["status"]}
                           for s in c.execute("SELECT * FROM scenes WHERE run_id=?", (r["id"],))}
            out.append(d)
    return {"runs": out}


@app.get("/api/runs/{rid}")
def get_run(rid: str):
    with db() as c:
        r = c.execute("SELECT r.*, u.handle FROM runs r JOIN users u ON u.id=r.user_id WHERE r.id=?", (rid,)).fetchone()
        if not r or r["hidden"]:
            raise HTTPException(404, "no such run")
        d = row(r)
        d["meta"] = json.loads(r["meta"]); d["checks"] = json.loads(r["checks"])
        d["scenes"] = {s["scene"]: json.loads(s["metrics"]) | {"status": s["status"], "title": bmx.SCENES[s["scene"]]["title"]}
                       for s in c.execute("SELECT * FROM scenes WHERE run_id=?", (rid,))}
        d["flags"] = c.execute("SELECT COUNT(*) FROM flags WHERE run_id=?", (rid,)).fetchone()[0]
    return d


def visible(rid):
    """A hidden run serves nothing: not its page data, its traces or its bundle."""
    with db() as c:
        r = c.execute("SELECT hidden FROM runs WHERE id=?", (rid,)).fetchone()
    return bool(r) and not r["hidden"]


@app.get("/api/runs/{rid}/trace/{scene}")
def trace(rid: str, scene: str):
    if not re.match(r"^[A-Za-z0-9]+$", rid) or scene not in bmx.SCENES or not visible(rid):
        raise HTTPException(404)
    p = DATA / "traces" / ("%s.%s.json.gz" % (rid, scene))
    if not p.exists():
        raise HTTPException(404)
    return Response(p.read_bytes(), media_type="application/json", headers={"Content-Encoding": "gzip",
                    "Cache-Control": "public, max-age=86400"})


@app.get("/api/runs/{rid}/bundle")
def bundle(rid: str):
    p = DATA / "bundles" / (rid + ".bmx.gz")
    if not re.match(r"^[A-Za-z0-9]+$", rid) or not p.exists() or not visible(rid):
        raise HTTPException(404)
    return Response(p.read_bytes(), media_type="application/gzip",
                    headers={"Content-Disposition": "attachment; filename=%s.bmx.gz" % rid})


@app.post("/api/runs/{rid}/flag")
async def flag(rid: str, req: Request):
    u = user_from(req)
    ratelimit("flag:%d" % u["id"], 20, 86400)
    body = await req.json()
    with db() as c:
        c.execute("INSERT INTO flags VALUES(?,?,?,?)", (rid, u["id"], clean(body.get("reason"), 1000), time.time()))
    return {"ok": True}


@app.post("/api/admin/runs/{rid}")
async def admin_run(rid: str, req: Request):
    if not ADMIN or not secrets.compare_digest(req.headers.get("x-admin-token", ""), ADMIN):
        raise HTTPException(403)
    body = await req.json()
    with db() as c:
        if "hidden" in body:
            c.execute("UPDATE runs SET hidden=? WHERE id=?", (1 if body["hidden"] else 0, rid))
        if body.get("status") in ("verified", "flagged"):
            c.execute("UPDATE runs SET status=? WHERE id=?", (body["status"], rid))
            c.execute("UPDATE scenes SET status=? WHERE run_id=?", (body["status"], rid))
    return {"ok": True}


@app.post("/api/admin/users/{handle}")
async def admin_user(handle: str, req: Request):
    if not ADMIN or not secrets.compare_digest(req.headers.get("x-admin-token", ""), ADMIN):
        raise HTTPException(403)
    body = await req.json()
    with db() as c:
        if "banned" in body:
            c.execute("UPDATE users SET banned=? WHERE handle=?", (1 if body["banned"] else 0, handle))
        if "verified_org" in body:
            c.execute("UPDATE users SET verified_org=? WHERE handle=?", (clean(body["verified_org"], 60), handle))
    return {"ok": True}


if os.environ.get("BMX_DEV"):  # local development: serve the static site too (nginx does this in production)
    from fastapi.staticfiles import StaticFiles
    from fastapi.responses import FileResponse

    @app.get("/run/{rid}")
    def dev_run(rid: str):
        return FileResponse(SITE / "run.html")

    class Site(StaticFiles):  # the pages link to /results, the file is results.html
        def lookup_path(self, path):
            full, stat = super().lookup_path(path)
            return (full, stat) if stat else super().lookup_path(path + ".html")

    app.mount("/", Site(directory=SITE, html=True), name="site")


def rescore(ids, dry_run=False):
    """Re-check stored bundles with the current rules and update each run's checks, status and scene metrics.
    Used when a check is fixed, so earlier runs are judged by the same rules as new ones."""
    with db() as c:
        rows = c.execute("SELECT r.id, r.status, r.user_id FROM runs r" + (" WHERE r.id IN (%s)" % ",".join("?" * len(ids))
                         if ids else ""), ids).fetchall()
    for r in rows:
        p = DATA / "bundles" / (r["id"] + ".bmx.gz")
        if not p.exists():
            print(r["id"], "no stored bundle, skipped"); continue
        b = json.loads(gzip.decompress(p.read_bytes()))
        with db() as c:
            u = c.execute("SELECT * FROM users WHERE id=?", (r["user_id"],)).fetchone()
        hard, checks = check_bundle(b, u, rescore=True)
        if hard:
            print(r["id"], "re-check hit hard errors, left unchanged:", hard[:3]); continue
        status = "verified" if all(c_["ok"] for c_ in checks) else "flagged"
        failed = [c_["name"] for c_ in checks if not c_["ok"]]
        print(r["id"], r["status"], "->", status, ("failing: " + "; ".join(failed)) if failed else "")
        if dry_run:
            continue
        with db() as c:
            c.execute("UPDATE runs SET status=?, checks=? WHERE id=?", (status, json.dumps(checks), r["id"]))
            for sc in b["scenes"]:
                n = sc["scene"]
                sst = "verified" if all(c_["ok"] for c_ in checks if c_["name"].startswith(n + ":")) else "flagged"
                c.execute("UPDATE scenes SET metrics=?, status=? WHERE run_id=? AND scene=?",
                          (json.dumps(scene_metrics(sc, bmx.SCENES[n])), sst, r["id"], n))


if __name__ == "__main__":
    import sys
    args = sys.argv[1:]
    if not args or args[0] != "rescore":
        sys.exit("usage: app.py rescore [--dry-run] [--all | RUN_ID ...]")
    rest = [a for a in args[1:] if a not in ("--dry-run", "--all")]
    if not rest and "--all" not in args:
        sys.exit("name run ids or pass --all")
    rescore(rest, dry_run="--dry-run" in args)
