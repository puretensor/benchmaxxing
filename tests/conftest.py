import os
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import support  # noqa: E402,F401  (puts server/ and tool/ on sys.path)

from benchmaxxing.app import create_app  # noqa: E402
from benchmaxxing.config import Settings  # noqa: E402


@pytest.fixture
def settings(tmp_path):
    return Settings(data=tmp_path / "data", site=support.REPO / "site", admin="adm", ip_salt="salt")


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    from fastapi.testclient import TestClient
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def api(client):
    return support.Api(client)


@pytest.fixture
def ctx(app):
    return app.state.ctx


@pytest.fixture
def proddata(tmp_path):
    """A COPY of the production data directory named by BMX_PRODDATA; skips when it is not available (the repository is
    public and carries none of it)."""
    src = os.environ.get("BMX_PRODDATA")
    if not src or not Path(src, "bmx.sqlite3").exists():
        pytest.skip("BMX_PRODDATA is not set: production data is not available")
    dst = tmp_path / "proddata"
    shutil.copytree(src, dst)
    return dst
