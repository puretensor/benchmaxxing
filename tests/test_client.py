"""The real tool end to end: tool/bmx.py run --submit against a fake OpenAI endpoint, with BMX_API pointing at a live
server. Proves the frozen client and the rewritten server still speak to each other."""
import os
import subprocess
import sys
import threading
import time
import urllib.request

import pytest
import uvicorn

from fake_openai import FakeServer
from support import REPO


@pytest.fixture
def live(app):
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield "http://127.0.0.1:%d" % port
    server.should_exit = True
    t.join(10)


def bmx(args, api, home):
    import site
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "BMX_API": api, "PYTHONPATH": site.getusersitepackages()}
    return subprocess.run([sys.executable, str(REPO / "tool" / "bmx.py"), *args], capture_output=True, text=True, env=env, timeout=240, cwd=home)


def test_tool_runs_a_suite_and_submits(live, tmp_path):
    key = __import__("json").loads(urllib.request.urlopen(urllib.request.Request(
        live + "/api/keys", data=b'{"handle":"clienttest"}', method="POST")).read())["key"]
    with FakeServer(tokens=60) as fake:
        p = bmx(["run", "--base", fake.base, "--hf-id", "org/fake-model", "--quant", "FP8", "--scenes", "c1,c8", "--key", key,
                 "--gpu-local", "false", "--gpu-name", "Fake GPU 9000", "--gpu-count", "2", "--vram-gb", "24",
                 "--command", "fake serve", "--gap", "0", "--submit"], live, tmp_path)
    assert p.returncode == 0, p.stderr + p.stdout
    first = p.stdout.splitlines()[0]
    assert first.startswith("run ") and first.endswith(": verified"), p.stdout
    rid = first.split()[1].rstrip(":")
    assert "%s/run/%s" % (live, rid) in p.stdout and "check failed" not in p.stdout
    run = __import__("json").loads(urllib.request.urlopen(live + "/api/runs/" + rid).read())
    assert run["hardware"] == "2x Fake GPU 9000" and run["hf_id"] == "org/fake-model" and run["handle"] == "clienttest"
    assert run["scenes"]["c8"]["generated"] == 8 * 60 and run["scenes"]["c1"]["agents"] == 1
    assert run["meta"]["engine"]["command"] == "fake serve" and run["meta"]["tool"]["name"] == "bmx"
    assert urllib.request.urlopen("%s/run/%s" % (live, rid)).status == 200
    # a second run with the same challenge is impossible; a new one works
    with FakeServer(tokens=40) as fake:
        p2 = bmx(["run", "--base", fake.base, "--hf-id", "org/fake-model", "--scenes", "c1", "--key", key, "--gpu-local", "false",
                  "--gap", "0", "--submit"], live, tmp_path)
    assert p2.returncode == 0 and ": verified" in p2.stdout, p2.stderr + p2.stdout


def test_tool_gets_the_suite_description_and_a_clear_rejection(live, tmp_path):
    suite = __import__("json").loads(urllib.request.urlopen(live + "/api/suite").read())
    assert suite["version"] == "bmx-suite-1"
    p = bmx(["submit", str(tmp_path / "missing.bmx.gz"), "--key", "bmx_nope"], live, tmp_path)
    assert p.returncode != 0


def test_tool_runs_high_concurrency_c128_end_to_end(live, tmp_path):
    key = __import__("json").loads(urllib.request.urlopen(urllib.request.Request(
        live + "/api/keys", data=b'{"handle":"highc"}', method="POST")).read())["key"]
    with FakeServer(tokens=16) as fake:
        p = bmx(["run", "--base", fake.base, "--hf-id", "org/dp-ep-model", "--quant", "MXFP4", "--engine", "ember",
                 "--scenes", "c1,c128", "--key", key, "--gpu-local", "false", "--gpu-name", "Fake GPU 9000",
                 "--gpu-count", "4", "--vram-gb", "96", "--gap", "0", "--submit"], live, tmp_path)
    assert p.returncode == 0, p.stderr + p.stdout
    first = p.stdout.splitlines()[0]
    assert first.startswith("run ") and first.endswith(": verified"), p.stdout
    rid = first.split()[1].rstrip(":")
    run = __import__("json").loads(urllib.request.urlopen(live + "/api/runs/" + rid).read())
    assert run["scenes"]["c128"]["agents"] == 128 and run["scenes"]["c128"]["generated"] == 128 * 16
    assert run["engine"] == "ember"
