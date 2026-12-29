"""HTTP API: /v1/shop/shops/{id}/videos and signed media links."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...database import get_db
from ...models import Organization
from .. import config
from ..access import current_member, get_shop_org
from ..channels import registry
from ..channels import service as channel_service
from ..channels.base import PublishRequest
from ..models import Shop
from ..workspace.spec_ops import settings_for
from . import service, storage
from .models import ShopVideoAsset, ShopVideoEdit
from .plan import SKILLS
from .storage import VideoError

router = APIRouter(prefix="/v1/shop", tags=["shop-video"])
# channel -> post kind that carries a video
VIDEO_KINDS = {"facebook": "video", "instagram": "reel"}


def install_video(app: FastAPI) -> None:
    @app.exception_handler(VideoError)
    async def _video(_: Request, exc: VideoError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc), "code": exc.code})

    app.include_router(router)


def _shop(db: Session, org: Organization, shop_id: int) -> Shop:
    shop = db.get(Shop, shop_id)
    if shop is None or shop.org_id != org.id:
        raise HTTPException(status_code=404, detail="shop not found")
    return shop


def _asset(db: Session, shop: Shop, asset_id: int) -> ShopVideoAsset:
    asset = db.get(ShopVideoAsset, asset_id)
    if asset is None or asset.shop_id != shop.id or asset.status == "deleted":
        raise HTTPException(status_code=404, detail="video not found")
    return asset


def _edit(db: Session, shop: Shop, edit_id: int) -> ShopVideoEdit:
    edit = db.get(ShopVideoEdit, edit_id)
    if edit is None or edit.shop_id != shop.id:
        raise HTTPException(status_code=404, detail="edit not found")
    return edit


@router.get("/shops/{shop_id}/videos")
def list_videos(shop_id: int, org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    uploads = db.query(ShopVideoAsset).filter(
        ShopVideoAsset.shop_id == shop.id, ShopVideoAsset.kind == "upload", ShopVideoAsset.status == "ready",
    ).order_by(ShopVideoAsset.id.desc()).limit(50).all()
    edits = db.query(ShopVideoEdit).filter(ShopVideoEdit.shop_id == shop.id).order_by(ShopVideoEdit.id.desc()).limit(30).all()
    channels = []
    for key, kind in VIDEO_KINDS.items():
        adapter = registry.get(key)
        channels += [{"channel": key, "title": adapter.title, "kind": kind, "account_id": ref.external_id, "name": ref.name}
                     for ref in adapter.accounts(db, shop.id)]
    return {
        "uploads": [service.asset_dict(a) for a in uploads],
        "edits": [service.edit_dict(db, e) for e in reversed(edits)],
        "usage": service.usage(db, shop),
        "skills": [{"key": k, "name": s["name"], "name_en": s["name_en"]} for k, s in SKILLS.items()],
        "channels": channels,
        "keep_days": {"upload": storage.UPLOAD_KEEP_DAYS, "output": storage.OUTPUT_KEEP_DAYS},
    }


class UploadBody(BaseModel):
    name: str = Field("video", max_length=300)
    size: int


@router.post("/shops/{shop_id}/videos/uploads")
def start_upload(shop_id: int, body: UploadBody, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    asset = service.start_upload(db, _shop(db, org, shop_id), body.name, body.size)
    return {"id": asset.id, "max_chunk": storage.MAX_CHUNK}


@router.put("/shops/{shop_id}/videos/uploads/{asset_id}")
async def put_chunk(shop_id: int, asset_id: int, offset: int, request: Request,
                    org: Organization = Depends(get_shop_org), db: Session = Depends(get_db)) -> dict[str, Any]:
    asset = await run_in_threadpool(lambda: _asset(db, _shop(db, org, shop_id), asset_id))
    data = bytearray()
    async for piece in request.stream():
        data += piece
        if len(data) > storage.MAX_CHUNK:
            raise VideoError("chunk_too_big", "Mảnh tải lên quá lớn.", 413)
    received = await run_in_threadpool(service.add_chunk, db, asset, offset, bytes(data))
    return {"received": received, "size": asset.size}


@router.post("/shops/{shop_id}/videos/uploads/{asset_id}/finish")
def finish_upload(shop_id: int, asset_id: int, org: Organization = Depends(get_shop_org),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"video": service.asset_dict(service.finish_upload(db, _asset(db, _shop(db, org, shop_id), asset_id)))}


@router.delete("/shops/{shop_id}/videos/files/{asset_id}")
def delete_video(shop_id: int, asset_id: int, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    service.delete_asset(db, _asset(db, _shop(db, org, shop_id), asset_id))
    return {"ok": True}


class EditBody(BaseModel):
    request: str = Field("", max_length=2000)
    asset_ids: list[int] = Field(default_factory=list, max_length=storage.MAX_CLIPS)
    skill: str = ""
    parent_id: int | None = None


@router.post("/shops/{shop_id}/videos/edits")
def create_edit(shop_id: int, body: EditBody, org: Organization = Depends(get_shop_org),
                db: Session = Depends(get_db)) -> dict[str, Any]:
    shop = _shop(db, org, shop_id)
    return {"edit": service.edit_dict(db, service.create_edit(db, shop, body.request, body.asset_ids, body.skill, body.parent_id))}


@router.get("/shops/{shop_id}/videos/edits/{edit_id}")
def get_edit(shop_id: int, edit_id: int, org: Organization = Depends(get_shop_org),
             db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"edit": service.edit_dict(db, _edit(db, _shop(db, org, shop_id), edit_id))}


class PublishVideoBody(BaseModel):
    channel: str
    text: str = Field("", max_length=5000)
    account_id: str | None = None


@router.post("/shops/{shop_id}/videos/edits/{edit_id}/publish")
def publish_edit(shop_id: int, edit_id: int, body: PublishVideoBody, org: Organization = Depends(get_shop_org),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    from ..channels.router import post_dict

    shop = _shop(db, org, shop_id)
    edit = _edit(db, shop, edit_id)
    output = db.get(ShopVideoAsset, edit.output_id) if edit.output_id else None
    if output is None or output.status != "ready":
        raise VideoError("not_ready", "Video chưa dựng xong hoặc đã bị xóa.", 409)
    if body.channel not in VIDEO_KINDS:
        raise VideoError("unsupported", "Kênh này chưa hỗ trợ đăng video từ NARNA.")
    if settings_for(db, shop).require_post_approval and current_member() is not None:
        raise VideoError("approval_required", "Shop yêu cầu duyệt bài: chủ shop cần tự bấm đăng video này.", 403)
    url = config.api_base_url() + storage.signed_path(output, 24 * 3600)
    req = PublishRequest(kind=VIDEO_KINDS[body.channel], text=body.text.strip(), video_url=url)
    return {"post": post_dict(channel_service.publish(db, shop, body.channel, req, body.account_id))}


@router.api_route("/media/{token}.mp4", methods=["GET", "HEAD"], include_in_schema=False)
def media(token: str, download: int = 0, db: Session = Depends(get_db)) -> FileResponse:
    asset_id = storage.asset_id_from_token(token)
    asset = db.get(ShopVideoAsset, asset_id) if asset_id else None
    path = storage.asset_path(asset) if asset and asset.status == "ready" else None
    if path is None or not path.exists():
        raise HTTPException(status_code=404, detail="video not found")
    return FileResponse(path, media_type="video/mp4", filename=asset.name if download else None,
                        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})
