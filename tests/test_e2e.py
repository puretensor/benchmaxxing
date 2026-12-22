"""Submit a synthetic valid bundle through the API and read it back through every surface."""
import gzip
import json

from support import bmx, gz, make_bundle


def test_submit_roundtrip(api, client, settings):
    r, key, b = api.run()
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "verified"
    names = [c["name"] for c in out["checks"]]
    assert "c1: all agents sent together" in names and "c8: agents ran concurrently" in names
    assert "c1: agents ran concurrently" not in names  # one agent: nothing to run together with
    assert len(names) == 6 + 7
    rid = out["id"]
    run = client.get("/api/runs/" + rid).json()
    assert run["scenes"]["c8"]["agents"] == 8 and run["scenes"]["c8"]["generated"] == 8 * 200
    assert run["hf_id"] == "org/model" and run["hardware"] == "1x RTX 9000 Test" and run["flags"] == 0
    assert run["meta"]["tool"] == {"name": "bmx", "version": bmx.VERSION}
    board = client.get("/api/board?scene=c8").json()["rows"]
    assert [x["id"] for x in board] == [rid]
    # trace: gzip the server wrote, replay shape
    t = client.get("/api/runs/%s/trace/c1" % rid)
    assert t.status_code == 200 and t.headers["content-encoding"] == "gzip"
    assert "immutable" in t.headers["cache-control"] and t.headers["etag"]
    assert client.get("/api/runs/%s/trace/c1" % rid, headers={"if-none-match": t.headers["etag"]}).status_code == 304
    replay = t.json()
    assert len(replay["streams"]) == 1 and replay["streams"][0]["tokens"] == 200
    # the stored bundle is exactly what was sent, and downloads
    d = client.get("/api/runs/%s/bundle" % rid)
    assert d.status_code == 200 and "attachment" in d.headers["content-disposition"]
    assert json.loads(gzip.decompress(d.content))["challenge"] == b["challenge"]
    # pages
    page = client.get("/run/" + rid)
    assert page.status_code == 200 and 'property="og:title"' in page.text and "org/model" in page.text
    assert rid in client.get("/board?scene=c8").text


def test_plain_json_is_accepted_and_stored_gzipped(api, client, settings):
    key = api.key()
    ch = api.challenge(key, ["c1"])
    body = json.dumps(make_bundle(ch["id"], ch["nonce"], ("c1",))).encode()
    r = api.submit(key, body, "application/json")
    assert r.status_code == 200, r.text
    stored = (settings.bundles_dir / (r.json()["id"] + ".bmx.gz")).read_bytes()
    assert stored[:2] == b"\x1f\x8b" and json.loads(gzip.decompress(stored))["nonce"] == ch["nonce"]


def test_challenge_is_single_use(api):
    r, key, b = api.run()
    assert r.status_code == 200
    again = api.submit(key, gz(b))
    assert again.status_code == 422
    assert "challenge already used" in again.json()["reasons"][0]


def test_flagged_run_lists_with_reason(api, client):
    key = api.key()
    ch = api.challenge(key, ["c8"])
    b = make_bundle(ch["id"], ch["nonce"], ("c8",), cached=4000, prompt_tokens=4100)
    r = api.submit(key, gz(b))
    assert r.status_code == 200 and r.json()["status"] == "flagged"
    failed = [c for c in r.json()["checks"] if not c["ok"]]
    assert [c["name"] for c in failed] == ["c8: prompts were cold"]
    row = client.get("/api/board?scene=c8").json()["rows"][0]
    assert row["status"] == "flagged"
