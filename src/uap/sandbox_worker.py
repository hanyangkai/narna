"""Run one sandbox job inside a single tenant workspace."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any


def job_router() -> Any:
    from .hosted_free import hosted_free_router
    from .model_router import ModelRouter

    key = (os.environ.get("UAP_JOB_LLM_KEY") or "").strip()
    if key:
        provider = (os.environ.get("UAP_JOB_LLM_PROVIDER") or "openrouter").strip().lower() or "openrouter"
        model = (os.environ.get("UAP_JOB_LLM_MODEL") or "").strip()
        models = {"cheap": model, "reason": model, "challenge": model} if model else None
        return ModelRouter(
            provider=provider,
            api_key=key,
            base_url=(os.environ.get("UAP_JOB_LLM_BASE_URL") or "").strip() or None,
            models=models,
        )
    hosted = hosted_free_router()
    if hosted is not None:
        return hosted
    return ModelRouter(provider="mock")


def run_job(workspace: str | Path, payload: dict[str, Any], *, router: Any = None) -> dict[str, Any]:
    from .metered_router import MeteredRouter
    from .narna_agent import NarnaAgent

    root = Path(workspace)
    previous = os.environ.get("NARNA_SOCIAL_OUTBOX_WAIT")
    os.environ["NARNA_SOCIAL_OUTBOX_WAIT"] = "1"
    try:
        kind = str(payload.get("kind") or "")
        active = router or job_router()
        tenant_id = str(payload.get("tenantId") or root.name)
        if kind == "company":
            return _run_company(root, payload, router=active, tenant_id=tenant_id)
        if kind == "ask-jobs":
            agent = NarnaAgent(workspace=root, tenant_id=tenant_id, router=MeteredRouter(active, root, kind="job"))
            ran = agent.run_due_jobs(limit=int(payload.get("limit") or 3), files=payload.get("files") or None)
            return {"ok": True, "kind": kind, "ran": len(ran), "jobs": [{"jobId": row.get("jobId")} for row in ran]}
        raise ValueError(f"unknown sandbox job kind: {kind}")
    finally:
        if previous is None:
            os.environ.pop("NARNA_SOCIAL_OUTBOX_WAIT", None)
        else:
            os.environ["NARNA_SOCIAL_OUTBOX_WAIT"] = previous


def _run_company(root: Path, payload: dict[str, Any], *, router: Any, tenant_id: str) -> dict[str, Any]:
    from .company_execution import execute_company_objective
    from .metered_router import MeteredRouter
    from .narna_agent import NarnaAgent

    router = MeteredRouter(
        router,
        root,
        kind="company",
        company_id=str(payload.get("companyId") or "") or None,
        session_id=str(payload.get("delegationId") or "") or None,
    )
    files = payload.get("files") if isinstance(payload.get("files"), list) else None
    principal = str(payload.get("principal") or "") or None

    def ask_fn(prompt: str, skill_id: str | None = None) -> dict[str, Any]:
        worker = NarnaAgent(workspace=root, tenant_id=tenant_id, router=router)
        return worker.ask(
            prompt,
            channel="company-ceo",
            capture_skill=False,
            principal=principal,
            skill_id=skill_id,
            files=files,
        )

    finished = execute_company_objective(
        root,
        str(payload.get("companyId") or ""),
        objective=dict(payload.get("objective") or {}),
        task_ids=[str(item) for item in (payload.get("taskIds") or [])],
        delegation_id=str(payload.get("delegationId") or ""),
        ask_fn=ask_fn,
        router=router,
        facts="\n\n".join(
            str(row.get("text") or "")
            for row in files or []
            if str(row.get("name") or "").startswith(("marketing-facts:", "social-business:"))
        ),
    )
    return {"ok": True, "kind": "company", "delegation": finished}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one NARNA tenant sandbox job")
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--job", required=True)
    args = parser.parse_args(argv)
    workspace = Path(args.workspace)
    job_path = Path(args.job)
    payload = json.loads(job_path.read_text(encoding="utf-8"))
    try:
        result = run_job(workspace, payload)
    except Exception as exc:
        result = {"ok": False, "error": str(exc)[:500]}
    result_path = job_path.with_name(job_path.stem + ".result.json")
    result_path.write_text(json.dumps(result, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
