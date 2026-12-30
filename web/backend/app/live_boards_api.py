"""Slides, dashboards, whiteboards and designs: make, edit in the browser, go back to an earlier state, export."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from uap.ids import new_id

from . import live_boards as boards, live_boards_ai as ai, live_boards_data as data
from .agent_os_api import _require
from .auth import get_org_optional
from .database import SessionLocal, get_db
from .live_board_models import LiveBoard, LiveBoardImage, LiveBoardVersion
from .models import Organization
from .shared_access import KINDS, Thing, forget, may, role_for, shared_with

router = APIRouter()

MAX_BOARDS, MAX_DOC, MAX_VERSIONS = 300, 1_000_000, 40
MAX_IMAGE, MAX_IMAGES_TOTAL = 6_000_000, 200_000_000
# While a person works, one earlier state is kept for each stretch of this length.
KEEP_EVERY = timedelta(minutes=10)
_ASK_STATUS = {"no_model": 503, "busy": 503, "unclear": 502, "need_data": 422, "nothing_changed": 422}
_PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"

Org = Depends(get_org_optional)
Db = Depends(get_db)


def _problem(code: str, status: int = 400) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code})


def _short(row: LiveBoard) -> dict[str, Any]:
    return {"id": row.id, "kind": row.kind, "title": row.title, "version": row.version, "updatedAt": _iso(row.updated_at)}


def _iso(value: datetime) -> str:
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


def _full(row: LiveBoard) -> dict[str, Any]:
    return {**_short(row), "doc": json.loads(row.doc)}


def _find(kind: str) -> Any:
    def find(db: Session, board_id: str) -> Thing | None:
        row = db.get(LiveBoard, board_id)
        return Thing(row.org_id, row.title, f"/boards/{row.id}") if row is not None and row.kind == kind else None

    return find


for _kind in boards.KINDS:
    KINDS[_kind] = _find(_kind)


def _open(db: Session, org_id: int, board_id: str, need: str) -> tuple[LiveBoard, str]:
    """The board and what this account may do with it. A board that was not shared looks the same as one that is not there."""
    row = db.get(LiveBoard, board_id)
    role = role_for(db, row.kind, row.id, row.org_id, org_id) if row is not None else None
    if row is None or role is None:
        raise _problem("not_found", 404)
    if not may(role, need):
        raise _problem("not_allowed", 403)
    return row, role


def _shop_choices(doc: dict[str, Any]) -> set[tuple[Any, Any]]:
    return {(source["figure"], source["shop"]) for source in doc.get("sources") or [] if source["kind"] == "shop"}


def _guard(row: LiveBoard, role: str, doc: str) -> str:
    """Live figures are the owner's. A guest may arrange those that the owner put here, but not bring in others."""
    if role != "owner" and row.kind == "dashboard" and not _shop_choices(json.loads(doc)) <= _shop_choices(json.loads(row.doc)):
        raise _problem("owner_figures", 403)
    return doc


def _clean(kind: str, given: Any) -> str:
    try:
        doc = boards.clean_doc(kind, given)
    except boards.BoardProblem as exc:
        raise HTTPException(status_code=400, detail={"code": "bad_board", "message": str(exc)}) from exc
    return _dump(doc)


def _dump(doc: dict[str, Any]) -> str:
    text = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
    if len(text.encode("utf-8")) > MAX_DOC:
        raise _problem("too_large", 413)
    return text


def _new(db: Session, org_id: int, kind: str, title: str, doc: str) -> LiveBoard:
    if db.query(LiveBoard).filter(LiveBoard.org_id == org_id).count() >= MAX_BOARDS:
        raise _problem("too_many", 409)
    row = LiveBoard(id=new_id("brd"), org_id=org_id, kind=kind, title=boards._line(title, 120) or "NARNA", doc=doc)
    db.add(row)
    db.commit()
    return row


def _keep(db: Session, row: LiveBoard, reason: str) -> None:
    db.add(LiveBoardVersion(board_id=row.id, org_id=row.org_id, title=row.title, doc=row.doc, reason=reason))
    db.flush()
    old = db.query(LiveBoardVersion.id).filter(LiveBoardVersion.board_id == row.id).order_by(LiveBoardVersion.id.desc()).offset(MAX_VERSIONS).all()
    if old:
        db.query(LiveBoardVersion).filter(LiveBoardVersion.id.in_([found[0] for found in old])).delete()


def _save(db: Session, row: LiveBoard, base: Any, *, doc: str | None = None, title: str | None = None, reason: str = "edit") -> None:
    """Write the new state only if nobody saved in between."""
    before = {"doc": row.doc, "title": row.title}
    if doc is not None and doc != row.doc:
        newest = db.query(func.max(LiveBoardVersion.created_at)).filter(LiveBoardVersion.board_id == row.id).scalar()
        newest = newest.replace(tzinfo=timezone.utc) if newest is not None and newest.tzinfo is None else newest
        if reason != "edit" or newest is None or datetime.now(timezone.utc) - newest > KEEP_EVERY:
            _keep(db, row, reason)
    taken = db.query(LiveBoard).filter(LiveBoard.id == row.id, LiveBoard.version == base).update({
        "doc": before["doc"] if doc is None else doc, "title": (boards._line(title, 120) or before["title"]) if title is not None else before["title"],
        "version": LiveBoard.version + 1, "updated_at": datetime.now(timezone.utc),
    }, synchronize_session=False)
    if not taken:
        db.rollback()
        raise _problem("changed_elsewhere", 409)
    db.commit()
    db.refresh(row)


def _base(body: dict[str, Any]) -> int:
    if not isinstance(body.get("baseVersion"), int) or isinstance(body.get("baseVersion"), bool):
        raise _problem("bad_board")
    return body["baseVersion"]


def _lang(body: dict[str, Any]) -> str:
    return "en" if body.get("lang") == "en" else "vi"


# ------------------------------------------------------------------ boards


@router.get("/v1/boards")
def list_boards(request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    resolved, _ws, _who = _require(request, org, db, "workspace.read")
    rows = db.query(LiveBoard.id, LiveBoard.kind, LiveBoard.title, LiveBoard.version, LiveBoard.updated_at).filter(LiveBoard.org_id == resolved.id)
    roles = {board_id: role for kind in boards.KINDS for board_id, role in shared_with(db, kind, resolved.id).items()}
    given = db.query(LiveBoard.id, LiveBoard.kind, LiveBoard.title, LiveBoard.version, LiveBoard.updated_at, Organization.name).join(
        Organization, Organization.id == LiveBoard.org_id).filter(LiveBoard.id.in_(roles), LiveBoard.org_id != resolved.id)
    return {
        "ok": True, "boards": [_short(row) for row in rows.order_by(LiveBoard.updated_at.desc()).all()], "shops": data.shops(db, resolved),
        "shared": [{**_short(row), "role": roles[row.id], "from": row.name} for row in given.order_by(LiveBoard.updated_at.desc()).all()],
    }


def _starter(db: Session, org: Organization, kind: str, body: dict[str, Any]) -> dict[str, Any]:
    lang, theme = _lang(body), str(body.get("theme") or "teal")
    if kind == "dashboard":
        if body.get("table"):
            tables = ai.read_tables(boards._text(body["table"], 400_000))
            if not tables:
                raise _problem("no_table", 422)
            return boards.dashboard_doc(tables)
        found = data.shops(db, org)
        if not found:
            raise _problem("need_data", 422)
        chosen = next((shop for shop in found if shop["id"] == body.get("shop")), found[0])
        return boards.dashboard_doc(data.shop_sources(lang, 30, chosen["id"]), data.shop_widgets(lang, chosen["currency"]))
    if kind == "whiteboard":
        return boards.whiteboard_doc({"columns": body.get("columns"), "nodes": body.get("nodes"), "links": body.get("links"), "title": body.get("heading")})
    if kind == "design":
        words = {"title": "Tiêu đề của bạn", "text": "Một dòng nói rõ lợi ích", "action": "Nhắn tin ngay"} if lang == "vi" else {"title": "Your headline", "text": "One line on the benefit", "action": "Message us"}
        return boards.design_doc(words, str(body.get("size") or "post"), theme)
    words = ("Tên bài thuyết trình", "Một dòng nói rõ nội dung", "Ý chính của trang này", ["Ý thứ nhất", "Ý thứ hai", "Ý thứ ba"]) if lang == "vi" else (
        "Presentation title", "One line on what it covers", "The point of this slide", ["First idea", "Second idea", "Third idea"])
    return boards.slides_doc([{"title": words[0], "text": words[1]}, {"title": words[2], "points": words[3]}], theme)


@router.post("/v1/boards")
def make_board(body: dict[str, Any], request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    """A new board: a starter, a copy of a file that an answer made (artifactId), or content sent by the page (doc)."""
    resolved, ws, principal = _require(request, org, db, "workspace.write")
    kind, title = body.get("kind"), boards._line(body.get("title"), 120)
    if kind not in boards.KINDS:
        raise _problem("bad_board")
    if body.get("artifactId"):
        from uap.agent_artifacts import ArtifactStore
        from uap.chat_access import ChatAccess

        made = ArtifactStore(ws).get(str(body["artifactId"]))
        if not made or not ChatAccess(ws, principal, ws.name).can_see_file(made):
            raise _problem("not_found", 404)
        if kind not in {"slides", "dashboard"}:
            raise _problem("bad_board")
        try:
            doc = _dump(boards.from_artifact(made, kind))
        except boards.BoardProblem as exc:
            raise _problem("no_table", 422) from exc
        title = title or str(made.get("title") or "")
    else:
        doc = _clean(kind, body["doc"]) if body.get("doc") is not None else _dump(_starter(db, resolved, kind, body))
    return {"ok": True, "board": _full(_new(db, resolved.id, kind, title, doc))}


# ------------------------------------------------------------------ NARNA writes


def _ready(resolved: Organization, body: dict[str, Any]) -> tuple[str, str, Any]:
    from .main import _router_for_org
    from .quota import enforce_plan_limit

    ask, material = boards._text(body.get("ask"), 4000).strip(), boards._text(body.get("material"), 60_000).strip()
    if not ask:
        raise _problem("empty_ask")
    enforce_plan_limit(org=resolved, projected_agent_turns=1)
    return ask, material, _router_for_org(resolved)


def _count(db: Session, org_id: int) -> None:
    from .quota import bump_agent_turns

    bump_agent_turns(org=db.get(Organization, org_id), db=db)


@router.post("/v1/boards/ask")
def ask_for_board(body: dict[str, Any], request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    """NARNA writes a new board from a request."""
    resolved, _ws, _who = _require(request, org, db, "workspace.write")
    kind = body.get("kind")
    if kind not in boards.KINDS:
        raise _problem("bad_board")
    ask, material, model = _ready(resolved, body)
    org_id, sources = resolved.id, []
    if kind == "dashboard" and data.shops(db, resolved):
        sources = data.fill(db, resolved, [row for row in map(boards.clean_source, data.shop_sources(_lang(body))) if row])
        sources = [row for row in sources if row["rows"]]
    db.close()  # the model takes seconds, and must not hold a database connection
    try:
        if kind == "dashboard":
            title, doc = ai.write_dashboard(model, ask, material, sources)
        else:
            title, doc = ai.write_board(model, kind, ask, material, size=str(body.get("size") or "post"))
    except ai.AskProblem as exc:
        raise _problem(exc.code, _ASK_STATUS[exc.code]) from exc
    with SessionLocal() as own:
        row = _new(own, org_id, kind, title or ask[:80], _dump(doc))
        _count(own, org_id)
        own.refresh(row)
        return {"ok": True, "board": _full(row)}


@router.post("/v1/boards/{board_id}/ask")
def ask_for_change(board_id: str, body: dict[str, Any], request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    """NARNA changes the open page, or only the selected items. The state before it stays in the history."""
    resolved, _ws, _who = _require(request, org, db, "workspace.write")
    (row, role), base = _open(db, resolved.id, board_id, "edit"), _base(body)
    if row.version != base:
        raise _problem("changed_elsewhere", 409)
    ask, _material, model = _ready(resolved, body)
    chosen = [value for value in boards._list(body.get("selected"), 100) if isinstance(value, str)]
    kind, doc, org_id = row.kind, json.loads(row.doc), resolved.id
    sources = data.fill(db, db.get(Organization, row.org_id), doc["sources"]) if kind == "dashboard" else []
    db.close()
    try:
        if kind == "dashboard":
            say, doc = ai.change_dashboard(model, doc, sources, chosen, ask)
        else:
            say, doc = ai.change_page(model, kind, doc, str(body.get("pageId") or ""), chosen, ask)
    except ai.AskProblem as exc:
        raise _problem(exc.code, _ASK_STATUS[exc.code]) from exc
    with SessionLocal() as own:
        row, role = _open(own, org_id, board_id, "edit")
        _save(own, row, base, doc=_guard(row, role, _dump(doc)), reason="ask")
        _count(own, org_id)
        own.refresh(row)
        return {"ok": True, "say": say, "board": {**_full(row), "role": role}}


# ------------------------------------------------------------------ pictures and live figures


def _room(db: Session, org_id: int, size: int) -> None:
    used = db.query(func.coalesce(func.sum(LiveBoardImage.size), 0)).filter(LiveBoardImage.org_id == org_id).scalar()
    if used + size > MAX_IMAGES_TOTAL:
        raise _problem("images_full", 409)


def _picture_kind(raw: bytes) -> str | None:
    return "image/png" if raw.startswith(b"\x89PNG\r\n\x1a\n") else "image/jpeg" if raw.startswith(b"\xff\xd8\xff") else None


async def _body(request: Request, too_large: str) -> bytes:
    raw = bytearray()
    async for part in request.stream():
        raw += part
        if len(raw) > MAX_IMAGE:
            raise _problem(too_large, 413)
    return bytes(raw)


@router.post("/v1/boards/workbook")
async def read_workbook(request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    """The tables in an Excel file. Nothing is kept."""
    _require(request, org, db, "workspace.read")
    raw = await _body(request, "too_large")
    db.close()
    try:
        return {"ok": True, "sources": await run_in_threadpool(boards.read_workbook, raw)}
    except boards.BoardProblem as exc:
        raise _problem("no_table", 422) from exc


@router.post("/v1/boards/images")
async def add_image(request: Request, board: str = "", org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    """The body is the picture itself. The page turns other kinds into JPEG or PNG first. A picture belongs to the owner of its board."""
    resolved, _ws, _who = _require(request, org, db, "workspace.write")
    owner = _open(db, resolved.id, board, "edit")[0].org_id if board else resolved.id
    raw = await _body(request, "image_too_large")
    mime = _picture_kind(raw)
    if mime is None:
        raise _problem("not_an_image", 415)
    _room(db, owner, len(raw))
    row = LiveBoardImage(id=new_id("img"), org_id=owner, mime=mime, size=len(raw), data=raw)
    db.add(row)
    db.commit()
    return {"ok": True, "id": row.id}


@router.get("/v1/boards/images/{image_id}")
def read_image(image_id: str, request: Request, board: str = "", org: Organization | None = Org, db: Session = Db) -> Response:
    resolved, _ws, _who = _require(request, org, db, "workspace.read")
    row = db.get(LiveBoardImage, image_id)
    if row is not None and row.org_id != resolved.id:
        # A guest sees the pictures that are on the board, and no others.
        shared = _open(db, resolved.id, board, "view")[0] if board else None
        row = row if shared and shared.org_id == row.org_id and row.id in boards.image_ids(json.loads(shared.doc)) else None
    if row is None:
        raise _problem("not_found", 404)
    return Response(row.data, media_type=row.mime, headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=86400"})


@router.post("/v1/boards/rows")
def live_rows(body: dict[str, Any], request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    """The rows of live sources, read now."""
    resolved, _ws, _who = _require(request, org, db, "workspace.read")
    sources = [row for row in map(boards.clean_source, boards._list(body.get("sources"), 12)) if row and row["kind"] == "shop"]
    owner = resolved
    if body.get("board"):
        row, role = _open(db, resolved.id, str(body["board"]), "view")
        if role != "owner":
            owner, kept = db.get(Organization, row.org_id), json.loads(row.doc)
            if not may(role, "edit"):
                sources = [source for source in kept.get("sources") or [] if source["kind"] == "shop"]
            sources = [source for source in sources if (source["figure"], source["shop"]) in _shop_choices(kept)]
    return {"ok": True, "sources": data.fill(db, owner, sources)}


# ------------------------------------------------------------------ one board


@router.get("/v1/boards/{board_id}")
def read_board(board_id: str, request: Request, since: int = 0, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    resolved, _ws, _who = _require(request, org, db, "workspace.read")
    row, role = _open(db, resolved.id, board_id, "view")
    if since and since == row.version:
        return {"ok": True, "same": True}  # the open page asks now and then whether someone else saved
    return {"ok": True, "board": {**_full(row), "role": role}, "themes": boards.THEMES, "shops": data.shops(db, resolved) if row.kind == "dashboard" and role == "owner" else []}


@router.put("/v1/boards/{board_id}")
def save_board(board_id: str, body: dict[str, Any], request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    resolved, _ws, _who = _require(request, org, db, "workspace.write")
    row, role = _open(db, resolved.id, board_id, "edit")
    title = body.get("title") if isinstance(body.get("title"), str) else None
    _save(db, row, _base(body), doc=_guard(row, role, _clean(row.kind, body["doc"])) if "doc" in body else None, title=title)
    return {"ok": True, "board": _short(row)}


@router.delete("/v1/boards/{board_id}")
def remove_board(board_id: str, request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    resolved, _ws, _who = _require(request, org, db, "workspace.write")
    row, _role = _open(db, resolved.id, board_id, "owner")
    forget(db, row.kind, row.id)
    db.query(LiveBoardVersion).filter(LiveBoardVersion.board_id == row.id).delete()
    db.delete(row)
    db.commit()
    return {"ok": True}


@router.post("/v1/boards/{board_id}/copy")
def copy_board(board_id: str, body: dict[str, Any], request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    resolved, _ws, _who = _require(request, org, db, "workspace.write")
    row, role = _open(db, resolved.id, board_id, "view")
    ending = " (copy)" if _lang(body) == "en" else " (bản sao)"
    text = row.doc
    if role != "owner":
        # The copy lives in the other account: its pictures go along, and live figures would be that account's own.
        doc = json.loads(text)
        images = db.query(LiveBoardImage).filter(LiveBoardImage.org_id == row.org_id, LiveBoardImage.id.in_(boards.image_ids(doc))).all()
        _room(db, resolved.id, sum(image.size for image in images))
        fresh = {image.id: LiveBoardImage(id=new_id("img"), org_id=resolved.id, mime=image.mime, size=image.size, data=image.data) for image in images}
        db.add_all(fresh.values())
        for page in doc.get("pages") or []:
            for item in page["items"]:
                if item["type"] == "image" and item["image"] in fresh:
                    item["image"] = fresh[item["image"]].id
        for source in doc.get("sources") or []:
            if source["kind"] == "shop":
                source["shop"] = 0
        text = _dump(doc)
    return {"ok": True, "board": _short(_new(db, resolved.id, row.kind, row.title[: 120 - len(ending)] + ending, text))}


@router.get("/v1/boards/{board_id}/versions")
def list_versions(board_id: str, request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    resolved, _ws, _who = _require(request, org, db, "workspace.read")
    row, _role = _open(db, resolved.id, board_id, "edit")
    rows = db.query(LiveBoardVersion.id, LiveBoardVersion.reason, LiveBoardVersion.created_at).filter(LiveBoardVersion.board_id == row.id)
    return {"ok": True, "versions": [{"id": v.id, "reason": v.reason, "at": _iso(v.created_at)} for v in rows.order_by(LiveBoardVersion.id.desc()).all()]}


@router.post("/v1/boards/{board_id}/versions/{version_id}")
def go_back(board_id: str, version_id: int, body: dict[str, Any], request: Request, org: Organization | None = Org, db: Session = Db) -> dict[str, Any]:
    """Go back to an earlier state. The present one is kept, so this can be undone too."""
    resolved, _ws, _who = _require(request, org, db, "workspace.write")
    (row, role), old = _open(db, resolved.id, board_id, "edit"), db.get(LiveBoardVersion, version_id)
    if old is None or old.board_id != row.id:
        raise _problem("not_found", 404)
    _save(db, row, _base(body), doc=_guard(row, role, old.doc), reason="restore")
    return {"ok": True, "board": {**_full(row), "role": role}}


@router.post("/v1/boards/{board_id}/pptx")
def powerpoint(board_id: str, body: dict[str, Any], request: Request, org: Organization | None = Org, db: Session = Db) -> Response:
    """A PowerPoint file. For a dashboard the page sends it as slides, because the page works out its figures."""
    from .live_boards_pptx import pptx

    resolved, _ws, _who = _require(request, org, db, "workspace.read")
    row, _role = _open(db, resolved.id, board_id, "view")
    kind = "slides" if row.kind == "dashboard" else row.kind
    if kind != row.kind and body.get("doc") is None:
        raise _problem("bad_board")
    doc = json.loads(_clean(kind, body["doc"])) if body.get("doc") is not None else json.loads(row.doc)
    pictures = db.query(LiveBoardImage.id, LiveBoardImage.data).filter(LiveBoardImage.org_id == row.org_id, LiveBoardImage.id.in_(boards.image_ids(doc) if _role != "view" else boards.image_ids(json.loads(row.doc))))
    found = {picture.id: picture.data for picture in pictures.all()}
    made = pptx(kind, row.title, doc, found.get)
    return Response(made, media_type=_PPTX, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(row.title)}.pptx"})
