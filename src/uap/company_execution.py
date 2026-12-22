"""Run a company objective through the CEO and department agents."""

from __future__ import annotations

from typing import Any, Callable

from .agent_tasks import TaskStore
from .company_store import CompanyStore
from .execution_integrity import execution_block_reason


AskFn = Callable[..., dict[str, Any]]


def call_ask(ask_fn: AskFn, prompt: str, *, skill_id: str | None = None) -> dict[str, Any]:
    try:
        return ask_fn(prompt, skill_id=skill_id)
    except TypeError:
        return ask_fn(prompt)


def _router_from(ask_fn: AskFn) -> Any | None:
    owner = getattr(ask_fn, "__self__", None)
    return getattr(owner, "router", None)


def _stamp_company(workspace: Any, result: dict[str, Any], company_id: str) -> None:
    run_id = str(result.get("runId") or "")
    if not run_id:
        return
    from .run_store import RunStore

    store = RunStore(workspace)
    row = store.get(run_id)
    if not row:
        return
    row["companyId"] = company_id
    store.save(row)


def _check_department(
    workspace: Any,
    *,
    result: dict[str, Any],
    criteria: list[Any],
    ask_fn: AskFn,
    scorer: Callable[..., list[dict[str, Any]]] | None,
) -> dict[str, Any]:
    from .run_checker import check_run, criteria_list

    run = {
        "answer": str(result.get("answer") or ""),
        "toolTrace": result.get("toolsUsed") or [],
        "postIds": result.get("postIds") or [],
    }
    scores = None
    if scorer is not None:
        scores = scorer(run, criteria_list(criteria))
    return check_run(
        workspace,
        run,
        criteria=criteria,
        scores=scores,
        router=None if scores is not None else _router_from(ask_fn),
    )


def execute_company_objective(
    workspace: Any,
    company_id: str,
    *,
    objective: dict[str, Any],
    task_ids: list[str],
    delegation_id: str,
    ask_fn: AskFn,
    scorer: Callable[..., list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    from .company_jobs import touch_lease

    store = CompanyStore(workspace)
    company = store.get(company_id)
    if company is None:
        raise KeyError(company_id)
    store.mark_delegation_running(company_id, delegation_id)
    touch_lease(workspace, delegation_id)
    from .run_checker import notify_run
    from .run_store import RunStore

    runs = RunStore(workspace)
    parent = runs.create(goal=str(objective.get("title") or ""), sessionId=delegation_id)
    parent["companyId"] = company_id
    parent["longWork"] = True
    runs.save(parent)
    tasks = TaskStore(workspace)
    outputs: list[dict[str, Any]] = []
    ceo_skill = str((company.get("ceo") or {}).get("skillId") or "") or None
    plan = call_ask(
        ask_fn,
        (
            f"You are the AI CEO of {company.get('name')}. "
            f"Create a short plan for this objective. Do not claim the work is finished.\n"
            f"{objective.get('title')}\n{objective.get('detail') or ''}"
        ),
        skill_id=ceo_skill,
    )
    _stamp_company(workspace, plan, company_id)
    plan_block = execution_block_reason(plan)
    outputs.append(
        {
            "role": "ceo",
            "title": "AI CEO",
            "skillId": ceo_skill,
            "sessionId": plan.get("sessionId"),
            "answer": str(plan.get("answer") or "")[:4000],
            "blockedReason": plan_block,
        }
    )
    prior = str(plan.get("answer") or "")
    departments = list(company.get("departments") or [])
    for index, task_id in enumerate(task_ids):
        dept = departments[index] if index < len(departments) else {}
        skill_id = str(dept.get("headSkillId") or "") or None
        tasks.update(task_id, status="active")
        child = runs.create(
            goal=str(objective.get("title") or ""),
            parentRunId=parent["runId"],
            skillId=skill_id,
        )
        child["companyId"] = company_id
        child["longWork"] = True
        runs.save(child)
        parent["childRunIds"] = list(parent.get("childRunIds") or []) + [child["runId"]]
        runs.save(parent)
        prompt = (
            f"You are the head of {dept.get('name') or 'this department'} in {company.get('name')}.\n"
            f"Objective: {objective.get('title')}\n{objective.get('detail') or ''}\n"
            f"CEO plan:\n{prior or 'No CEO plan was returned.'}\n"
            "Return a concrete work product. Do not publish, message customers, or spend money. "
            "Those actions stay blocked until a human approves them and a connected channel accepts them."
        )
        result = call_ask(ask_fn, prompt, skill_id=skill_id)
        _stamp_company(workspace, result, company_id)
        touch_lease(workspace, delegation_id)
        blocked = execution_block_reason(result) or plan_block
        current_task = tasks.get(task_id) or {}
        criteria = list(current_task.get("doneCriteria") or [])
        checked = _check_department(
            workspace,
            result=result,
            criteria=criteria,
            ask_fn=ask_fn,
            scorer=scorer,
        )
        attempts = 0
        while not blocked and not checked["passed"] and attempts < 2:
            attempts += 1
            fix = checked.get("reason") or "The result is not done yet."
            result = call_ask(
                ask_fn,
                prompt + f"\nThe previous result is not done. Fix this and finish:\n{fix}",
                skill_id=skill_id,
            )
            _stamp_company(workspace, result, company_id)
            blocked = execution_block_reason(result) or plan_block
            checked = _check_department(
                workspace,
                result=result,
                criteria=criteria,
                ask_fn=ask_fn,
                scorer=scorer,
            )
        answer = str(result.get("answer") or "")
        if not checked["passed"]:
            blocked = blocked or checked.get("reason") or "A done criterion is missing."
        child["status"] = "needs_human" if blocked else "done"
        child["answer"] = answer
        child["check"] = {"status": "passed" if checked["passed"] else "failed", "attempts": attempts, "items": checked.get("items") or []}
        runs.save(child)
        notify_run(workspace, child)
        current = tasks.get(task_id) or {}
        detail = str(current.get("detail") or "")
        tasks.update(
            task_id,
            status="blocked" if blocked else "done",
            session_id=str(result.get("sessionId") or "") or None,
            detail=(
                f"{detail}\n\nResult:\n{answer[:2500]}"
                + (f"\n\nBlocked: {blocked}" if blocked else "")
            )[:4000],
        )
        outputs.append(
            {
                "role": dept.get("key") or dept.get("name") or "department",
                "title": dept.get("name") or "Department",
                "skillId": skill_id,
                "taskId": task_id,
                "sessionId": result.get("sessionId"),
                "answer": answer[:4000],
                "blockedReason": blocked,
            }
        )
        if answer:
            prior = f"{prior}\n\n{dept.get('name')}: {answer[:1200]}"

    review = call_ask(
        ask_fn,
        (
            f"You are the AI CEO of {company.get('name')}. Review the department results. "
            "Say what is done, what is blocked, and what still needs a human approval. "
            "Do not claim a public post or customer message was sent.\n"
            + "\n\n".join(f"## {item['title']}\n{item.get('answer') or ''}" for item in outputs)
        ),
        skill_id=ceo_skill,
    )
    _stamp_company(workspace, review, company_id)
    review_block = execution_block_reason(review)
    outputs.append(
        {
            "role": "ceo-review",
            "title": "AI CEO review",
            "skillId": ceo_skill,
            "sessionId": review.get("sessionId"),
            "answer": str(review.get("answer") or "")[:4000],
            "blockedReason": review_block,
        }
    )
    blocked = next((item.get("blockedReason") for item in outputs if item.get("blockedReason")), None)
    status = "blocked" if blocked else "completed"
    finished = store.finish_delegation(
        company_id,
        delegation_id,
        status=status,
        outputs=outputs,
        blocked_reason=blocked,
    )
    parent["status"] = "needs_human" if blocked else "done"
    parent["answer"] = str(review.get("answer") or "")
    runs.save(parent)
    notify_run(workspace, parent)
    if status == "completed":
        from .company_documents import save_company_result

        text = "\n\n".join(
            f"{item.get('title')}\n{item.get('answer') or ''}".strip() for item in outputs
        )
        save_company_result(
            workspace,
            title=f"{company.get('name')}: {objective.get('title')}",
            text=text,
            company_name=str(company.get("name") or company_id),
            result={"answer": text, "modelsUsed": review.get("modelsUsed") or []},
        )
    from .company_jobs import clear_lease

    clear_lease(workspace, delegation_id)
    return finished
