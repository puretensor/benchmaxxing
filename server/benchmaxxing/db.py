"""SQLite access. Every connection is opened for one piece of work and closed after it. Reads use query_only
connections; writes run inside BEGIN IMMEDIATE so two writers queue instead of interleaving."""
import os
import sqlite3
from contextlib import contextmanager

SCHEMA_VERSION = 2
LATENCY_VERSION = 1

# These tables, their names and columns are read by an outside job: never rename or drop, only add.
BASE_SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, handle TEXT UNIQUE, key_hash TEXT UNIQUE, created REAL,
    ip_hash TEXT, contact TEXT, banned INTEGER DEFAULT 0, verified_org TEXT);
CREATE TABLE IF NOT EXISTS challenges(id TEXT PRIMARY KEY, user_id INTEGER, nonce TEXT, scenes TEXT, created REAL,
    used INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, user_id INTEGER, created REAL, status TEXT, hidden INTEGER DEFAULT 0,
    hf_id TEXT, quant TEXT, engine TEXT, engine_version TEXT, hardware TEXT, gpu_name TEXT, gpu_count INTEGER,
    meta TEXT, checks TEXT);
CREATE TABLE IF NOT EXISTS scenes(run_id TEXT, scene TEXT, metrics TEXT, status TEXT, PRIMARY KEY(run_id, scene));
CREATE TABLE IF NOT EXISTS flags(run_id TEXT, user_id INTEGER, reason TEXT, created REAL);
CREATE INDEX IF NOT EXISTS scenes_scene ON scenes(scene);
"""

# Additive migrations, applied in order once each (PRAGMA user_version records how far a file has got).
MIGRATIONS = [
    # 1: indexes for the board and for flag counts
    "CREATE INDEX IF NOT EXISTS runs_hidden_created ON runs(hidden, created);"
    "CREATE INDEX IF NOT EXISTS flags_run ON flags(run_id);"
    "CREATE INDEX IF NOT EXISTS challenges_user ON challenges(user_id);",
    # 2: derived latency is separate from the original scoring contract
    """CREATE TABLE IF NOT EXISTS scene_latency(
        run_id TEXT NOT NULL, scene TEXT NOT NULL,
        itl_p95_ms REAL NOT NULL CHECK(itl_p95_ms >= 0),
        itl_p99_ms REAL NOT NULL CHECK(itl_p99_ms >= itl_p95_ms),
        itl_intervals INTEGER NOT NULL CHECK(itl_intervals > 0),
        version INTEGER NOT NULL, PRIMARY KEY(run_id, scene));""",
]


class Database:
    def __init__(self, path):
        self.path = os.fspath(path)

    def _open(self, autocommit):
        c = sqlite3.connect(self.path, timeout=30, isolation_level=None if autocommit else "")
        c.row_factory = sqlite3.Row
        return c

    @contextmanager
    def read(self):
        """A query-only connection, closed on exit."""
        c = self._open(False)
        try:
            c.execute("PRAGMA query_only=ON")
            yield c
        finally:
            c.close()

    @contextmanager
    def tx(self):
        """A write transaction: BEGIN IMMEDIATE, COMMIT on success, ROLLBACK on any exception, then close."""
        c = self._open(True)
        try:
            c.execute("PRAGMA synchronous=NORMAL")
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
            except BaseException:
                c.execute("ROLLBACK")
                raise
            c.execute("COMMIT")
        finally:
            c.close()

    def migrate(self):
        c = self._open(True)
        try:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(BASE_SCHEMA)
            have = c.execute("PRAGMA user_version").fetchone()[0]
            for n, sql in enumerate(MIGRATIONS, 1):
                if n > have:
                    c.executescript(sql)
                    c.execute("PRAGMA user_version=%d" % n)
        finally:
            c.close()

    def stamp(self):
        """Cheap change detector for caches: the stat of the database and its write-ahead log."""
        out = []
        for suffix in ("", "-wal"):
            try:
                st = os.stat(self.path + suffix)
                out.append((st.st_mtime_ns, st.st_size))
            except OSError:
                out.append(None)
        return tuple(out)
