"""Shop figures prepared by the server for routines.

The routine engine can run in a container without the shop database, so the server writes the
finished texts here first. Three of the four need no model: the numbers come from stored records.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic

KINDS = ("orders_day", "follow_up", "low_stock", "week_posts")
# These texts are the result. The others are material for a model step.
READY_KINDS = frozenset({"orders_day", "follow_up", "low_stock"})
MAX_AGE = timedelta(hours=2)
NO_DATA = "Chưa đọc được số liệu của shop ở lượt này, nên em không viết con số nào. Anh/chị bấm Chạy để thử lại."


def _path(workspace: str | Path) -> Path:
    return Path(workspace) / ".uap" / "shop-work.json"


def save_shop_work(workspace: str | Path, texts: dict[str, str], *, now: datetime | None = None) -> None:
    path = _path(workspace)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"savedAt": (now or datetime.now(timezone.utc)).isoformat(), "texts": {k: texts[k] for k in KINDS if texts.get(k)}}
    write_text_atomic(path, json.dumps(body, ensure_ascii=False) + "\n")


def read_shop_work(workspace: str | Path, kind: str, *, now: datetime | None = None) -> str | None:
    """The prepared text, or None when it is missing or too old to report."""
    try:
        body = json.loads(_path(workspace).read_text(encoding="utf-8"))
        saved = datetime.fromisoformat(str(body["savedAt"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if (now or datetime.now(timezone.utc)) - saved > MAX_AGE:
        return None
    return str((body.get("texts") or {}).get(kind) or "") or None


def uses_shop_work(workspace: str | Path) -> bool:
    """True when a saved routine has a shop step, so accounts without one cost nothing."""
    for path in (Path(workspace) / ".uap" / "workflows").glob("*.json"):
        try:
            row: Any = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(row, dict) and any((node or {}).get("shopData") for node in row.get("nodes") or []):
            return True
    return False
