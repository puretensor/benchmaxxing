"""The application factory: create_app() builds the settings, database, caches and routes, and returns the ASGI app."""
import logging

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import PlainTextResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import admin, api, bundles, pages
from .config import Settings
from .context import build_context

log = logging.getLogger("benchmaxxing")


def create_app(settings=None):
    settings = settings or Settings.from_env()
    ctx = build_context(settings)
    for d in (settings.bundles_dir, settings.traces_dir):
        bundles.sweep_tmp(d)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ctx = ctx
    assets = pages.Assets(settings.site)
    env, theme_hash = pages.make_env(settings, assets)
    app.state.jinja, app.state.assets, app.state.theme_hash = env, assets, theme_hash
    app.add_middleware(pages.SecurityHeaders, policy=pages.csp(theme_hash))
    app.include_router(api.router)
    app.include_router(admin.router)
    app.include_router(pages.router)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(req: Request, exc: StarletteHTTPException):
        if req.url.path.startswith("/api/") or exc.status_code not in (404, 405, 403):
            return await http_exception_handler(req, exc)
        return pages.not_found(req, exc.status_code, "That page does not exist." if exc.status_code == 404
                               else "That request is not allowed here.")

    @app.exception_handler(Exception)
    async def crash(req: Request, exc: Exception):
        log.exception("unhandled error on %s", req.url.path)
        return PlainTextResponse("Internal Server Error", status_code=500)

    if settings.dev:
        from .dev import mount_dev
        mount_dev(app, settings)
    return app
