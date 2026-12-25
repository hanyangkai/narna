"""Run a company objective through the CEO and department agents."""

from __future__ import annotations

import json
import re
import time
from typing import Any, Callable

from .agent_tasks import TaskStore
from .company_drafts import (
    FORMAT_RULE,
    draft_list,
    drafts_problem,
    plain_math,
    read_drafts,
    schedule_problem,
    shows_private_figures,
    unsupported_claims,
)
from .company_store import CompanyStore
from .execution_integrity import execution_block_reason
from .metered_router import MeteredRouter
from .text_fold import fold


AskFn = Callable[..., dict[str, Any]]


def call_ask(ask_fn: AskFn, prompt: str, *, skill_id: str | None = None) -> dict[str, Any]:
    try:
        return ask_fn(prompt, skill_id=skill_id)
    except TypeError:
        return ask_fn(prompt)


_ASK_WAITS = (15.0, 45.0)


def _ask_patiently(ask_fn: AskFn, prompt: str, *, skill_id: str | None = None) -> dict[str, Any]:
    """Ask again when the model is busy. One failed department must not end the whole run."""
    from .model_router import is_busy_error

    for wait in (*_ASK_WAITS, None):
        try:
            return call_ask(ask_fn, prompt, skill_id=skill_id)
        except Exception as exc:  # noqa: BLE001 - the reason is stored on the department
            if wait is None or not is_busy_error(exc):
                return {"answer": "", "blockedReason": "The AI model was busy or did not answer. Try again later."}
            time.sleep(wait)
    raise AssertionError("unreachable")


_HONEST_RULE = (
    "Do not name made-up competitors, sources, customers, or survey results. A figure that the objective or a source you "
    "read does not give is an estimate: call it an estimate and say how the owner can check it. "
)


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


BUDGET_REASON = "The monthly AI budget of this company is used up."


def budget_block(workspace: Any, company_id: str) -> str | None:
    """Why the company may not start another model call, or None. The company is read again so a new cap counts at once."""
    company = CompanyStore(workspace).get(company_id) or {}
    published = (company.get("customization") or {}).get("published") or {}
    from .cost_ledger import CostLedger
    from .employee_config import _budget

    budget = _budget((published.get("rules") or {}).get("monthlyBudgetUsd"))
    if budget is None:
        return None
    return BUDGET_REASON if CostLedger(workspace).month_spent(company_id=company_id) >= budget else None


def _with_template_rules(company: dict[str, Any]) -> list[dict[str, Any]]:
    """Departments with the draft rules of their template, so a company created before a rule existed follows it too."""
    from .company_templates import get_company_template

    template = get_company_template(str(company.get("templateId") or "")) or {}
    specs = {str(item.get("key")): item for item in template.get("departments") or []}
    rows = []
    for dept in company.get("departments") or []:
        spec = specs.get(str(dept.get("key"))) or {}
        rows.append({**dept, **{key: spec[key] for key in ("checks", "drafts", "schedules") if spec.get(key)}})
    return rows


def _duties(dept: dict[str, Any]) -> str:
    return "; ".join(str(item) for item in dept.get("responsibilities") or [] if str(item).strip())


def split_plan(
    answer: str, departments: list[dict[str, Any]]
) -> tuple[str, dict[str, list[str]], dict[str, str]]:
    """Separate the CEO's readable plan from its done criteria and from the departments it leaves out, with the reason."""
    text = str(answer or "")
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S) or re.search(
        r"(\{\s*\"(?:criteria|skip)\".*\})\s*$", text, re.S
    )
    if not match:
        return text.strip(), {}, {}
    # The block is for the program, so the owner never sees it, not even a broken one.
    plan = (text[: match.start()] + text[match.end() :]).strip()
    block: dict[str, Any] = {}
    for ending in ("", "}", "}}"):  # Small models sometimes forget the last braces.
        try:
            block = json.loads(match.group(1) + ending)
            break
        except ValueError:
            continue
    rows, left_out = block.get("criteria"), block.get("skip")
    if not isinstance(rows, dict) and not isinstance(left_out, dict):
        return plan, {}, {}
    rows = rows if isinstance(rows, dict) else {}
    left_out = left_out if isinstance(left_out, dict) else {}
    wanted = {fold(name): items for name, items in rows.items() if isinstance(items, list)}
    reasons = {fold(name): " ".join(str(reason or "").split())[:300] for name, reason in left_out.items()}
    found: dict[str, list[str]] = {}
    skipped: dict[str, str] = {}
    for dept in departments:
        name = str(dept.get("name") or "")
        items = wanted.get(fold(name)) or wanted.get(fold(str(dept.get("key") or ""))) or []
        if name and items:
            found[name] = [str(item) for item in items if str(item).strip()][:3]
        elif name and fold(name) in reasons:
            # Checks for a department mean that it has work, so they win over a skip.
            skipped[name] = reasons[fold(name)]
    if len(skipped) >= len(departments):
        skipped = {}
    return plan, found, skipped


def _check_department(
    workspace: Any,
    *,
    goal: str,
    router: Any | None,
    result: dict[str, Any],
    criteria: list[Any],
    scorer: Callable[..., list[dict[str, Any]]] | None,
    facts: str | None = None,
    issue: str | None = None,
) -> dict[str, Any]:
    from .run_checker import check_run, criteria_list

    run = {
        "goal": goal,
        "answer": str(result.get("answer") or ""),
        "toolTrace": result.get("toolsUsed") or [],
        "postIds": result.get("postIds") or [],
    }
    if facts is not None:
        run["facts"] = facts
    if issue:
        run["codeIssue"] = issue
    scores = None
    if scorer is not None:
        scores = scorer(run, criteria_list(criteria))
    return check_run(
        workspace,
        run,
        criteria=criteria,
        scores=scores,
        router=None if scores is not None else router,
        must_score=True,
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
    router: Any | None = None,
    facts: str = "",
) -> dict[str, Any]:
    from .company_jobs import touch_lease

    store = CompanyStore(workspace)
    company = store.get(company_id)
    if company is None:
        raise KeyError(company_id)
    store.mark_delegation_running(company_id, delegation_id)
    touch_lease(workspace, delegation_id)
    from .run_checker import made_up_experience, notify_run
    from .run_store import RunStore

    runs = RunStore(workspace)
    parent = runs.create(goal=str(objective.get("title") or ""), sessionId=delegation_id)
    parent["companyId"] = company_id
    parent["longWork"] = True
    runs.save(parent)
    tasks = TaskStore(workspace)
    outputs: list[dict[str, Any]] = []
    grader = router if router is not None else _router_from(ask_fn)
    departments = _with_template_rules(company)
    written: list[dict[str, Any]] = []
    ceo_skill = str((company.get("ceo") or {}).get("skillId") or "") or None

    def ask(prompt: str, skill_id: str | None) -> dict[str, Any]:
        stop = budget_block(workspace, company_id)
        return {"answer": "", "blockedReason": stop} if stop else _ask_patiently(ask_fn, prompt, skill_id=skill_id)

    def working_for(department: str | None) -> None:
        if isinstance(grader, MeteredRouter):
            grader.department = department

    plan = ask(
        (
            f"You are the AI CEO of {company.get('name')}. "
            f"Create a short plan for this objective. Do not claim the work is finished.\n"
            f"{objective.get('title')}\n{objective.get('detail') or ''}\n"
            "Give each department its task in one or two sentences. Do not write posts, messages, scripts, or a department's "
            "result yourself, and do not promise a discount or gift that the owner's data does not have.\n"
            "Write in the language of the objective. End with one JSON code block that gives each department "
            "1 to 3 checks a reader can confirm from its written result alone: "
            '{"criteria":{"Department name":["check"]}}. '
            "Departments may not find live market data, so no check may require competitor prices, surveys, or "
            "statistics. Ask for estimates marked as estimates and a way for the owner to check them. "
            "Every department costs the owner money. When the objective clearly does not need a department, give it no "
            'checks and add it with a short reason: {"criteria":{...},"skip":{"Department name":"reason"}}. '
            "Keep a department when you are not sure, or when another one needs its result. "
            "The departments work in this order:\n"
            + "\n".join(f"- {item.get('name')}" + (f": {_duties(item)}" if _duties(item) else "") for item in departments)
        ),
        ceo_skill,
    )
    _stamp_company(workspace, plan, company_id)
    plan_block = execution_block_reason(plan)
    plan_text, plan_criteria, plan_skips = split_plan(str(plan.get("answer") or ""), departments)
    outputs.append(
        {
            "role": "ceo",
            "title": "AI CEO",
            "skillId": ceo_skill,
            "sessionId": plan.get("sessionId"),
            "answer": plain_math(plan_text)[:4000],
            "blockedReason": plan_block,
        }
    )
    prior = plan_text
    for index, task_id in enumerate(task_ids):
        dept = departments[index] if index < len(departments) else {}
        skill_id = str(dept.get("headSkillId") or "") or None
        name = str(dept.get("name") or "")
        criteria = list((tasks.get(task_id) or {}).get("doneCriteria") or [])
        if name in plan_skips and not criteria:
            tasks.delete(task_id)
            outputs.append(
                {
                    "role": dept.get("key") or name,
                    "title": name,
                    "skillId": skill_id,
                    "answer": plan_skips[name],
                    "blockedReason": None,
                    "skipped": True,
                }
            )
            continue
        if tasks.get(task_id) is None:
            # Skipped before a restart, or deleted by the owner.
            continue
        working_for(name)
        tasks.update(task_id, status="active")
        if not criteria:
            checks = [str(item) for item in dept.get("checks") or []]
            criteria = [*(plan_criteria.get(name) or [])[: 3 - len(checks)], *checks]
            if criteria:
                tasks.update(task_id, done_criteria=criteria)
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
            + (f"Your department's work: {_duties(dept)}\n" if _duties(dept) else "")
            + f"CEO plan:\n{prior or 'No CEO plan was returned.'}\n"
            "Do only your own department's work. The other departments do theirs, so do not repeat or continue it. "
            "Return a concrete work product. Do not publish, message customers, or spend money. "
            "Those actions stay blocked until a human approves them and a connected channel accepts them. "
            + _HONEST_RULE
            + "Write in the language of the objective. Do not mention tool names, IDs, or JSON. Write sums as plain text, not LaTeX."
            + (f"\n{FORMAT_RULE}" if dept.get("drafts") else "")
            + (
                "\nThese posts are written, and no others exist. Call each one by its number:\n" + draft_list(written)
                if written
                else ""
            )
            + ("\nThe result is done when:\n" + "\n".join(f"- {item}" for item in criteria) if criteria else "")
        )
        def issue(answer: dict[str, Any]) -> str | None:
            text = str(answer.get("answer") or "")
            if not text.strip():
                return None
            if dept.get("drafts"):
                return drafts_problem(text)
            return schedule_problem(text, written) if dept.get("schedules") else None

        result = ask(prompt, skill_id)
        _stamp_company(workspace, result, company_id)
        touch_lease(workspace, delegation_id)
        blocked = execution_block_reason(result) or plan_block
        checked = _check_department(
            workspace,
            goal=str(objective.get("title") or ""),
            # A blocked result goes to a person, so grading it would only cost money.
            router=None if blocked else grader,
            result=result,
            criteria=criteria,
            scorer=scorer,
            facts=facts if dept.get("checks") else None,
            issue=issue(result),
        )
        attempts = 0
        # Without a grade there is nothing to fix, so a person looks at it instead of paying for a rerun.
        while not blocked and not checked["passed"] and checked.get("graded") and attempts < 2 and not budget_block(workspace, company_id):
            attempts += 1
            fix = checked.get("reason") or "The result is not done yet."
            result = _ask_patiently(
                ask_fn,
                prompt
                + f"\nYour previous result:\n{str(result.get('answer') or '')[:6000]}\n"
                + f"\nThe previous result is not done. Fix this:\n{fix}\n"
                + "Give the complete result again with the fix in it, not only the part you changed.",
                skill_id=skill_id,
            )
            _stamp_company(workspace, result, company_id)
            blocked = execution_block_reason(result) or plan_block
            checked = _check_department(
                workspace,
                goal=str(objective.get("title") or ""),
                router=grader,
                result=result,
                criteria=criteria,
                scorer=scorer,
                facts=facts if dept.get("checks") else None,
                issue=issue(result),
            )
        answer = plain_math(str(result.get("answer") or ""))
        drafts: list[dict[str, Any]] = []
        if dept.get("drafts"):
            written = read_drafts(answer)
            title = str(objective.get("title") or "")
            # Only a post without made-up claims may go to the approval list. The others stay in the report.
            drafts = [
                item
                for item in written
                if not unsupported_claims(item["text"], f"{title} {facts}")
                and not shows_private_figures(item["text"])
                and not made_up_experience({"goal": title, "facts": facts, "answer": item["text"]})
            ]
        if not checked["passed"]:
            unproven = checked.get("reason") if checked.get("graded") else "The result could not be checked. Please review it."
            blocked = blocked or unproven or "A done criterion is missing."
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
                "answer": answer[:8000 if dept.get("drafts") else 4000],
                "blockedReason": blocked,
                **({"drafts": drafts, "draftsFor": dept["drafts"]} if drafts else {}),
            }
        )
        if answer:
            prior = f"{prior}\n\n{dept.get('name')}: {answer[:1200]}"

    working_for(None)
    review = ask(
        (
            f"You are the AI CEO of {company.get('name')}. Review the department results. "
            "Say what is done, what is blocked, and what still needs a human approval. "
            "Do not claim a public post or customer message was sent. "
            + _HONEST_RULE
            + "Do not say a survey or research was done when the results only give estimates.\n"
            + "\n\n".join(
                f"## {item['title']}\n{'Not needed for this objective. ' if item.get('skipped') else ''}{item.get('answer') or ''}"
                for item in outputs
            )
        ),
        ceo_skill,
    )
    _stamp_company(workspace, review, company_id)
    review_block = execution_block_reason(review)
    outputs.append(
        {
            "role": "ceo-review",
            "title": "AI CEO review",
            "skillId": ceo_skill,
            "sessionId": review.get("sessionId"),
            "answer": plain_math(str(review.get("answer") or ""))[:4000],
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
            f"{item.get('title')}\n{item.get('answer') or ''}".strip() for item in outputs if not item.get("skipped")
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
