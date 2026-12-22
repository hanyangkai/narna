"""Prepare a signed-in workspace: default company, skills, and durable metadata."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import threading

from sqlalchemy.orm import Session

_PREPARE_LOCKS: dict[int, threading.Lock] = {}
_PREPARE_GUARD = threading.Lock()


def _prepare_lock(org_id: int) -> threading.Lock:
    with _PREPARE_GUARD:
        lock = _PREPARE_LOCKS.get(org_id)
        if lock is None:
            lock = threading.Lock()
            _PREPARE_LOCKS[org_id] = lock
        return lock

from .shop.models import Shop
from .shop.skills.catalog import SKILL_EN, SKILLS
from .shop.skills.runner import _enabled
from .tenants import tenant_workspace
from .workspace_records import restore_workspace, sync_objects, sync_workspace


def _shop_flags(db: Session, org_id: int) -> dict[str, bool]:
    shops = db.query(Shop).filter(Shop.org_id == org_id).order_by(Shop.id.asc()).all()
    if not shops:
        return {key: False for key in SKILLS}
    flags: dict[str, bool] = {}
    for key in SKILLS:
        flags[key] = any(_enabled(db, shop, key) for shop in shops)
    return flags


def _connector_statuses(workspace: Path) -> dict[str, str]:
    from uap.universal_connect.runtime import connection_catalog

    catalog = connection_catalog(workspace)
    return {
        str(row.get("id")): str(row.get("status") or "disconnected")
        for row in catalog.get("connectors") or []
        if row.get("id")
    }


def install_shop_skills(workspace: Path, enabled: dict[str, bool]) -> None:
    from uap.agent_skills import SkillStore

    store = SkillStore(workspace)
    for key, skill in SKILLS.items():
        english = SKILL_EN.get(key) or {}
        on = enabled.get(key, False)
        name = str(english.get("name") or skill.name)
        when = str(english.get("trigger") or skill.trigger)
        steps = english.get("steps") or skill.steps
        state = "on" if on else "off"
        body = (
            f"This is the company wrapper for the Social business skill `{key}`.\n"
            f"The shop skill switch is currently {state}. Social business can turn it on or off.\n"
            f"Use it when: {when}\n"
            "Steps:\n"
            + "\n".join(f"- {step}" for step in steps)
            + "\nCustomer-bot replies still use the shop skill runner. "
            "In owner chat, draft the reply and wait for approval before any customer message is sent. "
            "Do not claim a message, order change, or payment was completed without a stored result."
        )
        skill_id = f"shop-{key.replace('_', '-')}"
        existing = store.get(skill_id)
        tags = ["social-business", "shop-skill", key]
        if existing and existing.get("body") == body and existing.get("whenToUse") == when[:240]:
            continue
        store.save(
            skill_id=skill_id,
            name=name[:80],
            body=body,
            tags=tags,
            description=when[:240],
            when_to_use=when[:240],
        )


def prepare_workspace(
    db: Session,
    org_id: int,
    *,
    account_name: str = "",
    principal: str | None = None,
) -> dict[str, Any]:
    from uap.company_skills import ensure_base_skills, ensure_connector_skills
    from uap.company_store import CompanyStore

    with _prepare_lock(org_id):
        workspace = tenant_workspace(org_id)
        restore_workspace(db, org_id, workspace)
        from uap.employees import migrate_employees

        # Existing companies keep the employees they already staffed.
        if CompanyStore(workspace).list_companies():
            migrate_employees(workspace)
        company = CompanyStore(workspace).ensure_default(name=account_name, principal=principal)
        migrate_employees(workspace)
        ensure_base_skills(workspace)
        from uap.agent_templates import ensure_all_templates
        from uap.practice_skills import ensure_practice_skills

        ensure_practice_skills(workspace)
        ensure_all_templates(workspace)
        install_shop_skills(workspace, _shop_flags(db, org_id))
        ensure_connector_skills(workspace, _connector_statuses(workspace))
        sync_workspace(db, org_id, workspace)
        sync_objects(db, org_id, workspace)
        return company


def remember_ask_result(db: Session, org_id: int, workspace: Path, message: str, result: dict[str, Any]) -> None:
    from uap.company_documents import save_company_result
    from uap.company_store import CompanyStore

    company = CompanyStore(workspace).ensure_default()
    saved = save_company_result(
        workspace,
        title=f"{company.get('name')}: {message}"[:160],
        text=str(result.get("answer") or ""),
        company_name=str(company.get("name") or "company"),
        result=result,
    )
    from uap.harness_lessons import record_lesson

    recorded = record_lesson(workspace, message, result, employee_id=str(result.get("employeeId") or "") or None)
    if saved or recorded:
        sync_workspace(db, org_id, workspace)
