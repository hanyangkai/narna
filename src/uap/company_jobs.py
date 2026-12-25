"""Resume company delegations that were interrupted after the page closed."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

from .atomic_file import write_text_atomic
from .company_store import CompanyStore

AskFn = Callable[..., dict[str, Any]]
STALE_SEC = 900


def _lease_path(workspace: Path, delegation_id: str) -> Path:
    root = workspace / ".uap" / "company-jobs"
    root.mkdir(parents=True, exist_ok=True)
    safe = "".join(ch for ch in delegation_id if ch.isalnum() or ch in "-_")[:80]
    return root / f"{safe}.json"


def touch_lease(workspace: str | Path, delegation_id: str) -> None:
    path = _lease_path(Path(workspace), delegation_id)
    write_text_atomic(path, json.dumps({"delegationId": delegation_id, "heartbeat": time.time()}) + "\n", encoding="utf-8")


def clear_lease(workspace: str | Path, delegation_id: str) -> None:
    path = _lease_path(Path(workspace), delegation_id)
    if path.exists():
        path.unlink()


def lease_fresh(workspace: str | Path, delegation_id: str, *, stale_sec: int = STALE_SEC) -> bool:
    path = _lease_path(Path(workspace), delegation_id)
    if not path.exists():
        return False
    try:
        row = json.loads(path.read_text(encoding="utf-8"))
        heartbeat = float(row.get("heartbeat") or 0)
    except Exception:
        return False
    return (time.time() - heartbeat) < stale_sec


def resume_company_jobs(
    workspace: str | Path,
    ask_fn: AskFn,
    *,
    stale_sec: int = STALE_SEC,
    runner: Callable[..., Any] | None = None,
    router: Any | None = None,
) -> list[str]:
    from .company_execution import execute_company_objective

    root = Path(workspace)
    store = CompanyStore(root)
    resumed: list[str] = []
    for company in store.list_companies():
        company_id = str(company.get("companyId") or "")
        objectives = {str(item.get("objectiveId")): item for item in company.get("objectives") or []}
        for delegation in company.get("delegations") or []:
            status = str(delegation.get("status") or "")
            if status not in {"delegated", "running"}:
                continue
            delegation_id = str(delegation.get("delegationId") or "")
            if not delegation_id or lease_fresh(root, delegation_id, stale_sec=stale_sec):
                continue
            objective = objectives.get(str(delegation.get("objectiveId") or ""))
            task_ids = [str(item) for item in (delegation.get("taskIds") or [])]
            if not objective or not task_ids:
                continue
            touch_lease(root, delegation_id)
            store.mark_delegation_running(company_id, delegation_id)
            if runner is not None:
                runner(
                    company_id=company_id,
                    objective=objective,
                    task_ids=task_ids,
                    delegation_id=delegation_id,
                )
            else:
                execute_company_objective(
                    root,
                    company_id,
                    objective=objective,
                    task_ids=task_ids,
                    delegation_id=delegation_id,
                    ask_fn=ask_fn,
                    router=router,
                )
            clear_lease(root, delegation_id)
            resumed.append(delegation_id)
    return resumed
