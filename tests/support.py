"""Shared test helpers: synthetic bundles built with the real prompt builder, a seeded database, a fake OpenAI endpoint."""
import copy
import gzip
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SERVER = REPO / "server"
for p in (str(SERVER), str(REPO / "tool")):
    if p not in sys.path:
        sys.path.insert(0, p)

import bmx  # noqa: E402  (the public tool, through server/bmx.py)

CORPUS = REPO / "site" / "suite" / "bmx-suite-1-corpus.txt"


def corpus():
    return CORPUS.read_text(encoding="utf-8")


def make_stream(scene, i, nonce, tokens=200, tps=50.0, ttft=0.5, start=100.0, prompt_tokens=40, cached=0, text=None, stagger=0.01):
    """One stream the way bmx.py records it: exact per-chunk counts, usage from the server."""
    prompt = bmx.build_prompt(scene, i, nonce, corpus() if "ctx_chars" in bmx.SCENES[scene] else None)
    t0 = start + i * stagger
    first = t0 + ttft
    events = []
    for k in range(1, tokens + 1):
        events.append([round(first + (k - 1) / tps, 4), text(i, k) if text else "s%dw%d " % (i, k), k])
    return {"i": i, "label": bmx.task_label(i), "prompt_sha256": bmx.sha(prompt), "events": events, "ttft": round(ttft, 4),
            "start": round(t0, 4), "end": round(events[-1][0] + 0.01, 4), "prompt_tokens": prompt_tokens,
            "cached_tokens": cached, "completion_tokens": tokens, "usage_final": True}


def make_scene(scene, nonce, **kw):
    n = bmx.SCENES[scene]["streams"]
    return {"scene": scene, "streams": [make_stream(scene, i, nonce, **kw) for i in range(n)], "token_timing": "exact",
            "telemetry": {"engine": [], "engine_counters": None, "gpu": []}}


def make_bundle(challenge, nonce, scenes=("c1", "c8"), hf_id="org/model", quant="FP8", engine="vllm", gpus=1, **kw):
    return {"format": "bmx/1", "suite": bmx.SUITE, "tool": {"name": "bmx", "version": bmx.VERSION},
            "challenge": challenge, "nonce": nonce, "created": "2026-01-01T00:00:00Z",
            "model": {"served_name": "m", "hf_id": hf_id, "quant": quant, "revision": None},
            "engine": {"name": engine, "version": "1.2.3", "counters": engine, "command": "serve it", "notes": None},
            "system": {"gpus": [{"name": "NVIDIA RTX 9000 Test", "vram_gb": 48} for _ in range(gpus)], "cpu": "A CPU",
                       "ram_gb": 128},
            "gpu_local": True, "think_kwarg": "enable_thinking", "scenes": [make_scene(s, nonce, **kw) for s in scenes]}


def gz(obj):
    return gzip.compress(json.dumps(obj, separators=(",", ":")).encode())


def mutated(bundle, fn):
    b = copy.deepcopy(bundle)
    fn(b)
    return b


class Api:
    """A thin wrapper over a TestClient for the key, challenge, submit round trip."""

    def __init__(self, client):
        self.c = client
        self.n = 0

    def key(self, handle=None):
        self.n += 1
        h = handle or "tester%d" % self.n
        r = self.c.post("/api/keys", json={"handle": h}, headers={"x-real-ip": "203.0.113.%d" % self.n})
        assert r.status_code == 200, r.text
        return r.json()["key"]

    def challenge(self, key, scenes=None):
        r = self.c.post("/api/challenge", json={"scenes": scenes} if scenes else None,
                        headers={"authorization": "Bearer " + key})
        assert r.status_code == 200, r.text
        return r.json()

    def submit(self, key, body, ctype="application/gzip"):
        return self.c.post("/api/runs", content=body, headers={"authorization": "Bearer " + key, "content-type": ctype})

    def run(self, key=None, scenes=("c1", "c8"), **kw):
        """Fetch a challenge, build a valid bundle, submit it. Returns (response, key, bundle)."""
        key = key or self.key()
        ch = self.challenge(key, list(scenes))
        b = make_bundle(ch["id"], ch["nonce"], scenes, **kw)
        return self.submit(key, gz(b)), key, b


def seed(db, runs):
    """Insert synthetic runs straight into the database. Each run: dict(handle, hf_id, quant, engine, hardware, gpu_name,
    scenes={scene: metrics}, status, hidden, created, id)."""
    with db.tx() as c:
        for r in runs:
            u = c.execute("SELECT id FROM users WHERE handle=?", (r["handle"],)).fetchone()
            if not u:
                u = {"id": c.execute("INSERT INTO users(handle,key_hash,created) VALUES(?,?,?)",
                                     (r["handle"], "h" + r["handle"], 0.0)).lastrowid}
            meta = {"model": {"hf_id": r["hf_id"], "quant": r.get("quant")}, "engine": {"name": r.get("engine"), "command": "serve"},
                    "system": {"gpus": [{"name": r.get("gpu_name"), "vram_gb": 48}]}, "tool": {"name": "bmx", "version": "1.1.0"},
                    "gpu_local": True, "scenes": list(r["scenes"])}
            checks = [{"name": "%s: all agents sent together" % s, "ok": True, "detail": "spread 0.01 s"} for s in r["scenes"]]
            c.execute("INSERT INTO runs(id,user_id,created,status,hidden,hf_id,quant,engine,engine_version,hardware,gpu_name,"
                      "gpu_count,meta,checks) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (r["id"], u["id"], r.get("created", time.time()), r.get("status", "verified"), r.get("hidden", 0),
                       r["hf_id"], r.get("quant"), r.get("engine"), r.get("engine_version", "1.0"), r.get("hardware", "1x " + r.get("gpu_name", "GPU")),
                       r.get("gpu_name", "GPU"), 1, json.dumps(meta), json.dumps(checks)))
            for s, m in r["scenes"].items():
                full = {"agents": bmx.SCENES[s]["streams"], "generated": 1000, "prompt_tokens": 100, "wall_s": 10.0,
                        "agg_tps": 100.0, "per_agent_tps": 50.0, "ttft_median_s": 0.5, "ttft_p90_s": 0.6, "ttft_max_s": 0.7,
                        "peak_prefill_tps": 1000, "prefill_source": "estimate", "token_timing": "exact", **m}
                c.execute("INSERT INTO scenes VALUES(?,?,?,?)", (r["id"], s, json.dumps(full), r.get("scene_status", "verified")))
