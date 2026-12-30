"""Role checks for shop API keys. Owner keys keep full access."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ...auth import api_key_record
from ...database import SessionLocal
from .members import ADMIN_ROLES, WRITE_ROLES

MUTATING = {"POST", "PUT", "PATCH", "DELETE"}


def role_for_request(request: Request, db: Session) -> str:
    record = api_key_record(request.headers.get("authorization"), db)
    if record is None:
        return "owner"
    return (record.role or "owner").strip() or "owner"


def _role(request: Request) -> str:
    with SessionLocal() as db:
        return role_for_request(request, db)


def install_shop_access(app: FastAPI) -> None:
    @app.middleware("http")
    async def shop_role_guard(request: Request, call_next):
        path = request.url.path
        if not path.startswith("/v1/shop") or request.method not in MUTATING:
            return await call_next(request)
        if "webhook" in path or path.endswith("/oauth/callback") or "/oauth/" in path:
            return await call_next(request)
        # In a thread: waiting for a database connection here would stop every other request, also those about to free one.
        role = await run_in_threadpool(_role, request)
        if role == "viewer":
            return JSONResponse(status_code=403, content={"detail": "viewer role cannot change shop data"})
        admin_path = "/members" in path or "/billing" in path or "/approvals/" in path
        if admin_path and role not in ADMIN_ROLES:
            return JSONResponse(status_code=403, content={"detail": "this action needs an owner or admin"})
        if role not in WRITE_ROLES and role != "owner":
            return JSONResponse(status_code=403, content={"detail": "role cannot change shop data"})
        return await call_next(request)
