"""Hostile and unlucky inputs: many-member gzip, hidden payloads, lone surrogates, odd digits, a locked database,
too many bodies at once, and the rate limits around them."""
import gzip
import json
import sqlite3
import time
import zlib

import pytest

from benchmaxxing import bundles, db as dbmod
from support import Api, gz, make_bundle


def auth(key):
    return {"authorization": "Bearer " + key}


def test_many_member_gzip_is_refused_quickly():
    member = gzip.compress(b"")
    body = member * 200_000
    t = time.time()
    with pytest.raises(bundles.BundleError) as e:
        bundles.gunzip_capped(body, 12 << 20)
    assert e.value.status == 400 and time.time() - t < 1.0
    # a few members are still fine
    assert bundles.gunzip_capped(gzip.compress(b"a") * bundles.MAX_MEMBERS, 100) == b"a" * bundles.MAX_MEMBERS


def test_unknown_top_level_field_is_rejected(client, api):
    key = api.key()
    ch = api.challenge(key, ["c1", "c8"])
    b = make_bundle(ch["id"], ch["nonce"], ("c1", "c8"))
    b["pad"] = [[]] * 10
    r = api.submit(key, gz(b))
    assert r.status_code == 422 and "unknown top-level field" in r.text


def test_raw_cap_default_is_small_enough_for_the_memory_budget(settings):
    assert settings.max_raw <= 12 << 20


@pytest.mark.parametrize("text", ["\ud800", "a\udfffb", "x\ud800y"])
def test_lone_surrogates_never_500(client, api, text):
    assert client.post("/api/keys", content=json.dumps({"handle": "surr%d" % (ord(text[-1]) % 97), "contact": text}).encode(
        "utf-8", "surrogatepass")).status_code == 200
    key = api.key()
    rid = api.run(key)[0].json()["id"]
    r = client.post("/api/runs/%s/flag" % rid, content=json.dumps({"reason": text}).encode("utf-8", "surrogatepass"),
                    headers=auth(key))
    assert r.status_code == 200
    h = {"x-admin-token": "adm"}
    client.post("/api/keys", json={"handle": "orgy"})
    assert client.post("/api/admin/users/orgy", content=json.dumps({"verified_org": text + "x"}).encode(
        "utf-8", "surrogatepass"), headers=h).status_code == 200


def test_lone_surrogate_in_bundle_text_is_stored_clean(client, api):
    key = api.key()
    ch = api.challenge(key, ["c1", "c8"])
    b = make_bundle(ch["id"], ch["nonce"], ("c1", "c8"), quant="a\ud800b")
    raw = gzip.compress(json.dumps(b, ensure_ascii=True).encode())
    r = api.submit(key, raw)
    assert r.status_code == 200, r.text
    assert client.get("/api/runs/" + r.json()["id"]).json()["quant"] == "ab"


@pytest.mark.parametrize("url", ["/board?limit=%C2%B2", "/?limit=%C2%B2", "/submit?gpu_name=x&gpu_count=%C2%B2",
                                 "/submit?gpu_name=x&vram_gb=%C2%B3"])
def test_unicode_digits_in_numeric_parameters_are_not_500(client, url):
    assert client.get(url).status_code == 200


def test_health_answers_head(client):
    assert client.head("/api/health").status_code == 200


def test_busy_replies_do_not_spend_the_daily_allowance(client, api, ctx):
    key = api.key()
    ctx.ingest_waiting = ctx.settings.ingest_waiting_max
    for _ in range(35):
        r = api.submit(key, b"x")
        assert r.status_code == 503 and r.headers["retry-after"] == "30"
    ctx.ingest_waiting = 0
    assert api.submit(key, b"x").status_code != 429


def test_body_slots_are_taken_before_reading(client, api, ctx):
    key = api.key()
    ctx.bodies_reading = ctx.settings.body_slots
    assert api.submit(key, b"x").status_code == 503
    ctx.bodies_reading = 0
    assert api.submit(key, b"x").status_code == 400
    assert ctx.bodies_reading == 0


def test_invalid_and_taken_handles_do_not_use_up_the_key_quota(client):
    h = {"x-real-ip": "198.51.100.7"}
    for _ in range(4):
        assert client.post("/api/keys", json={"handle": "!"}, headers=h).status_code == 400
    assert client.post("/api/keys", json={"handle": "first"}, headers=h).status_code == 200
    for _ in range(4):
        assert client.post("/api/keys", json={"handle": "first"}, headers=h).status_code == 409
    codes = [client.post("/api/keys", json={"handle": "more%d" % i}, headers=h).status_code for i in range(5)]
    assert codes == [200, 200, 200, 200, 429]


def test_trusted_proxies_limit_who_may_set_the_client_address(settings):
    from benchmaxxing.app import create_app
    from fastapi.testclient import TestClient
    settings.trusted_proxies = ("127.0.0.1",)   # the test client's peer is "testclient": its header is ignored
    c = TestClient(create_app(settings), raise_server_exceptions=False)
    codes = [c.post("/api/keys", json={"handle": "prox%d" % i}, headers={"x-real-ip": "203.0.113.%d" % (i + 50)}).status_code
             for i in range(7)]
    assert codes == [200] * 5 + [429, 429]


def test_locked_database_is_503_and_not_a_hang(client, api, ctx, monkeypatch):
    real = sqlite3.connect
    monkeypatch.setattr(dbmod.sqlite3, "connect", lambda *a, **k: real(*a, **{**k, "timeout": 0.2}))
    key = api.key()
    holder = real(str(ctx.settings.db_path), isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    try:
        t = time.time()
        r = client.post("/api/keys", json={"handle": "locked1"})
        assert r.status_code == 503 and r.headers["retry-after"] == "30" and time.time() - t < 5
        assert client.post("/api/challenge", headers=auth(key)).status_code == 503
        assert client.post("/api/runs/abcdefghijkl/flag", json={"reason": "x"}, headers=auth(key)).status_code in (404, 503)
        assert client.post("/api/admin/users/x", json={"banned": 1}, headers={"x-admin-token": "adm"}).status_code in (404, 503)
    finally:
        holder.execute("ROLLBACK")
        holder.close()
