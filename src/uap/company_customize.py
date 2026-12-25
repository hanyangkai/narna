"""Company customization draft, publish, history, and saved templates."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .company_store import CompanyStore

_SECRET_KEYS = {"documents", "connections", "connectionIds", "keys", "apiKey", "token", "members", "history"}


class DraftConflict(ValueError):
    pass


def default_customization() -> dict[str, Any]:
    return {
        "publishedVersion": 1,
        "draft": None,
        "published": {
            "brand": {"voice": "", "language": "vi", "bannedPhrases": [], "logoUrl": "", "color": "", "name": ""},
            "operating": {
                "ceoStyle": "",
                "runMode": "parallel",
                "workingHours": {"timezone": "Asia/Ho_Chi_Minh", "days": [1, 2, 3, 4, 5, 6], "from": "08:00", "to": "21:00"},
                "reportSchedule": "",
            },
            "rules": {"requireApprovalFrom": 3, "alwaysAskTools": [], "blockedTools": [], "monthlyBudgetUsd": None},
            "defaults": {"skillIds": [], "knowledgeDocIds": [], "doneCriteria": []},
        },
    }


def ensure_customization(company: dict[str, Any]) -> dict[str, Any]:
    current = company.get("customization") if isinstance(company.get("customization"), dict) else {}
    base = default_customization()
    published = current.get("published") if isinstance(current.get("published"), dict) else {}
    for key, value in base["published"].items():
        if isinstance(published.get(key), dict):
            base["published"][key] = {**value, **published[key]}
    base["publishedVersion"] = int(current.get("publishedVersion") or 1)
    base["draft"] = current.get("draft") if isinstance(current.get("draft"), dict) else None
    company["customization"] = base
    return base


def current_base_version(customization: dict[str, Any]) -> int:
    draft = customization.get("draft") if isinstance(customization.get("draft"), dict) else None
    if draft and draft.get("draftVersion") is not None:
        return int(draft.get("draftVersion") or 0)
    return int(customization.get("publishedVersion") or 1)


def _versions_dir(workspace: str | Path, company_id: str) -> Path:
    path = Path(workspace) / ".uap" / "company-versions" / company_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_version(workspace: str | Path, company: dict[str, Any]) -> None:
    customization = ensure_customization(company)
    version = int(customization.get("publishedVersion") or 1)
    path = _versions_dir(workspace, str(company["companyId"])) / f"{version}.json"
    write_text_atomic(path, json.dumps(customization["published"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def get_customization(workspace: str | Path, company_id: str) -> dict[str, Any]:
    store = CompanyStore(workspace)
    company = store.get(company_id)
    if not company:
        raise KeyError(company_id)
    customization = ensure_customization(company)
    if not (_versions_dir(workspace, company_id) / "1.json").exists():
        store._write(company)
        _write_version(workspace, company)
    return {
        "companyId": company_id,
        "published": customization["published"],
        "draft": customization.get("draft"),
        "baseVersion": current_base_version(customization),
        "publishedVersion": customization["publishedVersion"],
        "approvalPolicyNotes": list(company.get("approvalPolicies") or []),
    }


def save_draft(workspace: str | Path, company_id: str, patch: dict[str, Any], *, base_version: int) -> dict[str, Any]:
    store = CompanyStore(workspace)
    company = store.get(company_id)
    if not company:
        raise KeyError(company_id)
    customization = ensure_customization(company)
    if int(base_version) != current_base_version(customization):
        raise DraftConflict("draft changed")
    current = deepcopy(customization["published"])
    draft = customization.get("draft") if isinstance(customization.get("draft"), dict) else {}
    for key in ("brand", "operating", "rules", "defaults"):
        if isinstance(draft.get(key), dict):
            current[key] = {**current[key], **draft[key]}
        if isinstance(patch.get(key), dict):
            current[key] = {**current[key], **patch[key]}
    customization["draft"] = {
        **current,
        "baseVersion": int(customization["publishedVersion"]),
        "draftVersion": current_base_version(customization) + 1,
    }
    company["customization"] = customization
    store._write(company)
    return get_customization(workspace, company_id)


def publish(workspace: str | Path, company_id: str) -> dict[str, Any]:
    store = CompanyStore(workspace)
    company = store.get(company_id)
    if not company:
        raise KeyError(company_id)
    customization = ensure_customization(company)
    draft = customization.get("draft") if isinstance(customization.get("draft"), dict) else None
    if draft:
        published = deepcopy(customization["published"])
        for key in ("brand", "operating", "rules", "defaults"):
            if isinstance(draft.get(key), dict):
                published[key] = deepcopy(draft[key])
        customization["published"] = published
        customization["draft"] = None
        customization["publishedVersion"] = int(customization["publishedVersion"]) + 1
        company["customization"] = customization
        company["requireApprovalFrom"] = published.get("rules", {}).get("requireApprovalFrom")
        store._write(company)
        _write_version(workspace, company)
    return get_customization(workspace, company_id)


def list_versions(workspace: str | Path, company_id: str) -> list[dict[str, Any]]:
    get_customization(workspace, company_id)
    rows = []
    for path in sorted(_versions_dir(workspace, company_id).glob("*.json"), key=lambda item: int(item.stem) if item.stem.isdigit() else 0):
        rows.append({"version": int(path.stem)})
    return rows


def restore_version(workspace: str | Path, company_id: str, version: int) -> dict[str, Any]:
    store = CompanyStore(workspace)
    company = store.get(company_id)
    if not company:
        raise KeyError(company_id)
    path = _versions_dir(workspace, company_id) / f"{int(version)}.json"
    if not path.exists():
        raise FileNotFoundError(version)
    published = json.loads(path.read_text(encoding="utf-8"))
    customization = ensure_customization(company)
    customization["published"] = published
    customization["draft"] = None
    customization["publishedVersion"] = int(customization["publishedVersion"]) + 1
    company["customization"] = customization
    store._write(company)
    _write_version(workspace, company)
    return get_customization(workspace, company_id)


def save_as_template(workspace: str | Path, company_id: str) -> dict[str, Any]:
    store = CompanyStore(workspace)
    company = store.get(company_id)
    if not company:
        raise KeyError(company_id)
    customization = ensure_customization(company)["published"]
    departments = []
    for dept in company.get("departments") or []:
        departments.append(
            {
                "name": dept.get("name"),
                "instructions": dept.get("instructions") or "",
                "rules": dept.get("rules") or {},
            }
        )
    template = {
        "name": company.get("name"),
        "brand": customization.get("brand"),
        "operating": customization.get("operating"),
        "rules": customization.get("rules"),
        "defaults": {
            "skillIds": list((customization.get("defaults") or {}).get("skillIds") or []),
            "doneCriteria": list((customization.get("defaults") or {}).get("doneCriteria") or []),
        },
        "departments": departments,
    }
    blob = json.dumps(template)
    for banned in ("documents", "connection", "apiKey", "token", "members", "password", "secret"):
        if banned.lower() in blob.lower() and banned in {"apiKey", "token", "password", "secret"}:
            raise ValueError("template contains a secret field")
    folder = Path(workspace) / ".uap" / "company-user-templates"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{company_id}.json"
    write_text_atomic(path, json.dumps(template, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return template
