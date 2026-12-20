"""Desktop routes for the next-gen workspace surfaces."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request


def install_desktop_os(app: FastAPI, ws: Path) -> None:
    @app.get("/v1/agent/approvals")
    def approvals_list(status: str | None = None) -> dict[str, Any]:
        from uap.approval_store import ApprovalStore

        rows = ApprovalStore(ws).list_approvals(status=status)
        return {"ok": True, "approvals": rows, "count": len(rows)}

    @app.post("/v1/agent/approvals/{approval_id}/approve")
    def approval_approve(approval_id: str) -> dict[str, Any]:
        from uap.approval_store import ApprovalStore
        from uap.narna_config import make_agent

        store = ApprovalStore(ws)
        try:
            row = store.decide(approval_id, status="approved")
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        if not row:
            raise HTTPException(status_code=404, detail="approval not found")
        agent = make_agent(ws)
        args = dict(row.get("args") or {})
        args["approved"] = True
        if str(row.get("tool") or "") == "workflow_approval":
            from uap.agent_workflows import WorkflowStore

            workflow_id = str((row.get("args") or {}).get("workflowId") or "")

            def _ask(prompt: str) -> dict[str, Any]:
                return agent.ask(prompt, channel="workflow", capture_skill=False, principal="desktop")

            result = {"resumed": WorkflowStore(ws).resume(workflow_id, ask_fn=_ask)}
        else:
            result = agent.tools.call(str(row.get("tool") or ""), args)
        executed = store.mark_executed(approval_id, result)
        if row.get("sessionId"):
            agent.sessions.append(
                str(row["sessionId"]),
                role="assistant",
                content="Đã duyệt và chạy công cụ.\n" + json.dumps(result, ensure_ascii=False)[:4000],
                meta={"approvalId": approval_id},
            )
        return {"ok": True, "approval": executed, "result": result}

    @app.post("/v1/agent/approvals/{approval_id}/deny")
    def approval_deny(approval_id: str) -> dict[str, Any]:
        from uap.approval_store import ApprovalStore

        try:
            row = ApprovalStore(ws).decide(approval_id, status="denied")
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        if not row:
            raise HTTPException(status_code=404, detail="approval not found")
        return {"ok": True, "approval": row}

    @app.get("/v1/agent/audit")
    def audit_list(limit: int = 50) -> dict[str, Any]:
        from uap.audit_chain import AuditChain

        chain = AuditChain(ws)
        return {"ok": True, "events": chain.list_events(limit=limit), "verify": chain.verify()}

    @app.get("/v1/agent/action-policy")
    def action_policy_get() -> dict[str, Any]:
        from uap.action_policy import TOOL_LEVELS, ActionPolicy

        return {"ok": True, "policy": ActionPolicy(ws).load(), "toolLevels": TOOL_LEVELS}

    @app.get("/v1/agent/tasks")
    def tasks_list(projectId: str | None = None, status: str | None = None) -> dict[str, Any]:
        from uap.agent_tasks import TaskStore

        rows = TaskStore(ws).list_tasks(project_id=projectId, status=status)
        return {"ok": True, "tasks": rows, "count": len(rows)}

    @app.post("/v1/agent/tasks")
    def task_create(body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_tasks import TaskStore

        try:
            row = TaskStore(ws).create(
                title=str(body.get("title") or ""),
                detail=str(body.get("detail") or ""),
                project_id=str(body.get("projectId") or "") or None,
                assignee=str(body.get("assignee") or "") or None,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True, "task": row}

    @app.patch("/v1/agent/tasks/{task_id}")
    def task_update(task_id: str, body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_tasks import TaskStore

        try:
            row = TaskStore(ws).update(
                task_id,
                title=str(body["title"]) if "title" in body else None,
                status=str(body["status"]) if "status" in body else None,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        if not row:
            raise HTTPException(status_code=404, detail="task not found")
        return {"ok": True, "task": row}

    @app.get("/v1/agent/departments")
    def departments_list() -> dict[str, Any]:
        from uap.agent_departments import DepartmentStore

        rows = DepartmentStore(ws).list_departments()
        return {"ok": True, "departments": rows, "count": len(rows)}

    @app.post("/v1/agent/departments")
    def department_create(body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_departments import DepartmentStore

        try:
            row = DepartmentStore(ws).create(
                name=str(body.get("name") or ""),
                members=body.get("members") if isinstance(body.get("members"), list) else ["desktop"],
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True, "department": row}

    @app.get("/v1/agent/knowledge/documents")
    def knowledge_list(q: str | None = None) -> dict[str, Any]:
        from uap.agent_departments import DepartmentStore
        from uap.knowledge_docs import KnowledgeDocStore

        store = KnowledgeDocStore(ws)
        departments = DepartmentStore(ws).departments_for("desktop")
        if q:
            hits = store.search(q, principal="desktop", departments=departments)
            return {"ok": True, "documents": hits, "count": len(hits)}
        rows = [
            {k: v for k, v in row.items() if k not in {"text", "vector", "chunks"}}
            for row in store.visible(principal="desktop", departments=departments)
        ]
        return {"ok": True, "documents": rows, "count": len(rows)}

    @app.post("/v1/agent/knowledge/documents")
    def knowledge_ingest(body: dict[str, Any]) -> dict[str, Any]:
        from uap.knowledge_docs import KnowledgeDocStore

        try:
            row = KnowledgeDocStore(ws).ingest(
                title=str(body.get("title") or ""),
                text=str(body.get("text") or ""),
                visibility=str(body.get("visibility") or "tenant"),
                owner="desktop",
                department_id=str(body.get("departmentId") or "") or None,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True, "document": {k: v for k, v in row.items() if k not in {"text", "vector", "chunks"}}}

    @app.get("/v1/agent/artifacts")
    def artifacts_list() -> dict[str, Any]:
        from uap.agent_artifacts import ArtifactStore

        rows = ArtifactStore(ws).list_artifacts()
        return {"ok": True, "artifacts": rows, "count": len(rows)}

    @app.post("/v1/agent/artifacts")
    def artifact_create(body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_artifacts import ArtifactStore

        try:
            row = ArtifactStore(ws).save(
                title=str(body.get("title") or ""),
                text=str(body.get("text") or ""),
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True, "artifact": row}

    @app.get("/v1/agent/workflows")
    def workflows_list() -> dict[str, Any]:
        from uap.agent_workflows import WorkflowStore

        rows = WorkflowStore(ws).list_workflows()
        return {"ok": True, "workflows": rows, "count": len(rows)}

    @app.post("/v1/agent/workflows")
    def workflow_create(body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_workflows import WorkflowStore

        try:
            row = WorkflowStore(ws).create(
                name=str(body.get("name") or ""),
                steps=body.get("steps") if isinstance(body.get("steps"), list) else [],
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True, "workflow": row}

    @app.post("/v1/agent/workflows/{workflow_id}/run")
    def workflow_run(workflow_id: str) -> dict[str, Any]:
        from uap.agent_workflows import WorkflowStore
        from uap.narna_config import make_agent

        agent = make_agent(ws)

        def _ask(prompt: str) -> dict[str, Any]:
            return agent.ask(prompt, channel="workflow", capture_skill=False, principal="desktop")

        try:
            row = WorkflowStore(ws).run(workflow_id, ask_fn=_ask)
        except KeyError as e:
            raise HTTPException(status_code=404, detail="workflow not found") from e
        return {"ok": True, "workflow": row}

    @app.get("/v1/agent/control")
    def agent_control() -> dict[str, Any]:
        from uap.agent_control import AgentControlStore

        return {"ok": True, **AgentControlStore(ws).dashboard()}

    @app.patch("/v1/agent/control/{skill_id}")
    def agent_control_update(skill_id: str, body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_control import AgentControlStore
        from uap.agent_skills import SkillStore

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
        return {"ok": True, "agent": row}

    @app.get("/v1/agent/evaluations")
    def evaluations() -> dict[str, Any]:
        from uap.decision_trace import DecisionTraceStore

        traces = DecisionTraceStore(ws).list_traces(limit=100)
        scores = [int(t.get("dqs") or 0) for t in traces if t.get("dqs") is not None]
        return {
            "ok": True,
            "count": len(traces),
            "averageDqs": round(sum(scores) / len(scores), 1) if scores else None,
            "recent": traces[:12],
        }

    @app.get("/v1/agent/marketplace")
    def marketplace() -> dict[str, Any]:
        from uap.integration_marketplace import marketplace_status

        return marketplace_status(ws)

    @app.post("/v1/agent/ask/jobs")
    def ask_job_create(body: dict[str, Any]) -> dict[str, Any]:
        from uap.ask_jobs import AskJobStore
        from uap.narna_config import make_agent

        store = AskJobStore(ws)
        try:
            row = store.create(
                message=str(body.get("message") or ""),
                session_id=str(body.get("sessionId") or "") or None,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

        def _run(job: dict[str, Any]) -> dict[str, Any]:
            agent = make_agent(ws)
            return agent.ask(
                str(job.get("message") or ""),
                session_id=job.get("sessionId"),
                channel="background",
                principal="desktop",
            )

        store.start(row["jobId"], _run)
        return {"ok": True, "job": store.get(row["jobId"])}

    @app.get("/v1/agent/ask/jobs/{job_id}")
    def ask_job_get(job_id: str) -> dict[str, Any]:
        from uap.ask_jobs import AskJobStore

        row = AskJobStore(ws).get(job_id)
        if not row:
            raise HTTPException(status_code=404, detail="ask job not found")
        return {"ok": True, "job": row}

    @app.post("/v1/agent/ask/jobs/{job_id}/cancel")
    def ask_job_cancel(job_id: str) -> dict[str, Any]:
        from uap.ask_jobs import AskJobStore

        row = AskJobStore(ws).cancel(job_id)
        if not row:
            raise HTTPException(status_code=404, detail="ask job not found")
        return {"ok": True, "job": row}

    @app.patch("/v1/agent/sessions/{session_id}/messages/{index}")
    def session_edit(session_id: str, index: int, body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_session import AgentSessionStore

        try:
            row = AgentSessionStore(ws).edit_message(session_id, index, str(body.get("content") or ""))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        if not row:
            raise HTTPException(status_code=404, detail="session not found")
        return {"ok": True, "session": row}

    @app.post("/v1/agent/sessions/{session_id}/branch")
    def session_branch(session_id: str, body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_session import AgentSessionStore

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

    @app.post("/v1/agent/sessions/{session_id}/regenerate")
    def session_regenerate(session_id: str, body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_session import AgentSessionStore

        store = AgentSessionStore(ws)
        row = store.get(session_id)
        if not row:
            raise HTTPException(status_code=404, detail="session not found")
        messages = list(row.get("messages") or [])
        index = int(body.get("index") if body.get("index") is not None else len(messages) - 1)
        if index < 0 or index >= len(messages):
            raise HTTPException(status_code=400, detail="message index out of range")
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
        return {
            "ok": True,
            "session": updated,
            "message": str(messages[user_index].get("content") or ""),
            "sessionId": session_id,
        }

    @app.get("/v1/agent/members")
    def members_list() -> dict[str, Any]:
        from uap.org_members import ROLE_PERMISSIONS, MemberStore

        store = MemberStore(ws)
        actor = store.ensure_actor("desktop", org_credential=True)
        return {
            "ok": True,
            "principal": "desktop",
            "actor": actor,
            "members": store.list_members(),
            "permissions": sorted(ROLE_PERMISSIONS.get(str(actor.get("role") or ""), set())),
        }

    @app.post("/v1/agent/builder/draft")
    def builder_draft(body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_builder import draft_agent_spec

        try:
            spec = draft_agent_spec(str(body.get("description") or ""))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True, "spec": spec}

    @app.post("/v1/agent/builder")
    def builder_create(body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_builder import create_agent_from_description

        spec = body.get("spec") if isinstance(body.get("spec"), dict) else None
        try:
            created = create_agent_from_description(ws, str(body.get("description") or ""), spec)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True, **created}

    @app.post("/v1/agent/builder/{skill_id}/duplicate")
    def builder_duplicate(skill_id: str) -> dict[str, Any]:
        from uap.agent_builder import duplicate_agent

        try:
            created = duplicate_agent(ws, skill_id)
        except KeyError as e:
            raise HTTPException(status_code=404, detail="agent not found") from e
        return {"ok": True, **created}

    @app.get("/v1/agent/costs")
    def costs() -> dict[str, Any]:
        from uap.cost_ledger import CostLedger

        return {"ok": True, **CostLedger(ws).summary()}

    @app.post("/v1/agent/knowledge/upload")
    def knowledge_upload(body: dict[str, Any]) -> dict[str, Any]:
        from uap.knowledge_docs import KnowledgeDocStore
        from uap.knowledge_files import decode_upload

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
                owner="desktop",
                department_id=str(body.get("departmentId") or "") or None,
                source=parsed["filename"],
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True, "document": {k: v for k, v in row.items() if k not in {"text", "vector", "chunks"}}, "kind": parsed["kind"]}

    @app.get("/v1/agent/artifacts/{artifact_id}/export")
    def artifact_export(artifact_id: str, format: str = "md"):
        from fastapi.responses import Response
        from uap.agent_artifacts import ArtifactStore
        from uap.artifact_export import export_artifact

        row = ArtifactStore(ws).get(artifact_id)
        if not row:
            raise HTTPException(status_code=404, detail="artifact not found")
        try:
            payload, media, filename = export_artifact(row, format)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return Response(
            content=payload,
            media_type=media,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.get("/v1/agent/command-center")
    def command_center() -> dict[str, Any]:
        from uap.agent_control import AgentControlStore
        from uap.agent_tasks import TaskStore
        from uap.agent_workflows import WorkflowStore
        from uap.approval_store import ApprovalStore
        from uap.cost_ledger import CostLedger
        from uap.workforce import WorkforceStore

        tasks = TaskStore(ws).list_tasks()
        approvals = ApprovalStore(ws).list_approvals(status="pending")
        workflows = WorkflowStore(ws).list_workflows()
        alerts = []
        if approvals:
            alerts.append({"kind": "approval", "text": f"{len(approvals)} việc đang chờ duyệt"})
        blocked = [task for task in tasks if task.get("status") == "blocked"]
        if blocked:
            alerts.append({"kind": "task", "text": f"{len(blocked)} việc đang bị chặn"})
        return {
            "ok": True,
            "openTasks": [task for task in tasks if task.get("status") != "done"][:12],
            "pendingApprovals": approvals[:12],
            "agents": AgentControlStore(ws).dashboard().get("agents") or [],
            "workflows": workflows[:8],
            "workforce": WorkforceStore(ws).list_runs()[:6],
            "costs": CostLedger(ws).summary(),
            "alerts": alerts,
            "insights": __import__("uap.workspace_lifecycle", fromlist=["workspace_insights"]).workspace_insights(ws),
            **__import__("uap.workspace_lifecycle", fromlist=["task_deadlines"]).task_deadlines(tasks),
        }

    @app.post("/v1/agent/workforce")
    def workforce_start(body: dict[str, Any]) -> dict[str, Any]:
        from uap.narna_config import make_agent
        from uap.workforce import WorkforceStore

        store = WorkforceStore(ws)
        try:
            row = store.create(str(body.get("objective") or ""))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        def _ask(prompt: str) -> dict[str, Any]:
            return make_agent(ws).ask(prompt, channel="workforce", capture_skill=False, principal="desktop")

        if body.get("background"):
            import threading

            def _run() -> None:
                try:
                    store.run(row["runId"], ask_fn=_ask)
                except Exception:
                    return

            threading.Thread(target=_run, name="desktop-workforce", daemon=True).start()
            return {"ok": True, "run": store.get(row["runId"]) or row}

        try:
            done = store.run(row["runId"], ask_fn=_ask)
        except Exception as e:
            raise HTTPException(status_code=502, detail=str(e)) from e
        return {"ok": True, "run": done}

    @app.patch("/v1/agent/workflows/{workflow_id}")
    def workflow_update(workflow_id: str, body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_workflows import WorkflowStore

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
        return {"ok": True, "workflow": row}

    @app.post("/v1/agent/approvals/{approval_id}/modify")
    def approval_modify(approval_id: str, body: dict[str, Any]) -> dict[str, Any]:
        from uap.approval_store import ApprovalStore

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

    @app.post("/v1/agent/tasks/{task_id}/comments")
    def task_comment(task_id: str, body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_tasks import TaskStore

        try:
            row = TaskStore(ws).comment(task_id, author="desktop", text=str(body.get("text") or ""))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        if not row:
            raise HTTPException(status_code=404, detail="task not found")
        return {"ok": True, "task": row}

    @app.post("/v1/agent/workflows/draft")
    def workflow_draft(body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_workflows import draft_workflow

        try:
            draft = draft_workflow(str(body.get("description") or ""))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True, "draft": draft}

    @app.post("/v1/agent/knowledge/url")
    def knowledge_url(body: dict[str, Any]) -> dict[str, Any]:
        from uap.knowledge_docs import KnowledgeDocStore
        from uap.knowledge_urls import fetch_url_text

        try:
            fetched = fetch_url_text(str(body.get("url") or ""))
            row = KnowledgeDocStore(ws).ingest(
                title=str(body.get("title") or fetched["title"]),
                text=fetched["text"],
                visibility=str(body.get("visibility") or "tenant"),
                owner="desktop",
                source=fetched["url"],
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        except Exception as e:
            raise HTTPException(status_code=502, detail=str(e)) from e
        return {"ok": True, "document": {k: v for k, v in row.items() if k not in {"text", "vector", "chunks"}}}

    @app.get("/v1/agent/memory")
    def memory_list(category: str | None = None, q: str | None = None) -> dict[str, Any]:
        from uap.scoped_memory import ScopedMemoryStore

        rows = ScopedMemoryStore(ws).visible(principal="desktop", category=category, query=q)
        return {"ok": True, "memories": rows, "count": len(rows)}

    @app.post("/v1/agent/memory")
    def memory_write(body: dict[str, Any]) -> dict[str, Any]:
        from uap.scoped_memory import ScopedMemoryStore

        try:
            row = ScopedMemoryStore(ws).remember(
                category=str(body.get("category") or ""),
                text=str(body.get("text") or ""),
                principal="desktop",
                visibility=str(body.get("visibility") or "private"),
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True, "memory": row}

    @app.post("/v1/agent/workforce/{run_id}/resume")
    def workforce_resume(run_id: str) -> dict[str, Any]:
        from uap.narna_config import make_agent
        from uap.workforce import WorkforceStore

        agent = make_agent(ws)

        def _ask(prompt: str) -> dict[str, Any]:
            return agent.ask(prompt, channel="workforce", capture_skill=False, principal="desktop")

        try:
            row = WorkforceStore(ws).resume(run_id, ask_fn=_ask)
        except KeyError as e:
            raise HTTPException(status_code=404, detail="workforce run not found") from e
        return {"ok": True, "run": row}

    @app.get("/v1/agent/workforce/{run_id}")
    def workforce_get(run_id: str) -> dict[str, Any]:
        from uap.workforce import WorkforceStore

        row = WorkforceStore(ws).get(run_id)
        if not row:
            raise HTTPException(status_code=404, detail="workforce run not found")
        return {"ok": True, "run": row}

    @app.post("/v1/agent/workforce/{run_id}/cancel")
    def workforce_cancel(run_id: str) -> dict[str, Any]:
        from uap.workforce import WorkforceStore

        row = WorkforceStore(ws).cancel(run_id)
        if not row:
            raise HTTPException(status_code=404, detail="workforce run not found")
        return {"ok": True, "run": row}

    @app.get("/v1/agent/builder/{skill_id}")
    def builder_get(skill_id: str) -> dict[str, Any]:
        from uap.agent_builder import AgentSpecStore
        from uap.agent_skills import SkillStore

        skill = SkillStore(ws).get(skill_id)
        if not skill:
            raise HTTPException(status_code=404, detail="agent not found")
        return {"ok": True, "skill": skill, "spec": AgentSpecStore(ws).get(skill_id)}

    @app.patch("/v1/agent/builder/{skill_id}")
    def builder_update(skill_id: str, body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_builder import update_agent_spec

        spec = body.get("spec") if isinstance(body.get("spec"), dict) else body
        try:
            updated = update_agent_spec(ws, skill_id, spec)
        except KeyError as e:
            raise HTTPException(status_code=404, detail="agent not found") from e
        return {"ok": True, **updated}

    @app.patch("/v1/agent/artifacts/{artifact_id}")
    def artifact_update(artifact_id: str, body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_artifacts import ArtifactStore

        try:
            row = ArtifactStore(ws).update(
                artifact_id,
                title=str(body["title"]) if "title" in body else None,
                text=str(body["text"]) if "text" in body else None,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        if not row:
            raise HTTPException(status_code=404, detail="artifact not found")
        return {"ok": True, "artifact": row}

    @app.post("/v1/agent/backup")
    def workspace_backup() -> dict[str, Any]:
        from uap.workspace_ops import backup_workspace

        path = backup_workspace(ws)
        return {"ok": True, "file": path.name}

    @app.post("/v1/agent/workflows/events")
    def workflow_event(body: dict[str, Any]) -> dict[str, Any]:
        from uap.agent_workflows import WorkflowStore
        from uap.narna_config import make_agent

        def _ask(prompt: str) -> dict[str, Any]:
            return make_agent(ws).ask(prompt, channel="workflow", capture_skill=False, principal="desktop")

        try:
            ran = WorkflowStore(ws).fire_event(str(body.get("name") or ""), ask_fn=_ask)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True, "runs": ran, "count": len(ran)}

    @app.get("/v1/agent/organization")
    def organization_get() -> dict[str, Any]:
        from uap.org_profile import OrgProfileStore

        return {"ok": True, "organization": OrgProfileStore(ws).get()}

    @app.put("/v1/agent/organization")
    def organization_put(body: dict[str, Any]) -> dict[str, Any]:
        from uap.org_profile import OrgProfileStore

        try:
            profile = OrgProfileStore(ws).save(
                name=str(body.get("name") or ""),
                industry=str(body.get("industry") or ""),
                about=str(body.get("about") or ""),
                timezone_name=str(body.get("timezone") or "UTC"),
                budget_usd=body.get("budgetUsd"),
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True, "organization": profile}

    @app.post("/v1/agent/tasks/report")
    def tasks_report() -> dict[str, Any]:
        from uap.agent_tasks import task_report

        return {"ok": True, **task_report(ws)}

    @app.get("/v1/agent/builder/{skill_id}/export")
    def builder_export(skill_id: str) -> dict[str, Any]:
        from uap.agent_builder import export_agent_spec

        try:
            exported = export_agent_spec(ws, skill_id)
        except KeyError as e:
            raise HTTPException(status_code=404, detail="agent not found") from e
        return {"ok": True, **exported}

    @app.post("/v1/agent/integrations/{connector_id}/sync")
    def integration_sync(connector_id: str) -> dict[str, Any]:
        from uap.connector_sync import sync_connector

        try:
            row = sync_connector(ws, connector_id)
        except PermissionError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True, "sync": row}

    @app.get("/v1/agent/workspace/export")
    def workspace_export():
        from fastapi.responses import Response
        from uap.workspace_lifecycle import export_workspace_data

        payload = export_workspace_data(ws)
        return Response(
            content=payload,
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="narna-workspace.zip"'},
        )

    @app.get("/v1/agent/webhooks")
    def webhooks_list() -> dict[str, Any]:
        from uap.inbound_webhooks import InboundWebhookStore

        rows = []
        for row in InboundWebhookStore(ws).list_webhooks():
            item = dict(row)
            item["path"] = f"/v1/agent/hooks/{row['webhookId']}"
            rows.append(item)
        return {"ok": True, "webhooks": rows, "count": len(rows)}

    @app.post("/v1/agent/webhooks")
    def webhooks_create(body: dict[str, Any]) -> dict[str, Any]:
        from uap.inbound_webhooks import InboundWebhookStore

        try:
            row = InboundWebhookStore(ws).create(name=str(body.get("name") or ""), event=str(body.get("event") or ""))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True, "webhook": {**row, "path": f"/v1/agent/hooks/{row['webhookId']}"}}

    @app.post("/v1/agent/hooks/{webhook_id}")
    def webhook_inbound(webhook_id: str, request: Request) -> dict[str, Any]:
        from uap.agent_workflows import WorkflowStore
        from uap.inbound_webhooks import InboundWebhookStore
        from uap.narna_config import make_agent

        secret = (request.headers.get("x-narna-hook-secret") or "").strip()
        try:
            hook = InboundWebhookStore(ws).accept(webhook_id, secret)
        except PermissionError as e:
            raise HTTPException(status_code=401, detail=str(e)) from e

        def _ask(prompt: str) -> dict[str, Any]:
            return make_agent(ws).ask(prompt, channel="workflow", capture_skill=False, principal="desktop")

        ran = WorkflowStore(ws).fire_event(str(hook.get("event") or ""), ask_fn=_ask)
        return {"ok": True, "event": hook.get("event"), "count": len(ran)}

    @app.get("/v1/agent/pins")
    def pins_get() -> dict[str, Any]:
        from uap.workspace_pins import PinStore

        return {"ok": True, "pins": PinStore(ws).get()}

    @app.put("/v1/agent/pins")
    def pins_put(body: dict[str, Any]) -> dict[str, Any]:
        from uap.workspace_pins import PinStore

        pins = PinStore(ws).save(
            agents=body.get("agents") if isinstance(body.get("agents"), list) else None,
            projects=body.get("projects") if isinstance(body.get("projects"), list) else None,
        )
        return {"ok": True, "pins": pins}

    @app.get("/v1/agent/security")
    def security_status() -> dict[str, Any]:
        from uap.workspace_crypto import encryption_enabled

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

    @app.get("/v1/agent/workforce/{run_id}/checkpoint")
    def workforce_checkpoint(run_id: str) -> dict[str, Any]:
        from uap.workforce import WorkforceStore

        row = WorkforceStore(ws).checkpoint(run_id)
        if not row:
            raise HTTPException(status_code=404, detail="workforce run not found")
        return {"ok": True, "checkpoint": row}
