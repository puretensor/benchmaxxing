"""Admin routes: hide or restate a run, ban a user or mark one as a verified organisation. Token in X-Admin-Token.
An unknown run or user is a 404 (it used to answer ok and change nothing)."""
import secrets

from fastapi import APIRouter, HTTPException, Request

from .scoring import clean
from .web import in_thread, read_json

router = APIRouter()


def require_admin(req: Request):
    ctx = req.app.state.ctx
    given = req.headers.get("x-admin-token", "").encode("utf-8", "surrogateescape")
    if not ctx.settings.admin or not secrets.compare_digest(given, ctx.settings.admin.encode()):
        raise HTTPException(403)


@router.post("/api/admin/runs/{rid}")
async def admin_run(req: Request, rid: str):
    ctx = req.app.state.ctx
    require_admin(req)
    body = await read_json(req, ctx.settings.max_json_body)
    def work():
        with ctx.db.tx() as c:
            if c.execute("SELECT 1 FROM runs WHERE id=?", (rid,)).fetchone() is None:
                raise HTTPException(404, "no such run")
            if "hidden" in body:
                c.execute("UPDATE runs SET hidden=? WHERE id=?", (1 if body["hidden"] else 0, rid))
            if body.get("status") in ("verified", "flagged"):
                c.execute("UPDATE runs SET status=? WHERE id=?", (body["status"], rid))
                c.execute("UPDATE scenes SET status=? WHERE run_id=?", (body["status"], rid))
    await in_thread(work)
    ctx.snapshot.invalidate()
    return {"ok": True}


@router.post("/api/admin/users/{handle}")
async def admin_user(req: Request, handle: str):
    ctx = req.app.state.ctx
    require_admin(req)
    body = await read_json(req, ctx.settings.max_json_body)
    org = clean(body["verified_org"], 60) if "verified_org" in body else None

    def work():
        with ctx.db.tx() as c:
            if c.execute("SELECT 1 FROM users WHERE handle=?", (handle,)).fetchone() is None:
                raise HTTPException(404, "no such user")
            if "banned" in body:
                c.execute("UPDATE users SET banned=? WHERE handle=?", (1 if body["banned"] else 0, handle))
            if "verified_org" in body:
                c.execute("UPDATE users SET verified_org=? WHERE handle=?", (org, handle))
    await in_thread(work)
    ctx.snapshot.invalidate()
    return {"ok": True}
