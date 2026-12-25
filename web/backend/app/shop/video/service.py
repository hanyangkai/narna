"""Uploads, edits and the render of one edit."""

from __future__ import annotations

import json
import logging
import shutil
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from ..knowledge import load_knowledge
from ..llm import get_provider
from ..models import Shop
from . import ffmpeg, plan as planner, storage, transcribe
from .models import ShopVideoAsset, ShopVideoEdit
from .storage import VideoError

logger = logging.getLogger("nana-shop")
MAX_WAITING = 3
MAX_ATTEMPTS = 2


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


# --------------------------------------------------------------------------- views
def asset_dict(a: ShopVideoAsset) -> dict[str, Any]:
    return {"id": a.id, "kind": a.kind, "name": a.name, "status": a.status, "size": a.size,
            "duration": round(a.duration, 1), "width": a.width, "height": a.height, "has_audio": a.has_audio,
            "url": storage.signed_path(a) if a.status == "ready" else "", "created_at": _iso(a.created_at)}


def edit_dict(db: Session, e: ShopVideoEdit) -> dict[str, Any]:
    output = db.get(ShopVideoAsset, e.output_id) if e.output_id else None
    plan = json.loads(e.plan_json or "null")
    return {"id": e.id, "parent_id": e.parent_id, "request": e.request, "skill": e.skill,
            "asset_ids": json.loads(e.asset_ids_json), "status": e.status, "step": e.step, "error": e.error,
            "warnings": json.loads(e.warnings_json or "[]"), "reply": (plan or {}).get("reply", ""), "plan": plan,
            "output": asset_dict(output) if output and output.status == "ready" else None,
            "created_at": _iso(e.created_at), "finished_at": _iso(e.finished_at)}


def edits_this_month(db: Session, shop_id: int) -> int:
    start = _now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return db.query(ShopVideoEdit).filter(
        ShopVideoEdit.shop_id == shop_id, ShopVideoEdit.created_at >= start, ShopVideoEdit.status != "failed").count()


def usage(db: Session, shop: Shop) -> dict[str, int]:
    limit = storage.limits(shop)
    return {"edits_used": edits_this_month(db, shop.id), "edits_limit": limit["edits"],
            "bytes_used": storage.used_bytes(db, shop.id), "bytes_limit": limit["bytes"],
            "max_file_bytes": storage.max_file_bytes()}


# --------------------------------------------------------------------------- uploads
def start_upload(db: Session, shop: Shop, name: str, size: int) -> ShopVideoAsset:
    if not ffmpeg.available():
        raise VideoError("not_configured", "Máy chủ chưa cài bộ cắt video.", 503)
    if size <= 0:
        raise VideoError("bad_request", "Tệp trống.")
    if size > storage.max_file_bytes():
        raise VideoError("file_too_big", f"Mỗi video tối đa {storage.max_file_bytes() // storage.MB} MB.", 413)
    if storage.used_bytes(db, shop.id) + size > storage.limits(shop)["bytes"]:
        raise VideoError("storage_full", "Shop đã dùng hết chỗ lưu video. Xóa bớt video cũ hoặc nâng gói.", 402)
    storage.check_disk(size)
    asset = ShopVideoAsset(shop_id=shop.id, name=Path(name.replace("\\", "/")).name[:200] or "video", size=size)
    db.add(asset)
    db.commit()
    storage.asset_path(asset).write_bytes(b"")
    return asset


def add_chunk(db: Session, asset: ShopVideoAsset, offset: int, data: bytes) -> int:
    """Append one piece. Returns the bytes stored so far, so a client that lost a reply can carry on."""
    if asset.status != "uploading":
        raise VideoError("bad_state", "Video này đã tải lên xong.", 409)
    path = storage.asset_path(asset)
    have = path.stat().st_size if path.exists() else 0
    if offset != have:
        return have
    if have + len(data) > asset.size:
        raise VideoError("bad_request", "Dữ liệu dài hơn kích thước đã khai báo.")
    storage.check_disk(len(data))
    with path.open("ab") as f:
        f.write(data)
    return have + len(data)


def finish_upload(db: Session, asset: ShopVideoAsset) -> ShopVideoAsset:
    if asset.status == "ready":
        return asset
    path = storage.asset_path(asset)
    if asset.status != "uploading" or not path.exists() or path.stat().st_size != asset.size:
        raise VideoError("incomplete", "Video chưa tải lên đủ.", 409)
    try:
        info = ffmpeg.probe(path)
    except ffmpeg.FfmpegError as e:
        delete_asset(db, asset)
        raise VideoError("unreadable", "Không đọc được video này. Hãy dùng tệp MP4, MOV hoặc WebM.", 422) from e
    if info["duration"] > storage.MAX_CLIP_SECONDS or max(info["width"], info["height"]) > 4096:
        delete_asset(db, asset)
        raise VideoError("too_long", f"Mỗi video tối đa {storage.MAX_CLIP_SECONDS // 60} phút và 4K.", 422)
    for key, value in info.items():
        setattr(asset, key, value)
    asset.status = "ready"
    db.commit()
    return asset


def delete_asset(db: Session, asset: ShopVideoAsset) -> None:
    storage.asset_path(asset).unlink(missing_ok=True)
    asset.status, asset.transcript_json = "deleted", ""
    db.commit()


# --------------------------------------------------------------------------- edits
def create_edit(db: Session, shop: Shop, request: str, asset_ids: list[int], skill: str = "",
                parent_id: int | None = None) -> ShopVideoEdit:
    request = request.strip()
    if skill and skill not in planner.SKILLS:
        raise VideoError("bad_request", "Không có kiểu video này.")
    if parent_id is not None:
        parent = db.get(ShopVideoEdit, parent_id)
        if parent is None or parent.shop_id != shop.id:
            raise VideoError("not_found", "Không tìm thấy bản trước.", 404)
        asset_ids = asset_ids or json.loads(parent.asset_ids_json)
        skill = skill or parent.skill
    if not request and not skill:
        raise VideoError("bad_request", "Hãy ghi yêu cầu hoặc chọn kiểu video.")
    asset_ids = list(dict.fromkeys(asset_ids))
    if not 1 <= len(asset_ids) <= storage.MAX_CLIPS:
        raise VideoError("bad_request", f"Chọn từ 1 đến {storage.MAX_CLIPS} video.")
    for asset_id in asset_ids:
        asset = db.get(ShopVideoAsset, asset_id)
        if asset is None or asset.shop_id != shop.id or asset.status != "ready":
            raise VideoError("not_found", "Một video đã bị xóa hoặc chưa tải lên xong.", 404)
    waiting = db.query(ShopVideoEdit).filter(
        ShopVideoEdit.shop_id == shop.id, ShopVideoEdit.status.in_(("queued", "running"))).count()
    if waiting >= MAX_WAITING:
        raise VideoError("busy", "Đang có nhiều video chờ dựng. Đợi xong rồi gửi tiếp.", 429)
    limit = storage.limits(shop)["edits"]
    if edits_this_month(db, shop.id) >= limit:
        raise VideoError("plan_limit", f"Đã dùng hết {limit} lượt dựng video tháng này.", 402)
    edit = ShopVideoEdit(shop_id=shop.id, parent_id=parent_id, request=request[:2000], skill=skill,
                         asset_ids_json=json.dumps(asset_ids))
    db.add(edit)
    db.commit()
    return edit


def claim_next(db: Session) -> ShopVideoEdit | None:
    row = db.query(ShopVideoEdit.id).filter(ShopVideoEdit.status == "queued").order_by(ShopVideoEdit.id).first()
    if row is None:
        return None
    won = db.execute(update(ShopVideoEdit).where(ShopVideoEdit.id == row[0], ShopVideoEdit.status == "queued")
                     .values(status="running", attempts=ShopVideoEdit.attempts + 1))
    db.commit()
    return db.get(ShopVideoEdit, row[0]) if won.rowcount else None


def requeue_interrupted(db: Session) -> None:
    """After a restart nothing is really running: try again once, then give up."""
    for e in db.query(ShopVideoEdit).filter(ShopVideoEdit.status == "running"):
        if e.attempts >= MAX_ATTEMPTS:
            e.status, e.error = "failed", "Máy chủ bị ngắt khi đang dựng. Hãy gửi lại."
        else:
            e.status = "queued"
    db.commit()


def run_edit(db: Session, edit: ShopVideoEdit) -> None:
    try:
        _render(db, edit)
        edit.status, edit.error = "done", ""
    except VideoError as e:
        db.rollback()
        edit.status, edit.error = "failed", str(e)
    except Exception as e:  # noqa: BLE001 - one bad file must not stop the queue
        db.rollback()
        logger.exception("video edit %s failed", edit.id)
        timed_out = isinstance(e, ffmpeg.FfmpegError) and str(e) == "timeout"
        edit.status = "failed"
        edit.error = "Video quá nặng nên dựng quá lâu. Hãy thử clip ngắn hơn." if timed_out else "Không dựng được video. Hãy thử lại."
    edit.step, edit.finished_at = "", _now()
    db.commit()


def _step(db: Session, edit: ShopVideoEdit, step: str) -> None:
    edit.step = step
    db.commit()


def _shop_facts(db: Session, shop: Shop) -> str:
    k = load_knowledge(db, shop.id)
    products = [{x: p.get(x) for x in ("name", "price", "old_price", "unit", "combos") if p.get(x)}
                for p in (k.get("products") or [])[:30]]
    facts = {"shop": k.get("shop_name") or shop.name, "hotline": k.get("hotline"), "address": k.get("address"),
             "products": products, "promos": k.get("promos")}
    return json.dumps({a: b for a, b in facts.items() if b}, ensure_ascii=False)


def _history(db: Session, edit: ShopVideoEdit) -> str:
    """Earlier requests in this thread: a price given in the first message is still a fact in the third."""
    out, parent_id = [edit.request], edit.parent_id
    while parent_id and len(out) < 20:
        parent = db.get(ShopVideoEdit, parent_id)
        if parent is None or parent.shop_id != edit.shop_id:
            break
        out.append(parent.request)
        parent_id = parent.parent_id
    return "\n".join(out)


def _transcript(db: Session, asset: ShopVideoAsset) -> list[dict[str, Any]] | None:
    if not asset.has_audio:
        return []
    if asset.transcript_json:
        return json.loads(asset.transcript_json)
    rows = transcribe.transcribe(storage.asset_path(asset), asset.duration)
    if rows is not None:
        asset.transcript_json = json.dumps(rows, ensure_ascii=False)
        db.commit()
    return rows


def _render(db: Session, edit: ShopVideoEdit) -> None:
    shop = db.get(Shop, edit.shop_id)
    assets = [db.get(ShopVideoAsset, i) for i in json.loads(edit.asset_ids_json)]
    if shop is None or any(a is None or a.status != "ready" or not storage.asset_path(a).exists() for a in assets):
        raise VideoError("not_found", "Một video đã bị xóa trước khi dựng.")

    _step(db, edit, "listen")
    heard = [_transcript(db, a) for a in assets]

    _step(db, edit, "plan")
    parent = db.get(ShopVideoEdit, edit.parent_id) if edit.parent_id else None
    previous = json.loads(parent.plan_json) if parent and parent.plan_json else None
    if previous and json.loads(parent.asset_ids_json) != json.loads(edit.asset_ids_json):
        previous = {k: v for k, v in previous.items() if k != "clips"}  # clip numbers mean other files now
    facts = _shop_facts(db, shop)
    clips = [{"name": a.name, "duration": a.duration, "width": a.width, "height": a.height, "has_audio": a.has_audio,
              "transcript": t or []} for a, t in zip(assets, heard)]
    raw = None
    try:
        raw = get_provider().complete_json(
            planner.SYSTEM, planner.build_prompt(edit.request, edit.skill, clips, facts, previous))
    except Exception as e:  # noqa: BLE001
        logger.warning("video plan model failed: %s", type(e).__name__)
    warnings: list[str] = []
    if not isinstance(raw, dict) or not ({"clips", "aspect", "texts"} & raw.keys()):
        raw = planner.fallback(edit.request, edit.skill, previous)
        warnings.append("AI đang bận nên em dựng theo các từ khóa trong yêu cầu. Có thể nhắn sửa thêm.")
    plan, dropped = planner.validate(raw, [a.duration for a in assets], _history(db, edit) + "\n" + facts)
    warnings += dropped
    if plan["captions"] and any(t is None for t in heard):
        warnings.append("Chưa nghe được lời nói trong video nên phần đó chưa có phụ đề.")
    edit.plan_json = json.dumps(plan, ensure_ascii=False)
    edit.warnings_json = json.dumps(warnings, ensure_ascii=False)

    _step(db, edit, "cut")
    segments: list[dict[str, Any]] = []
    gaps: dict[int, list[tuple[float, float]]] = {}
    for index, clip in enumerate(plan["clips"]):
        asset = assets[clip["video"] - 1]
        pieces = [(clip["start"], clip["end"])]
        if plan["remove_silence"] and asset.has_audio:
            if clip["video"] not in gaps:
                gaps[clip["video"]] = ffmpeg.silences(storage.asset_path(asset))
            # A clip with no speech at all is B-roll: keep it whole instead of deleting it.
            pieces = ffmpeg.cut_silence(clip["start"], clip["end"], gaps[clip["video"]]) or pieces
        segments += [{"clip": index, "video": clip["video"], "start": a, "end": b} for a, b in pieces]
    speed = plan["speed"]
    segments = ffmpeg.fit_length(segments, (plan["target_s"] or planner.MAX_OUTPUT_SECONDS) * speed)
    if len(segments) > ffmpeg.MAX_SEGMENTS:
        raise VideoError("too_many_cuts", "Video có quá nhiều đoạn cắt. Hãy chọn đoạn ngắn hơn hoặc tắt bỏ khoảng lặng.")

    total = sum(s["end"] - s["start"] for s in segments) / speed
    size = ffmpeg.output_size(plan["aspect"], assets[segments[0]["video"] - 1].width, assets[segments[0]["video"] - 1].height)
    storage.check_disk(int(total * 6 * storage.MB))
    with tempfile.TemporaryDirectory(prefix="edit-", dir=storage.shop_dir(shop.id)) as tmp:
        work = Path(tmp)
        parts = []
        for i, seg in enumerate(segments):
            asset = assets[seg["video"] - 1]
            part = work / f"p{i:03d}.mkv"
            ffmpeg.render_segment(storage.asset_path(asset), seg, part, size, plan["fit"], speed, asset.has_audio, asset.hdr)
            parts.append(part)
        _step(db, edit, "export")
        lines = ffmpeg.captions({i + 1: t or [] for i, t in enumerate(heard)}, segments, speed) if plan["captions"] else []
        ass = work / "text.ass"
        drawn = ffmpeg.write_ass(ass, size, plan["texts"], lines, total)
        final = work / "final.mp4"
        loud = any(assets[s["video"] - 1].has_audio for s in segments)
        ffmpeg.join(parts, ass if drawn else None, final, plan["mute"], loud)
        info = ffmpeg.probe(final)
        output = ShopVideoAsset(shop_id=shop.id, kind="output", status="ready", name=f"narna-video-{edit.id}.mp4",
                                size=final.stat().st_size, **info)
        db.add(output)
        db.flush()
        shutil.move(final, storage.asset_path(output))
    edit.output_id = output.id
    db.commit()


# --------------------------------------------------------------------------- cleanup
def cleanup(db: Session) -> int:
    """Delete old files, uploads that never finished, and folders of shops that no longer exist."""
    now, count = _now(), 0
    busy = {i for (raw,) in db.query(ShopVideoEdit.asset_ids_json).filter(
        ShopVideoEdit.status.in_(("queued", "running"))) for i in json.loads(raw)}
    for a in db.query(ShopVideoAsset).filter(ShopVideoAsset.status != "deleted").all():
        created = a.created_at if a.created_at.tzinfo else a.created_at.replace(tzinfo=timezone.utc)
        days = storage.OUTPUT_KEEP_DAYS if a.kind == "output" else storage.UPLOAD_KEEP_DAYS
        keep = timedelta(days=1) if a.status == "uploading" else timedelta(days=days)
        if now - created > keep and a.id not in busy:
            delete_asset(db, a)
            count += 1
    shops = {str(i) for (i,) in db.query(Shop.id)}
    for folder in storage.media_root().iterdir():
        if folder.is_dir() and folder.name.isdigit() and folder.name not in shops:
            shutil.rmtree(folder, ignore_errors=True)
            count += 1
    return count
