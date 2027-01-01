"""The suite definition. tool/bmx.py is the one source of truth: the server imports it, never copies it."""
import hashlib
import math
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
CORE_SCENES = [s for s in SCENE_ORDER if not SCENES[s].get("high")]
HIGH_SCENES = [s for s in SCENE_ORDER if SCENES[s].get("high")]
AGENT_SCENES = [s for s in SCENE_ORDER if "ctx_chars" not in SCENES[s]]
CORE_AGENT_SCENES = [s for s in CORE_SCENES if "ctx_chars" not in SCENES[s]]

# Short labels for the load control and chart axes.
SCENE_SHORT = {
    "c1": "1", "c8": "8", "c16": "16", "c32": "32", "c64": "64",
    "c128": "128", "c256": "256", "c512": "512", "c1024": "1K",
    "ctx32k": "32K x16", "ctx128k": "125K",
}


def scene_info(sid):
    sp = SCENES[sid]
    return {"id": sid, "title": sp["title"], "short": SCENE_SHORT.get(sid, sid), "agents": sp["streams"],
            "max_tokens": sp["max_tokens"], "ctx_chars": sp.get("ctx_chars"),
            "kind": "context" if "ctx_chars" in sp else "agents", "high": bool(sp.get("high"))}


def visible_scenes(present, selected=None):
    """Core scenes always show; optional high-concurrency scenes appear once present in the data or selected by URL."""
    have = set(present)
    return [s for s in SCENE_ORDER if not SCENES[s].get("high") or s in have or s == selected]


def stop_pos(agents, max_agents=64):
    """Normalized [0, 1] x-position of an agent load on the desktop ruler and chart.
    Stays linear across 1..64 and switches smoothly to log2 once any load above 64 is in view."""
    if max_agents <= 1 or agents <= 1:
        return 0.0
    if max_agents <= 64:
        return (agents - 1) / (max_agents - 1)
    return math.log2(agents) / math.log2(max_agents)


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
