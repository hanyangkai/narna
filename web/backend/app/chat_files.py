"""Files sent in chat: Excel, Word, PowerPoint, PDF, pictures and text become words that NARNA can read.

The words are kept in Knowledge, private to the person who sent them, so that a later question can go back to the file.
The file itself is not kept.
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import unquote

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from uap.knowledge_files import OnlyPictures, extract_text, fit
from uap.picture_reader import PICTURES, CannotSee, pictures_of, read_pictures

from .agent_os_api import _audit, _embedding_credentials, _require
from .auth import get_org_optional
from .database import SessionLocal, get_db
from .live_docs_api import _upload
from .models import Organization
from .patient_reply import patient_reply
from .quota import bump_agent_turns, enforce_plan_limit

logger = logging.getLogger(__name__)
router = APIRouter()

KNOWN = PICTURES | {"txt", "md", "markdown", "csv", "tsv", "json", "yaml", "yml", "html", "htm", "pdf", "docx", "xlsx", "xlsm", "pptx"}
# The words tell the browser which message to show.
_REASONS = {"old or locked file", "unknown kind of file", "the file is too large", "the file could not be read"}


def _problem(exc: Exception) -> HTTPException:
    reason = str(exc)
    if "password" in reason:
        reason = "old or locked file"
    elif "no text" in reason:
        reason = "no text in the file"
    elif reason not in _REASONS:
        logger.warning("a chat file could not be read: %s", reason[:300])
        reason = "the file could not be read"
    return HTTPException(status_code=413 if "too large" in reason else 400, detail=reason)


@router.post("/v1/agent/files/read")
def read_chat_file(request: Request, raw: bytes = Depends(_upload), org: Organization | None = Depends(get_org_optional), db: Session = Depends(get_db)) -> Any:
    from uap.cost_ledger import record_ask_cost
    from uap.knowledge_docs import KnowledgeDocStore

    from .main import _router_for_org

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    name = " ".join(unquote(request.headers.get("x-file-name", "")[:2000]).replace("\\", "/").rsplit("/", 1)[-1].split())[-160:] or "file.txt"
    kind = name.rpartition(".")[2].lower()
    if kind in {"doc", "xls", "ppt"}:
        raise HTTPException(status_code=400, detail="old or locked file")
    if kind not in KNOWN:
        raise HTTPException(status_code=400, detail="unknown kind of file")
    text, pictures, pages = "", [], 0
    try:
        if kind not in PICTURES:
            text = str(extract_text(name, raw)["text"])
    except OnlyPictures:
        pass
    except (ValueError, ImportError, MemoryError, RecursionError) as exc:
        raise _problem(exc) from exc
    if not text:
        enforce_plan_limit(org=resolved, projected_agent_turns=1)
        try:
            pictures, pages = pictures_of(kind, raw)
        except Exception as exc:  # noqa: BLE001 - a broken picture fails in many ways inside the readers
            raise _problem(exc) from exc
    model = _router_for_org(resolved) if pictures else None
    credentials, org_id = _embedding_credentials(resolved), resolved.id
    db.commit()  # frees the connection while the model reads

    def _work() -> dict[str, Any]:
        words = text
        if pictures:
            result = read_pictures(model, pictures)
            words = fit(str(result.content).strip())
            if pages > len(pictures):
                words = f"[Only {len(pictures)} of the {pages} pages were read.]\n{words}"
            own = SessionLocal()
            try:
                if (current := own.get(Organization, org_id)) is not None:
                    bump_agent_turns(org=current, db=own)
            finally:
                own.close()
            used = {"answer": result.content, "usage": result.usage, "modelsUsed": [{"model": result.model, "provider": result.provider}]}
            record_ask_cost(ws, used, provider=str(result.provider or ""))
        row = KnowledgeDocStore(ws).ingest(title=name, text=words, visibility="private", owner=principal, source=name, credentials=credentials, apart=True)
        _audit(ws, "file.read", {"docId": row["docId"], "kind": kind, "principal": principal})
        return {"ok": True, "file": {"docId": row["docId"], "name": name, "text": words, "readPages": len(pictures) if pages > len(pictures) else None, "pages": pages or None}}

    def _explain(exc: Exception) -> HTTPException:
        logger.warning("reading a picture failed: %s", str(exc)[:500])
        return HTTPException(status_code=502, detail="pictures cannot be read" if isinstance(exc, CannotSee) else "the model is busy")

    return patient_reply(_work, _explain)
