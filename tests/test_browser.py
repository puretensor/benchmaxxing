"""What a visitor sees after the interactions that once went wrong, in a real browser. Needs the system python3 with playwright
and its browsers (the venv has neither), so it skips where they are not installed."""
from contextlib import contextmanager
import json
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

from benchmaxxing.app import create_app
from benchmaxxing.config import Settings
from support import REPO, seed

HERE = Path(__file__).parent


def have_browser(py):
    try:
        return subprocess.run([py, "-c", "from playwright.sync_api import sync_playwright as s\nwith s() as p: p.chromium.executable_path"],
                              capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


PY = shutil.which("python3") or "python3"
pytestmark = pytest.mark.skipif(not have_browser(PY), reason="no python3 with playwright and a browser here")


@pytest.fixture(scope="module")
def live(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("live")
    s = Settings(data=tmp_path / "d", site=REPO / "site", admin="a", ip_salt="s", dev=True)
    app = create_app(s)
    seed(app.state.ctx.db, [   # one setup whose best run differs by load, and a second setup
        dict(id="alphaone", handle="ann", hf_id="o/alpha", quant="FP8", engine="vllm", gpu_name="G1", created=1,
             scenes={"c1": {"agg_tps": 100.0}, "c8": {"agg_tps": 300.0}, "c32": {"agg_tps": 600.0}, "c64": {"agg_tps": 700.0}, "ctx32k": {"agg_tps": 90.0}}),
        dict(id="alphatwo", handle="ann", hf_id="o/alpha", quant="FP8", engine="vllm", gpu_name="G1", created=2,
             scenes={"c1": {"agg_tps": 90.0}, "c8": {"agg_tps": 400.0}, "c32": {"agg_tps": 500.0}, "c64": {"agg_tps": 600.0}}),
        dict(id="betaone", handle="bob", hf_id="o/beta", quant="Q4", engine="sglang", gpu_name="G2", created=3,
             scenes={"c1": {"agg_tps": 50.0}, "c8": {"agg_tps": 200.0}, "c32": {"agg_tps": 300.0}, "c64": {"agg_tps": 400.0}}),
    ])
    with serve(app) as url:
        yield url


@contextmanager
def serve(app):
    import uvicorn
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0)); port = sk.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True); t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    try:
        yield "http://127.0.0.1:%d" % port
    finally:
        server.should_exit = True
        t.join(5)


@pytest.fixture(scope="module")
def seen(live):
    r = subprocess.run([PY, str(HERE / "browser" / "checks.py"), live], capture_output=True, text=True, timeout=240)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_focus_stays_on_the_ruler_stop_between_every_kind_of_load(seen):
    assert [seen["focus_" + s] for s in ("ctx32k", "c1", "c8")] == ["ctx32k", "c1", "c8"]


def test_back_restores_the_search_box(seen):
    assert seen["typed_rows"] == 1 and seen["back_q"] == "" and seen["back_url"].endswith("/board") and seen["back_rows"] == 2


def test_a_pick_follows_its_setup_to_another_loads_best_run(seen):
    assert seen["pick_checked_at_c8"] == 1 and seen["pick_tray"].startswith("1 picked") and seen["pick_tray_after"] == 0
    assert seen["pick_removed_from_tray"] == 0


def test_the_last_load_chosen_wins_over_a_slow_earlier_one(seen):
    assert seen["race_url"].endswith("/board?scene=c8") and seen["race_current"] == "c8"


def test_larger_text_does_not_push_the_page_sideways(seen):
    over = {k: v for k, v in seen.items() if k.startswith("overflow_")}
    assert over and all(v <= 0 for v in over.values()), over
    assert seen["menu_inside_320"] and seen["menu_inside_390"]
    assert seen["errors"] == []


def test_speed_dashboard_control_state(seen):
    assert seen["search_focus"] == [True, True, True]
    assert seen["pinned"] == "alphatwo"
    assert seen["speed_sort"] == "per_agent_tps"
    assert seen["curve"] and seen["mobile_pick"]
