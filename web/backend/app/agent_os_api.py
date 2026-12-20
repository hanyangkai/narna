"""Next-gen workspace APIs: approvals, tasks, knowledge, workflows, marketplace."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .auth import get_org_optional
from .database import get_db
from .models import Organization
from .tenants import tenant_id_for_org, tenant_workspace

router = APIRouter()


def _resolved(request: Request, org: Organization | None, db: Session) -> Organization:
    from .main import _resolve_ask_org

    return _resolve_ask_org(request=request, org=org, db=db)


def _ws(request: Request, org: Organization | None, db: Session):
    resolved = _resolved(request, org, db)
    return resolved, tenant_workspace(resolved.id)


def _principal(request: Request, resolved: Organization) -> str:
    device = (request.headers.get("x-narna-device") or "").strip()
    return device or tenant_id_for_org(resolved.id)


def _org_credential(request: Request, org: Organization | None) -> bool:
    if org is None:
        return False
    auth = (request.headers.get("authorization") or "").strip()
    return bool(auth)


def _require(
    request: Request,
    org: Organization | None,
    db: Session,
    permission: str,
):
    from uap.org_members import MemberStore

    resolved, ws = _ws(request, org, db)
    principal = _principal(request, resolved)
    store = MemberStore(ws)
    credential = _org_credential(request, org)
    try:
        store.ensure_actor(principal, org_credential=credential)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not store.can(principal, permission, org_credential=credential):
        raise HTTPException(status_code=403, detail=f"missing permission {permission}")
    return resolved, ws, principal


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

    _, ws, _principal_id = _require(request, org, db, "workspace.read")
    rows = ApprovalStore(ws).list_approvals(status=status)
    return {"ok": True, "approvals": rows, "count": len(rows)}


@router.post("/v1/agent/approvals/{approval_id}/approve")
def approval_approve(
    approval_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.approval_store import ApprovalStore
    from uap.narna_agent import NarnaAgent

    _, ws, _principal_id = _require(request, org, db, "approval.decide")
    resolved = _resolved(request, org, db)
    store = ApprovalStore(ws)
    try:
        row = store.decide(approval_id, status="approved")
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if not row:
        raise HTTPException(status_code=404, detail="approval not found")
    from .main import _router_for_org

    agent = NarnaAgent(
        workspace=ws,
        tenant_id=tenant_id_for_org(resolved.id),
        router=_router_for_org(resolved),
    )
    args = dict(row.get("args") or {})
    args["approved"] = True
    if str(row.get("tool") or "") == "workflow_approval":
        from uap.agent_workflows import WorkflowStore

        workflow_id = str((row.get("args") or {}).get("workflowId") or "")

        def _ask(prompt: str) -> dict[str, Any]:
            return agent.ask(prompt, channel="workflow", capture_skill=False, principal=_principal_id)

        result = {"resumed": WorkflowStore(ws).resume(workflow_id, ask_fn=_ask)}
    else:
        result = agent.tools.call(str(row.get("tool") or ""), args)
    executed = store.mark_executed(approval_id, result)
    session_id = row.get("sessionId")
    if session_id:
        agent.sessions.append(
            str(session_id),
            role="assistant",
            content="Đã duyệt và chạy công cụ.\n" + json.dumps(result, ensure_ascii=False)[:4000],
            meta={"approvalId": approval_id},
        )
    return {"ok": True, "approval": executed, "result": result}


@router.post("/v1/agent/approvals/{approval_id}/deny")
def approval_deny(
    approval_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.approval_store import ApprovalStore

    _, ws, _principal_id = _require(request, org, db, "approval.decide")
    try:
        row = ApprovalStore(ws).decide(approval_id, status="denied")
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if not row:
        raise HTTPException(status_code=404, detail="approval not found")
    return {"ok": True, "approval": row}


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
) -> dict[str, Any]:
    from uap.agent_departments import DepartmentStore
    from uap.knowledge_docs import KnowledgeDocStore

    resolved, ws, principal = _require(request, org, db, "workspace.read")
    departments = DepartmentStore(ws).departments_for(principal)
    store = KnowledgeDocStore(ws)
    if q:
        hits = store.search(q, principal=principal, departments=departments)
        return {"ok": True, "documents": hits, "count": len(hits)}
    rows = []
    for row in store.visible(principal=principal, departments=departments):
        rows.append({k: v for k, v in row.items() if k not in {"text", "vector", "chunks"}})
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
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _audit(ws, "knowledge.ingested", {"docId": row["docId"], "principal": principal})
    return {"ok": True, "document": {k: v for k, v in row.items() if k not in {"text", "vector", "chunks"}}}


@router.get("/v1/agent/artifacts")
def artifacts_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_artifacts import ArtifactStore

    _, ws, _principal_id = _require(request, org, db, "workspace.read")
    rows = ArtifactStore(ws).list_artifacts()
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

    _, ws, _principal_id = _require(request, org, db, "workspace.read")
    row = ArtifactStore(ws).get(artifact_id)
    if not row:
        raise HTTPException(status_code=404, detail="artifact not found")
    return {"ok": True, "artifact": row}


@router.get("/v1/agent/workflows")
def workflows_list(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_workflows import WorkflowStore

    _, ws, _principal_id = _require(request, org, db, "workspace.read")
    rows = WorkflowStore(ws).list_workflows()
    return {"ok": True, "workflows": rows, "count": len(rows)}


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
        row = WorkflowStore(ws).create(name=str(body.get("name") or ""), steps=steps, nodes=nodes)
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

    def _ask(prompt: str) -> dict[str, Any]:
        return agent.ask(
            prompt,
            channel="workflow",
            capture_skill=False,
            challenge=False,
            principal=principal,
        )

    try:
        row = WorkflowStore(ws).run(workflow_id, ask_fn=_ask)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="workflow not found") from e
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

    _, ws, _principal_id = _require(request, org, db, "workspace.read")
    return {"ok": True, **AgentControlStore(ws).dashboard()}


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
        permission_scope=body.get("permissionScope")
        if isinstance(body.get("permissionScope"), list)
        else None,
    )
    _audit(ws, "agent.control", {"skillId": skill_id, "principal": principal, "paused": row.get("paused")})
    return {"ok": True, "agent": row}


@router.get("/v1/agent/evaluations")
def evaluations(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.decision_trace import DecisionTraceStore

    resolved, ws, _principal_id = _require(request, org, db, "workspace.read")
    traces = DecisionTraceStore(ws, tenant_id=tenant_id_for_org(resolved.id)).list_traces(limit=100)
    scores = [int(t.get("dqs") or 0) for t in traces if t.get("dqs") is not None]
    guardians: dict[str, int] = {}
    for trace in traces:
        key = str(trace.get("guardian") or "unknown")
        guardians[key] = guardians.get(key, 0) + 1
    return {
        "ok": True,
        "count": len(traces),
        "averageDqs": round(sum(scores) / len(scores), 1) if scores else None,
        "guardians": guardians,
        "recent": traces[:12],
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
    store = AskJobStore(ws)
    try:
        row = store.create(
            message=str(body.get("message") or ""),
            session_id=str(body.get("sessionId") or "") or None,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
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

    _, ws, _principal_id = _require(request, org, db, "workspace.read")
    row = AskJobStore(ws).get(job_id)
    if not row:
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

    _, ws, _principal_id = _require(request, org, db, "workspace.write")
    row = AskJobStore(ws).cancel(job_id)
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

    _, ws, _principal_id = _require(request, org, db, "workspace.write")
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

    _, ws, _principal_id = _require(request, org, db, "workspace.write")
    through = body.get("throughIndex")
    try:
        row = AgentSessionStore(ws).branch(
            session_id,
            through_index=int(through) if through is not None else None,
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

    _, ws, _principal_id = _require(request, org, db, "workspace.write")
    store = AgentSessionStore(ws)
    row = store.get(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="session not found")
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
    try:
        actor = store.ensure_actor(principal, org_credential=_org_credential(request, org))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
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
    return {"ok": True, "invite": {"token": invite["token"], "role": invite["role"]}}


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
    device = (request.headers.get("x-narna-device") or "").strip()
    if not token or not device:
        raise HTTPException(status_code=400, detail="token and device are required")
    bindings = MemberBindingStore(cloud_data_root())
    org_id = bindings.org_for_invite(token)
    if not org_id:
        raise HTTPException(status_code=404, detail="invite not found")
    target = db.query(Organization).filter(Organization.id == org_id).first()
    if target is None:
        raise HTTPException(status_code=404, detail="organization not found")
    ws = tenant_workspace(target.id)
    try:
        member = MemberStore(ws).accept_invite(token, principal=device, name=str(body.get("name") or device))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    bindings.bind(device, target.id)
    bindings.forget_invite(token)
    _audit(ws, "member.joined", {"principal": device, "role": member.get("role")})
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
        row = WorkflowStore(ws).update_graph(
            workflow_id,
            name=str(body["name"]) if "name" in body else None,
            nodes=body.get("nodes") if isinstance(body.get("nodes"), list) else None,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not row:
        raise HTTPException(status_code=404, detail="workflow not found")
    _audit(ws, "workflow.updated", {"workflowId": workflow_id, "principal": principal})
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

    _, ws, principal = _require(request, org, db, "knowledge.write")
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

    _, ws, _principal_id = _require(request, org, db, "workspace.read")
    row = ArtifactStore(ws).get(artifact_id)
    if not row:
        raise HTTPException(status_code=404, detail="artifact not found")
    try:
        payload, media, filename = export_artifact(row, format)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return Response(content=payload, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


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

    _, ws, _principal_id = _require(request, org, db, "workspace.read")
    tasks = TaskStore(ws).list_tasks()
    approvals = ApprovalStore(ws).list_approvals(status="pending")
    workflows = WorkflowStore(ws).list_workflows()
    alerts = []
    if approvals:
        alerts.append({"kind": "approval", "text": f"{len(approvals)} việc đang chờ duyệt"})
    blocked = [task for task in tasks if task.get("status") == "blocked"]
    if blocked:
        alerts.append({"kind": "task", "text": f"{len(blocked)} việc đang bị chặn"})
    overdue = [task for task in tasks if task.get("dueAt") and task.get("status") != "done"]
    if overdue:
        alerts.append({"kind": "deadline", "text": f"{len(overdue)} việc có hạn cần xem"})
    failed = [row for row in workflows if row.get("status") == "error"]
    if failed:
        alerts.append({"kind": "workflow", "text": f"{len(failed)} workflow lỗi"})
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
    try:
        row = store.create(str(body.get("objective") or ""))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    def _ask(prompt: str) -> dict[str, Any]:
        worker = NarnaAgent(
            workspace=ws,
            tenant_id=tenant_id_for_org(resolved.id),
            router=_router_for_org(resolved),
        )
        return worker.ask(prompt, channel="workforce", capture_skill=False, principal=principal)

    try:
        done = store.run(row["runId"], ask_fn=_ask)
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    _audit(ws, "workforce.started", {"runId": row["runId"], "principal": principal})
    return {"ok": True, "run": done}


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

    def _ask(prompt: str) -> dict[str, Any]:
        return agent.ask(prompt, channel="workforce", capture_skill=False, principal=principal)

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

    _, ws, principal = _require(request, org, db, "knowledge.write")
    try:
        fetched = fetch_url_text(str(body.get("url") or ""))
        row = KnowledgeDocStore(ws).ingest(
            title=str(body.get("title") or fetched["title"]),
            text=fetched["text"],
            visibility=str(body.get("visibility") or "tenant"),
            owner=principal,
            department_id=str(body.get("departmentId") or "") or None,
            source=fetched["url"],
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
    rows = ScopedMemoryStore(ws).visible(principal=principal, category=category, query=q)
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
    return {"ok": True, "memory": row}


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

    _, ws, _principal = _require(request, org, db, "workspace.read")
    rows = GoalStore(ws).list_goals()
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

    _require(request, org, db, "workspace.read")
    env_names = {
        "gmail": ("GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET"),
        "drive": ("GOOGLE_DRIVE_CLIENT_ID", "GOOGLE_DRIVE_CLIENT_SECRET"),
        "calendar": ("GOOGLE_CALENDAR_CLIENT_ID", "GOOGLE_CALENDAR_CLIENT_SECRET"),
        "github": ("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET"),
        "notion": ("NOTION_CLIENT_ID", "NOTION_CLIENT_SECRET"),
        "slack-oauth": ("SLACK_CLIENT_ID", "SLACK_CLIENT_SECRET"),
    }
    needed = env_names.get(connector_id)
    if not needed:
        raise HTTPException(status_code=404, detail="connector not found")
    missing = [name for name in needed if not (os.environ.get(name) or "").strip()]
    if missing:
        return {
            "ok": False,
            "ready": False,
            "connectorId": connector_id,
            "missing": missing,
            "detail": "OAuth client credentials are not configured",
        }
    client_id = os.environ[needed[0]]
    redirect = (os.environ.get("UAP_OAUTH_REDIRECT") or "").strip()
    if not redirect:
        return {
            "ok": False,
            "ready": False,
            "connectorId": connector_id,
            "missing": ["UAP_OAUTH_REDIRECT"],
            "detail": "OAuth redirect URL is not configured",
        }
    authorize = {
        "gmail": "https://accounts.google.com/o/oauth2/v2/auth",
        "drive": "https://accounts.google.com/o/oauth2/v2/auth",
        "calendar": "https://accounts.google.com/o/oauth2/v2/auth",
        "github": "https://github.com/login/oauth/authorize",
        "notion": "https://api.notion.com/v1/oauth/authorize",
        "slack-oauth": "https://slack.com/oauth/v2/authorize",
    }[connector_id]
    from urllib.parse import urlencode

    query = urlencode({"client_id": client_id, "redirect_uri": redirect, "response_type": "code", "state": connector_id})
    return {
        "ok": True,
        "ready": False,
        "connectorId": connector_id,
        "authorizeUrl": f"{authorize}?{query}",
        "detail": "Connector stays unready until the provider refresh token is stored",
    }

