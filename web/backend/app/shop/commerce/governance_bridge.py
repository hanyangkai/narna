"""Record commerce decisions on the core ADQA path when the runtime is importable.

The shop approval still gates execution. This bridge does not approve or execute anything.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger("nana-shop.commerce")


def _ensure_uap() -> None:
    src = Path(__file__).resolve().parents[5] / "src"
    if src.is_dir() and str(src) not in sys.path:
        sys.path.insert(0, str(src))


def score_action(action: str, *, shop_id: int, evidence: list[str]) -> dict[str, Any]:
    try:
        _ensure_uap()
        from uap.adqa import ADQAEngine
    except Exception as exc:  # noqa: BLE001
        logger.info("ADQA bridge unavailable: %s", exc)
        return {"available": False, "reason": "adqa_unavailable"}
    try:
        result = ADQAEngine().check_proposed(
            action=action,
            provider="narna-commerce",
            evidence_present=evidence,
            context={"shopId": shop_id, "surface": "commerce"},
            question=action,
            persist=False,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("ADQA bridge failed")
        return {"available": False, "reason": str(exc)[:200]}
    adqa = result.get("adqa") if isinstance(result, dict) else None
    decision = None
    if isinstance(adqa, dict):
        decision = adqa.get("decision") or adqa.get("guardian")
    if decision is None and isinstance(result, dict):
        decision = result.get("decision")
    return {
        "available": True,
        "action": action,
        "decision": decision,
        "dqs": (adqa or {}).get("dqs") if isinstance(adqa, dict) else result.get("dqs") if isinstance(result, dict) else None,
    }


def remember_decision(*, org_id: int, shop_id: int, action: str, approved: bool, note: str) -> dict[str, Any]:
    """Write the approval outcome to Decision Memory when the core runtime is importable."""
    import os

    try:
        _ensure_uap()
        from uap.decision_memory import DecisionMemory
    except Exception as exc:  # noqa: BLE001
        logger.info("Decision Memory bridge unavailable: %s", exc)
        return {"available": False, "reason": "decision_memory_unavailable"}
    workspace = (os.environ.get("UAP_TENANT_ROOT") or os.environ.get("NARNA_HOME") or "").strip()
    if not workspace:
        workspace = str(Path.home() / ".narna")
    try:
        row = DecisionMemory(workspace, tenant_id=str(org_id)).record(
            action=action,
            context={"shopId": shop_id, "surface": "commerce", "note": note},
            reasoning=["commerce approval"],
            provider="narna-commerce",
            decision="approved" if approved else "rejected",
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Decision Memory bridge failed")
        return {"available": False, "reason": str(exc)[:200]}
    return {"available": True, "decisionId": row.get("decisionId")}
