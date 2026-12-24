"""Goals, notifications, backup, retention, and model recommendation."""

from __future__ import annotations

import json
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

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
        self.path.write_text(json.dumps(rows[-80:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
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
            self.path.write_text(json.dumps(rows[-80:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            return row
        raise KeyError("goal not found")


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
    policy_path.write_text(json.dumps(policy, indent=2) + "\n", encoding="utf-8")
    return policy


def next_schedule_run(
    schedule: str | None,
    timezone_name: str | None = "UTC",
    *,
    now: datetime | None = None,
) -> str | None:
    from .org_profile import zone_info

    minutes = schedule_minutes(schedule)
    if not minutes and not str(schedule or "").strip():
        return None
    text = str(schedule or "").strip().lower()
    if not minutes and text not in {"every monday", "daily", "mỗi ngày", "every day", "weekly"}:
        if "monday" not in text and "thứ hai" not in text and "daily" not in text and "mỗi ngày" not in text:
            return None
    zone = zone_info(timezone_name or "UTC")
    current = (now or _now()).astimezone(zone)
    if "hour" in text:
        nxt = current + timedelta(hours=1)
    elif "monday" in text or "thứ hai" in text or "weekly" in text:
        days = (0 - current.weekday()) % 7
        candidate = current.replace(hour=9, minute=0, second=0, microsecond=0) + timedelta(days=days)
        if candidate <= current:
            candidate = candidate + timedelta(days=7)
        nxt = candidate
    elif "daily" in text or "mỗi ngày" in text or "every day" in text:
        candidate = current.replace(hour=9, minute=0, second=0, microsecond=0)
        if candidate <= current:
            candidate = candidate + timedelta(days=1)
        nxt = candidate
    elif minutes:
        nxt = current + timedelta(minutes=minutes)
    else:
        return None
    return nxt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def schedule_minutes(schedule: str | None) -> int | None:
    text = str(schedule or "").strip().lower()
    if not text or text in {"manual", "khi chạy"}:
        return None
    if "monday" in text or "thứ hai" in text or "weekly" in text:
        return 7 * 24 * 60
    if "daily" in text or "mỗi ngày" in text or "every day" in text:
        return 24 * 60
    if "hour" in text:
        return 60
    return None
