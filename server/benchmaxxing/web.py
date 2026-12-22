"""Request helpers shared by the JSON API, the admin routes and the pages: capped body reads, JSON bodies that answer
400 instead of crashing, ETag and conditional responses."""
import hashlib
import json
import sqlite3

import anyio

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response


async def read_body(req: Request, cap: int):
    """The request body, never more than `cap` bytes: a longer one is refused with 413 as soon as it is seen, whether it
    announces its size or not."""
    cl = req.headers.get("content-length")
    if cl is not None:
        try:
            if int(cl) > cap:
                raise HTTPException(413, "bundle too large" if cap > 1 << 20 else "request body too large")
        except ValueError:
            raise HTTPException(400, "bad content-length")
    buf = bytearray()
    async for chunk in req.stream():
        buf += chunk
        if len(buf) > cap:
            raise HTTPException(413, "bundle too large" if cap > 1 << 20 else "request body too large")
    return bytes(buf)


async def in_thread(fn, *args):
    """Run blocking database work off the event loop. A database that stays locked is a 503 with Retry-After, not a
    500 after the busy timeout, and the loop keeps answering meanwhile."""
    try:
        return await anyio.to_thread.run_sync(fn, *args)
    except sqlite3.OperationalError:
        raise HTTPException(503, "the database is busy, try again shortly", headers={"Retry-After": "30"})


async def read_json(req: Request, cap: int, empty_ok=False):
    """A JSON object from the body. Anything else (bad JSON, a list, a number) is a 400, never a 500."""
    raw = await read_body(req, cap)
    if not raw.strip():
        if empty_ok:
            return {}
        raise HTTPException(400, "expected a JSON object")
    try:
        body = json.loads(raw)
    except Exception:
        raise HTTPException(400, "body is not valid JSON")
    if not isinstance(body, dict):
        raise HTTPException(400, "body must be a JSON object")
    return body


def etag_of(body: bytes):
    return '"%s"' % hashlib.sha256(body).hexdigest()[:20]


def not_modified(req: Request, etag: str):
    inm = req.headers.get("if-none-match")
    if not inm:
        return False
    if inm.strip() == "*":
        return True
    return etag in [t.strip().removeprefix("W/") for t in inm.split(",")]


def cached(req: Request, response: Response, max_age: int, extra=None):
    """Give a finished response an ETag and a short Cache-Control, or answer 304 when the client already has it."""
    etag = etag_of(response.body)
    headers = {"ETag": etag, "Cache-Control": "public, max-age=%d" % max_age, **(extra or {})}
    if not_modified(req, etag):
        return Response(status_code=304, headers=headers)
    response.headers.update(headers)
    return response


def cached_json(req: Request, content, max_age: int):
    return cached(req, JSONResponse(content), max_age)
