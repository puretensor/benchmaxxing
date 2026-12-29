"""Synthetic Frontier examples only. A snapshot and its digest are separate inputs."""
import csv
import hashlib
import html
import io
import json
import re
import subprocess
from pathlib import Path

import pytest

from benchmaxxing import frontier
from benchmaxxing.config import Settings


@pytest.fixture
def snapshot():
    def result(n, k):
        return dict(correct=12*k, length=1, wrong=n-12*k-2, invalid=1, tokens=n*1024,
                    ci=[70, 90], domains=[k]*12, repeats=[])

    rows = [dict(name="Fixture", variant=v, profile="High", f1=result(300, 20), f2=result(96, 6))
            for v in ("Blue", "Green")]
    rows.append(dict(name="Fixture", variant="Red", profile="Harmony High", f1=result(300, 20), f2=None))
    rows[-1]["f1"]["repeats"] = [250]
    return {"date": "2026-01-01", "version": "1.0.0", "rows": rows}


def pin(settings, snapshot):
    settings.ensure_dirs()
    data = json.dumps(snapshot).encode()
    path = settings.data / "frontier.json"
    path.write_bytes(data)
    settings.frontier_sha256 = hashlib.sha256(data).hexdigest()
    return path


def test_disabled_by_default_even_with_a_file(client, settings, snapshot):
    pin(settings, snapshot)
    settings.frontier_sha256 = Settings.from_env({}).frontier_sha256
    assert frontier.load(settings) is None
    page = client.get("/evaluations")
    assert page.status_code == 200 and 'href="/evaluations/workday-100"' in page.text
    assert "data-frontier=" not in page.text and "PTBench Frontier" not in client.get("/").text
    assert client.get("/evaluations?download=csv").status_code == 404


def test_reviewed_data_matches_html_csv_and_home(client, settings, snapshot):
    pin(settings, snapshot)
    assert Settings.from_env({"BMX_FRONTIER_SHA256": settings.frontier_sha256}).frontier_sha256 == settings.frontier_sha256
    page = client.get("/evaluations")
    assert page.status_code == 200
    payload = json.loads(html.unescape(re.search(r'data-frontier="([^"]+)"', page.text)[1]))
    assert payload["rows"] == snapshot["rows"]
    assert payload["paired"] == 2 and payload["attempts"] == 1092
    # Every score is also accessible in the server-rendered tables without scripts.
    assert re.search(r'<details [^>]*id="fr-data"[^>]* open>', page.text)
    assert page.text.count('<th scope="row">Fixture') == 5
    assert page.text.count("<td>240/300</td>") == 3 and page.text.count("<td>72/96</td>") == 2
    assert 'href="/evaluations/workday-100"' in page.text
    home = client.get("/")
    assert home.content == page.content
    assert "3 configurations on Frontier-1, 2 on Frontier-2" in home.text
    assert '<link rel="canonical" href="https://benchmaxxing.io/">' in home.text
    assert client.get("/?utm_source=test").content == page.content
    assert 'data-frontier=' not in client.get("/board").text
    for route in ("/", "/evaluations", "/evaluations?download=csv"):
        head = client.head(route)
        assert head.status_code == 200 and not head.content
    link = client.get("/?scene=c8&m=agg_tps&q=a%20b", follow_redirects=False)
    assert link.status_code == 307 and link.headers["location"] == "/board?scene=c8&m=agg_tps&q=a%20b"

    download = client.get("/evaluations?download=csv")
    assert download.status_code == 200 and download.headers["content-type"].startswith("text/csv")
    assert download.headers["content-disposition"] == 'attachment; filename="frontier.csv"'
    rows = list(csv.DictReader(io.StringIO(download.text)))
    assert len(rows) == 5 and sum(int(r["items"]) for r in rows) == 1092
    assert [(r["variant"], r["panel"], r["accuracy_pct"]) for r in rows] == [
        (v, "F1", "80.0") for v in ("Blue", "Green", "Red")
    ] + [(v, "F2", "75.0") for v in ("Blue", "Green")]
    assert rows[2]["repeat_correct"] == "250" and rows[2]["correct"] == "240"
    for row in rows:
        domains = [int(n) for key, n in row.items() if key.endswith(" (correct)")]
        assert len(domains) == 12 and sum(domains) == int(row["correct"])


@pytest.mark.parametrize("change", ["absent", "tampered", "extra-field", "symlink"])
def test_invalid_pin_or_snapshot_fails_closed(client, settings, snapshot, change):
    if change == "extra-field":
        snapshot["rows"][0]["f1"]["answers"] = ["sentinel"]
    path = pin(settings, snapshot)
    if change == "absent":
        path.unlink()
    elif change == "tampered":
        path.write_bytes(path.read_bytes() + b" ")
    elif change == "symlink":
        target = path.rename(path.with_suffix(".original"))
        path.symlink_to(target)
    for route in ("/", "/evaluations", "/evaluations?download=csv"):
        error = client.get(route)
        assert error.status_code == 503 and error.headers["cache-control"] == "no-store"
        assert "Fixture" not in error.text and "sentinel" not in error.text
    assert client.get("/board").status_code == 200


def test_unavailable_archive_cannot_disable_frontier(client, settings, snapshot, monkeypatch):
    pin(settings, snapshot)
    monkeypatch.setattr(client.app.state.ctx.evals, "get", lambda: (None, "broken study"))
    assert client.get("/").status_code == 200
    assert 'id="archive"' not in client.get("/evaluations").text
    assert client.get("/evaluations?download=csv").status_code == 200
    assert client.get("/evaluations/workday-100").status_code == 503


def test_duplicate_object_keys_are_not_silently_overwritten(settings, snapshot):
    path = pin(settings, snapshot)
    data = b'{"version":"9.9.9",' + path.read_bytes()[1:]
    path.write_bytes(data)
    settings.frontier_sha256 = hashlib.sha256(data).hexdigest()
    with pytest.raises(ValueError):
        frontier.load(settings)


@pytest.mark.parametrize("edit", [
    lambda rows: rows.append(rows[0]),
    lambda rows: rows[1].update(f2=None),
    lambda rows: rows[0].update(name="=1+1"),
    lambda rows: rows[0].update(variant="<script>"),
    lambda rows: rows[0].update(profile="Harmony High"),
    lambda rows: rows[0]["f1"].update(invalid=True),
    lambda rows: rows[0]["f1"].update(wrong=0),
    lambda rows: rows[0]["f1"].update(tokens=300),
    lambda rows: rows[0]["f2"].update(ci=[float("nan"), 80]),
    lambda rows: rows[0]["f2"].update(ci=[0, 10**400]),
    lambda rows: rows[0]["f2"].update(ci=[78, 91]),
    lambda rows: rows[0]["f2"].update(repeats=[97]),
    lambda rows: rows[0]["f2"].update(domains=[5]*12),
    lambda rows: rows[0]["f2"].update(domains=[9, 3] + [6]*10),
])
def test_digest_alone_cannot_admit_bad_data(settings, snapshot, edit):
    edit(snapshot["rows"])
    pin(settings, snapshot)
    with pytest.raises(ValueError):
        frontier.load(settings)

def test_frontier_interactions(settings, snapshot):
    from benchmaxxing.app import create_app
    from test_browser import PY, have_browser, serve
    if not have_browser(PY):
        pytest.skip("no python3 with playwright and a browser here")
    pin(settings, snapshot)
    script = Path(__file__).parent / "browser" / "frontier_checks.py"
    settings.dev = True  # Serve static files from the app on loopback.
    with serve(create_app(settings)) as url:
        subprocess.run([PY, str(script), url], check=True, timeout=90)
