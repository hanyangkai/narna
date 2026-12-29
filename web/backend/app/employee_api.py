"""Employee list, customize draft, publish, and archive."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .agent_os_api import _require
from .auth import get_org_optional
from .database import get_db
from .models import Organization

router = APIRouter()


def _employee_or_404(ws, employee_id: str, *, include_archived: bool = False):
    from uap.employee_customize import load_employee

    row = load_employee(ws, employee_id)
    if not row or (not include_archived and row.get("status") == "archived"):
        raise HTTPException(status_code=404, detail="employee not found")
    return row


def _detail(ws, employee: dict[str, Any]) -> dict[str, Any]:
    from uap.employee_config import resolve_effective_config
    from uap.employee_customize import current_base_version, draft_snapshot

    resolved = resolve_effective_config(ws, employee_id=str(employee["employeeId"]))
    return {
        "ok": True,
        "employee": employee,
        "draft": employee.get("draft"),
        "draftView": draft_snapshot(employee),
        "baseVersion": current_base_version(employee),
        "effective": resolved.get("config"),
        "sources": resolved.get("sources"),
    }


def _audit(ws, kind: str, payload: dict[str, Any]) -> None:
    from uap.audit_chain import AuditChain

    AuditChain(ws).append(kind=kind, payload=payload)


@router.get("/v1/employees")
def employees_list(
    request: Request,
    companyId: str | None = None,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.employees import EmployeeStore

    from .company_ready import prepare_workspace

    resolved, ws, _principal = _require(request, org, db, "workspace.read")
    prepare_workspace(db, resolved.id, account_name=str(resolved.name or ""))
    rows = EmployeeStore(ws).list_employees(company_id=companyId)
    return {"ok": True, "employees": rows, "count": len(rows)}


@router.post("/v1/employees")
def employees_create(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.employee_customize import create_employee

    from .workspace_records import sync_objects

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    try:
        row = create_employee(ws, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    sync_objects(db, resolved.id, ws)
    _audit(ws, "employee.created", {"employeeId": row["employeeId"], "principal": principal})
    return _detail(ws, row)


@router.post("/v1/employees/import")
def employees_import(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.employee_customize import import_employee

    from .workspace_records import sync_objects

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    row = import_employee(ws, body, company_id=str(body.get("companyId") or "") or None)
    sync_objects(db, resolved.id, ws)
    _audit(ws, "employee.imported", {"employeeId": row["employeeId"], "principal": principal})
    return _detail(ws, row)


@router.get("/v1/employees/{employee_id}")
def employee_get(
    employee_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _resolved, ws, _principal = _require(request, org, db, "workspace.read")
    return _detail(ws, _employee_or_404(ws, employee_id))


@router.patch("/v1/employees/{employee_id}/draft")
def employee_draft(
    employee_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.employee_customize import DraftConflict, save_draft, touches_policy

    from .workspace_records import sync_objects

    if touches_policy(body):
        resolved, ws, principal = _require(request, org, db, "policy.write")
    else:
        resolved, ws, principal = _require(request, org, db, "workspace.write")
    employee = _employee_or_404(ws, employee_id)
    if body.get("baseVersion") is None:
        raise HTTPException(status_code=400, detail="baseVersion is required")
    try:
        saved = save_draft(ws, str(employee["employeeId"]), body, base_version=int(body["baseVersion"]))
    except DraftConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="employee not found") from exc
    sync_objects(db, resolved.id, ws)
    if touches_policy(body):
        _audit(ws, "employee.policy.draft", {"employeeId": saved["employeeId"], "principal": principal})
    return _detail(ws, saved)


@router.post("/v1/employees/{employee_id}/draft/suggest")
def employee_suggest(
    employee_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.employee_customize import suggest_change

    from .main import _router_for_org

    resolved, ws, _principal = _require(request, org, db, "workspace.write")
    employee = _employee_or_404(ws, employee_id)
    instruction = str(body.get("instruction") or "").strip()
    if not instruction:
        raise HTTPException(status_code=400, detail="instruction is required")
    try:
        suggestion = suggest_change(ws, str(employee["employeeId"]), instruction, _router_for_org(resolved))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, **suggestion}


@router.post("/v1/employees/{employee_id}/preview")
def employee_preview(
    employee_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.employee_customize import preview_employee

    from .main import _router_for_org

    resolved, ws, _principal = _require(request, org, db, "workspace.read")
    employee = _employee_or_404(ws, employee_id)
    message = str(body.get("message") or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="message is required")
    preview = preview_employee(ws, str(employee["employeeId"]), message, _router_for_org(resolved))
    return {"ok": True, **preview}


@router.post("/v1/employees/{employee_id}/publish")
def employee_publish(
    employee_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.employee_customize import publish

    from .workspace_records import sync_objects

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    employee = _employee_or_404(ws, employee_id)
    draft = employee.get("draft") if isinstance(employee.get("draft"), dict) else {}
    published_connections = list((employee.get("equipment") or {}).get("connectionIds") or [])
    draft_connections = list((draft.get("equipment") or {}).get("connectionIds") or [])
    if draft and (draft.get("rules") != employee.get("rules") or draft_connections != published_connections):
        resolved, ws, principal = _require(request, org, db, "policy.write")
    saved = publish(ws, str(employee["employeeId"]))
    sync_objects(db, resolved.id, ws)
    _audit(ws, "employee.published", {"employeeId": saved["employeeId"], "version": saved.get("publishedVersion"), "principal": principal})
    return _detail(ws, saved)


@router.get("/v1/employees/{employee_id}/versions")
def employee_versions(
    employee_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.employee_customize import list_versions

    _resolved, ws, _principal = _require(request, org, db, "workspace.read")
    employee = _employee_or_404(ws, employee_id)
    return {"ok": True, "versions": list_versions(ws, str(employee["employeeId"]))}


@router.post("/v1/employees/{employee_id}/versions/{version}/restore")
def employee_restore(
    employee_id: str,
    version: int,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.employee_customize import restore_version

    from .workspace_records import sync_objects

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    employee = _employee_or_404(ws, employee_id)
    try:
        saved = restore_version(ws, str(employee["employeeId"]), version)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="version not found") from exc
    sync_objects(db, resolved.id, ws)
    _audit(ws, "employee.restored", {"employeeId": saved["employeeId"], "fromVersion": version, "principal": principal})
    return _detail(ws, saved)


@router.post("/v1/employees/{employee_id}/reset")
def employee_reset(
    employee_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.employee_customize import reset_draft

    from .workspace_records import sync_objects

    resolved, ws, _principal = _require(request, org, db, "workspace.write")
    employee = _employee_or_404(ws, employee_id)
    try:
        saved = reset_draft(ws, str(employee["employeeId"]), str(body.get("group") or "all"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    sync_objects(db, resolved.id, ws)
    return _detail(ws, saved)


@router.post("/v1/employees/{employee_id}/duplicate")
def employee_duplicate(
    employee_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.employee_customize import duplicate_employee

    from .workspace_records import sync_objects

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    employee = _employee_or_404(ws, employee_id)
    saved = duplicate_employee(ws, str(employee["employeeId"]))
    sync_objects(db, resolved.id, ws)
    _audit(ws, "employee.duplicated", {"employeeId": saved["employeeId"], "principal": principal})
    return _detail(ws, saved)


@router.get("/v1/employees/{employee_id}/export")
def employee_export(
    employee_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.employee_customize import export_employee

    _resolved, ws, _principal = _require(request, org, db, "workspace.read")
    employee = _employee_or_404(ws, employee_id)
    return {"ok": True, "employee": export_employee(ws, str(employee["employeeId"]))}


@router.post("/v1/employees/{employee_id}/unarchive")
def employee_unarchive(
    employee_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.employees import EmployeeStore

    from .workspace_records import sync_objects

    resolved, ws, principal = _require(request, org, db, "agent.control")
    row = EmployeeStore(ws).unarchive(employee_id)
    if not row:
        found = _employee_or_404(ws, employee_id, include_archived=True)
        row = EmployeeStore(ws).unarchive(str(found["employeeId"]))
    if not row:
        raise HTTPException(status_code=404, detail="employee not found")
    sync_objects(db, resolved.id, ws)
    _audit(ws, "employee.unarchived", {"employeeId": row["employeeId"], "principal": principal})
    return _detail(ws, row)


@router.delete("/v1/employees/{employee_id}")
def employee_delete(
    employee_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.employee_customize import load_employee
    from uap.employees import EmployeeStore

    from .workspace_records import sync_objects

    resolved, ws, principal = _require(request, org, db, "agent.control")
    row = load_employee(ws, employee_id)
    if not row or not EmployeeStore(ws).archive(str(row["employeeId"])):
        raise HTTPException(status_code=404, detail="employee not found")
    sync_objects(db, resolved.id, ws)
    _audit(ws, "employee.archived", {"employeeId": row["employeeId"], "principal": principal})
    return {"ok": True, "employeeId": row["employeeId"], "status": "archived"}
