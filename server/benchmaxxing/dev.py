"""Development serving: the app serves /static and the root-level files itself. In production nginx serves them."""
import re
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse

VERSIONED = re.compile(r"^v-[0-9a-f]{8}/")
IMMUTABLE = "public, max-age=31536000, immutable"
PLAIN = "public, max-age=60"


def mount_dev(app, settings):
    site = Path(settings.site).resolve()

    def send(rel, cache=None):
        p = (site / rel).resolve()
        if site not in p.parents or not p.is_file():
            raise HTTPException(404)
        return FileResponse(p, headers={"Cache-Control": cache} if cache else None)

    @app.get("/bmx.py", include_in_schema=False)
    def bmx_py():
        return send("bmx.py")

    @app.get("/og.png", include_in_schema=False)
    def og():
        return send("og.png")

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon():
        return send("favicon.svg")

    @app.get("/suite/{name}", include_in_schema=False)
    def suite_file(name: str):
        return send("suite/" + name)

    @app.get("/static/{path:path}", include_in_schema=False)
    def static(path: str):
        """/static/v-<8 hex>/css/site.css is the file css/site.css, cached for a year; /static/css/site.css still works
        with a short cache."""
        rel, n = VERSIONED.subn("", path, count=1)
        return send(rel, IMMUTABLE if n else PLAIN)
