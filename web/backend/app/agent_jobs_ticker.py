"""Background ticker — run due Ask agent jobs across all tenant workspaces."""

from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger("uap-cloud.jobs")


def _interval_sec() -> int:
    try:
        return max(60, int(os.environ.get("UAP_AGENT_JOBS_TICK_SEC", "60")))
    except Exception:
        return 60


def _enabled() -> bool:
    return os.environ.get("UAP_AGENT_JOBS_TICKER", "1").strip().lower() not in {
        "0",
        "false",
        "off",
        "no",
    }


def tick_all_tenants(*, limit_per_tenant: int = 3) -> dict[str, Any]:
    from uap.company_jobs import resume_company_jobs
    from uap.narna_agent import NarnaAgent
    from uap.tenant_sandbox import run_workspace_job

    from .job_router import llm_override, router_for_tenant_workspace
    from .tenants import cloud_data_root

    root = cloud_data_root()
    summary: dict[str, Any] = {"tenants": 0, "ran": 0, "errors": []}
    if not root.exists():
        return summary
    workspaces: list[Path] = []
    for path in sorted(root.iterdir()):
        if not path.is_dir():
            continue
        if path.name == "guest":
            workspaces.extend(sorted(child for child in path.iterdir() if child.is_dir()))
            continue
        workspaces.append(path)
    for path in workspaces:
        jobs_dir = path / ".uap" / "agent-jobs"
        companies_dir = path / ".uap" / "companies"
        if not jobs_dir.exists() and not companies_dir.exists():
            continue
        summary["tenants"] += 1
        try:
            router = router_for_tenant_workspace(path)
            llm = llm_override(router)

            files: list[dict[str, str]] = []
            if path.name.startswith("org_"):
                try:
                    from .business_context import ask_files_for_org
                    from .database import SessionLocal

                    org_id = int(path.name.split("_", 1)[1])
                    files_db = SessionLocal()
                    try:
                        files = ask_files_for_org(files_db, org_id)
                    finally:
                        files_db.close()
                except Exception:
                    files = []

            def _run_company(**kwargs: Any) -> None:
                from .social_outbox import run_with_outbox

                run_with_outbox(
                    path,
                    lambda: run_workspace_job(
                        path,
                        str(kwargs["delegation_id"]),
                        {
                            "kind": "company",
                            "companyId": kwargs["company_id"],
                            "delegationId": kwargs["delegation_id"],
                            "objective": kwargs["objective"],
                            "taskIds": kwargs["task_ids"],
                            "tenantId": path.name if path.parent.name != "guest" else f"guest:{path.name}",
                            "files": files,
                        },
                        router=router,
                        llm=llm,
                    ),
                )
                if path.name.startswith("org_"):
                    from .draft_queue import queue_run_drafts

                    queue_run_drafts(path, int(path.name.split("_", 1)[1]), str(kwargs["company_id"]), str(kwargs["delegation_id"]))

            resumed = resume_company_jobs(path, lambda *_args, **_kwargs: {}, runner=_run_company)
            summary["ran"] += len(resumed)
            agent = NarnaAgent(workspace=path, tenant_id=path.name, router=router)
            due = agent.jobs.due_jobs()
            if not due:
                continue
            from .social_outbox import run_with_outbox

            ran = run_with_outbox(
                path,
                lambda: run_workspace_job(
                    path,
                    f"ask-{int(time.time())}",
                    {
                        "kind": "ask-jobs",
                        "tenantId": path.name,
                        "limit": limit_per_tenant,
                        "files": files,
                    },
                    router=router,
                    llm=llm,
                ),
            )
            summary["ran"] += int(ran.get("ran") or 0)
        except Exception as e:
            logger.warning("jobs tick failed tenant=%s err=%s", path.name, e)
            summary["errors"].append({"tenant": path.name, "error": str(e)})
    return summary


def start_jobs_ticker() -> None:
    if not _enabled():
        logger.info("agent jobs ticker disabled")
        return

    def loop() -> None:
        # stagger first tick
        time.sleep(45)
        while True:
            try:
                out = tick_all_tenants()
                if out.get("ran") or out.get("errors"):
                    logger.info("agent jobs tick %s", out)
            except Exception as e:
                logger.warning("agent jobs ticker error: %s", e)
            from .shared_app_links import deliver

            deliver()  # lines that did not reach a Google Sheet at once
            time.sleep(_interval_sec())

    t = threading.Thread(target=loop, name="narna-agent-jobs", daemon=True)
    t.start()
    logger.info("agent jobs ticker started interval=%ss", _interval_sec())
