"""Documents and sheets that people edit in the browser: saving, versions, asking NARNA, and files to download."""

from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import func, update
from sqlalchemy.orm import Session

from . import live_docs_ask, live_docs_export, live_docs_import, live_docs_sheet
from .agent_os_api import _audit, _require
from .auth import get_org_optional
from .database import SessionLocal, get_db
from .live_docs_models import LiveDoc, LiveDocVersion
from .models import Organization
from .patient_reply import patient_reply
from .quota import bump_agent_turns, enforce_plan_limit
from .shared_access import KINDS as SHARED_KINDS, Thing, forget, may, role_for, shared_with

router = APIRouter()
logger = logging.getLogger("uap-cloud")

KINDS = {"doc", "sheet"}
MAX_DOCS = 300
MAX_BYTES = 800_000
MAX_VERSIONS = 40
VERSION_EVERY = timedelta(minutes=10)
_TABLE_KINDS = {"xlsx", "csv"}
_TEXT_KINDS = {"docx", "md", "markdown", "note", "text"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)  # SQLite drops the zone


def _title(raw: Any) -> str:
    return " ".join(str(raw or "").split())[:160]


def _content(kind: str, raw: Any) -> str:
    try:
        text = live_docs_sheet.clean(raw) if kind == "sheet" else str(raw or "").replace("\x00", "")
    except (ValueError, AttributeError, TypeError) as exc:
        raise HTTPException(status_code=400, detail="the sheet could not be read") from exc
    if len(text.encode()) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="the document is too large")
    return text


def _thing(db: Session, doc_id: str) -> Thing | None:
    """What an invite and a comment are about. Nobody is invited to something in the trash."""
    doc = db.get(LiveDoc, doc_id)
    if doc is None or doc.trashed:
        return None
    return Thing(doc.org_id, doc.title or ("Bảng tính" if doc.kind == "sheet" else "Tài liệu"), f"/documents/{doc.id}")


SHARED_KINDS["doc"] = _thing


def _find(db: Session, org_id: int, doc_id: str, need: str) -> tuple[LiveDoc, str]:
    """The document and what this account may do with it. For others it is gone while it is in the trash."""
    doc = db.get(LiveDoc, doc_id)
    role = role_for(db, "doc", doc.id, doc.org_id, org_id) if doc else None
    if role is None or (doc.trashed and role != "owner"):
        raise HTTPException(status_code=404, detail="document not found")
    if not may(role, need):
        raise HTTPException(status_code=403, detail="not allowed")
    return doc, role


def _row(doc: LiveDoc, role: str = "owner", *, content: bool = False) -> dict[str, Any]:
    out = {
        "id": doc.id, "kind": doc.kind, "title": doc.title, "rev": doc.rev, "trashed": bool(doc.trashed), "role": role,
        "createdAt": _aware(doc.created_at).isoformat(), "updatedAt": _aware(doc.updated_at).isoformat(),
    }
    return {**out, "content": doc.content} if content else out


def _keep(db: Session, doc: LiveDoc, reason: str, name: str = "") -> None:
    """Keep the state as it is now. The oldest unnamed ones go first."""
    newest = db.query(LiveDocVersion).filter(LiveDocVersion.doc_id == doc.id).order_by(LiveDocVersion.id.desc()).first()
    if newest is not None and newest.content == doc.content:
        if name:
            newest.reason, newest.name = "named", name
        return
    db.add(LiveDocVersion(doc_id=doc.id, org_id=doc.org_id, reason=reason, name=name, content=doc.content))
    db.flush()
    extra = db.query(LiveDocVersion.id).filter(LiveDocVersion.doc_id == doc.id).count() - MAX_VERSIONS
    if extra > 0:
        old = db.query(LiveDocVersion.id).filter(LiveDocVersion.doc_id == doc.id).order_by(LiveDocVersion.name != "", LiveDocVersion.id).limit(extra)
        db.query(LiveDocVersion).filter(LiveDocVersion.id.in_([row[0] for row in old])).delete(synchronize_session=False)


def _write(db: Session, doc: LiveDoc, role: str, rev: int, content: str) -> None:
    """Save only when nobody saved since rev. Otherwise 409 with the current state, so that the browser can merge."""
    done = db.execute(update(LiveDoc).where(LiveDoc.id == doc.id, LiveDoc.rev == rev).values(content=content, rev=rev + 1, updated_at=_now()))
    if done.rowcount != 1:
        db.rollback()
        db.refresh(doc)
        raise HTTPException(status_code=409, detail={"message": "changed elsewhere", "doc": _row(doc, role, content=True)})


def _room(db: Session, org_id: int) -> None:
    if db.query(func.count(LiveDoc.id)).filter(LiveDoc.org_id == org_id).scalar() >= MAX_DOCS:
        raise HTTPException(status_code=400, detail=f"up to {MAX_DOCS} documents for one account")


Org = Depends(get_org_optional)
Db = Depends(get_db)


async def _upload(request: Request, org: Organization | None = Org) -> bytes:
    """The file as sent. Nothing is read for somebody who is not signed in, and never more than the limit."""
    if org is None:
        raise HTTPException(status_code=401, detail="sign in first")
    raw = bytearray()
    async for part in request.stream():
        raw += part
        if len(raw) > live_docs_import.MAX_FILE:
            raise HTTPException(status_code=413, detail="the file is too large")
    return bytes(raw)


@router.get("/v1/docs")
def list_docs(request: Request, trash: bool = False, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.read")
    rows = db.query(LiveDoc).filter(LiveDoc.org_id == resolved.id, LiveDoc.trashed == int(trash)).order_by(LiveDoc.updated_at.desc()).all()
    out = [_row(doc) for doc in rows]
    if not trash and (given := shared_with(db, "doc", resolved.id)):
        others = db.query(LiveDoc, Organization.name).join(Organization, Organization.id == LiveDoc.org_id).filter(LiveDoc.id.in_(given), LiveDoc.org_id != resolved.id, LiveDoc.trashed == 0)
        out += [{**_row(doc, given[doc.id]), "from": owner} for doc, owner in others.order_by(LiveDoc.updated_at.desc())]
    return {"ok": True, "docs": out}


@router.post("/v1/docs")
def create_doc(body: dict[str, Any], request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    """A new document: empty, a copy of another one, or a file that an answer in the chat made."""
    resolved, ws, principal = _require(request, org, db, "workspace.write")
    kind, title, content, artifact_id = str(body.get("kind") or "doc"), _title(body.get("title")), "", ""
    if body.get("copyOf"):
        source, _role = _find(db, resolved.id, str(body["copyOf"]), "view")
        kind, content, title = source.kind, source.content, title or source.title
    elif body.get("artifactId"):
        from uap.agent_artifacts import ArtifactStore
        from uap.chat_access import ChatAccess

        artifact_id = str(body["artifactId"])
        same = db.query(LiveDoc).filter(LiveDoc.org_id == resolved.id, LiveDoc.artifact_id == artifact_id, LiveDoc.trashed == 0).first()
        if same is not None:
            return {"ok": True, "doc": _row(same, content=True)}
        made = ArtifactStore(ws).get(artifact_id)
        if not made or not ChatAccess(ws, principal, f"org_{resolved.id}").can_see_file(made) or made.get("kind") not in _TABLE_KINDS | _TEXT_KINDS:
            raise HTTPException(status_code=404, detail="file not found")
        title, text = title or _title(made.get("title")), str(made.get("text") or "")
        kind = "sheet" if made["kind"] in _TABLE_KINDS else "doc"
        content = live_docs_sheet.from_table_text(title, text) if kind == "sheet" else _content("doc", text)
    elif kind not in KINDS:
        raise HTTPException(status_code=400, detail="kind must be doc or sheet")
    else:
        content = _content(kind, body["content"]) if body.get("content") else live_docs_sheet.empty() if kind == "sheet" else ""
    _room(db, resolved.id)
    doc = LiveDoc(id=secrets.token_urlsafe(12), org_id=resolved.id, kind=kind, title=title, content=content, artifact_id=artifact_id)
    db.add(doc)
    db.commit()
    _audit(ws, "doc.created", {"docId": doc.id, "kind": kind, "principal": principal})
    return {"ok": True, "doc": _row(doc, content=True)}


@router.post("/v1/docs/import")
def import_doc(request: Request, raw: bytes = Depends(_upload), org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    """A Word, Excel, CSV or text file from the person's computer becomes a document or sheet. The file itself is not kept."""
    resolved, ws, principal = _require(request, org, db, "workspace.write")
    _room(db, resolved.id)
    try:
        made = live_docs_import.read_file(request.headers.get("x-file-name", "")[:2000], raw)
    except live_docs_import.ImportProblem as exc:
        raise HTTPException(status_code=413 if "too large" in str(exc) else 400, detail=str(exc)) from exc
    content = made["content"].replace("\x00", "")
    if len(content.encode()) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="the file is too large")
    doc = LiveDoc(id=secrets.token_urlsafe(12), org_id=resolved.id, kind=made["kind"], title=_title(made["title"]), content=content)
    db.add(doc)
    db.commit()
    _audit(ws, "doc.created", {"docId": doc.id, "kind": doc.kind, "from": "file", "principal": principal})
    return {"ok": True, "doc": _row(doc, content=True), "left": made["left"]}


@router.get("/v1/docs/{doc_id}")
def open_doc(doc_id: str, request: Request, rev: int = 0, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    """With rev, the content comes only when it is newer. An open editor asks this every few seconds."""
    resolved, _ws, _principal = _require(request, org, db, "workspace.read")
    doc, role = _find(db, resolved.id, doc_id, "view")
    return {"ok": True, "doc": _row(doc, role, content=doc.rev != rev)}


@router.patch("/v1/docs/{doc_id}")
def save_doc(doc_id: str, body: dict[str, Any], request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    doc, role = _find(db, resolved.id, doc_id, "owner" if "trashed" in body else "edit")
    if "content" in body:
        if doc.trashed:
            raise HTTPException(status_code=409, detail={"message": "in the trash"})
        content, rev = _content(doc.kind, body["content"]), body.get("rev")
        if not isinstance(rev, int):
            raise HTTPException(status_code=400, detail="rev is required")
        if content != doc.content:
            reason = body["keep"] if body.get("keep") in {"ask", "conflict"} else ""
            last = db.query(func.max(LiveDocVersion.created_at)).filter(LiveDocVersion.doc_id == doc.id).scalar()
            if doc.content and rev == doc.rev and (reason or last is None or _now() - _aware(last) >= VERSION_EVERY):
                _keep(db, doc, reason or "auto")
            _write(db, doc, role, rev, content)
            db.refresh(doc)
    if "title" in body:
        doc.title = _title(body["title"])
    if isinstance(body.get("trashed"), bool):
        doc.trashed = int(body["trashed"])
    db.commit()
    return {"ok": True, "doc": _row(doc, role)}


@router.delete("/v1/docs/{doc_id}")
def delete_doc(doc_id: str, request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    """For good, with its versions. Only from the trash."""
    resolved, ws, principal = _require(request, org, db, "workspace.write")
    doc, _role = _find(db, resolved.id, doc_id, "owner")
    if not doc.trashed:
        raise HTTPException(status_code=409, detail="move it to the trash first")
    db.query(LiveDocVersion).filter(LiveDocVersion.doc_id == doc.id).delete(synchronize_session=False)
    forget(db, "doc", doc.id)
    db.delete(doc)
    db.commit()
    _audit(ws, "doc.deleted", {"docId": doc_id, "principal": principal})
    return {"ok": True}


# ------------------------------------------------------------------ versions


def _version(db: Session, doc: LiveDoc, version_id: int) -> LiveDocVersion:
    row = db.get(LiveDocVersion, version_id)
    if row is None or row.doc_id != doc.id:
        raise HTTPException(status_code=404, detail="version not found")
    return row


def _version_row(row: LiveDocVersion) -> dict[str, Any]:
    return {"id": row.id, "reason": row.reason, "name": row.name, "at": _aware(row.created_at).isoformat()}


@router.get("/v1/docs/{doc_id}/versions")
def versions(doc_id: str, request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.read")
    doc, _role = _find(db, resolved.id, doc_id, "edit")  # an older state can hold what was taken out for readers
    rows = db.query(LiveDocVersion).filter(LiveDocVersion.doc_id == doc.id).order_by(LiveDocVersion.id.desc()).all()
    return {"ok": True, "versions": [_version_row(row) for row in rows]}


@router.post("/v1/docs/{doc_id}/versions")
def name_version(doc_id: str, body: dict[str, Any], request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    doc, name = _find(db, resolved.id, doc_id, "edit")[0], _title(body.get("name"))[:80]
    if not name:
        raise HTTPException(status_code=400, detail="name is required")
    _keep(db, doc, "named", name)
    db.commit()
    return {"ok": True}


@router.get("/v1/docs/{doc_id}/versions/{version_id}")
def open_version(doc_id: str, version_id: int, request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.read")
    row = _version(db, _find(db, resolved.id, doc_id, "edit")[0], version_id)
    return {"ok": True, "version": {**_version_row(row), "content": row.content}}


@router.post("/v1/docs/{doc_id}/versions/{version_id}/restore")
def restore_version(doc_id: str, version_id: int, request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    doc, role = _find(db, resolved.id, doc_id, "edit")
    content = _version(db, doc, version_id).content
    if content != doc.content:
        _keep(db, doc, "restore")
        _write(db, doc, role, doc.rev, content)
        db.commit()
        db.refresh(doc)
    return {"ok": True, "doc": _row(doc, role, content=True)}


# ------------------------------------------------------------------ NARNA and files


@router.post("/v1/docs/{doc_id}/ask")
def ask_doc(doc_id: str, body: dict[str, Any], request: Request, org: Organization | None = Org, db: Session = Db) -> Any:
    """What NARNA proposes. Nothing is saved: the browser shows it, and the person applies or drops it."""
    from uap.cost_ledger import record_ask_cost

    from .business_context import business_context_files
    from .main import _router_for_org

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    doc, _role = _find(db, resolved.id, doc_id, "edit")
    enforce_plan_limit(org=resolved, projected_agent_turns=1)
    try:
        files = business_context_files(db, resolved.id)
    except Exception:  # noqa: BLE001 - the facts are a help, not a need
        logger.exception("business facts for a document failed")
        files = []
    kind, content, org_id = doc.kind, doc.content, resolved.id
    asked = live_docs_ask.messages(kind, doc.title, content, body, files)
    model = _router_for_org(resolved)
    db.commit()  # frees the connection while the model writes

    def _work() -> dict[str, Any]:
        out, result = live_docs_ask.propose(model, kind, content, asked)
        own = SessionLocal()
        try:
            if (current := own.get(Organization, org_id)) is not None:
                bump_agent_turns(org=current, db=own)
        finally:
            own.close()
        used = {"answer": result.content, "usage": result.usage, "modelsUsed": [{"model": result.model, "provider": result.provider}]}
        record_ask_cost(ws, used, provider=str(result.provider or ""))
        _audit(ws, "doc.asked", {"docId": doc_id, "principal": principal})
        return {"ok": True, **out}

    def _explain(exc: Exception) -> HTTPException:
        logger.warning("asking about a document failed: %s", str(exc)[:500])
        return HTTPException(status_code=502, detail="the model is busy")

    return patient_reply(_work, _explain)


_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
    "md": "text/markdown; charset=utf-8",
}


@router.post("/v1/docs/{doc_id}/export")
def export_doc(doc_id: str, body: dict[str, Any], request: Request, org: Organization | None = Org, db: Session = Db) -> Response:
    """docx, pdf or md for a document; xlsx or pdf for a sheet. A sheet's PDF needs "values", because the browser computes them."""
    resolved, _ws, _principal = _require(request, org, db, "workspace.read")
    doc, form = _find(db, resolved.id, doc_id, "view")[0], str(body.get("format") or "")
    title = doc.title or ("Bảng tính" if doc.kind == "sheet" else "Tài liệu")
    if form not in ({"xlsx", "pdf"} if doc.kind == "sheet" else {"docx", "pdf", "md"}):
        raise HTTPException(status_code=400, detail="this document has no such file")
    if form == "xlsx":
        data = live_docs_export.xlsx(title, doc.content)
    elif form == "docx":
        data = live_docs_export.docx(title, doc.content)
    elif form == "md":
        data = doc.content.encode()
    elif doc.kind == "doc":
        data = live_docs_export.pdf(title, doc.content)
    else:
        try:
            data = live_docs_export.sheet_pdf(title, body.get("values"))
        except (ValueError, AttributeError, TypeError) as exc:
            raise HTTPException(status_code=400, detail="the sheet could not be printed") from exc
    name = quote("".join(ch for ch in title if ch not in '\\/:*?"<>|')[:80] or "narna")
    return Response(data, media_type=_TYPES[form], headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}.{form}", "Cache-Control": "no-store"})
