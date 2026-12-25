"""Goals, notifications, backup, retention, and model recommendation."""

from __future__ import annotations

import json
import re
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .ids import new_id


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None = None) -> str:
    return (dt or _now()).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class GoalStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.path = self.workspace / ".uap" / "goals.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _read(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return []
        return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []

    def list_goals(self) -> list[dict[str, Any]]:
        return list(reversed(self._read()))

    def add(self, *, title: str, target: str = "", kpi: str = "", company_id: str = "") -> dict[str, Any]:
        cleaned = " ".join(str(title or "").split())[:160]
        if not cleaned:
            raise ValueError("title is required")
        row = {
            "goalId": new_id("goal"),
            "title": cleaned,
            "target": " ".join(str(target or "").split())[:240],
            "kpi": " ".join(str(kpi or "").split())[:160],
            "status": "open",
            "createdAt": _iso(),
        }
        linked = " ".join(str(company_id or "").split())[:80]
        if linked:
            row["companyId"] = linked
        rows = self._read()
        rows.append(row)
        write_text_atomic(self.path, json.dumps(rows[-80:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return row

    def update(self, goal_id: str, *, status: str | None = None, progress: str | None = None) -> dict[str, Any]:
        rows = self._read()
        for row in rows:
            if row.get("goalId") != goal_id:
                continue
            if status is not None:
                cleaned = str(status).strip().lower()
                if cleaned not in {"open", "done", "paused"}:
                    raise ValueError("status must be open, done, or paused")
                row["status"] = cleaned
            if progress is not None:
                row["progress"] = " ".join(str(progress).split())[:240]
            row["updatedAt"] = _iso()
            write_text_atomic(self.path, json.dumps(rows[-80:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            return row
        raise KeyError("goal not found")

    def note_progress(self, text: str, *, source: str = "work") -> list[dict[str, Any]]:
        """Update open goals whose title appears in finished work. Do not mark them done."""
        blob = " ".join(str(text or "").lower().split())
        if not blob:
            return []
        updated: list[dict[str, Any]] = []
        stop = {"the", "and", "for", "with", "this", "that", "from", "goal", "muc", "tieu"}
        for row in self._read():
            if row.get("status") != "open":
                continue
            title = " ".join(str(row.get("title") or "").lower().split())
            words = [word for word in re.findall(r"[a-z0-9à-ỹ]{4,}", title) if word not in stop]
            hits = [word for word in words if word in blob]
            needed = 1 if len(words) <= 1 else 2
            if len(hits) < needed:
                continue
            snippet = " ".join(str(text or "").split())[:180]
            row["progress"] = f"Updated from {source}: {snippet}"[:240]
            row["updatedFrom"] = source
            row["updatedAt"] = _iso()
            updated.append(dict(row))
        if updated:
            rows = self._read()
            by_id = {str(row.get("goalId")): row for row in updated}
            merged = [by_id.get(str(row.get("goalId")), row) for row in rows]
            write_text_atomic(self.path, json.dumps(merged[-80:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return updated


class NotificationStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.path = self.workspace / ".uap" / "notifications.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def add(self, *, kind: str, text: str, ref: str | None = None) -> dict[str, Any]:
        row = {
            "notificationId": new_id("note"),
            "kind": str(kind or "info")[:40],
            "text": " ".join(str(text or "").split())[:400],
            "ref": ref,
            "read": False,
            "createdAt": _iso(),
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        return row

    def list_notifications(self, *, limit: int = 30) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        rows: list[dict[str, Any]] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except Exception:
                continue
            if isinstance(row, dict):
                rows.append(row)
        return list(reversed(rows[-max(1, min(int(limit or 30), 100)) :]))


def recommend_model(
    message: str,
    *,
    tools_needed: bool = False,
    estimated_usd: float | None = None,
    latency_ms: int | None = None,
    preferred_mode: str | None = None,
) -> dict[str, Any]:
    text = " ".join(str(message or "").split())
    lowered = text.lower()
    length = len(text)
    preference = str(preferred_mode or "").strip().lower()
    if any(word in lowered for word in ("pháp lý", "legal", "hợp đồng", "rủi ro cao", "critical")) or length > 1200:
        mode = "critical"
        reason = "Việc dài hoặc hệ trọng. Dùng chế độ kiểm tra kỹ."
    elif any(word in lowered for word in ("chiến lược", "chien luoc", "strategy", "phân tích", "phan tich", "analyze", "báo cáo", "bao cao")) or length > 280:
        mode = "quality"
        reason = "Việc cần phân tích. Dùng chế độ chất lượng."
    elif tools_needed or any(word in lowered for word in ("tìm", "tim ", "search", "duyệt web", "duyet web", "mở trang")):
        mode = "quality"
        reason = "Việc cần công cụ. Dùng chế độ chất lượng."
    else:
        mode = "cheap"
        reason = "Việc ngắn. Dùng chế độ nhanh."
    if preference in {"cheap", "quality", "critical"} and mode == "cheap" and preference != "cheap" and length > 40:
        mode = preference
        reason = "Theo chế độ mặc định của workspace."
    if mode != "critical" and estimated_usd is not None and estimated_usd > 1 and length < 280 and not tools_needed:
        mode = "cheap"
        reason = "Chi phí gần đây đã cao. Việc ngắn dùng chế độ nhanh."
    if mode == "cheap" and latency_ms is not None and latency_ms > 8000 and length > 280:
        mode = "quality"
        reason = "Độ trễ gần đây cao trên việc dài. Dùng chế độ chất lượng."
    return {"mode": mode, "reason": reason, "model": "workspace-default"}


def backup_workspace(workspace: str | Path) -> Path:
    root = Path(workspace)
    source = root / ".uap"
    dest_dir = root / ".uap" / "backups"
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = _now().strftime("%Y%m%dT%H%M%SZ")
    dest = dest_dir / f"workspace-{stamp}.zip"
    skip = {"backups"}
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        if source.exists():
            for path in source.rglob("*"):
                if not path.is_file():
                    continue
                relative = path.relative_to(source)
                if relative.parts and relative.parts[0] in skip:
                    continue
                if path.name in {"narna-config.json", "config.json"}:
                    continue
                archive.write(path, relative.as_posix())
    return dest


def apply_retention(workspace: str | Path, *, days: int) -> dict[str, Any]:
    keep_days = max(1, min(int(days or 30), 3650))
    cutoff = _now() - timedelta(days=keep_days)
    root = Path(workspace) / ".uap"
    removed = 0
    for folder in ("agent-sessions", "ask-jobs", "notifications.jsonl"):
        path = root / folder
        if path.is_file():
            continue
        if not path.exists():
            continue
        for item in path.glob("*.json"):
            mtime = datetime.fromtimestamp(item.stat().st_mtime, timezone.utc)
            if mtime < cutoff:
                item.unlink()
                removed += 1
    policy = {"days": keep_days, "removed": removed, "appliedAt": _iso()}
    policy_path = root / "retention.json"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(policy_path, json.dumps(policy, indent=2) + "\n", encoding="utf-8")
    return policy


_WEEKDAY_INDEX = {
    "monday": 0,
    "thứ hai": 0,
    "thu hai": 0,
    "tuesday": 1,
    "thứ ba": 1,
    "thu ba": 1,
    "wednesday": 2,
    "thứ tư": 2,
    "thu tu": 2,
    "thursday": 3,
    "thứ năm": 3,
    "thu nam": 3,
    "friday": 4,
    "thứ sáu": 4,
    "thu sau": 4,
    "saturday": 5,
    "thứ bảy": 5,
    "thu bay": 5,
    "sunday": 6,
    "chủ nhật": 6,
    "chu nhat": 6,
}


def parse_clock(text: str | None) -> tuple[int, int] | None:
    raw = str(text or "").strip().lower()
    if not raw:
        return None
    match = re.search(r"\b([01]?\d|2[0-3])[:h]([0-5]\d)\b", raw)
    if match:
        return int(match.group(1)), int(match.group(2))
    match = re.search(r"\b([1-9]|1[0-2])\s*(am|pm)\b", raw)
    if match:
        hour = int(match.group(1)) % 12
        if match.group(2) == "pm":
            hour += 12
        return hour, 0
    match = re.search(r"\b([01]?\d|2[0-3])\s*giờ(?:\s*([0-5]?\d))?", raw)
    if match:
        return int(match.group(1)), int(match.group(2) or 0)
    return None


def parse_schedule(schedule: str | None) -> dict[str, Any]:
    text = " ".join(str(schedule or "").strip().lower().split())
    clock = parse_clock(text) or (9, 0)
    if not text or text in {"manual", "khi chạy"}:
        return {"kind": "manual"}
    if text.startswith("location:") or text.startswith("địa điểm:"):
        place = str(schedule or "").split(":", 1)[-1].strip()
        return {"kind": "location", "place": place}
    if text.startswith("once "):
        return {"kind": "once", "at": text[5:].strip(), "hour": clock[0], "minute": clock[1]}
    if text.startswith("một lần "):
        return {"kind": "once", "at": text[len("một lần "):].strip(), "hour": clock[0], "minute": clock[1]}
    if re.search(r"\b(hourly|hour)\b", text) or "mỗi giờ" in text or "moi gio" in text:
        return {"kind": "hourly"}
    weekday = next((index for name, index in _WEEKDAY_INDEX.items() if name in text), None)
    if "weekday" in text or "ngày trong tuần" in text or "ngay trong tuan" in text:
        return {"kind": "weekdays", "hour": clock[0], "minute": clock[1]}
    if weekday is not None or "weekly" in text:
        return {"kind": "weekly", "weekday": 0 if weekday is None else weekday, "hour": clock[0], "minute": clock[1]}
    if "daily" in text or "mỗi ngày" in text or "every day" in text or "hàng ngày" in text:
        return {"kind": "daily", "hour": clock[0], "minute": clock[1]}
    return {"kind": "manual"}


def _at_clock(current: datetime, hour: int, minute: int) -> datetime:
    return current.replace(hour=hour, minute=minute, second=0, microsecond=0)


def next_schedule_run(
    schedule: str | None,
    timezone_name: str | None = "UTC",
    *,
    now: datetime | None = None,
) -> str | None:
    from .org_profile import zone_info

    parsed = parse_schedule(schedule)
    kind = parsed.get("kind")
    if kind in {"manual", "location"}:
        return None
    zone = zone_info(timezone_name or "UTC")
    current = (now or _now()).astimezone(zone)
    if kind == "hourly":
        nxt = current + timedelta(hours=1)
    elif kind == "once":
        stamp = str(parsed.get("at") or "")
        try:
            if "t" in stamp:
                local = datetime.fromisoformat(stamp.replace("z", "+00:00"))
                if local.tzinfo is None:
                    local = local.replace(tzinfo=zone)
            else:
                local = datetime.strptime(stamp[:16], "%Y-%m-%d %H:%M").replace(tzinfo=zone)
        except ValueError:
            return None
        if local <= current:
            return None
        nxt = local
    elif kind == "weekly":
        days = (int(parsed["weekday"]) - current.weekday()) % 7
        candidate = _at_clock(current, int(parsed["hour"]), int(parsed["minute"])) + timedelta(days=days)
        if candidate <= current:
            candidate = candidate + timedelta(days=7)
        nxt = candidate
    elif kind == "weekdays":
        candidate = _at_clock(current, int(parsed["hour"]), int(parsed["minute"]))
        if candidate <= current:
            candidate = candidate + timedelta(days=1)
        while candidate.weekday() >= 5:
            candidate = candidate + timedelta(days=1)
        nxt = candidate
    elif kind == "daily":
        candidate = _at_clock(current, int(parsed["hour"]), int(parsed["minute"]))
        if candidate <= current:
            candidate = candidate + timedelta(days=1)
        nxt = candidate
    else:
        return None
    return nxt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def schedule_minutes(schedule: str | None) -> int | None:
    kind = parse_schedule(schedule).get("kind")
    if kind == "hourly":
        return 60
    if kind in {"daily", "weekdays"}:
        return 24 * 60
    if kind == "weekly":
        return 7 * 24 * 60
    if kind == "once":
        return 1
    return None
