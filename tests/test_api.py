"""The JSON API: its contract (status codes, messages) and every fault the first server had."""
import gzip
import json
import sqlite3
import threading
import time
import tracemalloc

import pytest

from benchmaxxing import bundles, scoring
from benchmaxxing.config import Settings
from benchmaxxing.app import create_app
from fastapi.testclient import TestClient
from support import Api, bmx, gz, make_bundle, mutated, seed


def auth(key):
    return {"authorization": "Bearer " + key}


# ------------------------------------------------------------ keys, challenges, auth
def test_key_lifecycle_and_messages(client):
    assert client.post("/api/keys", json={"handle": "AB"}).json()["detail"].startswith("handle: 3 to 24")
    r = client.post("/api/keys", json={"handle": "  Alice_1 ", "contact": "a@b.c"})
    assert r.status_code == 200 and r.json()["handle"] == "alice_1" and r.json()["key"].startswith("bmx_")
    assert client.post("/api/keys", json={"handle": "alice_1"}).status_code == 409
    assert client.post("/api/challenge").status_code == 401
    assert client.post("/api/challenge", headers=auth("bmx_nope")).json()["detail"] == "unknown key"
    assert client.post("/api/challenge", headers={"authorization": "Bearer xyz"}).status_code == 401


@pytest.mark.parametrize("content", [b"{nope", b"[1,2]", b"3", b"", b'"s"'])
def test_malformed_json_bodies_are_400_not_500(client, api, content):
    assert client.post("/api/keys", content=content).status_code == 400
    key = api.key()
    if content.strip():  # an empty challenge body is allowed
        assert client.post("/api/challenge", content=content, headers=auth(key)).status_code == 400
    assert client.post("/api/runs/abc/flag", content=content, headers=auth(key)).status_code == 400
    assert client.post("/api/admin/runs/abc", content=content, headers={"x-admin-token": "adm"}).status_code == 400
    assert client.post("/api/admin/users/abc", content=content, headers={"x-admin-token": "adm"}).status_code == 400


@pytest.mark.parametrize("body", [{"handle": 5}, {"handle": ["abc"]}, {"handle": None}, {}])
def test_handle_of_the_wrong_type_is_400(client, body):
    assert client.post("/api/keys", json=body).status_code == 400


def test_challenge_scenes_validation(client, api):
    key = api.key()
    ok = client.post("/api/challenge", json={"scenes": ["c1", "zz", ["x"], 3]}, headers=auth(key))
    assert ok.status_code == 200 and set(ok.json()) == {"id", "nonce", "expires_in_s"}
    assert client.post("/api/challenge", json={"scenes": "c1"}, headers=auth(key)).status_code == 400
    assert client.post("/api/challenge", headers=auth(key)).status_code == 200


def test_oversized_small_bodies_are_413(client, settings):
    big = b'{"handle":"' + b"a" * (settings.max_json_body + 10) + b'"}'
    assert client.post("/api/keys", content=big).status_code == 413


def test_banned_key_is_403(client, api):
    key = api.key("bob")
    assert client.post("/api/admin/users/bob", json={"banned": True}, headers={"x-admin-token": "adm"}).status_code == 200
    assert client.post("/api/challenge", headers=auth(key)).status_code == 403


# ------------------------------------------------------------ rate limits
def test_rate_limits(client, api):
    codes = [client.post("/api/keys", json={"handle": "user%d" % i}, headers={"x-real-ip": "9.9.9.9"}).status_code
             for i in range(6)]
    assert codes == [200] * 5 + [429]
    assert client.post("/api/keys", json={"handle": "other"}, headers={"x-real-ip": "9.9.9.9"}).json()["detail"] == \
        "too many requests, try again later"
    key = api.key()
    assert [client.post("/api/challenge", headers=auth(key)).status_code for _ in range(61)][-2:] == [200, 429]


def test_rate_limiter_memory_is_bounded():
    from benchmaxxing.ratelimit import RateLimiter
    now = [0.0]
    rl = RateLimiter(max_keys=100, sweep_every=10, clock=lambda: now[0])
    for i in range(5000):
        now[0] += 0.001
        assert rl.allow("k%d" % i, 5, 86400)
    assert len(rl) <= 100 + 10
    # expiry: the window slides
    rl2 = RateLimiter(clock=lambda: now[0])
    assert [rl2.allow("a", 2, 10) for _ in range(3)] == [True, True, False]
    now[0] += 11
    assert rl2.allow("a", 2, 10)
    # keys that went quiet are dropped on a sweep
    rl3 = RateLimiter(max_keys=10**6, sweep_every=1, clock=lambda: now[0])
    for i in range(50):
        rl3.allow("q%d" % i, 1, 5)
    now[0] += 100
    rl3.allow("fresh", 1, 5)
    assert len(rl3) == 1


# ------------------------------------------------------------ submit: limits and bombs
def test_gzip_bomb_is_refused_while_inflating(tmp_path):
    s = Settings(data=tmp_path / "d", site=__import__("support").REPO / "site", admin="a", max_raw=1 << 20)
    c = TestClient(create_app(s), raise_server_exceptions=False)
    key = Api(c).key()
    bomb = gzip.compress(b"\0" * (64 << 20))  # 64 MB of zeros in ~64 KB
    assert len(bomb) < 100_000
    tracemalloc.start()
    r = Api(c).submit(key, bomb)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert r.status_code == 413 and r.json()["detail"] == "bundle too large"
    assert peak < 8 << 20, "inflated %d bytes before giving up" % peak


def test_gunzip_capped_unit():
    assert bundles.gunzip_capped(gzip.compress(b"hello"), 10) == b"hello"
    assert bundles.gunzip_capped(gzip.compress(b"a") + gzip.compress(b"b"), 10) == b"ab"  # multi-member
    for bad in (gzip.compress(b"x" * 100)[:-8], b"\x1f\x8bgarbage", gzip.compress(b"a") + b"junk"):
        with pytest.raises(bundles.BundleError) as e:
            bundles.gunzip_capped(bad, 1000)
        assert e.value.status == 400
    with pytest.raises(bundles.BundleError) as e:
        bundles.gunzip_capped(gzip.compress(b"x" * 1001), 1000)
    assert e.value.status == 413
    assert bundles.gunzip_capped(gzip.compress(b"x" * 1000), 1000) == b"x" * 1000  # exactly the cap is fine


def test_body_is_capped_before_it_is_read(tmp_path):
    s = Settings(data=tmp_path / "d", site=__import__("support").REPO / "site", admin="a", max_gz=1000)
    c = TestClient(create_app(s), raise_server_exceptions=False)
    key = Api(c).key()
    assert Api(c).submit(key, b"x" * 1001).status_code == 413
    # no Content-Length (chunked): still stopped at the cap
    def chunks():
        for _ in range(50):
            yield b"y" * 100
    r = c.post("/api/runs", content=chunks(), headers=auth(key))
    assert r.status_code == 413


def test_bad_bodies_are_400(api):
    key = api.key()
    for body in (b"not json", gzip.compress(b"not json"), gzip.compress(b"[1]"), b"\x1f\x8b" + b"0" * 30, b"\xff\xfe"):
        r = api.submit(key, body)
        assert r.status_code == 400 and r.json()["detail"] == "not a gzip JSON bundle", body


def test_deeply_nested_json_is_400(api):
    key = api.key()
    assert api.submit(key, gz(None).__class__(b"[" * 100000 + b"]" * 100000)).status_code == 400


# ------------------------------------------------------------ malformed but parseable bundles never give 500
def _del(*path):
    def f(b):
        o = b
        for p in path[:-1]:
            o = o[p]
        del o[path[-1]]
    return f


def _set(path, value):
    def f(b):
        o = b
        for p in path[:-1]:
            o = o[p]
        o[path[-1]] = value
    return f


NAN = float("nan")
MALFORMED = {
    "no model": _del("model"), "model a string": _set(["model"], "x"), "model hf_id int": _set(["model", "hf_id"], 5),
    "scenes a dict": _set(["scenes"], {"a": 1}), "scene a string": _set(["scenes", 0], "c1"),
    "scene without streams key": _del("scenes", 0, "streams"), "streams not a list": _set(["scenes", 0, "streams"], 5),
    "stream a string": _set(["scenes", 0, "streams", 0], "s"), "no start": _del("scenes", 0, "streams", 0, "start"),
    "start string": _set(["scenes", 0, "streams", 0, "start"], "0"),
    "no end": _del("scenes", 0, "streams", 0, "end"),
    "events a string": _set(["scenes", 0, "streams", 0, "events"], "abc"),
    "event short": _set(["scenes", 0, "streams", 0, "events", 3], [1.0]),
    "event text int": _set(["scenes", 0, "streams", 0, "events", 3, 1], 7),
    "nan event time": _set(["scenes", 0, "streams", 0, "events", 3, 0], NAN),
    "inf event time": _set(["scenes", 0, "streams", 0, "events", 3, 0], float("inf")),
    "nan count": _set(["scenes", 0, "streams", 0, "events", 3, 2], NAN),
    "nan ttft": _set(["scenes", 0, "streams", 0, "ttft"], NAN),
    "nan end": _set(["scenes", 0, "streams", 0, "end"], NAN),
    "nan prompt tokens": _set(["scenes", 0, "streams", 0, "prompt_tokens"], NAN),
    "tokens a float": _set(["scenes", 0, "streams", 0, "completion_tokens"], 2.5),
    "telemetry a list": _set(["scenes", 0, "telemetry"], [1]),
    "telemetry rows bad": _set(["scenes", 0, "telemetry"], {"engine": [["a", "b"]], "gpu": []}),
    "telemetry nan": _set(["scenes", 0, "telemetry"], {"engine": [[1.0, NAN, 2.0]], "gpu": []}),
    "gpu telemetry bad": _set(["scenes", 0, "telemetry"], {"engine": [], "gpu": [[1.0, "x", 3]]}),
    "system a list": _set(["system"], [1]), "gpus a string": _set(["system", "gpus"], "x"),
    "gpu a string": _set(["system", "gpus"], ["x"]), "engine a list": _set(["engine"], [1]),
    "tool a string": _set(["tool"], "bmx"), "scenes null": _set(["scenes"], None),
    "challenge a list": _set(["challenge"], ["x"]), "nonce an int": _set(["nonce"], 1),
}


@pytest.mark.parametrize("name", list(MALFORMED))
def test_malformed_bundles_never_500(api, name):
    key = api.key()
    ch = api.challenge(key, ["c1", "c8"])
    b = mutated(make_bundle(ch["id"], ch["nonce"], ("c1", "c8")), MALFORMED[name])
    body = gzip.compress(json.dumps(b, allow_nan=True).encode())
    r = api.submit(key, body)
    if name in ("tool a string",):  # harmless: stored as null
        assert r.status_code == 200
        return
    assert r.status_code in (400, 422), (name, r.status_code, r.text)
    assert r.json()["error"] == "rejected" and r.json()["reasons"] and all(isinstance(x, str) for x in r.json()["reasons"])
    # nothing was stored, and the challenge is still usable
    assert api.c.get("/api/runs").json()["runs"] == []
    if "challenge" not in name and "nonce" not in name:
        again = api.submit(key, gz(make_bundle(ch["id"], ch["nonce"], ("c1", "c8"))))
        assert again.status_code == 200


def test_submitted_numbers_are_sanitised(api, client):
    key = api.key()
    ch = api.challenge(key, ["c1"])
    b = make_bundle(ch["id"], ch["nonce"], ("c1",))
    b["system"].update(ram_gb=NAN, gpus=[{"name": "GPU X", "vram_gb": float("inf"), "power_limit_w": "300"}])
    b["tool"] = {"name": "bmx", "version": "1", "extra": "x" * 100000}
    r = api.submit(key, gzip.compress(json.dumps(b).encode()))
    assert r.status_code == 200, r.text
    meta = client.get("/api/runs/" + r.json()["id"]).json()["meta"]
    assert meta["system"]["ram_gb"] is None and meta["system"]["gpus"][0]["vram_gb"] is None
    assert meta["system"]["gpus"][0]["power_limit_w"] is None and meta["tool"] == {"name": "bmx", "version": "1"}


def test_agents_that_did_not_run_together_are_flagged(api, client):
    key = api.key()
    ch = api.challenge(key, ["c8"])
    b = make_bundle(ch["id"], ch["nonce"], ("c8",))
    streams = b["scenes"][0]["streams"]
    streams[0]["events"] = streams[0]["events"][:10]            # the first agent finishes early ...
    streams[0]["completion_tokens"] = 10
    streams[0]["end"] = round(streams[0]["events"][-1][0] + 0.01, 4)
    for s in streams[6:]:                                       # ... and two agents had not started yet
        shift = 1.5
        s["start"] += shift; s["end"] += shift
        for e in s["events"]:
            e[0] = round(e[0] + shift, 4)
    r = api.submit(key, gz(b))
    assert r.status_code == 200 and r.json()["status"] == "flagged"
    bad = {c["name"]: c["detail"] for c in r.json()["checks"] if not c["ok"]}
    assert bad == {"c8: agents ran concurrently": "6 of 8 running at once"}


# ------------------------------------------------------------ rejections keep their messages
@pytest.mark.parametrize("name,fn,reason", [
    ("format", _set(["format"], "bmx/2"), "unknown bundle format"),
    ("suite", _set(["suite"], "bmx-suite-9"), "suite 'bmx-suite-9' is not bmx-suite-1; download the current bmx.py"),
    ("hf id", _set(["model", "hf_id"], "nonsense"), "model.hf_id must be a Hugging Face repo id like org/name"),
    ("nonce", _set(["nonce"], "0000"), "nonce does not match the challenge"),
    ("challenge", _set(["challenge"], "nope"), "challenge missing or not yours: run bmx with --key so it fetches one"),
    ("scene names", _set(["scenes", 0, "scene"], "zz"), "scenes must be distinct members of"),
    ("prompt", _set(["scenes", 0, "streams", 0, "prompt_sha256"], "0"), "c1 stream 0: prompt is not the suite prompt"),
    ("no output", _set(["scenes", 0, "streams", 0, "events"], []), "c1 stream 0: no output"),
    ("cap", _set(["scenes", 0, "streams", 0, "completion_tokens"], 5000), "c1 stream 0: 5000 tokens exceeds the cap of 1100"),
    ("order", _set(["scenes", 0, "streams", 0, "start"], 1e6), "c1 stream 0: timestamps out of order"),
    ("monotonic", _set(["scenes", 0, "streams", 0, "events", 5, 0], 0.0), "c1 stream 0: events not monotonic"),
])
def test_rejection_messages(api, name, fn, reason):
    key = api.key()
    ch = api.challenge(key, ["c1", "c8"])
    b = mutated(make_bundle(ch["id"], ch["nonce"], ("c1", "c8")), fn)
    r = api.submit(key, gz(b))
    assert r.status_code == 422 and r.json()["error"] == "rejected"
    assert any(x.startswith(reason) for x in r.json()["reasons"]), r.json()


def test_challenge_not_yours_and_scene_list_and_expiry(api, ctx):
    k1, k2 = api.key(), api.key()
    ch = api.challenge(k1, ["c1"])
    r = api.submit(k2, gz(make_bundle(ch["id"], ch["nonce"], ("c1",))))
    assert r.status_code == 422 and r.json()["reasons"][0].startswith("challenge missing or not yours")
    r = api.submit(k1, gz(make_bundle(ch["id"], ch["nonce"], ("c1", "c8"))))
    assert "scenes differ from the ones the challenge was issued for" in r.json()["reasons"]
    with ctx.db.tx() as c:
        c.execute("UPDATE challenges SET created=?", (time.time() - 13 * 3600,))
    r = api.submit(k1, gz(make_bundle(ch["id"], ch["nonce"], ("c1",))))
    assert r.json()["reasons"] == ["challenge expired (runs must be submitted within 12 hours)"]


# ------------------------------------------------------------ concurrency, atomicity, threads
def test_ingest_runs_off_the_event_loop(api, monkeypatch):
    from benchmaxxing import api as api_module
    seen = {}
    real_ingest, real_limit = bundles.ingest, api_module.limit

    def spy(*a, **k):
        seen["worker"] = threading.get_ident()
        return real_ingest(*a, **k)

    def loop_spy(req, key, n, window):  # called from the async handler, so it runs on the event loop's thread
        if key.startswith("run:"):
            seen["loop"] = threading.get_ident()
        return real_limit(req, key, n, window)
    monkeypatch.setattr(bundles, "ingest", spy)
    monkeypatch.setattr(api_module, "limit", loop_spy)
    r, _, _ = api.run()
    assert r.status_code == 200
    assert seen["worker"] != seen["loop"], "parsing and checking ran on the event loop thread"


def test_two_submissions_of_one_challenge_cannot_both_win(ctx, api, monkeypatch):
    key = api.key()
    ch = api.challenge(key, ["c1"])
    b = make_bundle(ch["id"], ch["nonce"], ("c1",))
    raw = gz(b)
    with ctx.db.read() as c:
        user = c.execute("SELECT * FROM users").fetchone()
    barrier = threading.Barrier(2, timeout=10)
    real = scoring.check_bundle

    def slow(*a, **k):
        out = real(*a, **k)
        barrier.wait()  # both submissions have passed the checks before either has written anything
        return out
    monkeypatch.setattr(scoring, "check_bundle", slow)
    results = []

    def go():
        try:
            results.append(("ok", bundles.ingest(ctx, user, raw)))
        except bundles.BundleError as e:
            results.append(("err", e))
    ts = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in ts]
    [t.join(20) for t in ts]
    kinds = sorted(k for k, _ in results)
    assert kinds == ["err", "ok"], results
    err = next(v for k, v in results if k == "err")
    assert err.status == 422 and "challenge already used" in err.body["reasons"][0]
    with ctx.db.read() as c:
        assert c.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 1
        assert c.execute("SELECT used FROM challenges").fetchone()[0] == 1
    assert len(list(ctx.settings.bundles_dir.iterdir())) == 1  # the loser left no file behind
    assert len(list(ctx.settings.traces_dir.iterdir())) == 1


def test_failure_after_staging_leaves_nothing_and_keeps_the_challenge(api, ctx, monkeypatch):
    key = api.key()
    ch = api.challenge(key, ["c1", "c8"])
    raw = gz(make_bundle(ch["id"], ch["nonce"], ("c1", "c8")))
    calls = {"n": 0}
    real = bundles.os.replace

    def flaky(a, b):
        calls["n"] += 1
        if calls["n"] == 2:  # the second file fails to move into place
            raise OSError("disk full")
        return real(a, b)
    monkeypatch.setattr(bundles.os, "replace", flaky)
    assert api.submit(key, raw).status_code == 500
    monkeypatch.undo()
    with ctx.db.read() as c:
        assert c.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0 and c.execute("SELECT used FROM challenges").fetchone()[0] == 0
    assert list(ctx.settings.bundles_dir.iterdir()) == [] and list(ctx.settings.traces_dir.iterdir()) == []
    assert api.submit(key, raw).status_code == 200  # the same challenge still works


def test_database_failure_removes_staged_files(api, ctx, monkeypatch):
    key = api.key()
    ch = api.challenge(key, ["c1"])
    raw = gz(make_bundle(ch["id"], ch["nonce"], ("c1",)))
    monkeypatch.setattr(bundles, "new_run_id", lambda: "fixedid")
    assert api.submit(key, raw).status_code == 200
    ch2 = api.challenge(key, ["c1"])
    raw2 = gz(make_bundle(ch2["id"], ch2["nonce"], ("c1",)))
    assert api.submit(key, raw2).status_code == 500  # primary key clash on the run id
    assert sorted(p.name for p in ctx.settings.bundles_dir.iterdir()) == ["fixedid.bmx.gz"]
    assert sorted(p.name for p in ctx.settings.traces_dir.iterdir()) == ["fixedid.c1.json.gz"]
    with ctx.db.read() as c:
        assert c.execute("SELECT used FROM challenges WHERE id=?", (ch2["id"],)).fetchone()[0] == 0


def test_no_partially_written_file_is_ever_visible(tmp_path):
    p = tmp_path / "x.bin"
    bundles.atomic_write(p, b"abc")
    assert p.read_bytes() == b"abc" and [q.name for q in tmp_path.iterdir()] == ["x.bin"]
    tmp = bundles.stage(tmp_path / "y.bin", b"zzz")
    assert not (tmp_path / "y.bin").exists() and tmp.name.startswith(".y.bin.tmp-")
    import os
    os.utime(tmp, (0, 0))
    bundles.sweep_tmp(tmp_path)
    assert not tmp.exists()


def test_busy_ingest_queue_answers_503(api, ctx):
    key = api.key()
    ctx.ingest_waiting = ctx.settings.ingest_waiting_max
    r = api.submit(key, b"x")
    ctx.ingest_waiting = 0
    assert r.status_code == 503 and r.headers["retry-after"]


# ------------------------------------------------------------ connections
def test_every_sqlite_connection_is_closed(app, api, monkeypatch):
    opened = []
    real = sqlite3.connect

    class Tracked(sqlite3.Connection):
        closed = False

        def close(self):
            self.closed = True
            super().close()

    def connect(*a, **k):
        c = real(*a, factory=Tracked, **k)
        opened.append(c)
        return c
    monkeypatch.setattr("benchmaxxing.db.sqlite3.connect", connect)
    from fastapi.testclient import TestClient
    c = TestClient(app, raise_server_exceptions=False)
    a = Api(c)
    r, key, _ = a.run()
    for p in ("/api/board", "/api/facets", "/api/runs", "/api/runs/" + r.json()["id"], "/api/health", "/", "/run/" + r.json()["id"],
              "/compare?runs=" + r.json()["id"], "/api/runs/nope/flag"):
        c.get(p)
    c.post("/api/runs/%s/flag" % r.json()["id"], json={"reason": "x"}, headers=auth(key))
    assert len(opened) > 10 and all(x.closed for x in opened)


# ------------------------------------------------------------ read endpoints
def test_get_run_and_flag_validate(api, client):
    r, key, _ = api.run()
    rid = r.json()["id"]
    for bad in ("a.b", "a%20b", "a%0A", "..%2F..%2Fetc", "x" * 40):
        assert client.get("/api/runs/" + bad).status_code == 404
        assert client.get("/api/runs/%s/bundle" % bad).status_code == 404
        assert client.get("/api/runs/%s/trace/c1" % bad).status_code == 404
    assert client.get("/api/runs/nope").json() == {"detail": "no such run"}
    assert client.post("/api/runs/nope/flag", json={"reason": "x"}, headers=auth(key)).status_code == 404
    assert client.post("/api/runs/a.b/flag", json={}, headers=auth(key)).status_code == 404
    ok = client.post("/api/runs/%s/flag" % rid, json={"reason": "looks odd"}, headers=auth(key))
    assert ok.json() == {"ok": True} and client.get("/api/runs/" + rid).json()["flags"] == 1
    assert client.post("/api/runs/%s/flag" % rid, json={"reason": 12}, headers=auth(key)).status_code == 200
    # a hidden run takes no flags and serves nothing
    client.post("/api/admin/runs/" + rid, json={"hidden": True}, headers={"x-admin-token": "adm"})
    assert client.post("/api/runs/%s/flag" % rid, json={}, headers=auth(key)).status_code == 404
    assert client.get("/api/runs/" + rid).status_code == 404 and client.get("/api/runs/%s/bundle" % rid).status_code == 404
    assert client.get("/api/runs/%s/trace/c1" % rid).status_code == 404
    assert client.get("/api/board?scene=c1").json()["rows"] == []


def test_board_parameters_keep_strict_behaviour(client):
    assert client.get("/api/board?scene=zz").json() == {"detail": "unknown scene"}
    assert client.get("/api/board?limit=abc").status_code == 422
    assert client.get("/api/board?best=x").status_code == 422
    assert client.get("/api/board?sort=whatever").status_code == 200
    assert client.get("/api/runs?limit=0").status_code == 200


def test_board_filters_sort_best_and_limit(ctx, client):
    seed(ctx.db, [
        dict(id="r1", handle="ann", hf_id="o/a", quant="Q", engine="vllm", gpu_name="G1", created=1, scenes={"c64": {"agg_tps": 100.0, "ttft_median_s": 2.0}}),
        dict(id="r2", handle="ann", hf_id="o/a", quant="Q", engine="vllm", gpu_name="G1", created=2, scenes={"c64": {"agg_tps": 300.0, "ttft_median_s": 1.0}}),
        dict(id="r3", handle="bob", hf_id="o/b", quant="Q", engine="sglang", gpu_name="G2", created=3, scenes={"c64": {"agg_tps": 200.0, "ttft_median_s": 0.5, "tok_per_joule": 1.5}}, scene_status="flagged"),
        dict(id="r4", handle="bob", hf_id="o/c", quant="Q", engine="sglang", gpu_name="G2", created=4, scenes={"c64": {"agg_tps": 50.0}}, hidden=1),
    ])
    ids = lambda q: [r["id"] for r in client.get("/api/board?scene=c64" + q).json()["rows"]]
    assert ids("") == ["r2", "r3"]                       # best run per setup, hidden run absent
    assert ids("&best=0") == ["r2", "r3", "r1"]
    assert ids("&sort=ttft") == ["r3", "r2"] and ids("&sort=ttft&best=0") == ["r3", "r2", "r1"]
    assert ids("&sort=efficiency&best=0") == ["r3", "r1", "r2"]  # a missing value sorts last, ties keep table order
    assert ids("&engine=sglang") == ["r3"] and ids("&model=o/a&best=0") == ["r2", "r1"]
    assert ids("&gpu=G2") == ["r3"] and ids("&status=flagged") == ["r3"] and ids("&status=verified&best=0") == ["r2", "r1"]
    assert ids("&best=0&limit=1") == ["r2"] and ids("&limit=0") == ["r2"]
    assert client.get("/api/facets").json() == {"hf_id": ["o/a", "o/b"], "gpu_name": ["G1", "G2"], "engine": ["sglang", "vllm"],
                                                "runs": 3, "submitters": 2, "tokens": 3000}


def test_etags_and_cache_headers(client, ctx):
    seed(ctx.db, [dict(id="r1", handle="ann", hf_id="o/a", engine="vllm", gpu_name="G", scenes={"c64": {}})])
    for path in ("/api/board", "/api/suite", "/api/facets", "/api/runs", "/api/runs/r1"):
        r = client.get(path)
        assert r.status_code == 200 and r.headers["etag"] and "max-age" in r.headers["cache-control"], path
        r2 = client.get(path, headers={"if-none-match": r.headers["etag"]})
        assert r2.status_code == 304 and r2.content == b"", path
        assert client.get(path, headers={"if-none-match": '"other", ' + r.headers["etag"]}).status_code == 304
        assert client.get(path, headers={"if-none-match": '"other"'}).status_code == 200
    seed(ctx.db, [dict(id="r2", handle="ann", hf_id="o/a", engine="vllm", gpu_name="G", scenes={"c64": {"agg_tps": 5.0}})])
    ctx.snapshot.invalidate()
    assert client.get("/api/board").json()["rows"][0]["id"] == "r1"


def test_snapshot_follows_outside_writes(client, ctx):
    seed(ctx.db, [dict(id="r1", handle="ann", hf_id="o/a", engine="vllm", gpu_name="G", scenes={"c64": {}})])
    assert len(client.get("/api/board?best=0").json()["rows"]) == 1
    seed(ctx.db, [dict(id="r2", handle="ann", hf_id="o/a", engine="vllm", gpu_name="G", scenes={"c64": {}})])  # another process
    assert len(client.get("/api/board?best=0").json()["rows"]) == 2


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["version"] == "2.0.0"
    assert r.headers["cache-control"] == "no-store"


def test_suite_endpoint_shape(client):
    s = client.get("/api/suite").json()
    assert s["version"] == "bmx-suite-1" and list(s["scenes"]) == list(bmx.SCENES) and s["tool_url"] == "/bmx.py"
    assert len(s["corpus_sha256"]) == 64 and s["tool_version"] == bmx.VERSION and len(s["tool_sha256"]) == 64


# ------------------------------------------------------------ admin
def test_admin_auth(client, api):
    api.key("carol")
    assert client.post("/api/admin/runs/x", json={}).status_code == 403
    assert client.post("/api/admin/runs/x", json={}, headers={"x-admin-token": "wrong"}).status_code == 403
    assert client.post("/api/admin/runs/x", json={}, headers={"x-admin-token": "caf\u00e9".encode("latin-1")}).status_code == 403  # non-ASCII: no 500
    assert client.post("/api/admin/users/carol", json={"verified_org": "Org"}, headers={"x-admin-token": "adm"}).json() == {"ok": True}


def test_admin_without_a_token_configured_is_always_403(tmp_path):
    s = Settings(data=tmp_path / "d", site=__import__("support").REPO / "site", admin="")
    c = TestClient(create_app(s), raise_server_exceptions=False)
    assert c.post("/api/admin/runs/x", json={}, headers={"x-admin-token": ""}).status_code == 403


def test_admin_status_change_moves_the_board(client, ctx):
    seed(ctx.db, [dict(id="r1", handle="ann", hf_id="o/a", engine="vllm", gpu_name="G", scenes={"c64": {}})])
    assert client.get("/api/board?status=flagged").json()["rows"] == []
    client.post("/api/admin/runs/r1", json={"status": "flagged"}, headers={"x-admin-token": "adm"})
    assert [r["id"] for r in client.get("/api/board?status=flagged").json()["rows"]] == ["r1"]
