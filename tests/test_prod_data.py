"""Scoring parity against stored runs. Needs a copy of the production data directory (BMX_PRODDATA=<dir holding
bmx.sqlite3 and bundles/>); skipped cleanly without it, because the repository is public and carries none of that data."""
import json

from benchmaxxing import bundles, scoring
from benchmaxxing.app import create_app
from benchmaxxing.config import Settings
from support import REPO, bmx


def test_stored_bundles_rescore_to_the_stored_results(proddata):
    ctx = create_app(Settings(data=proddata, site=REPO / "site", admin="x")).state.ctx
    with ctx.db.read() as c:
        runs = c.execute("SELECT * FROM runs").fetchall()
    assert runs, "the data directory has no runs"
    checked = 0
    for r in runs:
        p = proddata / "bundles" / (r["id"] + ".bmx.gz")
        if not p.exists():
            continue
        b = json.loads(bundles.gunzip_capped(p.read_bytes(), 200 << 20))
        with ctx.db.read() as c:
            user = c.execute("SELECT * FROM users WHERE id=?", (r["user_id"],)).fetchone()
            ch = bundles.lookup_challenge(c, b)
            stored = {s["scene"]: json.loads(s["metrics"]) for s in c.execute("SELECT * FROM scenes WHERE run_id=?", (r["id"],))}
        hard, checks = scoring.check_bundle(b, user, ch, ctx.suite, rescore=True)
        assert hard == [], (r["id"], hard)
        assert scoring.shape_problems(b) == []
        # stored details may carry an earlier rule version's wording; the checks themselves and their verdicts must agree
        assert [(c["name"], c["ok"]) for c in checks] == [(c["name"], c["ok"]) for c in json.loads(r["checks"])], r["id"]
        assert ("verified" if all(c["ok"] for c in checks) else "flagged") == r["status"], r["id"]
        for sc in b["scenes"]:
            assert scoring.scene_metrics(sc, bmx.SCENES[sc["scene"]]) == stored[sc["scene"]], (r["id"], sc["scene"])
        checked += 1
    assert checked >= 1


def test_rescore_dry_run_output_on_the_copy(proddata):
    ctx = create_app(Settings(data=proddata, site=REPO / "site", admin="x")).state.ctx
    lines = []
    bundles.rescore(ctx, [], dry_run=True, out=lambda *a: lines.append(" ".join(str(x) for x in a)))
    assert lines and all(" -> " in l or "skipped" in l for l in lines)
    with ctx.db.read() as c:
        before = [tuple(r) for r in c.execute("SELECT id,status,checks FROM runs ORDER BY id")]
    bundles.rescore(ctx, [], dry_run=True, out=lambda *a: None)
    with ctx.db.read() as c:
        assert [tuple(r) for r in c.execute("SELECT id,status,checks FROM runs ORDER BY id")] == before  # a dry run writes nothing


def test_every_stored_trace_and_bundle_is_served(proddata):
    from fastapi.testclient import TestClient
    c = TestClient(create_app(Settings(data=proddata, site=REPO / "site", admin="x")), raise_server_exceptions=False)
    for run in c.get("/api/runs?limit=100").json()["runs"]:
        assert c.get("/api/runs/%s/bundle" % run["id"]).status_code == 200
        for sc in run["scenes"]:
            assert c.get("/api/runs/%s/trace/%s" % (run["id"], sc)).status_code == 200
        assert c.get("/run/" + run["id"]).status_code == 200
