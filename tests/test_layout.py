"""Repository invariants: the frozen tool and suite, the symlink, the version, the pins."""
import hashlib
import os
import re
from pathlib import Path

from benchmaxxing import __version__

REPO = Path(__file__).resolve().parent.parent


def test_server_bmx_is_the_tool_through_a_relative_symlink():
    link = REPO / "server" / "bmx.py"
    assert link.is_symlink() and not os.path.isabs(os.readlink(link))
    assert link.resolve() == (REPO / "tool" / "bmx.py").resolve()


def test_site_copy_of_the_tool_is_byte_identical():
    assert (REPO / "site" / "bmx.py").read_bytes() == (REPO / "tool" / "bmx.py").read_bytes()


def test_suite_corpus_is_frozen():
    sha = hashlib.sha256((REPO / "site" / "suite" / "bmx-suite-1-corpus.txt").read_bytes()).hexdigest()
    import support
    from benchmaxxing.suite import Suite
    from benchmaxxing.config import Settings
    assert Suite(Settings(site=REPO / "site")).info()["corpus_sha256"] == sha and support.bmx.SUITE == "bmx-suite-1"


def test_version_file_matches_the_package():
    assert (REPO / "VERSION").read_text().strip() == __version__ == "2.3.1"


def test_requirements_are_pinned():
    lines = [l.strip() for l in (REPO / "server" / "requirements.txt").read_text().splitlines() if l.strip() and not l.startswith("#")]
    pins = dict(l.split("==") for l in lines)
    assert {"fastapi", "starlette", "uvicorn", "jinja2"} <= set(pins)
    assert pins["fastapi"] == "0.167.0" and pins["starlette"] == "1.10.0" and pins["uvicorn"] == "0.56.0"
    assert all(re.fullmatch(r"[\w.]+==[\w.]+", l) for l in lines)


def test_no_private_details_in_committed_files():
    """The repository is public: no home paths, internal hostnames or addresses, and no secrets."""
    bad = re.compile(r"/home/|/mnt/|/root/|\b(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+(?:\.\d+)?\b|\.ts\.net|\.internal\b|BEGIN [A-Z ]*PRIVATE KEY", re.I)
    skip = {".git", "__pycache__", ".pytest_cache", "venv"}
    for p in REPO.rglob("*"):
        if p.is_dir() or any(part in skip for part in p.parts) or p.suffix in (".png", ".woff2", ".gz", ".txt", ".svg") or p.name == "test_layout.py":
            continue
        if p.is_symlink():
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        m = bad.search(text)
        assert not m, "%s contains %r" % (p.relative_to(REPO), m.group(0))


def test_the_corpus_ships_with_its_psf_licence():
    lic = (REPO / "site" / "suite" / "LICENSE-PSF.txt").read_text(encoding="utf-8")
    assert "2022, 2023 Python Software Foundation" in lic and "A. HISTORY OF THE SOFTWARE" in lic and "PYTHON SOFTWARE FOUNDATION LICENSE VERSION 2" in lic
    assert "LICENSE-PSF.txt" in (REPO / "README.md").read_text(encoding="utf-8")


def test_contributing_names_only_files_that_exist():
    import re
    text = (REPO / "CONTRIBUTING.md").read_text(encoding="utf-8")
    for path in re.findall(r"`((?:site|tool|server|tests)/[\w./]+)`", text):
        assert (REPO / path).exists(), path + " is named in CONTRIBUTING.md but does not exist"
