"""Bundles in and out: a streaming gunzip with a hard cap, ingest of one submission (run in a worker thread, one at a
time), atomic file writes, and re-scoring of stored bundles."""
import gzip
import json
import os
import secrets
import sqlite3
import time
import zlib
from pathlib import Path

from . import scoring
from .scoring import bmx


MAX_MEMBERS = 8   # the client sends one gzip member; a few more are tolerated, not thousands

class BundleError(Exception):
    """A submission that cannot be stored. `status` is the HTTP status and `body` the JSON payload to send."""

    def __init__(self, status, detail=None, body=None):
        super().__init__(detail)
        self.status, self.detail, self.body = status, detail, body


def gunzip_capped(data, cap):
    """Inflate gzip data (one or more members) and stop with BundleError(413) the moment the output passes `cap` bytes.
    Never holds more than cap + one chunk. Bad or truncated gzip raises BundleError(400)."""
    out, total, members = [], 0, 0
    rest = bytes(data)
    while True:
        members += 1
        if members > MAX_MEMBERS:  # each member restarts the inflater and copies the tail: an unbounded count is quadratic
            raise BundleError(400, "not a gzip JSON bundle")
        d = zlib.decompressobj(31)
        try:
            buf = rest
            while not d.eof:
                chunk = d.decompress(buf, 1 << 20)
                buf = d.unconsumed_tail
                total += len(chunk)
                if total > cap:
                    raise BundleError(413, "bundle too large")
                out.append(chunk)
                if not chunk and not buf:
                    break
            if not d.eof:
                raise zlib.error("truncated gzip data")
        except zlib.error:
            raise BundleError(400, "not a gzip JSON bundle")
        rest = d.unused_data
        if not rest:
            return b"".join(out)
        if rest[:2] != b"\x1f\x8b":
            raise BundleError(400, "not a gzip JSON bundle")


def parse_bundle(raw, max_raw):
    """The bundle object and the gzip bytes to store, from a request body that is gzip or plain JSON."""
    gz = raw[:2] == b"\x1f\x8b"
    data = gunzip_capped(raw, max_raw) if gz else raw
    if len(data) > max_raw:
        raise BundleError(413, "bundle too large")
    try:
        b = json.loads(data)
    except Exception:  # bad UTF-8, bad JSON, or nesting deep enough to exhaust the stack
        raise BundleError(400, "not a gzip JSON bundle")
    if not isinstance(b, dict):
        raise BundleError(400, "not a gzip JSON bundle")
    return b, (bytes(raw) if gz else gzip.compress(raw))


def atomic_write(path, data):
    """Write to a temporary name beside the target, flush it to disk, then rename into place."""
    tmp = stage(path, data)
    os.replace(tmp, path)


def stage(path, data):
    """Write data to a hidden temporary file beside `path` and return its name; the caller renames it into place."""
    path = Path(path)
    tmp = path.with_name(".%s.tmp-%s" % (path.name, secrets.token_hex(4)))
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    return tmp


def sweep_tmp(directory, older_than_s=3600):
    """Delete temporary files left by a crash mid-write."""
    now = time.time()
    for p in Path(directory).glob(".*.tmp-*"):
        try:
            if now - p.stat().st_mtime > older_than_s:
                p.unlink()
        except OSError:
            pass


def new_run_id():
    return secrets.token_urlsafe(9).replace("-", "a").replace("_", "b")


def lookup_challenge(conn, b):
    cid = b.get("challenge")
    return conn.execute("SELECT * FROM challenges WHERE id=?", (cid if isinstance(cid, str) else "",)).fetchone()


def malformed(e):
    if isinstance(e, KeyError):
        return "malformed bundle: missing field %s" % e
    return "malformed bundle: a field has the wrong type or shape (%s)" % type(e).__name__


def build_meta(b, user, now_handle):
    sysd = b.get("system") or {}
    gpus = sysd.get("gpus") or []
    gname = scoring.gpu_short(scoring.clean(gpus[0].get("name"), 80)) if gpus else None
    gcount = len(gpus) or None
    hw = ("%dx %s" % (gcount, gname)) if gname else "unspecified"
    model, eng = b["model"], b.get("engine") or {}
    tool = b.get("tool")
    meta = {"model": {k: scoring.clean(model.get(k), 120) for k in ("served_name", "hf_id", "quant", "revision")},
            "engine": {"name": scoring.clean(eng.get("name"), 40), "version": scoring.clean(eng.get("version"), 60),
                       "command": scoring.clean(eng.get("command"), 1500), "notes": scoring.clean(eng.get("notes"), 2000)},
            "system": {"gpus": [{"name": scoring.clean(g.get("name"), 80), "vram_gb": scoring.number_or_none(g.get("vram_gb")),
                                 "power_limit_w": scoring.number_or_none(g.get("power_limit_w"))} for g in gpus[:16]],
                       "cpu": scoring.clean(sysd.get("cpu"), 120), "ram_gb": scoring.number_or_none(sysd.get("ram_gb")),
                       "os": scoring.clean(sysd.get("os"), 80), "driver": scoring.clean(sysd.get("driver"), 60),
                       "power_source": scoring.clean(sysd.get("power_source"), 60)},
            "tool": ({"name": scoring.clean(tool.get("name"), 40), "version": scoring.clean(tool.get("version"), 40)}
                     if isinstance(tool, dict) else None),
            "gpu_local": bool(b.get("gpu_local")), "submitted_by": now_handle,
            "scenes": [s["scene"] for s in b["scenes"]]}
    return meta, hw, gname, gcount


def ingest(ctx, user, raw):
    """Check and store one submission. Blocking: call from a worker thread. Returns the response dict, or raises
    BundleError (413/400 for a body that is not a bundle, 422 for a bundle that fails the rules)."""
    s = ctx.settings
    b, gz = parse_bundle(raw, s.max_raw)
    del raw
    with ctx.db.read() as c:
        ch = lookup_challenge(c, b)
    try:
        hard, checks = scoring.check_bundle(b, user, ch, ctx.suite)
        if not hard:
            hard = scoring.shape_problems(b)
        if hard:
            raise BundleError(422, body={"error": "rejected", "reasons": hard[:20]})
        status = "verified" if all(c["ok"] for c in checks) else "flagged"
        rid = new_run_id()
        meta, hw, gname, gcount = build_meta(b, user, user["handle"])
        metrics = {}
        for sc in b["scenes"]:
            m = scoring.scene_metrics(sc, bmx.SCENES[sc["scene"]])
            if not scoring.finite_metrics(m):
                raise BundleError(422, body={"error": "rejected", "reasons": ["%s: the numbers do not give finite results" % sc["scene"]]})
            metrics[sc["scene"]] = m
    except BundleError:
        raise
    except UnicodeError:
        raise BundleError(422, body={"error": "rejected", "reasons": ["a text field is not valid Unicode"]})
    except Exception as e:  # missing keys, wrong types, anything a hostile or broken bundle can provoke
        raise BundleError(422, body={"error": "rejected", "reasons": [malformed(e)]})
    staged, placed = [], []
    try:
        bundle_final = s.bundles_dir / (rid + ".bmx.gz")
        staged.append((stage(bundle_final, gz), bundle_final))
        del gz
        for sc in b["scenes"]:
            final = s.traces_dir / ("%s.%s.json.gz" % (rid, sc["scene"]))
            body = gzip.compress(json.dumps(scoring.replay(sc), separators=(",", ":")).encode())
            staged.append((stage(final, body), final))
            del body
        cid = b["challenge"]
        with ctx.db.tx() as c:
            claim = c.execute("UPDATE challenges SET used=1 WHERE id=? AND used=0 AND user_id=?", (cid, user["id"]))
            if claim.rowcount != 1:  # a concurrent submission got there first
                raise BundleError(422, body={"error": "rejected", "reasons": [
                    "challenge already used: each run needs a fresh one"]})
            c.execute("INSERT INTO runs(id,user_id,created,status,hf_id,quant,engine,engine_version,hardware,gpu_name,gpu_count,"
                      "meta,checks) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (rid, user["id"], time.time(), status, meta["model"]["hf_id"], meta["model"]["quant"],
                       meta["engine"]["name"], meta["engine"]["version"], hw, gname, gcount, json.dumps(meta),
                       json.dumps(checks)))
            for sc in b["scenes"]:
                n = sc["scene"]
                sst = "verified" if all(c_["ok"] for c_ in checks if c_["name"].startswith(n + ":")) else "flagged"
                c.execute("INSERT INTO scenes VALUES(?,?,?,?)", (rid, n, json.dumps(metrics[n]), sst))
            for tmp, final in staged:  # files appear only once the rows exist, and vanish again if the commit fails
                os.replace(tmp, final)
                placed.append(final)
    except sqlite3.OperationalError as e:
        _undo(staged, placed)
        raise BundleError(503, "the database is busy, try again shortly") from e
    except UnicodeError:
        _undo(staged, placed)
        raise BundleError(422, body={"error": "rejected", "reasons": ["a text field is not valid Unicode"]})
    except BaseException:
        _undo(staged, placed)
        raise
    ctx.snapshot.invalidate()
    return {"id": rid, "status": status, "checks": checks}


def _undo(staged, placed):
    for tmp, _ in staged:
        Path(tmp).unlink(missing_ok=True)
    for p in placed:
        Path(p).unlink(missing_ok=True)


def rescore(ctx, ids, dry_run=False, out=print):
    """Re-check stored bundles with the current rules and update each run's checks, status and scene metrics.
    Used when a check is fixed, so earlier runs are judged by the same rules as new ones."""
    s = ctx.settings
    with ctx.db.read() as c:
        rows = c.execute("SELECT r.id, r.status, r.user_id FROM runs r" + (" WHERE r.id IN (%s)" % ",".join("?" * len(ids))
                         if ids else ""), ids).fetchall()
    for r in rows:
        p = s.bundles_dir / (r["id"] + ".bmx.gz")
        if not p.exists():
            out(r["id"], "no stored bundle, skipped"); continue
        try:
            b = json.loads(gunzip_capped(p.read_bytes(), s.max_raw))
            with ctx.db.read() as c:
                u = c.execute("SELECT * FROM users WHERE id=?", (r["user_id"],)).fetchone()
                ch = lookup_challenge(c, b)
            hard, checks = scoring.check_bundle(b, u, ch, ctx.suite, rescore=True)
            if not hard:
                hard = scoring.shape_problems(b)
            if not hard:
                new_metrics = {sc["scene"]: scoring.scene_metrics(sc, bmx.SCENES[sc["scene"]]) for sc in b["scenes"]}
        except Exception as e:
            out(r["id"], "re-check failed, left unchanged:", malformed(e) if not isinstance(e, BundleError) else e.detail); continue
        if hard:
            out(r["id"], "re-check hit hard errors, left unchanged:", hard[:3]); continue
        status = "verified" if all(c_["ok"] for c_ in checks) else "flagged"
        failed = [c_["name"] for c_ in checks if not c_["ok"]]
        out(r["id"], r["status"], "->", status, ("failing: " + "; ".join(failed)) if failed else "")
        if dry_run:
            continue
        with ctx.db.tx() as c:
            c.execute("UPDATE runs SET status=?, checks=? WHERE id=?", (status, json.dumps(checks), r["id"]))
            for sc in b["scenes"]:
                n = sc["scene"]
                sst = "verified" if all(c_["ok"] for c_ in checks if c_["name"].startswith(n + ":")) else "flagged"
                c.execute("UPDATE scenes SET metrics=?, status=? WHERE run_id=? AND scene=?",
                          (json.dumps(new_metrics[n]), sst, r["id"], n))
        ctx.snapshot.invalidate()
