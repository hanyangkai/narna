"""Employee list and lookup. Customize endpoints belong to a later change."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .agent_os_api import _require
from .auth import get_org_optional
from .database import get_db
from .models import Organization

router = APIRouter()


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


@router.get("/v1/employees/{employee_id}")
def employee_get(
    employee_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.employees import EmployeeStore

    _resolved, ws, _principal = _require(request, org, db, "workspace.read")
    row = EmployeeStore(ws).get(employee_id)
    if not row:
        raise HTTPException(status_code=404, detail="employee not found")
    return {"ok": True, "employee": row}


@router.delete("/v1/employees/{employee_id}")
def employee_delete(
    employee_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.employees import EmployeeStore

    from .workspace_records import sync_objects

    resolved, ws, _principal = _require(request, org, db, "agent.control")
    if not EmployeeStore(ws).delete(employee_id):
        raise HTTPException(status_code=404, detail="employee not found")
    sync_objects(db, resolved.id, ws)
    return {"ok": True, "employeeId": employee_id}
