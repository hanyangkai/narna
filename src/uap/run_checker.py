"""Check a run against its done criteria before it can be marked done."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from .text_fold import fold

DEFAULT_CRITERION = "The result answers the request."


def criteria_list(criteria: list[Any] | None) -> list[str]:
    rows = [str(item).strip() for item in (criteria or []) if str(item).strip()]
    return rows or [DEFAULT_CRITERION]


def _trace(run: dict[str, Any]) -> list[dict[str, Any]]:
    rows = run.get("toolTrace") or run.get("toolsUsed") or []
    return [item for item in rows if isinstance(item, dict)]


_SOURCE_TOOLS = ("web_", "browser_", "read_url", "http_request", "knowledge_search", "drive_", "docs_", "sheets_", "excel_")
_RESEARCH_RE = re.compile(
    r"(?<!chua )(?<!se )(?<!can )\bda (?:khao sat|nghien cuu|thu thap|tham khao) .{0,40}(?:doi thu|thi truong|shop)|"
    r"ket qua khao sat|theo khao sat|"
    r"(?:doi thu|competitor) \d+ ?\(?.{0,4}(?:shop|brand) [a-e]\b|"
    r"\b(?:we|i) (?:have )?(?:surveyed|researched|interviewed)|survey results"
)


def used_a_source(run: dict[str, Any]) -> bool:
    """True when a step in this run really read something outside the model."""
    return any(
        str(item.get("tool") or "").startswith(_SOURCE_TOOLS) and (item.get("result") or {}).get("ok") is True
        for item in _trace(run)
        if isinstance(item.get("result"), dict)
    )


def unsourced_research(run: dict[str, Any]) -> bool:
    """The answer says research was done, but no step read a source."""
    return bool(_RESEARCH_RE.search(fold(str(run.get("answer") or "")))) and not used_a_source(run)


def code_check(run: dict[str, Any]) -> str | None:
    """Return why the run fails a code check, or None when the code checks pass."""
    answer = str(run.get("answer") or "").strip()
    if not answer:
        return "The run has no result."
    for item in _trace(run):
        result = item.get("result")
        if isinstance(result, dict) and result.get("code") == "no_results":
            continue  # An empty search is an answer. The result has to say so.
        if isinstance(result, dict) and result.get("ok") is False and not result.get("needsApproval"):
            return f"Tool {item.get('tool') or 'call'} did not succeed."
    return None


_NO_ANSWER_RE = re.compile(
    r"(?:chua co|khong co|khong tim thay)(?: \w+){0,4} (?:thong tin|du lieu|cau tra loi)|"
    r"(?:don't|do not) have (?:the |any |enough )?(?:information|data)|"
    r"(?:unable to|cannot|can't) (?:help|answer|complete)"
)


def is_non_answer(answer: str) -> bool:
    """A short reply that only says there is no information is not finished work."""
    text = fold(answer)
    return len(text) < 240 and bool(_NO_ANSWER_RE.search(text))


_USED_IT_RE = re.compile(r"(?<!khong viet )(?<!['\"“‘])\bminh (?:da |dang )?(?:dung|xai) (?:thu|thuc te|roi|thay|duoc|qua|em)\b")


def made_up_experience(run: dict[str, Any]) -> bool:
    """A draft that says "I used it" although the owner never said so. Buyers would read a false review."""
    known = fold(f"{run.get('goal') or ''} {run.get('facts') or ''}")
    return bool(_USED_IT_RE.search(fold(run.get("answer") or ""))) and not _USED_IT_RE.search(known)


def _words(text: str) -> str:
    return " " + " ".join(re.findall(r"\w+", fold(text))) + " "


def evidence_exists(workspace: Path, run: dict[str, Any], evidence: str) -> bool:
    text = str(evidence or "").strip()
    if not text:
        return False
    trace = _trace(run)
    if text.startswith("step:"):
        try:
            index = int(text.split(":", 1)[1])
        except ValueError:
            return False
        return 0 <= index < len(trace)
    if text.startswith("tool:"):
        name = text.split(":", 1)[1]
        return any(str(item.get("tool") or "") == name for item in trace)
    if text.startswith("file:") or text.startswith("path:"):
        rel = text.split(":", 1)[1].lstrip("/")
        if not rel or ".." in Path(rel).parts:
            return False
        path = (workspace / rel).resolve()
        try:
            path.relative_to(workspace.resolve())
        except ValueError:
            return False
        if not path.is_file():
            return False
        try:
            path.read_text(encoding="utf-8")
        except Exception:
            return False
        return True
    if text.startswith("answer:"):
        # Graders copy the words but not the Markdown marks, and join two places with "...".
        answer = _words(str(run.get("answer") or ""))
        parts = [_words(part) for part in re.split(r"\.{3}|…|\[\.+\]", text.split(":", 1)[1])]
        parts = [part for part in parts if part.strip()]
        return sum(len(part) for part in parts) >= 8 and all(f" {part.strip()} " in answer for part in parts)
    if text.startswith("post:"):
        post_id = text.split(":", 1)[1].strip()
        known = {str(item) for item in (run.get("postIds") or []) if str(item).strip()}
        return bool(post_id) and post_id in known
    return False


def _json_object(text: str) -> dict[str, Any]:
    """Read one JSON object, also when the model wraps it in a code fence or a sentence."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return {}
    try:
        payload = json.loads(text[start : end + 1])
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


# A finished result should not wait for a person only because the grader was busy or replied in prose.
_GRADE_WAITS = (20.0,)


def score_with_model(router: Any, run: dict[str, Any], criteria: list[str]) -> list[dict[str, Any]]:
    """Ask the router to score each criterion. A bad reply scores nothing."""
    numbered = [{"n": index + 1, "criterion": item} for index, item in enumerate(criteria)]
    prompt = (
        "You check another agent's work. Score each criterion strictly. "
        "An apology, a plan to do it later, or a reply without the requested content fails. "
        "Reply with JSON only: "
        '{"results":[{"n":1,"passed":true,"evidence":"answer:exact words from the answer","fix":""}]}. '
        "Evidence must be answer:EXACT WORDS copied from the answer, step:N, tool:NAME, file:PATH, path:PATH, "
        "or post:ID from this run. When passed is false, fix says in one sentence what is missing, "
        "in the language of the answer.\n"
        f"Request: {str(run.get('goal') or '')[:800]}\n"
        f"Criteria: {json.dumps(numbered, ensure_ascii=False)}\n"
        + (
            f"Facts the owner gave. A product claim that is not in them is made up:\n{str(run.get('facts'))[:6000]}\n"
            if run.get("facts")
            else ""
        )
        + f"Answer: {str(run.get('answer') or '')[:6000]}\n"
        f"Tools: {json.dumps(_trace(run), ensure_ascii=False)[:4000]}"
    )
    rows: Any = None
    for wait in (*_GRADE_WAITS, None):
        busy = False
        try:
            result = router.complete(messages=[{"role": "user", "content": prompt}], task="reason")
            rows = _json_object(str(getattr(result, "content", "") or "")).get("results")
        except Exception as exc:  # noqa: BLE001 - no grade means a person reviews the result
            from .model_router import is_busy_error

            busy = is_busy_error(exc)
            if not busy:
                return []
        if isinstance(rows, list) and rows:
            break
        if wait is None:
            return []
        if busy:
            time.sleep(wait)
    scored: list[dict[str, Any]] = []
    for item in rows if isinstance(rows, list) else []:
        if not isinstance(item, dict):
            continue
        number = item.get("n")
        if isinstance(number, int) and 1 <= number <= len(criteria):
            item = {**item, "criterion": criteria[number - 1]}
        scored.append(item)
    return scored


def check_run(
    workspace: str | Path,
    run: dict[str, Any],
    *,
    criteria: list[Any] | None = None,
    scores: list[dict[str, Any]] | None = None,
    router: Any | None = None,
    must_score: bool = False,
) -> dict[str, Any]:
    """Return per-criterion results. Missing criteria or bad evidence fail the check.

    With must_score, the default criterion is scored too instead of passing on any text.
    """
    root = Path(workspace)
    declared = [str(item).strip() for item in (criteria or []) if str(item).strip()]
    wanted = criteria_list(declared)
    code_reason = code_check(run)
    if code_reason is None and must_score and is_non_answer(str(run.get("answer") or "")):
        code_reason = "The result says there is no information instead of doing the work."
    if code_reason is None and must_score and unsourced_research(run):
        code_reason = (
            "The result says research was done, but no source was read. Remove made-up competitors and survey claims. "
            "Mark every market figure as an estimate the owner has to check, and say how to check it."
        )
    if code_reason is None and run.get("codeIssue"):
        code_reason = str(run["codeIssue"])
    if code_reason is None and "facts" in run and made_up_experience(run):
        code_reason = (
            "The draft says the writer used the product, but the owner did not say so. "
            "Remove it and leave [chủ điền trải nghiệm thật] in its place."
        )
    if code_reason is None and "facts" in run:
        from .company_drafts import unsupported_claims

        claims = unsupported_claims(str(run.get("answer") or ""), f"{run.get('goal') or ''} {run.get('facts') or ''}")
        if claims:
            code_reason = (
                f"The draft says things about the product or an offer that the owner did not give: {'; '.join(claims[:8])}. "
                "Remove them, or leave [chủ điền đặc điểm] in their place. Do not replace them with other praise."
            )
    scored = list(scores) if scores is not None else None
    if scored is None and (declared or must_score) and router is not None and code_reason is None:
        scored = score_with_model(router, run, wanted)
    by_name = {str(item.get("criterion") or ""): item for item in (scored or []) if isinstance(item, dict)}
    results: list[dict[str, Any]] = []
    for criterion in wanted:
        if code_reason:
            results.append(
                {
                    "criterion": criterion,
                    "passed": False,
                    "evidence": "",
                    "fix": code_reason,
                }
            )
            continue
        if not declared and scored is None and not must_score:
            results.append(
                {
                    "criterion": criterion,
                    "passed": True,
                    "evidence": "answer",
                    "fix": "",
                }
            )
            continue
        score = by_name.get(criterion)
        if score is None:
            results.append(
                {
                    "criterion": criterion,
                    "passed": False,
                    "evidence": "",
                    "fix": "This criterion was not scored.",
                }
            )
            continue
        evidence = str(score.get("evidence") or "")
        passed = bool(score.get("passed")) and evidence_exists(root, run, evidence)
        results.append(
            {
                "criterion": criterion,
                "passed": passed,
                "evidence": evidence,
                "fix": "" if passed else str(score.get("fix") or "Evidence must point to a real step, file, path, or post."),
            }
        )
    missing = [item["criterion"] for item in results if not item["passed"]]
    return {
        "graded": bool(code_reason or scored or (not declared and not must_score)),
        "passed": not missing,
        "status": "passed" if not missing else "failed",
        "results": results,
        "items": results,
        "reason": "" if not missing else code_reason or "Missing or unproven: " + "; ".join(missing),
    }


def notify_run(workspace: str | Path, run: dict[str, Any]) -> None:
    """Store a title and link. Do not copy customer content into the notice."""
    status = str(run.get("status") or "")
    if status == "done":
        long_work = bool(run.get("toolTrace") or run.get("companyId") or run.get("longWork"))
        if not long_work:
            return
    elif status not in {"waiting_approval", "failed", "needs_human"}:
        return
    titles = {
        "waiting_approval": "A decision is needed",
        "failed": "A run failed",
        "needs_human": "A run needs a person",
        "done": "A long run finished",
    }
    title = titles.get(status)
    if not title:
        return
    run_id = str(run.get("runId") or "")
    ref = f"/runs/{run_id}" if run_id else "/runs"
    from .workspace_ops import NotificationStore

    NotificationStore(workspace).add(kind=status, text=title, ref=ref)
    prefs_path = Path(workspace) / ".uap" / "notification-prefs.json"
    if not prefs_path.is_file():
        return
    try:
        prefs = json.loads(prefs_path.read_text(encoding="utf-8"))
    except Exception:
        return
    channel = str((prefs or {}).get("channel") or "").strip().lower()
    target = str((prefs or {}).get("deliverTo") or "").strip()
    if channel not in {"email", "telegram", "whatsapp", "zalo"} or not target:
        return
    text = f"{title}\n{ref}"
    if channel == "zalo":
        name = Path(workspace).name
        if not name.startswith("org_"):
            return
        try:
            from app.owner_notify import deliver_zalo
        except Exception:
            return
        deliver_zalo(int(name[4:]), target, text)
        return
    from .job_delivery import deliver_job_result

    deliver_job_result(
        channel=channel,
        deliver_to=target,
        out={"answer": text},
        job_id=run_id,
    )
