"""Resume a run after approval, denial, or process restart."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .approval_store import ApprovalStore
from .run_store import RunStore


def _agent_for(workspace: Path, agent: Any | None = None) -> Any:
    if agent is not None:
        return agent
    from .narna_agent import NarnaAgent

    return NarnaAgent(workspace=workspace)


def resume_approval(
    workspace: str | Path,
    approval_id: str,
    *,
    agent: Any | None = None,
    deny: bool = False,
) -> dict[str, Any]:
    """Approve or deny once, then continue the run. A second click does not rerun the tool."""
    root = Path(workspace)
    store = ApprovalStore(root)
    runs = RunStore(root)
    row = store.get(approval_id)
    if not row:
        raise KeyError(approval_id)
    if row.get("status") == "executed" and not deny:
        run = _run_for_approval(runs, approval_id)
        return {
            "ok": True,
            "approval": row,
            "result": row.get("result") or {},
            "run": run,
            "continued": False,
        }
    if row.get("status") in {"denied", "executed"} and deny:
        return {"ok": True, "approval": row, "result": {"denied": True}, "continued": False}
    if row.get("status") != "pending":
        raise ValueError("approval is no longer pending")

    decided = store.decide(approval_id, status="denied" if deny else "approved")
    from .workflow_chat import DELETE_TOOL, SAVE_TOOL

    if str((decided or {}).get("tool") or "") in {SAVE_TOOL, DELETE_TOOL}:
        return _finish_routine(root, decided or {}, store=store, runs=runs, deny=deny)
    runtime = _agent_for(root, agent)
    run = _run_for_approval(runs, approval_id)
    if deny:
        if str((decided or {}).get("tool") or "") == "workflow_approval":
            from .agent_workflows import WorkflowStore

            workflow_id = str(((decided or {}).get("args") or {}).get("workflowId") or "")
            if workflow_id:
                WorkflowStore(root).deny_approval(workflow_id)
        continued = None
        if run:
            continued = runtime.ask(
                "The previous tool call was denied. Do not retry that same call. Continue the task another way.",
                session_id=str(run.get("sessionId") or "") or None,
                skill_id=str(run.get("skillId") or "") or None,
                project_id=str(run.get("projectId") or "") or None,
                resume_run_id=str(run["runId"]),
                capture_skill=False,
            )
            run = runs.get(str(run["runId"]))
        return {"ok": True, "approval": decided, "result": {"denied": True}, "run": run, "ask": continued, "continued": True}

    pending = (run or {}).get("pendingCall")
    if isinstance(pending, dict):
        call_id = str(pending.get("callId") or approval_id)
    else:
        call_id = str(pending or approval_id)
    run_id = str((run or {}).get("runId") or approval_id)
    if run and not runs.claim_call(run_id, call_id):
        current = store.get(approval_id) or decided
        return {
            "ok": True,
            "approval": current,
            "result": current.get("result") or {},
            "run": runs.get(run_id),
            "continued": False,
        }

    args = dict((decided or {}).get("args") or {})
    args["approved"] = True
    tool = str((decided or {}).get("tool") or "")
    if run:
        run["inFlight"] = {"tool": tool, "args": args, "callId": call_id}
        run["status"] = "running"
        runs.save(run)
    if tool == "workflow_approval":
        from .agent_workflows import WorkflowStore

        workflow_id = str(args.get("workflowId") or "")

        def _ask(prompt: str) -> dict[str, Any]:
            return runtime.ask(prompt, channel="workflow", capture_skill=False)

        result = {"resumed": WorkflowStore(root).resume(workflow_id, ask_fn=_ask)}
    else:
        from . import computer_access

        if tool in computer_access.COMPUTER_TOOLS:
            result = (
                computer_access.run_tool(root, tool, args)
                if computer_access.allowed_for(root, str((run or {}).get("channel") or ""))
                else {"ok": False, "error": f"unknown tool: {tool}"}
            )
        else:
            if tool.startswith("social_"):
                args["approvalId"] = approval_id  # the API process checks that this very approval covers the request
            result = runtime.tools.call(tool, args)
    executed = store.mark_executed(approval_id, result)
    continued = None
    if run:
        run = runs.get(run_id) or run
        run["inFlight"] = None
        trace = list(run.get("toolTrace") or [])
        trace.append({"tool": tool, "args": args, "result": result, "approvalId": approval_id})
        run["toolTrace"] = trace
        messages = list(run.get("messages") or [])
        from .narna_agent import _for_model

        messages.append(
            {
                "role": "user",
                "content": "Approved tool result (JSON). Continue the task.\n"
                + json.dumps({"tool": tool, "result": _for_model(tool, result)}, ensure_ascii=False)[:8000],
            }
        )
        run["messages"] = messages
        run["pendingApprovalId"] = None
        run["pendingCall"] = None
        runs.save(run)
        continued = runtime.ask(
            "The approved tool has finished. Continue the task and give the final result.",
            session_id=str(run.get("sessionId") or "") or None,
            skill_id=str(run.get("skillId") or "") or None,
            project_id=str(run.get("projectId") or "") or None,
            resume_run_id=run_id,
            capture_skill=False,
        )
        run = runs.get(run_id)
    if run and run.get("sessionId") and not str((continued or {}).get("answer") or "").strip():
        # The continued run already wrote its own answer. Never put raw tool data in the conversation.
        done = result.get("ok") is not False if isinstance(result, dict) else True
        runtime.sessions.append(
            str(run["sessionId"]),
            role="assistant",
            content="Đã duyệt và chạy xong bước này." if done else "Đã duyệt nhưng bước này chưa chạy được.",
            meta={"approvalId": approval_id, "runId": run.get("runId")},
        )
    return {"ok": True, "approval": executed, "result": result, "run": run, "ask": continued, "continued": True}


def _finish_routine(
    root: Path,
    row: dict[str, Any],
    *,
    store: ApprovalStore,
    runs: RunStore,
    deny: bool,
) -> dict[str, Any]:
    """Save, delete, or drop a routine preview, then close its run."""
    from .agent_session import AgentSessionStore
    from .workflow_chat import apply_routine_decision

    approval_id = str(row["approvalId"])
    result = apply_routine_decision(root, str(row.get("tool") or ""), dict(row.get("args") or {}), deny=deny)
    approval = row if deny else store.mark_executed(approval_id, result)
    run = _run_for_approval(runs, approval_id)
    answer = str(result.get("answer") or "")
    if run:
        run.update({"status": "done", "answer": answer, "pendingApprovalId": None, "pendingCall": None})
        run = runs.save(run)
    session_id = str((run or {}).get("sessionId") or row.get("sessionId") or "")
    if session_id:
        AgentSessionStore(root).append(
            session_id,
            role="assistant",
            content=answer,
            meta={"approvalId": approval_id, "workflowId": result.get("workflowId")},
        )
    return {
        "ok": True,
        "approval": approval,
        "result": result,
        "run": run,
        "ask": {"answer": answer, "workflowId": result.get("workflowId"), "runStatus": "done"},
        "continued": True,
    }


def resume_one_run(workspace: str | Path, run_id: str, *, agent: Any | None = None) -> dict[str, Any] | None:
    """Continue one unfinished run. Unknown external calls become needs_human."""
    root = Path(workspace)
    runs = RunStore(root)
    row = runs.get(run_id)
    if row is None:
        return None
    if row.get("status") not in {"running", "queued"}:
        return row
    if row.get("inFlight"):
        row["status"] = "needs_human"
        row["answer"] = "An external action may already have run. A person needs to check before anything is sent again."
        runs.save(row)
        return row
    runtime = _agent_for(root, agent)
    runtime.ask(
        "Continue the unfinished task from the saved checkpoint. Do not repeat a tool call that already finished.",
        session_id=str(row.get("sessionId") or "") or None,
        skill_id=str(row.get("skillId") or "") or None,
        project_id=str(row.get("projectId") or "") or None,
        resume_run_id=str(row["runId"]),
        capture_skill=False,
    )
    return runs.get(str(row["runId"]))


def resume_open_runs(workspace: str | Path, *, agent: Any | None = None) -> list[dict[str, Any]]:
    """Continue runs left running. Unknown external calls become needs_human."""
    root = Path(workspace)
    runs = RunStore(root)
    runtime = _agent_for(root, agent)
    resumed: list[dict[str, Any]] = []
    for row in runs.list_runs():
        if row.get("status") != "running":
            continue
        if row.get("inFlight"):
            row["status"] = "needs_human"
            row["answer"] = "An external action may already have run. A person needs to check before anything is sent again."
            runs.save(row)
            resumed.append(row)
            continue
        continued = runtime.ask(
            "Continue the unfinished task from the saved checkpoint. Do not repeat a tool call that already finished.",
            session_id=str(row.get("sessionId") or "") or None,
            skill_id=str(row.get("skillId") or "") or None,
            project_id=str(row.get("projectId") or "") or None,
            resume_run_id=str(row["runId"]),
            capture_skill=False,
        )
        resumed.append(runs.get(str(row["runId"])) or {"ask": continued})
    return resumed


def _run_for_approval(runs: RunStore, approval_id: str) -> dict[str, Any] | None:
    for row in runs.list_runs():
        if row.get("pendingApprovalId") == approval_id:
            return row
    return None
