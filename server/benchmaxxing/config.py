"""Settings: the environment names are the ones the service has always used (BMX_DATA, BMX_SITE, BMX_ADMIN_TOKEN,
BMX_IP_SALT, BMX_DEV, BMX_FRONTIER_SHA256, BMX_TRUSTED_PROXIES). Everything else is a fixed limit that tests may override on an instance."""
import os
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
SERVER_DIR = PACKAGE_DIR.parent
TEMPLATE_DIR = SERVER_DIR / "templates"


@dataclass
class Settings:
    data: Path = Path("./data")
    site: Path = Path("../site")
    admin: str = ""
    ip_salt: str = ""
    dev: bool = False
    frontier_sha256: str = ""
    site_url: str = "https://benchmaxxing.io"
    max_gz: int = 30 * 1024 * 1024        # the compressed bundle a client may send
    max_raw: int = 12 * 1024 * 1024       # what it may expand to (a full c1..c64 run is 3.4 MB; json.loads can need 25x on hostile nesting, so 12 MB keeps the peak near 350 MB), enforced while inflating
    body_slots: int = 2                   # bundle bodies read at the same time; more are refused with 503 before any byte is read
    body_deadline_s: int = 120            # the longest a client may take to send one bundle body
    trusted_proxies: tuple = ()           # peers whose X-Real-IP is believed; empty means any peer (the app sits behind nginx only)
    max_json_body: int = 64 * 1024        # every other POST body (keys, challenges, flags, admin)
    ingest_waiting_max: int = 3           # submissions allowed to queue behind the one being ingested
    # response caching (seconds)
    api_max_age: int = 30
    page_max_age: int = 15
    templates: Path = field(default_factory=lambda: TEMPLATE_DIR)

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        return cls(data=Path(env.get("BMX_DATA", "./data")), site=Path(env.get("BMX_SITE", "../site")),
                   admin=env.get("BMX_ADMIN_TOKEN", ""), ip_salt=env.get("BMX_IP_SALT", ""),
                   dev=bool(env.get("BMX_DEV")), frontier_sha256=env.get("BMX_FRONTIER_SHA256", ""),
                   trusted_proxies=tuple(p.strip() for p in env.get("BMX_TRUSTED_PROXIES", "").split(",") if p.strip()))

    @property
    def db_path(self):
        return self.data / "bmx.sqlite3"

    @property
    def bundles_dir(self):
        return self.data / "bundles"

    @property
    def traces_dir(self):
        return self.data / "traces"

    @property
    def corpus_path(self):
        return self.site / "suite" / "bmx-suite-1-corpus.txt"

    @property
    def tool_path(self):
        return self.site / "bmx.py"

    def ensure_dirs(self):
        for d in (self.data, self.bundles_dir, self.traces_dir):
            d.mkdir(parents=True, exist_ok=True)
