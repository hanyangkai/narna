"""Next-gen workspace APIs: approvals, tasks, knowledge, workflows, marketplace."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .auth import get_org_optional
from .database import get_db
from .models import Organization
from .tenants import tenant_id_for_org, tenant_workspace

router = APIRouter()


def download_header(filename: str) -> str:
    """Header for a file name that may hold Vietnamese letters. A plain header only allows Latin-1."""
    name = " ".join(re.sub(r'[\\/:*?"<>|\r\n]', " ", filename).split()) or "narna"
    plain = name.encode("ascii", "ignore").decode("ascii").strip(" .") or "narna"
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name)}"


def _resolved(request: Request, org: Organization | None, db: Session) -> Organization:
    from .main import _resolve_ask_org

    return _resolve_ask_org(request=request, org=org, db=db)


def _ws(request: Request, org: Organization | None, db: Session):
    from .main import _authorize_workspace

    permission = "workspace.read" if request.method in {"GET", "HEAD"} else "workspace.write"
    resolved = _authorize_workspace(request, org, db, permission)
    return resolved, tenant_workspace(resolved.id)


def _principal(request: Request, resolved: Organization) -> str:
    from .main import _workspace_principal

    return _workspace_principal(request, resolved)


def _embedding_credentials(org: Organization) -> dict[str, Any]:
    raw = getattr(org, "llm_config_json", None)
    if not raw:
        return {}
    try:
        cfg = json.loads(raw)
    except Exception:
        return {}
    if not isinstance(cfg, dict):
        return {}
    return {"provider": cfg.get("provider"), "apiKey": cfg.get("apiKey")}


def _require(
    request: Request,
    org: Organization | None,
    db: Session,
    permission: str,
):
    from .main import _authorize_workspace, _workspace_principal

    resolved = _authorize_workspace(request, org, db, permission)
    return resolved, tenant_workspace(resolved.id), _workspace_principal(request, resolved)


def _chats(ws, principal: str):
    """What this person may open in the workspace. The tenant folder carries the workspace id."""
    from uap.chat_access import ChatAccess

    return ChatAccess(ws, principal, ws.name)


def _own_chat(ws, principal: str, session_id: str, *, write: bool = True) -> dict[str, Any]:
    row = _chats(ws, principal).open(session_id, write=write)
    if not row:
        raise HTTPException(status_code=404, detail="session not found")
    return row


def _new_or_own_chat(ws, principal: str, session_id: Any) -> None:
    """A message may start a chat under a new id, but may not go into someone else's chat."""
    from uap.agent_session import AgentSessionStore

    if session_id and AgentSessionStore(ws).get(str(session_id)):
        _own_chat(ws, principal, str(session_id))


def _can_decide(request: Request) -> bool:
    from uap.org_members import ROLE_PERMISSIONS

    return "approval.decide" in ROLE_PERMISSIONS.get(str(getattr(request.state, "narna_role", "") or ""), set())


def _approvals_for(request: Request, access, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The text of a held action comes from a chat. Those who decide see all; others see their own."""
    if _can_decide(request):
        return rows
    return [row for row in rows if not row.get("sessionId") or access.can_read_id(str(row["sessionId"]))]


def _average_latency(ws) -> float | None:
    from uap.cost_ledger import CostLedger

    values = [int(row["latencyMs"]) for row in CostLedger(ws).list_entries(limit=100) if row.get("latencyMs") is not None]
    if not values:
        return None
    return round(sum(values) / len(values), 1)


def _feedback_summary(ws, org_id: int) -> dict[str, Any]:
    from uap.decision_memory import DecisionMemory

    rows = DecisionMemory(ws, tenant_id=tenant_id_for_org(org_id)).query(limit=100)
    helpful = 0
    unhelpful = 0
    for row in rows:
        status = str((row.get("outcome") or {}).get("status") or "")
        if status in {"success", "ok"}:
            helpful += 1
        elif status in {"failure", "fail", "not_helpful"}:
            unhelpful += 1
    total = helpful + unhelpful
    return {"helpful": helpful, "notHelpful": unhelpful, "rated": total}


def _verified_outcomes(ws, org_id: int) -> int:
    from uap.decision_memory import DecisionMemory

    rows = DecisionMemory(ws, tenant_id=tenant_id_for_org(org_id)).query(limit=100)
    return sum(1 for row in rows if row.get("outcome"))


def _audit(ws, kind: str, payload: dict[str, Any]) -> None:
    from uap.audit_chain import AuditChain

    AuditChain(ws).append(kind=kind, payload=payload)


def _org_llm(resolved: Organization) -> dict[str, Any]:
    raw = getattr(resolved, "llm_config_json", None)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


@router.get("/v1/agent/approvals")
def approvals_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
    status: str | None = None,
) -> dict[str, Any]:
    from uap.approval_store import ApprovalStore

    _, ws, principal = _require(request, org, db, "workspace.read")
    rows = _approvals_for(request, _chats(ws, principal), ApprovalStore(ws).list_approvals(status=status))
    return {"ok": True, "approvals": rows, "count": len(rows)}


@router.post("/v1/agent/approvals/{approval_id}/approve")
def approval_approve(
    approval_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.narna_agent import NarnaAgent
    from uap.run_engine import resume_approval

    _, ws, _principal_id = _require(request, org, db, "approval.decide")
    resolved = _resolved(request, org, db)
    from .main import _router_for_org

    agent = NarnaAgent(
        workspace=ws,
        tenant_id=tenant_id_for_org(resolved.id),
        router=_router_for_org(resolved),
    )
    try:
        resumed = resume_approval(ws, approval_id, agent=agent)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="approval not found") from e
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return {
        "ok": True,
        "approval": resumed.get("approval"),
        "result": resumed.get("result"),
        "run": resumed.get("run"),
        "ask": resumed.get("ask"),
    }


@router.post("/v1/agent/approvals/{approval_id}/deny")
def approval_deny(
    approval_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.narna_agent import NarnaAgent
    from uap.run_engine import resume_approval

    _, ws, _principal_id = _require(request, org, db, "approval.decide")
    resolved = _resolved(request, org, db)
    from .main import _router_for_org

    agent = NarnaAgent(
        workspace=ws,
        tenant_id=tenant_id_for_org(resolved.id),
        router=_router_for_org(resolved),
    )
    try:
        resumed = resume_approval(ws, approval_id, agent=agent, deny=True)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="approval not found") from e
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return {"ok": True, "approval": resumed.get("approval"), "run": resumed.get("run"), "ask": resumed.get("ask")}


@router.get("/v1/agent/action-policy")
def action_policy_get(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.action_policy import TOOL_LEVELS, ActionPolicy

    _, ws, _principal_id = _require(request, org, db, "workspace.read")
    return {"ok": True, "policy": ActionPolicy(ws).load(), "toolLevels": TOOL_LEVELS}


@router.put("/v1/agent/action-policy")
def action_policy_put(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.action_policy import ActionPolicy

    _, ws, principal = _require(request, org, db, "policy.write")
    policy = ActionPolicy(ws).save(body)
    _audit(ws, "policy.updated", {"principal": principal})
    return {"ok": True, "policy": policy}


@router.get("/v1/agent/pins")
def pins_get(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.workspace_pins import PinStore

    _, ws, _principal_id = _require(request, org, db, "workspace.read")
    return {"ok": True, "pins": PinStore(ws).get()}


@router.put("/v1/agent/pins")
def pins_put(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.workspace_pins import PinStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    pins = PinStore(ws).save(
        agents=body.get("agents") if isinstance(body.get("agents"), list) else None,
        projects=body.get("projects") if isinstance(body.get("projects"), list) else None,
    )
    _audit(ws, "pins.updated", {"principal": principal})
    return {"ok": True, "pins": pins}


@router.get("/v1/agent/security")
def security_status(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.workspace_crypto import encryption_enabled

    _, _ws, _principal_id = _require(request, org, db, "workspace.read")
    enabled = encryption_enabled()
    return {
        "ok": True,
        "encryptionAtRest": enabled,
        "encryptionNote": (
            "Bản ghi workspace được mã hóa khi UAP_WORKSPACE_KEY được đặt."
            if enabled
            else "Mã hóa lúc lưu chưa bật vì UAP_WORKSPACE_KEY chưa được đặt."
        ),
    }


@router.get("/v1/agent/audit")
def audit_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
    limit: int = 50,
) -> dict[str, Any]:
    from uap.audit_chain import AuditChain

    _, ws, _principal_id = _require(request, org, db, "audit.read")
    chain = AuditChain(ws)
    return {"ok": True, "events": chain.list_events(limit=limit), "verify": chain.verify()}


@router.get("/v1/agent/tasks")
def tasks_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
    projectId: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    from uap.agent_tasks import TaskStore

    _, ws, _principal_id = _require(request, org, db, "workspace.read")
    rows = TaskStore(ws).list_tasks(project_id=projectId, status=status)
    return {"ok": True, "tasks": rows, "count": len(rows)}


@router.post("/v1/agent/tasks")
def task_create(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_tasks import TaskStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    try:
        row = TaskStore(ws).create(
            title=str(body.get("title") or ""),
            detail=str(body.get("detail") or ""),
            project_id=str(body.get("projectId") or "") or None,
            session_id=str(body.get("sessionId") or "") or None,
            assignee=str(body.get("assignee") or "") or None,
            depends_on=body.get("dependsOn") if isinstance(body.get("dependsOn"), list) else None,
        )
        if body.get("priority") or body.get("dueAt"):
            row = TaskStore(ws).update(
                row["taskId"],
                priority=str(body.get("priority") or "") or None,
                due_at=str(body.get("dueAt") or "") or None,
            ) or row
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _audit(ws, "task.created", {"taskId": row["taskId"], "principal": principal})
    return {"ok": True, "task": row}


@router.patch("/v1/agent/tasks/{task_id}")
def task_update(
    task_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_tasks import TaskStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    try:
        row = TaskStore(ws).update(
            task_id,
            title=str(body["title"]) if "title" in body else None,
            detail=str(body["detail"]) if "detail" in body else None,
            status=str(body["status"]) if "status" in body else None,
            project_id=str(body["projectId"]) if "projectId" in body else None,
            assignee=str(body["assignee"]) if "assignee" in body else None,
            priority=str(body["priority"]) if "priority" in body else None,
            due_at=str(body["dueAt"]) if "dueAt" in body else None,
            depends_on=body.get("dependsOn") if isinstance(body.get("dependsOn"), list) else None,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not row:
        raise HTTPException(status_code=404, detail="task not found")
    _audit(ws, "task.updated", {"taskId": task_id, "principal": principal, "status": row.get("status")})
    return {"ok": True, "task": row}


@router.get("/v1/agent/departments")
def departments_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_departments import DepartmentStore

    _, ws, _principal_id = _require(request, org, db, "workspace.read")
    rows = DepartmentStore(ws).list_departments()
    return {"ok": True, "departments": rows, "count": len(rows)}


@router.post("/v1/agent/departments")
def department_create(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_departments import DepartmentStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    members = body.get("members") if isinstance(body.get("members"), list) else []
    if principal not in members:
        members = [principal, *[str(m) for m in members]]
    try:
        row = DepartmentStore(ws).create(name=str(body.get("name") or ""), members=members)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"ok": True, "department": row}


@router.patch("/v1/agent/departments/{department_id}")
def department_update(
    department_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_departments import DepartmentStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    try:
        row = DepartmentStore(ws).update(
            department_id,
            name=str(body["name"]) if "name" in body else None,
            members=body.get("members") if isinstance(body.get("members"), list) else None,
            agent_ids=body.get("agentIds") if isinstance(body.get("agentIds"), list) else None,
            project_ids=body.get("projectIds") if isinstance(body.get("projectIds"), list) else None,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not row:
        raise HTTPException(status_code=404, detail="department not found")
    return {"ok": True, "department": row}


@router.get("/v1/agent/knowledge/documents")
def knowledge_docs_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
    q: str | None = None,
    source: str | None = None,
    visibility: str | None = None,
) -> dict[str, Any]:
    from uap.agent_departments import DepartmentStore
    from uap.knowledge_docs import KnowledgeDocStore

    resolved, ws, principal = _require(request, org, db, "workspace.read")
    departments = DepartmentStore(ws).departments_for(principal)
    store = KnowledgeDocStore(ws)
    credentials = _embedding_credentials(resolved)
    if q:
        hits = store.search(
            q,
            principal=principal,
            departments=departments,
            source=source,
            visibility=visibility,
            credentials=credentials,
        )
        mode = "provider" if hits and all(hit.get("embeddingMode") == "provider" for hit in hits) else "local-hash"
        return {"ok": True, "documents": hits, "count": len(hits), "embeddingMode": mode}
    rows = []
    for row in store.visible(principal=principal, departments=departments):
        rows.append({k: v for k, v in row.items() if k not in {"text", "vector", "chunks", "providerVector"}})
    return {"ok": True, "documents": rows, "count": len(rows)}


@router.post("/v1/agent/knowledge/documents")
def knowledge_docs_ingest(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.knowledge_docs import KnowledgeDocStore

    _, ws, principal = _require(request, org, db, "knowledge.write")
    resolved = _resolved(request, org, db)
    try:
        row = KnowledgeDocStore(ws).ingest(
            title=str(body.get("title") or ""),
            text=str(body.get("text") or ""),
            visibility=str(body.get("visibility") or "tenant"),
            owner=principal,
            department_id=str(body.get("departmentId") or "") or None,
            source=str(body.get("source") or "") or None,
            credentials=_embedding_credentials(resolved),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _audit(ws, "knowledge.ingested", {"docId": row["docId"], "principal": principal})
    from .workspace_records import sync_workspace

    sync_workspace(db, resolved.id, ws)
    return {"ok": True, "document": {k: v for k, v in row.items() if k not in {"text", "vector", "chunks"}}}


@router.delete("/v1/agent/knowledge/documents/{doc_id}")
def knowledge_docs_delete(
    doc_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_departments import DepartmentStore
    from uap.knowledge_docs import KnowledgeDocStore

    _, ws, principal = _require(request, org, db, "knowledge.write")
    store = KnowledgeDocStore(ws)
    row = store.get(doc_id)
    departments = DepartmentStore(ws).departments_for(principal)
    if not row or not store.can_read(row, principal=principal, departments=departments):
        raise HTTPException(status_code=404, detail="document not found")
    store.delete(doc_id)
    from .workspace_records import forget_document

    resolved, _, _ = _require(request, org, db, "knowledge.write")
    forget_document(db, resolved.id, doc_id)
    _audit(ws, "knowledge.deleted", {"docId": doc_id, "principal": principal})
    return {"ok": True, "docId": doc_id}


@router.get("/v1/agent/artifacts")
def artifacts_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_artifacts import ArtifactStore

    _, ws, principal = _require(request, org, db, "workspace.read")
    access = _chats(ws, principal)
    rows = [row for row in ArtifactStore(ws).list_artifacts() if access.can_see_file(row)]
    return {"ok": True, "artifacts": rows, "count": len(rows)}


@router.post("/v1/agent/artifacts")
def artifact_create(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_artifacts import ArtifactStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    try:
        row = ArtifactStore(ws).save(
            title=str(body.get("title") or ""),
            text=str(body.get("text") or ""),
            kind=str(body.get("kind") or "note"),
            session_id=str(body.get("sessionId") or "") or None,
            project_id=str(body.get("projectId") or "") or None,
            owner=principal if body.get("sessionId") else None,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _audit(ws, "artifact.saved", {"artifactId": row["artifactId"], "principal": principal})
    return {"ok": True, "artifact": row}


@router.get("/v1/agent/artifacts/{artifact_id}")
def artifact_get(
    artifact_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_artifacts import ArtifactStore

    _, ws, principal = _require(request, org, db, "workspace.read")
    row = ArtifactStore(ws).get(artifact_id)
    if not row or not _chats(ws, principal).can_see_file(row):
        raise HTTPException(status_code=404, detail="artifact not found")
    return {"ok": True, "artifact": row}


@router.get("/v1/agent/workflows")
def workflows_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
    companyId: str | None = None,
) -> dict[str, Any]:
    from uap.agent_workflows import WorkflowStore

    _, ws, _principal_id = _require(request, org, db, "workspace.read")
    store = WorkflowStore(ws)
    rows = store.list_workflows(companyId)
    upcoming = store.upcoming(companyId)
    return {"ok": True, "workflows": rows, "upcoming": upcoming, "count": len(rows)}


@router.post("/v1/agent/workflows")
def workflow_create(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_workflows import WorkflowStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    steps = body.get("steps") if isinstance(body.get("steps"), list) else []
    nodes = body.get("nodes") if isinstance(body.get("nodes"), list) else None
    try:
        row = WorkflowStore(ws).create(
            name=str(body.get("name") or ""),
            steps=steps,
            nodes=nodes,
            edges=body.get("edges") if isinstance(body.get("edges"), list) else None,
            company_id=str(body.get("companyId") or "") or None,
            session_id=str(body.get("sessionId") or "") or None,
            sources=str(body.get("sources") or ""),
            boundaries=str(body.get("boundaries") or ""),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _audit(ws, "workflow.created", {"workflowId": row["workflowId"], "principal": principal})
    return {"ok": True, "workflow": row}


@router.post("/v1/agent/workflows/{workflow_id}/run")
def workflow_run(
    workflow_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_workflows import WorkflowStore
    from uap.narna_agent import NarnaAgent

    from .main import _router_for_org

    _, ws, principal = _require(request, org, db, "workspace.write")
    resolved = _resolved(request, org, db)
    agent = NarnaAgent(
        workspace=ws,
        tenant_id=tenant_id_for_org(resolved.id),
        router=_router_for_org(resolved),
    )

    from .business_context import ask_files_for_org

    workflow_files = ask_files_for_org(db, resolved.id, account_name=str(resolved.name or ""), principal=principal)

    def _ask(prompt: str) -> dict[str, Any]:
        return agent.ask(
            prompt,
            channel="workflow",
            capture_skill=False,
            challenge=False,
            principal=principal,
            files=workflow_files,
        )

    try:
        row = WorkflowStore(ws).run(workflow_id, ask_fn=_ask)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="workflow not found") from e
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    return {"ok": True, "workflow": row}


@router.get("/v1/agent/control")
def agent_control(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_control import AgentControlStore

    _, ws, principal = _require(request, org, db, "workspace.read")
    return {"ok": True, **AgentControlStore(ws).dashboard(_chats(ws, principal))}


@router.patch("/v1/agent/control/{skill_id}")
def agent_control_update(
    skill_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_control import AgentControlStore
    from uap.agent_skills import SkillStore

    _, ws, principal = _require(request, org, db, "agent.control")
    if not SkillStore(ws).get(skill_id):
        raise HTTPException(status_code=404, detail="agent not found")
    row = AgentControlStore(ws).update(
        skill_id,
        paused=bool(body["paused"]) if "paused" in body else None,
        disabled=bool(body["disabled"]) if "disabled" in body else None,
        permission_scope=body.get("permissionScope")
        if isinstance(body.get("permissionScope"), list)
        else None,
    )
    _audit(
        ws,
        "agent.control",
        {
            "skillId": skill_id,
            "principal": principal,
            "paused": row.get("paused"),
            "disabled": row.get("disabled"),
        },
    )
    return {"ok": True, "agent": row}


@router.get("/v1/agent/evaluations")
def evaluations(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.decision_trace import DecisionTraceStore

    resolved, ws, principal = _require(request, org, db, "workspace.read")
    access = _chats(ws, principal)
    traces = DecisionTraceStore(ws, tenant_id=tenant_id_for_org(resolved.id)).list_traces(limit=100)
    scores = [int(t.get("dqs") or 0) for t in traces if t.get("dqs") is not None]
    guardians: dict[str, int] = {}
    for trace in traces:
        key = str(trace.get("guardian") or "unknown")
        guardians[key] = guardians.get(key, 0) + 1
    from uap.agent_tasks import TaskStore
    from uap.approval_store import ApprovalStore
    from uap.cost_ledger import CostLedger

    tasks = TaskStore(ws).list_tasks()
    done = [task for task in tasks if task.get("status") == "done"]
    failed = [task for task in tasks if task.get("status") in {"blocked", "error"}]
    approvals = ApprovalStore(ws).list_approvals()
    decided = [row for row in approvals if row.get("status") in {"approved", "denied", "executed"}]
    costs = CostLedger(ws).summary()
    return {
        "ok": True,
        "count": len(traces),
        "averageDqs": round(sum(scores) / len(scores), 1) if scores else None,
        "guardians": guardians,
        "recent": [row for row in traces if access.can_read_id(str(row.get("sessionId") or ""))][:12],
        "taskCompletionRate": round(len(done) / len(tasks), 3) if tasks else None,
        "taskFailureRate": round(len(failed) / len(tasks), 3) if tasks else None,
        "humanInterventionRate": round(len(decided) / len(approvals), 3) if approvals else None,
        "estimatedUsd": costs.get("estimatedUsd"),
        "costPerTask": round(float(costs.get("estimatedUsd") or 0) / len(tasks), 6) if tasks else None,
        "averageLatencyMs": _average_latency(ws),
        "userFeedback": _feedback_summary(ws, resolved.id),
        "verifiedOutcomes": _verified_outcomes(ws, resolved.id),
    }


@router.get("/v1/agent/marketplace")
def marketplace(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.integration_marketplace import marketplace_status

    resolved, ws, _principal_id = _require(request, org, db, "workspace.read")
    return marketplace_status(ws, org_llm=_org_llm(resolved))


@router.post("/v1/agent/ask/jobs")
def ask_job_create(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.ask_jobs import AskJobStore
    from uap.narna_agent import NarnaAgent

    from .main import _router_for_org

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    _new_or_own_chat(ws, principal, body.get("sessionId"))
    store = AskJobStore(ws)
    try:
        row = store.create(
            message=str(body.get("message") or ""),
            session_id=str(body.get("sessionId") or "") or None,
            owner=principal,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    from .company_ready import prepare_workspace

    # A new account that starts here has no skills yet.
    prepare_workspace(db, resolved.id, account_name=str(resolved.name or ""), principal=principal)
    db.commit()
    router = _router_for_org(resolved)
    tenant_id = tenant_id_for_org(resolved.id)
    def _run(job: dict[str, Any]) -> dict[str, Any]:
        agent = NarnaAgent(workspace=ws, tenant_id=tenant_id, router=router)
        return agent.ask(
            str(job.get("message") or ""),
            session_id=job.get("sessionId"),
            channel="background",
            principal=principal,
        )

    store.start(row["jobId"], _run)
    return {"ok": True, "job": store.get(row["jobId"])}


@router.get("/v1/agent/ask/jobs/{job_id}")
def ask_job_get(
    job_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.ask_jobs import AskJobStore

    _, ws, principal = _require(request, org, db, "workspace.read")
    row = AskJobStore(ws).get(job_id)
    if not row or not _chats(ws, principal).owns(row):
        raise HTTPException(status_code=404, detail="ask job not found")
    return {"ok": True, "job": row}


@router.post("/v1/agent/ask/jobs/{job_id}/cancel")
def ask_job_cancel(
    job_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.ask_jobs import AskJobStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    found = AskJobStore(ws).get(job_id)
    row = AskJobStore(ws).cancel(job_id) if found and _chats(ws, principal).owns(found) else None
    if not row:
        raise HTTPException(status_code=404, detail="ask job not found")
    return {"ok": True, "job": row}


@router.patch("/v1/agent/sessions/{session_id}/messages/{index}")
def session_edit_message(
    session_id: str,
    index: int,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_session import AgentSessionStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    _own_chat(ws, principal, session_id)
    try:
        row = AgentSessionStore(ws).edit_message(session_id, index, str(body.get("content") or ""))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not row:
        raise HTTPException(status_code=404, detail="session not found")
    return {"ok": True, "session": row}


@router.post("/v1/agent/sessions/{session_id}/branch")
def session_branch(
    session_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_session import AgentSessionStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    # A shared chat may be copied. The copy is the reader's own.
    _own_chat(ws, principal, session_id, write=False)
    through = body.get("throughIndex")
    try:
        row = AgentSessionStore(ws).branch(
            session_id,
            through_index=int(through) if through is not None else None,
            owner=principal,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not row:
        raise HTTPException(status_code=404, detail="session not found")
    return {"ok": True, "session": row}


@router.post("/v1/agent/sessions/{session_id}/regenerate")
def session_regenerate(
    session_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_session import AgentSessionStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    store = AgentSessionStore(ws)
    row = _own_chat(ws, principal, session_id)
    messages = list(row.get("messages") or [])
    index = body.get("index")
    if index is None:
        index = len(messages) - 1
    try:
        index = int(index)
    except Exception as e:
        raise HTTPException(status_code=400, detail="index required") from e
    if index < 0 or index >= len(messages):
        raise HTTPException(status_code=400, detail="message index out of range")
    # Keep the user turn, drop later assistant turns so Ask can answer again.
    user_index = index
    while user_index >= 0 and str(messages[user_index].get("role") or "") != "user":
        user_index -= 1
    if user_index < 0:
        raise HTTPException(status_code=400, detail="no user message to regenerate")
    if user_index == 0:
        row["messages"] = []
        store._write(row)
        updated = row
    else:
        updated = store.truncate_after(session_id, user_index - 1)
    prompt = str(messages[user_index].get("content") or "")
    return {"ok": True, "session": updated, "message": prompt, "sessionId": session_id}


@router.get("/v1/agent/members")
def members_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.org_members import ROLE_PERMISSIONS, MemberStore

    resolved, ws = _ws(request, org, db)
    principal = _principal(request, resolved)
    store = MemberStore(ws)
    actor = store.get(principal)
    if actor is None:
        raise HTTPException(status_code=403, detail="not authorized")
    return {
        "ok": True,
        "principal": principal,
        "actor": actor,
        "members": store.list_members(),
        "permissions": sorted(ROLE_PERMISSIONS.get(str(actor.get("role") or ""), set())),
    }


@router.post("/v1/agent/members/invites")
def member_invite(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.member_bindings import MemberBindingStore
    from uap.org_members import MemberStore

    from .tenants import cloud_data_root

    resolved, ws, principal = _require(request, org, db, "member.manage")
    try:
        invite = MemberStore(ws).create_invite(role=str(body.get("role") or "member"), created_by=principal)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    MemberBindingStore(cloud_data_root()).remember_invite(invite["token"], resolved.id)
    _audit(ws, "member.invited", {"role": invite["role"], "principal": principal})
    return {"ok": True, "invite": {"token": invite["token"], "role": invite["role"], "expiresAt": invite.get("expiresAt")}}


@router.post("/v1/agent/members/join")
def member_join(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.member_bindings import MemberBindingStore
    from uap.org_members import MemberStore

    from .tenants import cloud_data_root, tenant_workspace

    token = str(body.get("token") or "").strip()
    if not token:
        raise HTTPException(status_code=400, detail="token is required")
    home = _resolved(request, org, db)
    principal = _principal(request, home)
    home_id = int(getattr(request.state, "narna_home_org_id", home.id))
    bindings = MemberBindingStore(cloud_data_root())
    org_id = bindings.org_for_invite(token)
    if not org_id:
        raise HTTPException(status_code=404, detail="invite not found")
    target = db.query(Organization).filter(Organization.id == org_id).first()
    if target is None:
        raise HTTPException(status_code=404, detail="organization not found")
    if int(target.id) == home_id:
        raise HTTPException(status_code=400, detail="already a member of this organization")
    ws = tenant_workspace(target.id)
    try:
        member = MemberStore(ws).accept_invite(token, principal=principal, name=str(body.get("name") or principal))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    bindings.bind(principal, target.id, home_org_id=home_id)
    bindings.forget_invite(token)
    _audit(ws, "member.joined", {"principal": principal, "role": member.get("role")})
    return {"ok": True, "member": member, "orgId": target.id}


@router.patch("/v1/agent/members/{principal}")
def member_update(
    principal: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.org_members import MemberStore

    _, ws, actor = _require(request, org, db, "member.manage")
    try:
        row = MemberStore(ws).set_role(principal, str(body.get("role") or ""))
    except KeyError as e:
        raise HTTPException(status_code=404, detail="member not found") from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _audit(ws, "member.role", {"principal": principal, "role": row.get("role"), "actor": actor})
    return {"ok": True, "member": row}


@router.post("/v1/agent/approvals/{approval_id}/modify")
def approval_modify(
    approval_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.approval_store import ApprovalStore

    _, ws, _principal_id = _require(request, org, db, "approval.decide")
    try:
        row = ApprovalStore(ws).modify(
            approval_id,
            args=body.get("args") if isinstance(body.get("args"), dict) else None,
            reason=str(body["reason"]) if "reason" in body else None,
        )
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if not row:
        raise HTTPException(status_code=404, detail="approval not found")
    return {"ok": True, "approval": row}


@router.patch("/v1/agent/workflows/{workflow_id}")
def workflow_update(
    workflow_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_workflows import WorkflowStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    try:
        store = WorkflowStore(ws)
        if "paused" in body and "nodes" not in body and "name" not in body:
            row = store.set_paused(workflow_id, bool(body.get("paused")))
        else:
            row = store.update_graph(
                workflow_id,
                name=str(body["name"]) if "name" in body else None,
                nodes=body.get("nodes") if isinstance(body.get("nodes"), list) else None,
                edges=body.get("edges") if isinstance(body.get("edges"), list) else None,
                sources=str(body["sources"]) if "sources" in body else None,
                boundaries=str(body["boundaries"]) if "boundaries" in body else None,
                company_id=str(body["companyId"]) if "companyId" in body else None,
                session_id=str(body["sessionId"]) if "sessionId" in body else None,
            )
            if row and "paused" in body:
                row = store.set_paused(workflow_id, bool(body.get("paused")))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not row:
        raise HTTPException(status_code=404, detail="workflow not found")
    _audit(ws, "workflow.updated", {"workflowId": workflow_id, "principal": principal})
    return {"ok": True, "workflow": row}


@router.delete("/v1/agent/workflows/{workflow_id}")
def workflow_delete(
    workflow_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_workflows import WorkflowStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    try:
        deleted = WorkflowStore(ws).delete(workflow_id)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if not deleted:
        raise HTTPException(status_code=404, detail="workflow not found")
    _audit(ws, "workflow.deleted", {"workflowId": workflow_id, "principal": principal})
    return {"ok": True, "deleted": True}


@router.post("/v1/agent/workflows/{workflow_id}/arrive")
def workflow_arrive(
    workflow_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_workflows import WorkflowStore
    from uap.narna_agent import NarnaAgent

    from .main import _router_for_org

    _, ws, principal = _require(request, org, db, "workspace.write")
    resolved = _resolved(request, org, db)
    agent = NarnaAgent(
        workspace=ws,
        tenant_id=tenant_id_for_org(resolved.id),
        router=_router_for_org(resolved),
    )

    def _ask(prompt: str) -> dict[str, Any]:
        return agent.ask(prompt, channel="workflow", capture_skill=False, principal=principal)

    try:
        row = WorkflowStore(ws).arrive(workflow_id, ask_fn=_ask)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="workflow not found") from e
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    _audit(ws, "workflow.arrived", {"workflowId": workflow_id, "principal": principal})
    return {"ok": True, "workflow": row}


@router.post("/v1/agent/builder/draft")
def builder_draft(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_builder import draft_agent_spec

    _require(request, org, db, "workspace.read")
    try:
        spec = draft_agent_spec(str(body.get("description") or ""))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"ok": True, "spec": spec}


@router.post("/v1/agent/builder")
def builder_create(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_builder import create_agent_from_description

    _, ws, principal = _require(request, org, db, "workspace.write")
    spec = body.get("spec") if isinstance(body.get("spec"), dict) else None
    try:
        created = create_agent_from_description(ws, str(body.get("description") or ""), spec)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _audit(ws, "agent.created", {"skillId": created["skill"]["skillId"], "principal": principal})
    return {"ok": True, **created}


@router.post("/v1/agent/builder/{skill_id}/duplicate")
def builder_duplicate(
    skill_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_builder import duplicate_agent

    _, ws, principal = _require(request, org, db, "workspace.write")
    try:
        created = duplicate_agent(ws, skill_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="agent not found") from e
    _audit(ws, "agent.duplicated", {"skillId": skill_id, "principal": principal})
    return {"ok": True, **created}


@router.get("/v1/agent/costs")
def costs(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.cost_ledger import CostLedger

    _, ws, _principal_id = _require(request, org, db, "cost.read")
    return {"ok": True, **CostLedger(ws).summary()}


@router.post("/v1/agent/knowledge/upload")
def knowledge_upload(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.knowledge_docs import KnowledgeDocStore
    from uap.knowledge_files import decode_upload

    resolved, ws, principal = _require(request, org, db, "knowledge.write")
    try:
        parsed = decode_upload(
            filename=str(body.get("filename") or "upload.txt"),
            text=str(body.get("text") or "") or None,
            content_base64=str(body.get("contentBase64") or "") or None,
        )
        row = KnowledgeDocStore(ws).ingest(
            title=str(body.get("title") or parsed["filename"]),
            text=parsed["text"],
            visibility=str(body.get("visibility") or "tenant"),
            owner=principal,
            department_id=str(body.get("departmentId") or "") or None,
            source=parsed["filename"],
            credentials=_embedding_credentials(resolved),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _audit(ws, "knowledge.uploaded", {"docId": row["docId"], "principal": principal})
    return {"ok": True, "document": {k: v for k, v in row.items() if k not in {"text", "vector", "chunks"}}, "kind": parsed["kind"]}


@router.get("/v1/agent/artifacts/{artifact_id}/export")
def artifact_export(
    artifact_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
    format: str = "md",
):
    from fastapi.responses import Response
    from uap.agent_artifacts import ArtifactStore
    from uap.artifact_export import export_artifact

    _, ws, principal = _require(request, org, db, "workspace.read")
    row = ArtifactStore(ws).get(artifact_id)
    if not row or not _chats(ws, principal).can_see_file(row):
        raise HTTPException(status_code=404, detail="artifact not found")
    try:
        payload, media, filename = export_artifact(row, format)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return Response(content=payload, media_type=media, headers={"Content-Disposition": download_header(filename)})


@router.get("/v1/agent/command-center")
def command_center(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_control import AgentControlStore
    from uap.agent_tasks import TaskStore
    from uap.agent_workflows import WorkflowStore
    from uap.approval_store import ApprovalStore
    from uap.cost_ledger import CostLedger
    from uap.workforce import WorkforceStore

    _, ws, principal = _require(request, org, db, "workspace.read")
    tasks = TaskStore(ws).list_tasks()
    approvals = _approvals_for(request, _chats(ws, principal), ApprovalStore(ws).list_approvals(status="pending"))
    workflows = WorkflowStore(ws).list_workflows()
    alerts = []
    if approvals:
        alerts.append({"kind": "approval", "text": f"{len(approvals)} việc đang chờ duyệt"})
    blocked = [task for task in tasks if task.get("status") == "blocked"]
    if blocked:
        alerts.append({"kind": "task", "text": f"{len(blocked)} việc đang bị chặn"})
    deadlines = __import__("uap.workspace_lifecycle", fromlist=["task_deadlines"]).task_deadlines(tasks)
    overdue = deadlines["overdueTasks"]
    if overdue:
        alerts.append({"kind": "deadline", "text": f"{len(overdue)} việc đã quá hạn"})
    if deadlines["upcomingDeadlines"]:
        alerts.append({"kind": "deadline", "text": f"{len(deadlines['upcomingDeadlines'])} việc sắp đến hạn"})
    failed = [row for row in workflows if row.get("status") == "error"]
    if failed:
        alerts.append({"kind": "workflow", "text": f"{len(failed)} workflow lỗi"})
    from uap.connector_sync import campaign_alerts

    alerts.extend(campaign_alerts(ws))
    layout_path = ws / ".uap" / "command-center.json"
    layout = {"widgets": ["alerts", "tasks", "approvals", "agents", "costs"]}
    if layout_path.exists():
        try:
            saved = json.loads(layout_path.read_text(encoding="utf-8"))
            if isinstance(saved, dict) and isinstance(saved.get("widgets"), list):
                layout = saved
        except Exception:
            pass
    return {
        "ok": True,
        "openTasks": [task for task in tasks if task.get("status") != "done"][:12],
        "pendingApprovals": approvals[:12],
        "agents": AgentControlStore(ws).dashboard().get("agents") or [],
        "workflows": workflows[:8],
        "workforce": WorkforceStore(ws).list_runs()[:6],
        "costs": CostLedger(ws).summary(),
        "alerts": alerts,
        "layout": layout,
        "goals": __import__("uap.workspace_ops", fromlist=["GoalStore"]).GoalStore(ws).list_goals(),
        "notifications": __import__("uap.workspace_ops", fromlist=["NotificationStore"]).NotificationStore(ws).list_notifications(),
        "insights": __import__("uap.workspace_lifecycle", fromlist=["workspace_insights"]).workspace_insights(ws),
        **__import__("uap.workspace_lifecycle", fromlist=["task_deadlines"]).task_deadlines(tasks),
    }


@router.put("/v1/agent/command-center")
def command_center_layout(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _, ws, principal = _require(request, org, db, "workspace.write")
    widgets = body.get("widgets") if isinstance(body.get("widgets"), list) else []
    cleaned = [str(item)[:40] for item in widgets if str(item).strip()][:12]
    if not cleaned:
        raise HTTPException(status_code=400, detail="widgets are required")
    path = ws / ".uap" / "command-center.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    layout = {"widgets": cleaned}
    path.write_text(json.dumps(layout, indent=2) + "\n", encoding="utf-8")
    _audit(ws, "command_center.updated", {"principal": principal})
    return {"ok": True, "layout": layout}


@router.post("/v1/agent/workforce")
def workforce_start(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.narna_agent import NarnaAgent
    from uap.workforce import WorkforceStore

    from .main import _router_for_org

    _, ws, principal = _require(request, org, db, "workspace.write")
    resolved = _resolved(request, org, db)
    store = WorkforceStore(ws)
    from uap.reliability import IdempotencyStore

    idem = (request.headers.get("idempotency-key") or "").strip()
    if idem:
        cached = IdempotencyStore(ws).get(idem)
        if cached:
            return cached
    try:
        row = store.create(str(body.get("objective") or ""))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    from .business_context import ask_files_for_org

    workforce_files = ask_files_for_org(db, resolved.id, account_name=str(resolved.name or ""), principal=principal)

    def _ask(prompt: str, skill_id: str | None = None) -> dict[str, Any]:
        worker = NarnaAgent(
            workspace=ws,
            tenant_id=tenant_id_for_org(resolved.id),
            router=_router_for_org(resolved),
        )
        return worker.ask(
            prompt,
            channel="workforce",
            capture_skill=False,
            principal=principal,
            skill_id=skill_id,
            files=workforce_files,
        )

    if body.get("background"):
        import threading

        def _run() -> None:
            try:
                store.run(row["runId"], ask_fn=_ask)
            except Exception:
                return

        threading.Thread(target=_run, name="workforce-run", daemon=True).start()
        payload = {"ok": True, "run": store.get(row["runId"]) or row}
        _audit(ws, "workforce.started", {"runId": row["runId"], "principal": principal})
        if idem:
            IdempotencyStore(ws).remember(idem, payload)
        return payload

    try:
        done = store.run(row["runId"], ask_fn=_ask)
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    _audit(ws, "workforce.started", {"runId": row["runId"], "principal": principal})
    payload = {"ok": True, "run": done}
    if idem:
        IdempotencyStore(ws).remember(idem, payload)
    return payload


@router.get("/v1/agent/workforce/{run_id}/checkpoint")
def workforce_checkpoint(
    run_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.workforce import WorkforceStore

    _, ws, _principal_id = _require(request, org, db, "workspace.read")
    row = WorkforceStore(ws).checkpoint(run_id)
    if not row:
        raise HTTPException(status_code=404, detail="workforce run not found")
    return {"ok": True, "checkpoint": row}


@router.get("/v1/agent/workforce/{run_id}")
def workforce_get(
    run_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.workforce import WorkforceStore

    _, ws, _principal_id = _require(request, org, db, "workspace.read")
    row = WorkforceStore(ws).get(run_id)
    if not row:
        raise HTTPException(status_code=404, detail="workforce run not found")
    return {"ok": True, "run": row}


@router.post("/v1/agent/workforce/{run_id}/resume")
def workforce_resume(
    run_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.narna_agent import NarnaAgent
    from uap.workforce import WorkforceStore

    from .main import _router_for_org

    _, ws, principal = _require(request, org, db, "workspace.write")
    resolved = _resolved(request, org, db)
    agent = NarnaAgent(workspace=ws, tenant_id=tenant_id_for_org(resolved.id), router=_router_for_org(resolved))

    from .business_context import ask_files_for_org

    workforce_files = ask_files_for_org(db, resolved.id, account_name=str(resolved.name or ""), principal=principal)

    def _ask(prompt: str, skill_id: str | None = None) -> dict[str, Any]:
        return agent.ask(
            prompt,
            channel="workforce",
            capture_skill=False,
            principal=principal,
            skill_id=skill_id,
            files=workforce_files,
        )

    try:
        row = WorkforceStore(ws).resume(run_id, ask_fn=_ask)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="workforce run not found") from e
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    return {"ok": True, "run": row}


@router.post("/v1/agent/tasks/{task_id}/comments")
def task_comment(
    task_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_tasks import TaskStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    try:
        row = TaskStore(ws).comment(task_id, author=principal, text=str(body.get("text") or ""))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not row:
        raise HTTPException(status_code=404, detail="task not found")
    _audit(ws, "task.commented", {"taskId": task_id, "principal": principal})
    return {"ok": True, "task": row}


@router.post("/v1/agent/workflows/draft")
def workflow_draft(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_workflows import draft_workflow

    _require(request, org, db, "workspace.read")
    try:
        draft = draft_workflow(str(body.get("description") or ""))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"ok": True, "draft": draft}


@router.post("/v1/agent/knowledge/url")
def knowledge_url(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_departments import DepartmentStore
    from uap.knowledge_docs import KnowledgeDocStore
    from uap.knowledge_urls import fetch_url_text

    resolved, ws, principal = _require(request, org, db, "knowledge.write")
    try:
        fetched = fetch_url_text(str(body.get("url") or ""))
        row = KnowledgeDocStore(ws).ingest(
            title=str(body.get("title") or fetched["title"]),
            text=fetched["text"],
            visibility=str(body.get("visibility") or "tenant"),
            owner=principal,
            department_id=str(body.get("departmentId") or "") or None,
            source=fetched["url"],
            credentials=_embedding_credentials(resolved),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    _audit(ws, "knowledge.url", {"docId": row["docId"], "principal": principal})
    return {"ok": True, "document": {k: v for k, v in row.items() if k not in {"text", "vector", "chunks"}}}


@router.get("/v1/agent/memory")
def memory_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
    category: str | None = None,
    q: str | None = None,
) -> dict[str, Any]:
    from uap.scoped_memory import ScopedMemoryStore

    _, ws, principal = _require(request, org, db, "workspace.read")
    rows = [_public_memory(row) for row in ScopedMemoryStore(ws).visible(principal=principal, category=category, query=q)]
    return {"ok": True, "memories": rows, "count": len(rows)}


@router.post("/v1/agent/memory")
def memory_write(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.scoped_memory import ScopedMemoryStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    try:
        row = ScopedMemoryStore(ws).remember(
            category=str(body.get("category") or ""),
            text=str(body.get("text") or ""),
            principal=principal,
            visibility=str(body.get("visibility") or "private"),
            project_id=str(body.get("projectId") or "") or None,
            agent_id=str(body.get("agentId") or "") or None,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _audit(ws, "memory.saved", {"memoryId": row["memoryId"], "principal": principal, "category": row["category"]})
    return {"ok": True, "memory": _public_memory(row)}


def _public_memory(row: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in row.items() if key != "ciphertext"}


@router.patch("/v1/agent/memory/{memory_id}")
def memory_update(
    memory_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.scoped_memory import ScopedMemoryStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    try:
        row = ScopedMemoryStore(ws).update(memory_id, principal=principal, text=str(body.get("text") or ""))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except KeyError as e:
        raise HTTPException(status_code=404, detail="memory not found") from e
    _audit(ws, "memory.updated", {"memoryId": memory_id, "principal": principal})
    return {"ok": True, "memory": _public_memory(row)}


@router.delete("/v1/agent/memory/{memory_id}")
def memory_forget(
    memory_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.scoped_memory import ScopedMemoryStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    try:
        ScopedMemoryStore(ws).forget(memory_id, principal=principal)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="memory not found") from e
    _audit(ws, "memory.forgotten", {"memoryId": memory_id, "principal": principal})
    return {"ok": True, "memoryId": memory_id}


@router.post("/v1/agent/ask/turns/{turn_id}/cancel")
def ask_turn_cancel(
    turn_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.ask_cancel import TurnCancelStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    try:
        row = TurnCancelStore(ws).request(turn_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _audit(ws, "ask.cancelled", {"turnId": turn_id, "principal": principal})
    return {"ok": True, "turn": row}


@router.post("/v1/agent/workforce/{run_id}/cancel")
def workforce_cancel(
    run_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.workforce import WorkforceStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    row = WorkforceStore(ws).cancel(run_id)
    if not row:
        raise HTTPException(status_code=404, detail="workforce run not found")
    _audit(ws, "workforce.cancelled", {"runId": run_id, "principal": principal})
    return {"ok": True, "run": row}


@router.post("/v1/agent/tasks/{task_id}/attachments")
def task_attach(
    task_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_tasks import TaskStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    row = TaskStore(ws).attach(task_id, doc_id=str(body.get("docId") or ""))
    if not row:
        raise HTTPException(status_code=404, detail="task not found")
    _audit(ws, "task.attached", {"taskId": task_id, "principal": principal})
    return {"ok": True, "task": row}


@router.get("/v1/agent/goals")
def goals_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.workspace_ops import GoalStore

    resolved, ws, _principal = _require(request, org, db, "workspace.read")
    sales: dict[str, Any] = {}
    try:
        from .business_context import company_sales

        sales = company_sales(db, resolved.id)
    except Exception:
        sales = {}
    linked: dict[str, str] = {}
    try:
        from uap.company_store import CompanyStore

        for company in CompanyStore(ws).list_companies():
            company_id = str(company.get("companyId") or "")
            for kpi in company.get("kpis") or []:
                goal_id = str((kpi or {}).get("goalId") or "")
                if goal_id and company_id:
                    linked[goal_id] = company_id
    except Exception:
        linked = {}
    rows = []
    for row in GoalStore(ws).list_goals():
        item = dict(row)
        goal_id = str(item.get("goalId") or "")
        if not item.get("companyId") and goal_id in linked:
            item["companyId"] = linked[goal_id]
        kpi = f"{item.get('kpi') or ''} {item.get('title') or ''}".lower()
        if sales.get("available") and any(word in kpi for word in ("order", "sale", "revenue", "đơn", "don hang", "doanh")):
            currency = str(sales.get("currency") or "").strip()
            item["progress"] = (
                f"Last 30 days: {int(sales.get('orders') or 0)} orders, "
                f"revenue {sales.get('revenue')}" + (f" {currency}" if currency else "")
            )
            item["updatedFrom"] = "shop sales"
        rows.append(item)
    return {"ok": True, "goals": rows, "count": len(rows)}


@router.post("/v1/agent/goals")
def goals_create(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.workspace_ops import GoalStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    try:
        row = GoalStore(ws).add(
            title=str(body.get("title") or ""),
            target=str(body.get("target") or ""),
            kpi=str(body.get("kpi") or ""),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _audit(ws, "goal.created", {"goalId": row["goalId"], "principal": principal})
    return {"ok": True, "goal": row}


@router.patch("/v1/agent/goals/{goal_id}")
def goals_update(
    goal_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.workspace_ops import GoalStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    try:
        row = GoalStore(ws).update(
            goal_id,
            status=None if body.get("status") is None else str(body.get("status")),
            progress=None if body.get("progress") is None else str(body.get("progress")),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except KeyError as e:
        raise HTTPException(status_code=404, detail="goal not found") from e
    _audit(ws, "goal.updated", {"goalId": goal_id, "principal": principal})
    return {"ok": True, "goal": row}


@router.get("/v1/agent/browser")
def browser_watch(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.browser_session import watch_browser

    _, ws, _principal = _require(request, org, db, "workspace.read")
    return watch_browser(ws)


@router.post("/v1/agent/browser/takeover")
def browser_takeover(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.browser_session import peek_browser_session, set_takeover, watch_browser

    _, ws, _principal = _require(request, org, db, "workspace.write")
    active = bool(body.get("active"))
    if active and peek_browser_session(ws) is None:
        from uap.browser_session import get_browser_session, owner_control

        try:
            with owner_control():
                get_browser_session(ws).navigate("https://example.com")
        except Exception as exc:
            raise HTTPException(status_code=409, detail=str(exc)[:300]) from exc
    set_takeover(ws, active)
    return watch_browser(ws)


@router.post("/v1/agent/browser/act")
def browser_act(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.browser_session import owner_control, peek_browser_session, takeover_active, watch_browser

    _, ws, _principal = _require(request, org, db, "workspace.write")
    action = str(body.get("action") or "").strip().lower()
    if action != "navigate" and not takeover_active(ws):
        raise HTTPException(status_code=409, detail="Take over the browser before clicking or typing.")
    session = peek_browser_session(ws)
    if session is None and action == "navigate":
        from uap.browser_session import get_browser_session

        session = get_browser_session(ws)
    if session is None:
        raise HTTPException(status_code=409, detail="The agent has not opened a browser in this workspace.")
    try:
        with owner_control():
            if action == "click":
                session.click_at(int(body.get("x") or 0), int(body.get("y") or 0))
            elif action == "type":
                session.type_keys(str(body.get("text") or ""))
            elif action == "navigate":
                url = str(body.get("url") or "").strip()
                if not url.startswith(("http://", "https://")):
                    raise HTTPException(status_code=400, detail="url must start with http(s)://")
                session.navigate(url)
            else:
                raise HTTPException(status_code=400, detail="action must be click, type, or navigate")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=409, detail=str(exc)[:300]) from exc
    return watch_browser(ws)


@router.post("/v1/agent/shop-review")
def shop_review_run(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.shop_review import build_shop_review, save_shop_review
    from uap.workspace_ops import GoalStore

    from .business_context import company_sales

    resolved, ws, _principal = _require(request, org, db, "workspace.write")
    sales = company_sales(db, resolved.id)
    report = build_shop_review(sales)
    artifact = save_shop_review(ws, report)
    GoalStore(ws).note_progress(str(report.get("text") or ""), source="shop review")
    return {"ok": True, "report": report, "artifact": artifact}


@router.get("/v1/agent/machine")
def machine_status(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.browser_session import browser_ready
    from uap.tenant_sandbox import sandbox_status

    resolved, ws, _principal = _require(request, org, db, "workspace.read")
    sandbox = sandbox_status()
    return {
        "ok": True,
        "workspaceId": f"org_{resolved.id}",
        "filesPersist": True,
        "note": "Workspace files stay on this server after a job ends. Company runs use a short-lived container on the shared host.",
        "sandbox": sandbox,
        "browser": browser_ready(),
        "workspacePathReady": ws.is_dir(),
    }


@router.get("/v1/agent/owner-channels")
def owner_channels(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from .owner_notify import channel_status

    resolved, _ws, _principal = _require(request, org, db, "workspace.read")
    from uap.owner_bind import OwnerBindStore
    from .tenants import cloud_data_root

    status = channel_status(db, resolved.id)
    status.update(OwnerBindStore(cloud_data_root()).status(resolved.id))
    return {"ok": True, **status}


@router.post("/v1/agent/owner-channels/bind")
def owner_channel_bind(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.owner_bind import OwnerBindStore
    from .owner_notify import channel_status
    from .tenants import cloud_data_root

    resolved, _ws, _principal = _require(request, org, db, "workspace.write")
    channel = str(body.get("channel") or "").strip().lower()
    status = channel_status(db, resolved.id)
    if channel == "telegram" and not status.get("telegramConfigured"):
        raise HTTPException(status_code=409, detail="Telegram bot is not configured")
    if channel == "whatsapp" and not status.get("whatsappConfigured"):
        raise HTTPException(status_code=409, detail="WhatsApp is not configured")
    if channel == "zalo":
        raise HTTPException(
            status_code=409,
            detail="Zalo owner chat stays in Sales. Connect the Official Account there, then save the Zalo user id for notices.",
        )
    try:
        issued = OwnerBindStore(cloud_data_root()).issue(org_id=resolved.id, channel=channel)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    instruction = (
        f"Send {issued['code']} to the NARNA Telegram bot."
        if channel == "telegram"
        else f"Send {issued['code']} to the NARNA WhatsApp number."
    )
    return {"ok": True, **issued, "instruction": instruction}


@router.post("/v1/agent/image")
def image_create(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_tools import AgentToolbelt

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    cfg = _org_llm(resolved)
    belt = AgentToolbelt(
        workspace=ws,
        llm_api_key=str(cfg.get("apiKey") or "") or None,
        llm_provider=str(cfg.get("provider") or "") or None,
        llm_base_url=str(cfg.get("baseUrl") or cfg.get("base_url") or "") or None,
    )
    result = belt.call("image_gen", {"prompt": str(body.get("prompt") or "")})
    _audit(ws, "image.requested", {"principal": principal, "ok": bool(result.get("ok"))})
    if not result.get("ok"):
        raise HTTPException(status_code=409, detail=str(result.get("error") or "image generation failed"))
    return {"ok": True, "text": result.get("text") or "", "images": result.get("images") or [], "provider": result.get("provider") or ""}


@router.get("/v1/agent/notifications")
def notifications_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.workspace_ops import NotificationStore

    _, ws, _principal = _require(request, org, db, "workspace.read")
    rows = NotificationStore(ws).list_notifications()
    return {"ok": True, "notifications": rows, "count": len(rows)}


@router.post("/v1/agent/model-recommend")
def model_recommend(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.workspace_ops import recommend_model

    _require(request, org, db, "workspace.read")
    return {"ok": True, **recommend_model(str(body.get("message") or ""))}


@router.post("/v1/agent/backup")
def workspace_backup(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.workspace_ops import backup_workspace

    _, ws, principal = _require(request, org, db, "member.manage")
    path = backup_workspace(ws)
    _audit(ws, "workspace.backup", {"principal": principal, "file": path.name})
    return {"ok": True, "file": path.name}


@router.post("/v1/agent/retention")
def workspace_retention(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.workspace_ops import apply_retention

    _, ws, principal = _require(request, org, db, "member.manage")
    policy = apply_retention(ws, days=int(body.get("days") or 30))
    _audit(ws, "workspace.retention", {"principal": principal, "days": policy["days"]})
    return {"ok": True, "retention": policy}


@router.get("/v1/agent/integrations/{connector_id}/connect")
def integration_connect(
    connector_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    import os

    _, ws, principal = _require(request, org, db, "workspace.read")
    from uap.oauth_connectors import begin_oauth

    try:
        return begin_oauth(ws, connector_id, principal=principal)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="connector not found") from exc


@router.get("/v1/agent/integrations/oauth/callback")
def integration_oauth_callback(code: str = "", state: str = "", error: str = "") -> Any:
    from fastapi.responses import HTMLResponse
    from uap.oauth_connectors import finish_oauth

    if error or not code or not state:
        return HTMLResponse("<p>Kết nối chưa hoàn tất.</p>", status_code=400)
    try:
        result = finish_oauth(code=code, state=state)
    except Exception as exc:
        return HTMLResponse(f"<p>Không lưu được kết nối: {exc}</p>", status_code=400)
    return HTMLResponse(f"<p>Đã lưu kết nối {result['connectorId']}.</p>")


@router.post("/v1/agent/integrations/{connector_id}/disconnect")
def integration_disconnect(
    connector_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.oauth_connectors import OAuthTokenStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    removed = OAuthTokenStore(ws).revoke(connector_id)
    _audit(ws, "integration.disconnected", {"connectorId": connector_id, "principal": principal})
    return {"ok": True, "removed": removed, "connectorId": connector_id}


@router.get("/v1/agent/integrations/{connector_id}/health")
def integration_health(
    connector_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.oauth_connectors import OAuthTokenStore

    from uap.connector_sync import ConnectorSyncStore, _ENDPOINTS

    _, ws, _principal = _require(request, org, db, "workspace.read")
    health = OAuthTokenStore(ws).health(connector_id)
    snapshot = ConnectorSyncStore(ws).get(connector_id) or {}
    health["syncSupported"] = connector_id in _ENDPOINTS
    health["lastSyncStatus"] = snapshot.get("status")
    health["lastSyncedAt"] = snapshot.get("syncedAt")
    return {"ok": True, **health}


@router.get("/v1/agent/builder/{skill_id}")
def builder_get(
    skill_id: str,
    request: Request,
    companyId: str | None = None,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_builder import AgentSpecStore
    from uap.agent_skills import SkillStore
    from uap.employees import resolve_employee, resolve_skill_id

    _, ws, _principal = _require(request, org, db, "workspace.read")
    resolved_id = resolve_skill_id(ws, skill_id, company_id=companyId)
    skill = SkillStore(ws).get(resolved_id)
    if not skill:
        raise HTTPException(status_code=404, detail="agent not found")
    employee = resolve_employee(ws, skill_id, company_id=companyId)
    payload = {"ok": True, "skill": skill, "spec": AgentSpecStore(ws).get(resolved_id) or AgentSpecStore(ws).get(skill_id)}
    if employee:
        payload["employeeId"] = employee.get("employeeId")
    return payload


@router.patch("/v1/agent/builder/{skill_id}")
def builder_update(
    skill_id: str,
    body: dict[str, Any],
    request: Request,
    companyId: str | None = None,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_builder import update_agent_spec
    from uap.employees import resolve_employee, resolve_skill_id

    _, ws, principal = _require(request, org, db, "workspace.write")
    resolved_id = resolve_skill_id(ws, skill_id, company_id=companyId)
    spec = body.get("spec") if isinstance(body.get("spec"), dict) else body
    try:
        updated = update_agent_spec(ws, resolved_id, spec)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="agent not found") from exc
    employee = resolve_employee(ws, skill_id, company_id=companyId)
    if employee:
        from uap.employees import EmployeeStore

        fields = {}
        if "name" in spec:
            fields["name"] = spec.get("name")
        if "instructions" in spec:
            fields["instructions"] = spec.get("instructions")
        if "role" in spec:
            fields["role"] = spec.get("role")
        if fields:
            EmployeeStore(ws).update_profile(str(employee["employeeId"]), **fields)
    _audit(ws, "agent.updated", {"skillId": resolved_id, "principal": principal})
    return {"ok": True, **updated}


@router.patch("/v1/agent/artifacts/{artifact_id}")
def artifact_update(
    artifact_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_artifacts import ArtifactStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    found = ArtifactStore(ws).get(artifact_id)
    if not found or not _chats(ws, principal).can_see_file(found):
        raise HTTPException(status_code=404, detail="artifact not found")
    try:
        row = ArtifactStore(ws).update(
            artifact_id,
            title=str(body["title"]) if "title" in body else None,
            text=str(body["text"]) if "text" in body else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not row:
        raise HTTPException(status_code=404, detail="artifact not found")
    _audit(ws, "artifact.updated", {"artifactId": artifact_id, "principal": principal})
    return {"ok": True, "artifact": row}


@router.post("/v1/agent/knowledge/conversation")
def knowledge_from_conversation(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_session import AgentSessionStore
    from uap.knowledge_docs import KnowledgeDocStore

    resolved, ws, principal = _require(request, org, db, "knowledge.write")
    session_id = str(body.get("sessionId") or "")
    session = _own_chat(ws, principal, session_id, write=False)
    lines = []
    for message in session.get("messages") or []:
        lines.append(f"{message.get('role')}: {message.get('content')}")
    text = "\n".join(lines).strip()
    if not text:
        raise HTTPException(status_code=400, detail="conversation is empty")
    row = KnowledgeDocStore(ws).ingest(
        title=str(body.get("title") or session.get("title") or "Hội thoại"),
        text=text,
        visibility=str(body.get("visibility") or "private"),
        owner=principal,
        source=f"conversation:{session_id}",
        credentials=_embedding_credentials(resolved),
    )
    _audit(ws, "knowledge.conversation", {"docId": row["docId"], "sessionId": session_id, "principal": principal})
    return {"ok": True, "document": {k: v for k, v in row.items() if k not in {"text", "vector", "chunks", "providerVector"}}}


@router.post("/v1/agent/workflows/events")
def workflow_event(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_workflows import WorkflowStore
    from uap.narna_agent import NarnaAgent

    from .main import _router_for_org

    _, ws, principal = _require(request, org, db, "workspace.write")
    resolved = _resolved(request, org, db)

    def _ask(prompt: str) -> dict[str, Any]:
        worker = NarnaAgent(workspace=ws, tenant_id=tenant_id_for_org(resolved.id), router=_router_for_org(resolved))
        return worker.ask(prompt, channel="workflow", capture_skill=False, principal=principal)

    try:
        ran = WorkflowStore(ws).fire_event(str(body.get("name") or ""), ask_fn=_ask)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _audit(ws, "workflow.event", {"name": body.get("name"), "count": len(ran), "principal": principal})
    return {"ok": True, "runs": ran, "count": len(ran)}


@router.get("/v1/agent/model-policy")
def model_policy_get(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.workspace_lifecycle import ModelPolicyStore

    _, ws, _principal = _require(request, org, db, "workspace.read")
    return {"ok": True, "policy": ModelPolicyStore(ws).get()}


@router.put("/v1/agent/model-policy")
def model_policy_put(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.workspace_lifecycle import ModelPolicyStore

    _, ws, principal = _require(request, org, db, "member.manage")
    try:
        policy = ModelPolicyStore(ws).save(
            default_mode=str(body.get("defaultMode") or "cheap"),
            allowed_providers=body.get("allowedProviders") if isinstance(body.get("allowedProviders"), list) else [],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _audit(ws, "model_policy.updated", {"principal": principal})
    return {"ok": True, "policy": policy}


@router.post("/v1/agent/workspace/delete")
def workspace_delete(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.workspace_lifecycle import delete_workspace_data

    _, ws, principal = _require(request, org, db, "member.manage")
    try:
        result = delete_workspace_data(ws, confirm=str(body.get("confirm") or ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _audit(ws, "workspace.deleted", {"principal": principal, "removedFiles": result["removedFiles"]})
    return result


@router.get("/v1/agent/workspace/export")
def workspace_export(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
):
    from fastapi.responses import Response
    from uap.workspace_lifecycle import export_workspace_data

    _, ws, principal = _require(request, org, db, "member.manage")
    payload = export_workspace_data(ws)
    _audit(ws, "workspace.exported", {"principal": principal, "bytes": len(payload)})
    return Response(
        content=payload,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="narna-workspace.zip"'},
    )


@router.get("/v1/agent/webhooks")
def webhooks_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.inbound_webhooks import InboundWebhookStore

    resolved, ws, _principal_id = _require(request, org, db, "workspace.read")
    tenant = tenant_id_for_org(resolved.id)
    rows = []
    for row in InboundWebhookStore(ws).list_webhooks():
        item = dict(row)
        item["path"] = f"/v1/agent/hooks/{tenant}/{row['webhookId']}"
        rows.append(item)
    return {"ok": True, "webhooks": rows, "count": len(rows)}


@router.post("/v1/agent/webhooks")
def webhooks_create(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.inbound_webhooks import InboundWebhookStore

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    try:
        row = InboundWebhookStore(ws).create(name=str(body.get("name") or ""), event=str(body.get("event") or ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    tenant = tenant_id_for_org(resolved.id)
    _audit(ws, "webhook.created", {"webhookId": row["webhookId"], "event": row["event"], "principal": principal})
    return {"ok": True, "webhook": {**row, "path": f"/v1/agent/hooks/{tenant}/{row['webhookId']}"}}


@router.post("/v1/agent/hooks/{tenant_id}/{webhook_id}")
def webhook_inbound(
    tenant_id: str,
    webhook_id: str,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_workflows import WorkflowStore
    from uap.audit_chain import AuditChain
    from uap.inbound_webhooks import InboundWebhookStore
    from uap.narna_agent import NarnaAgent

    from .main import _router_for_org
    from .models import Organization as OrgModel

    if not tenant_id.startswith("org_"):
        raise HTTPException(status_code=404, detail="webhook not found")
    try:
        org_id = int(tenant_id[4:])
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="webhook not found") from exc
    org = db.get(OrgModel, org_id)
    if org is None:
        raise HTTPException(status_code=404, detail="webhook not found")
    ws = tenant_workspace(org_id)
    secret = (request.headers.get("x-narna-hook-secret") or "").strip()
    try:
        hook = InboundWebhookStore(ws).accept(webhook_id, secret)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    def _ask(prompt: str) -> dict[str, Any]:
        worker = NarnaAgent(workspace=ws, tenant_id=tenant_id, router=_router_for_org(org))
        return worker.ask(prompt, channel="workflow", capture_skill=False, principal="webhook")

    ran = WorkflowStore(ws).fire_event(str(hook.get("event") or ""), ask_fn=_ask)
    AuditChain(ws).append(
        kind="webhook.fired",
        payload={"webhookId": webhook_id, "event": hook.get("event"), "count": len(ran)},
    )
    return {"ok": True, "event": hook.get("event"), "count": len(ran)}


@router.get("/v1/agent/organization")
def organization_get(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.org_profile import OrgProfileStore

    _, ws, _principal = _require(request, org, db, "workspace.read")
    return {"ok": True, "organization": OrgProfileStore(ws).get()}


@router.put("/v1/agent/organization")
def organization_put(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.org_profile import OrgProfileStore

    _, ws, principal = _require(request, org, db, "member.manage")
    previous = str(OrgProfileStore(ws).get().get("timezone") or "UTC")
    try:
        profile = OrgProfileStore(ws).save(
            name=str(body.get("name") or ""),
            industry=str(body.get("industry") or ""),
            about=str(body.get("about") or ""),
            timezone_name=str(body.get("timezone") or "UTC"),
            budget_usd=body.get("budgetUsd"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if str(profile.get("timezone") or "UTC") != previous:
        from uap.agent_workflows import WorkflowStore

        WorkflowStore(ws).retarget_timezone(previous, str(profile.get("timezone") or "UTC"))
    _audit(ws, "organization.updated", {"principal": principal})
    return {"ok": True, "organization": profile}


@router.post("/v1/agent/tasks/report")
def tasks_report(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_tasks import task_report

    _, ws, principal = _require(request, org, db, "workspace.write")
    report = task_report(ws)
    _audit(ws, "task.report", {"principal": principal, "artifactId": report["artifact"]["artifactId"]})
    return {"ok": True, **report}


@router.get("/v1/agent/builder/{skill_id}/export")
def builder_export(
    skill_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_builder import export_agent_spec

    _, ws, _principal = _require(request, org, db, "workspace.read")
    try:
        exported = export_agent_spec(ws, skill_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="agent not found") from exc
    return {"ok": True, **exported}


@router.post("/v1/agent/integrations/{connector_id}/sync")
def integration_sync(
    connector_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.connector_sync import sync_connector

    _, ws, principal = _require(request, org, db, "workspace.write")
    try:
        row = sync_connector(ws, connector_id)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _audit(ws, "integration.synced", {"connectorId": connector_id, "principal": principal, "status": row.get("status")})
    return {"ok": True, "sync": row}


@router.post("/v1/agent/evaluations/apply")
def evaluations_apply(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_builder import AgentSpecStore, update_agent_spec
    from uap.agent_skills import SkillStore
    from uap.decision_trace import DecisionTraceStore

    resolved, ws, principal = _require(request, org, db, "agent.control")
    traces = DecisionTraceStore(ws, tenant_id=tenant_id_for_org(resolved.id)).list_traces(limit=100)
    scores = [int(item.get("dqs") or 0) for item in traces if item.get("dqs") is not None]
    average = round(sum(scores) / len(scores), 1) if scores else None
    note = (
        f"Đánh giá gần nhất: {len(traces)} quyết định, DQS trung bình {average}."
        if average is not None
        else "Chưa có điểm đánh giá để cải thiện cấu hình."
    )
    updated = []
    for skill in SkillStore(ws).list_skills():
        skill_id = str(skill.get("skillId") or "")
        spec = AgentSpecStore(ws).get(skill_id)
        if not spec:
            continue
        scope = list(spec.get("permissionScope") or [])
        row = update_agent_spec(ws, skill_id, {"improvementNotes": note, "permissionScope": scope})
        updated.append(row["spec"]["skillId"])
    _audit(ws, "evaluation.applied", {"principal": principal, "agents": updated})
    return {"ok": True, "note": note, "updated": updated, "permissionScopeUnchanged": True}


@router.get("/v1/agent/organizations")
def organizations_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.member_bindings import MemberBindingStore
    from uap.org_members import MemberStore
    from uap.org_profile import OrgProfileStore

    from .tenants import cloud_data_root

    resolved, _ws_path = _ws(request, org, db)
    principal = _principal(request, resolved)
    home_id = int(getattr(request.state, "narna_home_org_id", resolved.id))
    bindings = MemberBindingStore(cloud_data_root())
    active = bindings.org_for(principal) or home_id
    rows = []
    seen: set[int] = set()
    for org_id in [home_id, *bindings.memberships_for(principal)]:
        if org_id in seen:
            continue
        seen.add(org_id)
        row = db.query(Organization).filter(Organization.id == org_id).first()
        if row is None:
            continue
        if org_id != home_id:
            member = MemberStore(tenant_workspace(row.id)).get(principal)
            if member is None or member.get("status") != "active":
                continue
        profile = OrgProfileStore(tenant_workspace(row.id)).get()
        rows.append(
            {
                "orgId": row.id,
                "name": profile.get("name") or ("Tổ chức của tôi" if row.id == home_id else f"Tổ chức {row.id}"),
                "home": row.id == home_id,
                "active": row.id == active,
            }
        )
    return {"ok": True, "activeOrgId": active, "organizations": rows}


@router.post("/v1/agent/organizations/active")
def organizations_activate(
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.member_bindings import MemberBindingStore
    from uap.org_members import MemberStore

    from .tenants import cloud_data_root

    resolved = _resolved(request, org, db)
    principal = _principal(request, resolved)
    home_id = int(getattr(request.state, "narna_home_org_id", resolved.id))
    try:
        target_id = int(body.get("orgId"))
    except Exception as exc:
        raise HTTPException(status_code=400, detail="orgId is required") from exc
    target = db.query(Organization).filter(Organization.id == target_id).first()
    if target is None:
        raise HTTPException(status_code=404, detail="organization not found")
    bindings = MemberBindingStore(cloud_data_root())
    bindings.remember_home(principal, home_id)
    member = MemberStore(tenant_workspace(target.id)).get(principal)
    allowed = target.id == home_id or (member is not None and member.get("status") == "active")
    if not allowed:
        raise HTTPException(status_code=403, detail="organization is not available")
    try:
        bindings.activate(principal, target.id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="organization is not available") from exc
    return {"ok": True, "activeOrgId": target.id}


@router.get("/v1/agent/integrations/{connector_id}/settings")
def integration_settings_get(
    connector_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.connector_settings import ConnectorSettingsStore

    _, ws, _principal = _require(request, org, db, "workspace.read")
    return {"ok": True, "settings": ConnectorSettingsStore(ws).get(connector_id)}


@router.put("/v1/agent/integrations/{connector_id}/settings")
def integration_settings_put(
    connector_id: str,
    body: dict[str, Any],
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.connector_settings import ConnectorSettingsStore

    _, ws, principal = _require(request, org, db, "workspace.write")
    settings = ConnectorSettingsStore(ws).save(connector_id, body)
    _audit(ws, "integration.settings", {"connectorId": connector_id, "principal": principal})
    return {"ok": True, "settings": settings}

