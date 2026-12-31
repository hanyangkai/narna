"""AI Company template catalog and company instance APIs."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .agent_os_api import _audit, _require
from .auth import get_org_optional
from .database import get_db
from .models import Organization
from .tenants import tenant_id_for_org

router = APIRouter()


@router.get("/v1/company-templates")
def company_templates_list() -> dict[str, Any]:
    from uap.company_templates import list_company_templates

    rows = list_company_templates()
    return {"ok": True, "templates": rows, "count": len(rows)}


@router.get("/v1/company-templates/{template_id}")
def company_template_get(template_id: str) -> dict[str, Any]:
    from uap.company_templates import get_company_template

    row = get_company_template(template_id)
    if row is None:
        raise HTTPException(status_code=404, detail="template not found")
    return {"ok": True, "template": row}


@router.get("/v1/companies")
def companies_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.company_store import CompanyStore

    resolved, ws, principal = _require(request, org, db, "workspace.read")
    from .company_ready import prepare_workspace

    prepare_workspace(db, resolved.id, account_name=str(resolved.name or ""), principal=principal)
    store = CompanyStore(ws)
    from .business_context import business_status

    business = business_status(db, resolved.id)
    from .business_context import company_sales

    sales = company_sales(db, resolved.id)
    rows = []
    for row in store.list_companies():
        snapshot = store.snapshot(str(row["companyId"])) or row
        snapshot["business"] = business
        snapshot["sales"] = sales
        from uap.company_documents import company_documents

        snapshot["documents"] = company_documents(ws, str(snapshot.get("name") or ""))
        rows.append(snapshot)
    return {"ok": True, "companies": rows, "count": len(rows)}


@router.post("/v1/companies/ensure")
def company_ensure(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.company_store import CompanyStore

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    from .company_ready import prepare_workspace

    store = CompanyStore(ws)
    before = {str(row.get("companyId")) for row in store.list_companies()}
    company = prepare_workspace(db, resolved.id, account_name=str(resolved.name or "").strip(), principal=principal)
    snapshot = store.snapshot(str(company["companyId"])) or company
    from .business_context import business_status

    snapshot["business"] = business_status(db, resolved.id)
    from .business_context import company_sales

    snapshot["sales"] = company_sales(db, resolved.id)
    return {"ok": True, "company": snapshot, "created": str(company["companyId"]) not in before}


@router.post("/v1/companies")
def company_deploy(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.company_store import CompanyStore

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    store = CompanyStore(ws)
    try:
        if body.get("templateId"):
            row = store.deploy_from_template(
                str(body.get("templateId")),
                name=str(body.get("name") or ""),
                about=str(body.get("about") or ""),
                industry=str(body.get("industry") or ""),
                principal=principal,
            )
        else:
            departments = body.get("departments") if isinstance(body.get("departments"), list) else []
            row = store.deploy_custom(
                name=str(body.get("name") or ""),
                industry=str(body.get("industry") or ""),
                about=str(body.get("about") or ""),
                department_names=[str(item) for item in departments],
                principal=principal,
            )
    except KeyError as e:
        raise HTTPException(status_code=404, detail="template not found") from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _audit(ws, "company.deployed", {"companyId": row["companyId"], "principal": principal})
    from .company_ready import prepare_workspace

    prepare_workspace(db, resolved.id, account_name=str(resolved.name or ""), principal=principal)
    snapshot = store.snapshot(row["companyId"]) or row
    return {"ok": True, "company": snapshot}


@router.get("/v1/companies/{company_id}")
def company_get(
    company_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.company_store import CompanyStore

    resolved, ws, principal = _require(request, org, db, "workspace.read")
    from .company_ready import prepare_workspace

    prepare_workspace(db, resolved.id, account_name=str(resolved.name or ""), principal=principal)
    snapshot = CompanyStore(ws).snapshot(company_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="company not found")
    from .business_context import business_status

    snapshot["business"] = business_status(db, resolved.id)
    from .business_context import company_sales

    snapshot["sales"] = company_sales(db, resolved.id)
    from uap.company_documents import company_documents

    snapshot["documents"] = company_documents(ws, str(snapshot.get("name") or ""))
    return {"ok": True, "company": snapshot}


@router.patch("/v1/companies/{company_id}")
def company_update(
    company_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.company_store import CompanyStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    store = CompanyStore(ws)
    try:
        row = store.update_context(
            company_id,
            name=str(body["name"]) if "name" in body else None,
            about=str(body["about"]) if "about" in body else None,
            industry=str(body["industry"]) if "industry" in body else None,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if row is None:
        raise HTTPException(status_code=404, detail="company not found")
    _audit(ws, "company.updated", {"companyId": company_id, "principal": principal})
    return {"ok": True, "company": store.snapshot(company_id)}


@router.delete("/v1/companies/{company_id}")
def company_delete(
    company_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.company_store import CompanyStore

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    store = CompanyStore(ws)
    try:
        deleted = store.delete(company_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not deleted:
        raise HTTPException(status_code=404, detail="company not found")
    from .workspace_records import WorkspaceCompany

    row = (
        db.query(WorkspaceCompany)
        .filter(WorkspaceCompany.org_id == resolved.id, WorkspaceCompany.company_id == company_id)
        .one_or_none()
    )
    if row is not None:
        db.delete(row)
        db.commit()
    _audit(ws, "company.deleted", {"companyId": company_id, "principal": principal})
    return {"ok": True, "companyId": company_id}


@router.post("/v1/companies/{company_id}/departments")
def company_department_create(
    company_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.company_store import CompanyStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    store = CompanyStore(ws)
    if store.get(company_id) is None:
        raise HTTPException(status_code=404, detail="company not found")
    try:
        department = store.add_department(company_id, name=str(body.get("name") or ""), principal=principal)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="company not found") from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _audit(ws, "company.department.created", {"companyId": company_id, "departmentId": department["departmentId"], "principal": principal})
    return {"ok": True, "department": department, "company": store.snapshot(company_id)}


@router.patch("/v1/companies/{company_id}/departments/{department_id}")
def company_department_update(
    company_id: str,
    department_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.company_store import CompanyStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    store = CompanyStore(ws)
    company = store.get(company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="company not found")
    if not any(str(item.get("departmentId")) == department_id for item in company.get("departments") or []):
        raise HTTPException(status_code=404, detail="department not found")
    try:
        department = store.update_department(
            company_id,
            department_id,
            name=str(body["name"]) if "name" in body else None,
            agent_ids=[str(item) for item in body.get("agentIds")] if isinstance(body.get("agentIds"), list) else None,
            head_skill_id=str(body["headSkillId"]) if "headSkillId" in body else None,
        )
    except KeyError as e:
        raise HTTPException(status_code=404, detail="department not found") from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _audit(ws, "company.department.updated", {"companyId": company_id, "departmentId": department_id, "principal": principal})
    return {"ok": True, "department": department, "company": store.snapshot(company_id)}


@router.delete("/v1/companies/{company_id}/departments/{department_id}")
def company_department_delete(
    company_id: str,
    department_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.company_store import CompanyStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    store = CompanyStore(ws)
    company = store.get(company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="company not found")
    if not any(str(item.get("departmentId")) == department_id for item in company.get("departments") or []):
        raise HTTPException(status_code=404, detail="department not found")
    try:
        store.remove_department(company_id, department_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="department not found") from e
    _audit(ws, "company.department.deleted", {"companyId": company_id, "departmentId": department_id, "principal": principal})
    return {"ok": True, "company": store.snapshot(company_id)}


@router.post("/v1/companies/{company_id}/objectives")
def company_objective_create(
    company_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.company_store import CompanyStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    try:
        objective = CompanyStore(ws).add_objective(
            company_id,
            title=str(body.get("title") or ""),
            detail=str(body.get("detail") or ""),
        )
    except KeyError as e:
        raise HTTPException(status_code=404, detail="company not found") from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _audit(ws, "company.objective", {"companyId": company_id, "principal": principal})
    return {"ok": True, "objective": objective}


@router.post("/v1/companies/{company_id}/delegate")
def company_delegate(
    company_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_tasks import TaskStore
    from uap.company_store import CompanyStore
    from uap.tenant_sandbox import SandboxError, run_workspace_job

    from .business_context import ask_files_for_org
    from .job_router import llm_override
    from .main import _router_for_org
    from .marketing_facts import marketing_files

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    store = CompanyStore(ws)
    company = store.get(company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="company not found")
    objective_id = str(body.get("objectiveId") or "")
    objective = next((item for item in company.get("objectives") or [] if item.get("objectiveId") == objective_id), None)
    if objective is None:
        title = str(body.get("title") or "").strip()
        if not title:
            raise HTTPException(status_code=400, detail="objectiveId or title is required")
        try:
            objective = store.add_objective(company_id, title=title, detail=str(body.get("detail") or ""))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        company = store.get(company_id) or company

    tasks = TaskStore(ws)
    task_ids: list[str] = []
    for dept in company.get("departments") or []:
        created = tasks.create(
            title=f"{dept.get('name')}: {objective['title']}"[:160],
            detail=(
                f"Company {company.get('name')} · objective {objective['objectiveId']}\n"
                f"{objective.get('detail') or objective['title']}\n"
                "Prepare work, cite evidence, and wait for approval before external actions."
            ),
            assignee=str((dept.get("agentIds") or [None])[0] or "") or None,
        )
        task_ids.append(str(created["taskId"]))

    try:
        delegation = store.record_delegation(
            company_id,
            objective_id=str(objective["objectiveId"]),
            task_ids=task_ids,
            workforce_run_id=None,
        )
    except (KeyError, ValueError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    if body.get("runWorkforce", True):
        from uap.company_jobs import touch_lease

        touch_lease(ws, str(delegation["delegationId"]))
        sent = [item for item in body.get("files") or [] if isinstance(item, dict)][:5]
        files = ask_files_for_org(db, resolved.id, sent, account_name=str(resolved.name or ""), principal=principal)
        files.extend(marketing_files(db, resolved.id))
        router = _router_for_org(resolved)
        resolved_id = int(resolved.id)  # The request's session is closed when the run ends.

        def _run() -> None:
            try:
                from uap.company_jobs import touch_lease

                touch_lease(ws, str(delegation["delegationId"]))
                from .social_outbox import run_with_outbox

                run_with_outbox(
                    ws,
                    lambda: run_workspace_job(
                        ws,
                        str(delegation["delegationId"]),
                        {
                            "kind": "company",
                            "companyId": company_id,
                            "delegationId": str(delegation["delegationId"]),
                            "objective": objective,
                            "taskIds": task_ids,
                            "tenantId": tenant_id_for_org(resolved.id),
                            "principal": principal,
                            "files": files,
                        },
                        router=router,
                        llm=llm_override(router),
                    ),
                )
                from .database import SessionLocal
                from .draft_queue import queue_run_drafts
                from .workspace_records import sync_workspace

                queue_run_drafts(ws, resolved_id, company_id, str(delegation["delegationId"]))
                sync_db = SessionLocal()
                try:
                    sync_workspace(sync_db, resolved_id, ws)
                finally:
                    sync_db.close()
            except SandboxError as exc:
                try:
                    store.finish_delegation(
                        company_id,
                        str(delegation["delegationId"]),
                        status="blocked",
                        outputs=[],
                        blocked_reason=str(exc)[:300],
                    )
                except Exception:
                    return
            except Exception:
                try:
                    store.finish_delegation(
                        company_id,
                        str(delegation["delegationId"]),
                        status="failed",
                        outputs=[],
                        blocked_reason="Company execution failed before a result was stored.",
                    )
                except Exception:
                    return

        if body.get("background", True):
            import threading

            threading.Thread(target=_run, name="company-ceo-run", daemon=True).start()
        else:
            _run()
    _audit(
        ws,
        "company.delegated",
        {"companyId": company_id, "delegationId": delegation["delegationId"], "principal": principal},
    )
    return {
        "ok": True,
        "objective": objective,
        "delegation": delegation,
        "company": store.snapshot(company_id),
    }


def _company_sync(db: Session, org_id: int, ws) -> None:
    from .workspace_records import sync_workspace

    sync_workspace(db, org_id, ws)


@router.get("/v1/companies/{company_id}/customization")
def company_customization_get(
    company_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.company_customize import get_customization

    _resolved, ws, _principal = _require(request, org, db, "workspace.read")
    try:
        row = get_customization(ws, company_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="company not found") from exc
    return {"ok": True, **row}


@router.patch("/v1/companies/{company_id}/customization/draft")
def company_customization_draft(
    company_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.company_customize import DraftConflict, save_draft

    permission = "policy.write" if isinstance(body.get("rules"), dict) else "workspace.write"
    resolved, ws, principal = _require(request, org, db, permission)
    if body.get("baseVersion") is None:
        raise HTTPException(status_code=400, detail="baseVersion is required")
    try:
        row = save_draft(ws, company_id, body, base_version=int(body["baseVersion"]))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="company not found") from exc
    except DraftConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    _company_sync(db, resolved.id, ws)
    if permission == "policy.write":
        _audit(ws, "company.policy.draft", {"companyId": company_id, "principal": principal})
    return {"ok": True, **row}


@router.post("/v1/companies/{company_id}/customization/publish")
def company_customization_publish(
    company_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.company_customize import get_customization, publish

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    try:
        current = get_customization(ws, company_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="company not found") from exc
    draft = current.get("draft") if isinstance(current.get("draft"), dict) else {}
    if draft.get("rules") and draft.get("rules") != (current.get("published") or {}).get("rules"):
        resolved, ws, principal = _require(request, org, db, "policy.write")
    row = publish(ws, company_id)
    _company_sync(db, resolved.id, ws)
    _audit(ws, "company.published", {"companyId": company_id, "version": row.get("publishedVersion"), "principal": principal})
    return {"ok": True, **row}


@router.get("/v1/companies/{company_id}/customization/versions")
def company_customization_versions(
    company_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.company_customize import list_versions

    _resolved, ws, _principal = _require(request, org, db, "workspace.read")
    try:
        rows = list_versions(ws, company_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="company not found") from exc
    return {"ok": True, "versions": rows}


@router.post("/v1/companies/{company_id}/customization/versions/{version}/restore")
def company_customization_restore(
    company_id: str,
    version: int,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.company_customize import restore_version

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    try:
        row = restore_version(ws, company_id, version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="company not found") from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="version not found") from exc
    _company_sync(db, resolved.id, ws)
    _audit(ws, "company.restored", {"companyId": company_id, "fromVersion": version, "principal": principal})
    return {"ok": True, **row}


@router.post("/v1/companies/{company_id}/save-as-template")
def company_save_as_template(
    company_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.company_customize import save_as_template

    _resolved, ws, principal = _require(request, org, db, "workspace.write")
    try:
        template = save_as_template(ws, company_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="company not found") from exc
    _audit(ws, "company.template.saved", {"companyId": company_id, "principal": principal})
    return {"ok": True, "template": template}
