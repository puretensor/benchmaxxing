"""Re-scoring stored bundles: same flags, same output lines, and it changes only what the rules change."""
import subprocess
import sys

from benchmaxxing import bundles
from support import REPO, gz


def lines_of(ctx, ids=(), dry=False):
    out = []
    bundles.rescore(ctx, list(ids), dry_run=dry, out=lambda *a: out.append(" ".join(str(x) for x in a)))
    return out


def test_rescore_updates_status_and_metrics(api, ctx, client):
    r, key, b = api.run()
    rid = r.json()["id"]
    assert lines_of(ctx) == [rid + " verified -> verified "]
    with ctx.db.tx() as c:  # pretend an earlier rule set judged it wrongly
        c.execute("UPDATE runs SET status='flagged', checks='[]' WHERE id=?", (rid,))
        c.execute("UPDATE scenes SET status='flagged', metrics='{}' WHERE run_id=?", (rid,))
    assert lines_of(ctx, dry=True) == [rid + " flagged -> verified "]
    assert client.get("/api/runs/" + rid).json()["status"] == "flagged"        # dry run left it alone
    assert lines_of(ctx, [rid]) == [rid + " flagged -> verified "]
    run = client.get("/api/runs/" + rid).json()
    assert run["status"] == "verified" and len(run["checks"]) == 13 and run["scenes"]["c8"]["agents"] == 8


def test_rescore_reports_missing_bundles_and_unknown_ids(api, ctx):
    r, _, _ = api.run()
    rid = r.json()["id"]
    (ctx.settings.bundles_dir / (rid + ".bmx.gz")).unlink()
    assert lines_of(ctx) == [rid + " no stored bundle, skipped"]
    assert lines_of(ctx, ["nope"]) == []


def test_rescore_leaves_corrupt_bundles_alone_without_crashing(api, ctx):
    r, _, _ = api.run()
    rid = r.json()["id"]
    (ctx.settings.bundles_dir / (rid + ".bmx.gz")).write_bytes(gz({"format": "bmx/1", "suite": "bmx-suite-1"}))
    (out,) = lines_of(ctx)
    assert out.startswith(rid + " re-check hit hard errors, left unchanged:") or "left unchanged" in out
    (ctx.settings.bundles_dir / (rid + ".bmx.gz")).write_bytes(b"garbage")
    assert "left unchanged" in lines_of(ctx)[0]


def test_cli_usage_and_flags(tmp_path):
    env = {"BMX_DATA": str(tmp_path / "d"), "BMX_SITE": str(REPO / "site"), "PATH": "/usr/bin:/bin"}
    run = lambda *a: subprocess.run([sys.executable, str(REPO / "server" / "app.py"), *a], cwd=REPO / "server", env=env,
                                    capture_output=True, text=True)
    assert run().returncode != 0 and "usage: app.py rescore" in run().stderr
    assert "name run ids or pass --all" in run("rescore").stderr
    ok = run("rescore", "--dry-run", "--all")
    assert ok.returncode == 0 and ok.stdout == ""
