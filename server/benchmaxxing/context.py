"""The objects a running app shares, built once in create_app and reached through request.app.state.ctx."""
import hmac
from dataclasses import dataclass

from .config import Settings
from .db import Database
from .queries import Snapshot
from .ratelimit import RateLimiter
from .results import ResultsFile
from .suite import Suite


@dataclass
class Context:
    settings: Settings
    db: Database
    suite: Suite
    snapshot: Snapshot
    limiter: RateLimiter
    results: ResultsFile
    ingest_lock: object = None   # asyncio.Lock, created inside the running loop
    ingest_waiting: int = 0
    bodies_reading: int = 0

    def ip_hash(self, ip):
        # keyed with a server secret, so stored hashes can't be reversed by hashing all IPv4 addresses
        key = (self.settings.ip_salt or self.settings.admin or "dev").encode()
        return hmac.new(key, ip.encode(), "sha256").hexdigest()[:24]


def build_context(settings: Settings) -> Context:
    settings.ensure_dirs()
    db = Database(settings.db_path)
    db.migrate()
    return Context(settings=settings, db=db, suite=Suite(settings), snapshot=Snapshot(db), limiter=RateLimiter(),
                   results=ResultsFile(settings.site / "results.json"))


