"""The latency table supplements stored runs without changing their score records."""
import gzip
import json
import sqlite3

import pytest

from benchmaxxing import bundles, cli, db, scoring
from support import gz, make_bundle


def saved(ctx):
    with ctx.db.read() as c:
        return [tuple(r) for r in c.execute("SELECT * FROM scene_latency ORDER BY run_id,scene")]


def scores(ctx):
    with ctx.db.read() as c:
        return tuple([tuple(r) for r in c.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                     for table in ("runs", "scenes", "challenges"))


def archive(ctx, rid):
    return ctx.settings.bundles_dir / (rid + ".bmx.gz")


def backfill(ctx, ids=(), dry_run=False):
    lines = []
    bundles.backfill_latency(ctx.settings, ids, dry_run=dry_run, out=lambda *a: lines.append(" ".join(map(str, a))))
    return lines


def clear_latency(ctx):
    with ctx.db.tx() as c:
        c.execute("DELETE FROM scene_latency")


def test_ingest_stores_only_eligible_scenes_and_preserves_score_contract(api, ctx):
    key = api.key()
    ch = api.challenge(key, ["c1", "c8"])
    b = make_bundle(ch["id"], ch["nonce"], tokens=11)
    b["scenes"][1]["token_timing"] = "chunk"  # plausible totals, unconfirmed individual events
    rid = api.submit(key, gz(b)).json()["id"]
    assert saved(ctx) == [(rid, "c1", 20.0, 20.0, 10, db.LATENCY_VERSION)]
    with ctx.db.read() as c:
        stored = {r["scene"]: json.loads(r["metrics"]) for r in c.execute("SELECT * FROM scenes")}
    for sc in b["scenes"]:
        assert stored[sc["scene"]] == scoring.scene_metrics(sc, scoring.bmx.SCENES[sc["scene"]])
        assert not any(k.startswith("itl_") for k in stored[sc["scene"]])
    clear_latency(ctx)
    backfill(ctx)
    assert saved(ctx) == [(rid, "c1", 20.0, 20.0, 10, db.LATENCY_VERSION)]


def test_cli_dry_run_on_legacy_database_then_migration_and_repeat(api, ctx, monkeypatch, capsys):
    response, _, _ = api.run(tokens=11)
    rid = response.json()["id"]
    original = scores(ctx)
    with ctx.db.tx() as c:
        c.execute("DROP TABLE scene_latency")
        c.execute("PRAGMA user_version=1")
    monkeypatch.setenv("BMX_DATA", str(ctx.settings.data))
    with pytest.raises(SystemExit):
        cli.main(["latency"])
    cli.main(["latency", "--all", "--dry-run"])
    assert rid in capsys.readouterr().out
    with ctx.db.read() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 1
        assert not c.execute("SELECT * FROM sqlite_master WHERE name='scene_latency'").fetchone()
    cli.main(["latency", "--all"])
    expected = [(rid, "c1", 20.0, 20.0, 10, 1), (rid, "c8", 20.0, 20.0, 80, 1)]
    assert saved(ctx) == expected
    with ctx.db.tx() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION == 2
        c.execute("CREATE TRIGGER no_rewrite BEFORE UPDATE ON scene_latency BEGIN SELECT RAISE(ABORT, 'rewrite'); END")
    cli.main(["latency", rid])
    assert saved(ctx) == expected
    assert scores(ctx) == original


@pytest.mark.parametrize("damage", ["absent", "gzip", "json", "duplicate", "other model", "agents", "generated",
                                    "token_timing", "raw cap", "compressed cap"])
def test_backfill_skips_bad_archives_without_leaking_contents(api, ctx, damage):
    response, _, b = api.run(tokens=6)
    rid = response.json()["id"]
    clear_latency(ctx)
    path = archive(ctx, rid)
    if damage == "absent":
        path.unlink()
    elif damage == "gzip":
        path.write_bytes(b"broken PRIVATE")
    elif damage == "json":
        path.write_bytes(gzip.compress(b"broken PRIVATE"))
    elif damage == "duplicate":
        b["scenes"][1] = b["scenes"][0]
        path.write_bytes(gz(b))
    elif damage == "other model":
        b["model"]["hf_id"] = "org/PRIVATE"
        path.write_bytes(gz(b))
    elif damage in ("agents", "generated", "token_timing"):
        with ctx.db.tx() as c:
            m = json.loads(c.execute("SELECT metrics FROM scenes WHERE scene='c8'").fetchone()[0])
            m[damage] = "PRIVATE"
            c.execute("UPDATE scenes SET metrics=? WHERE scene='c8'", (json.dumps(m),))
    elif damage == "raw cap":
        ctx.settings.max_raw = 10
    elif damage == "compressed cap":
        ctx.settings.max_gz = 10
    original = scores(ctx)
    line, = backfill(ctx)
    assert rid in line and "skipped" in line and "PRIVATE" not in line
    assert saved(ctx) == [] and scores(ctx) == original


def test_one_bad_archive_does_not_block_other_runs_or_change_existing_rows(api, ctx):
    first = api.run(tokens=3)[0].json()["id"]
    second = api.run(tokens=4)[0].json()["id"]
    clear_latency(ctx)
    original = scores(ctx)
    backfill(ctx, [first])
    before = saved(ctx)
    assert {r[0] for r in before} == {first}
    archive(ctx, first).write_bytes(b"no longer valid")
    out = backfill(ctx)
    assert len(out) == 2 and any("skipped" in line and first in line for line in out)
    after = saved(ctx)
    assert [r for r in after if r[0] == first] == before
    assert {r[0] for r in after} == {first, second}
    assert scores(ctx) == original


def fail_second_scene(ctx):
    with ctx.db.tx() as c:
        c.execute("CREATE TRIGGER fail_write BEFORE INSERT ON scene_latency WHEN NEW.scene='c8' "
                  "BEGIN SELECT RAISE(ABORT, 'failure'); END")


def test_ingest_latency_failure_rolls_back_challenge_and_all_files(api, ctx):
    fail_second_scene(ctx)
    response, _, _ = api.run(tokens=5)
    assert response.status_code == 500
    runs, scenes, challenges = scores(ctx)
    assert not runs and not scenes and challenges[0][-1] == 0
    assert not saved(ctx)
    assert not list(ctx.settings.bundles_dir.iterdir()) and not list(ctx.settings.traces_dir.iterdir())


def test_backfill_write_failure_rolls_back_all_scenes_in_run(api, ctx):
    api.run(tokens=5)
    clear_latency(ctx)
    original = scores(ctx)
    fail_second_scene(ctx)
    with pytest.raises(sqlite3.IntegrityError):
        backfill(ctx)
    assert not saved(ctx)
    assert scores(ctx) == original


def test_backfill_rechecks_scene_rows_after_archive_calculation(api, ctx, monkeypatch):
    rid = api.run(tokens=5)[0].json()["id"]
    clear_latency(ctx)
    calculate = scoring.inter_token_metrics

    def concurrent_rescore(sc):
        if sc["scene"] == "c8":
            # The scan must not hold a write lock and must not commit stale results.
            with ctx.db.tx() as c:
                c.execute("UPDATE scenes SET metrics='{}' WHERE run_id=? AND scene='c1'", (rid,))
        return calculate(sc)

    monkeypatch.setattr(scoring, "inter_token_metrics", concurrent_rescore)
    line, = backfill(ctx)
    assert "changed" in line and "skipped" in line
    assert not saved(ctx)
