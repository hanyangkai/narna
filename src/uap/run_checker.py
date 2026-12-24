"""Check a run against its done criteria before it can be marked done."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_CRITERION = "The result answers the request."


def criteria_list(criteria: list[Any] | None) -> list[str]:
    rows = [str(item).strip() for item in (criteria or []) if str(item).strip()]
    return rows or [DEFAULT_CRITERION]


def _trace(run: dict[str, Any]) -> list[dict[str, Any]]:
    rows = run.get("toolTrace") or run.get("toolsUsed") or []
    return [item for item in rows if isinstance(item, dict)]


def code_check(run: dict[str, Any]) -> str | None:
    """Return why the run fails a code check, or None when the code checks pass."""
    answer = str(run.get("answer") or "").strip()
    if not answer:
        return "The run has no result."
    for item in _trace(run):
        result = item.get("result")
        if isinstance(result, dict) and result.get("ok") is False and not result.get("needsApproval"):
            return f"Tool {item.get('tool') or 'call'} did not succeed."
    return None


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
    if text.startswith("post:"):
        post_id = text.split(":", 1)[1].strip()
        known = {str(item) for item in (run.get("postIds") or []) if str(item).strip()}
        return bool(post_id) and post_id in known
    return False


def score_with_model(router: Any, run: dict[str, Any], criteria: list[str]) -> list[dict[str, Any]]:
    """Ask the router to score each criterion. A bad reply scores nothing."""
    prompt = (
        "Score each criterion. Reply with JSON only: "
        '{"results":[{"criterion":"","passed":true,"evidence":"step:0","fix":""}]}. '
        "Evidence must be step:N, tool:NAME, file:PATH, path:PATH, or post:ID from this run.\n"
        f"Criteria: {json.dumps(criteria, ensure_ascii=False)}\n"
        f"Answer: {str(run.get('answer') or '')[:2000]}\n"
        f"Tools: {json.dumps(_trace(run), ensure_ascii=False)[:4000]}"
    )
    try:
        result = router.complete(messages=[{"role": "user", "content": prompt}], task="reason")
        payload = json.loads(str(getattr(result, "content", "") or ""))
    except Exception:
        return []
    rows = payload.get("results") if isinstance(payload, dict) else None
    return [item for item in (rows or []) if isinstance(item, dict)]


def check_run(
    workspace: str | Path,
    run: dict[str, Any],
    *,
    criteria: list[Any] | None = None,
    scores: list[dict[str, Any]] | None = None,
    router: Any | None = None,
) -> dict[str, Any]:
    """Return per-criterion results. Missing criteria or bad evidence fail the check."""
    root = Path(workspace)
    declared = [str(item).strip() for item in (criteria or []) if str(item).strip()]
    wanted = criteria_list(declared)
    code_reason = code_check(run)
    scored = list(scores) if scores is not None else None
    if scored is None and declared and router is not None and code_reason is None:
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
        if not declared and scored is None:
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
        "passed": not missing,
        "status": "passed" if not missing else "failed",
        "results": results,
        "items": results,
        "reason": "" if not missing else "Missing or unproven: " + "; ".join(missing),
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
