"""Files on disk, size limits and signed links."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from sqlalchemy.orm import Session

from ...tenants import cloud_data_root
from .. import config, security
from ..models import Shop
from ..plans import effective_plan
from .models import ShopVideoAsset

MB = 1024 * 1024
MAX_CHUNK = 8 * MB
MAX_CLIP_SECONDS = 600
MAX_CLIPS = 10
UPLOAD_KEEP_DAYS = 7
OUTPUT_KEEP_DAYS = 30
LINK_SECONDS = 6 * 3600

# Per plan: edits a month, total bytes stored.
LIMITS = {
    "free": {"edits": 5, "bytes": 500 * MB},
    "pro": {"edits": 60, "bytes": 3000 * MB},
    "business": {"edits": 200, "bytes": 8000 * MB},
    # Legacy aliases after prepaid cutover.
    "topup": {"edits": 60, "bytes": 3000 * MB},
    "pro_plus": {"edits": 200, "bytes": 8000 * MB},
}


class VideoError(RuntimeError):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


def _int_env(name: str, default: int) -> int:
    try:
        return int(config.env(name) or default)
    except ValueError:
        return default


def max_file_bytes() -> int:
    return _int_env("NANA_VIDEO_MAX_FILE_MB", 300) * MB


def min_free_bytes() -> int:
    return _int_env("NANA_VIDEO_MIN_FREE_DISK_MB", 5000) * MB


def limits(shop: Shop) -> dict[str, int]:
    return LIMITS[effective_plan(shop)]


def media_root() -> Path:
    # Not an org workspace: agent sandboxes only mount org_* folders, so they never see this one.
    root = Path(config.env("NANA_VIDEO_ROOT") or cloud_data_root() / "_shop_video")
    root.mkdir(parents=True, exist_ok=True)
    return root


def shop_dir(shop_id: int) -> Path:
    path = media_root() / str(int(shop_id))
    path.mkdir(parents=True, exist_ok=True)
    return path


def asset_path(asset: ShopVideoAsset) -> Path:
    suffix = ".mp4" if asset.kind == "output" else ".src"
    return shop_dir(asset.shop_id) / f"{asset.id}{suffix}"


def used_bytes(db: Session, shop_id: int) -> int:
    rows = db.query(ShopVideoAsset.size).filter(
        ShopVideoAsset.shop_id == shop_id, ShopVideoAsset.status != "deleted").all()
    return sum(int(r[0] or 0) for r in rows)


def check_disk(extra: int) -> None:
    if shutil.disk_usage(media_root()).free - extra < min_free_bytes():
        raise VideoError("disk_full", "Máy chủ đang đầy, anh/chị thử lại sau.", 507)


def signed_path(asset: ShopVideoAsset, seconds: int = LINK_SECONDS) -> str:
    """Path that plays without an API key: <video> tags, Facebook and Instagram cannot send one."""
    token = security.encrypt(f"video:{asset.id}:{int(time.time()) + seconds}").rsplit(":", 1)[1]
    return f"/v1/shop/media/{token}.mp4"


def asset_id_from_token(token: str) -> int | None:
    parts = security.decrypt(f"enc:v1:{token}").split(":")
    if len(parts) != 3 or parts[0] != "video" or int(parts[2]) < time.time():
        return None
    return int(parts[1])
