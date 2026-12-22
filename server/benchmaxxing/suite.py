"""The suite definition. tool/bmx.py is the one source of truth: the server imports it, never copies it."""
import hashlib
import sys
import threading

try:
    import bmx
except ImportError:  # run from somewhere that does not have server/ on the path
    from .config import SERVER_DIR
    sys.path.insert(0, str(SERVER_DIR))
    import bmx

SUITE = bmx.SUITE
SCENES = bmx.SCENES
SCENE_ORDER = list(SCENES)
AGENT_SCENES = [s for s in SCENE_ORDER if "ctx_chars" not in SCENES[s]]

# Short labels for the load control and chart axes.
SCENE_SHORT = {"c1": "1", "c8": "8", "c16": "16", "c32": "32", "c64": "64", "ctx32k": "32K x16", "ctx128k": "125K"}


def scene_info(sid):
    sp = SCENES[sid]
    return {"id": sid, "title": sp["title"], "short": SCENE_SHORT.get(sid, sid), "agents": sp["streams"],
            "max_tokens": sp["max_tokens"], "ctx_chars": sp.get("ctx_chars"), "kind": "context" if "ctx_chars" in sp else "agents"}


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Suite:
    """Lazy, thread-safe holder for the corpus text and the /api/suite description."""

    def __init__(self, settings):
        self.settings = settings
        self._corpus = None
        self._info = None
        self._lock = threading.Lock()

    def corpus(self):
        with self._lock:
            if self._corpus is None:
                self._corpus = self.settings.corpus_path.read_text(encoding="utf-8")
            return self._corpus

    def info(self):
        with self._lock:
            if self._info is None:
                s = self.settings
                self._info = {"version": bmx.SUITE, "scenes": bmx.SCENES, "corpus_url": "/suite/bmx-suite-1-corpus.txt",
                              "corpus_sha256": sha_file(s.corpus_path), "corpus_bytes": s.corpus_path.stat().st_size,
                              "tool_url": "/bmx.py", "tool_version": bmx.VERSION,
                              "tool_sha256": sha_file(s.tool_path) if s.tool_path.exists() else None}
            return self._info
