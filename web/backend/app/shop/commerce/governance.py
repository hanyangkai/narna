"""Classify commerce operations and persist approvals + audit history."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..models import Shop
from .models import CommerceApproval, CommerceAudit
from .sdk import APPROVAL, PREPARE, READ, RESTRICTED
from .util import dumps, iso, loads

CONSEQUENTIAL = {
    "publish": APPROVAL,
    "send_message": APPROVAL,
    "change_price": APPROVAL,
    "modify_inventory": APPROVAL,
    "launch_ads": APPROVAL,
    "refund": APPROVAL,
    "cancel_order": APPROVAL,
    "generate_content": PREPARE,
    "draft_listing": PREPARE,
    "read": READ,
}

RESTRICTED_ACTIONS = {
    "export_credentials", "bypass_oauth", "scrape_private", "unofficial_automation",
}


def classify(action: str) -> str:
    if action in RESTRICTED_ACTIONS:
        return RESTRICTED
    return CONSEQUENTIAL.get(action, READ)


def audit(db: Session, shop: Shop, action: str, target: str = "", detail: dict[str, Any] | None = None,
          actor: str = "owner") -> CommerceAudit:
    row = CommerceAudit(
        shop_id=shop.id, org_id=shop.org_id, actor=actor, action=action,
        classification=classify(action), target=target, detail_json=dumps(detail or {}),
    )
    db.add(row)
    db.flush()
    return row


def request_approval(db: Session, shop: Shop, kind: str, target_type: str, target_id: int,
                     payload: dict[str, Any], actor: str = "owner") -> CommerceApproval:
    row = CommerceApproval(
        shop_id=shop.id, kind=kind, target_type=target_type, target_id=target_id,
        payload_json=dumps(payload), requested_by=actor, status="pending",
    )
    db.add(row)
    db.flush()
    from .governance_bridge import score_action
    scored = score_action(kind, shop_id=shop.id, evidence=[f"{target_type}:{target_id}"])
    audit(db, shop, kind if kind in CONSEQUENTIAL else "publish", f"{target_type}:{target_id}",
          {"approval_id": row.id, "kind": kind, "adqa": scored}, actor)
    return row


def decide(db: Session, shop: Shop, approval_id: int, approve: bool, note: str = "",
           actor: str = "owner") -> CommerceApproval:
    row = db.get(CommerceApproval, approval_id)
    if row is None or row.shop_id != shop.id:
        raise LookupError("approval")
    if row.status != "pending":
        raise ValueError("already_decided")
    row.status = "approved" if approve else "rejected"
    row.decided_by = actor
    row.decision_note = note
    row.decided_at = datetime.now(timezone.utc)
    audit(db, shop, "approval_decision", f"approval:{row.id}",
          {"approved": approve, "kind": row.kind}, actor)
    from .governance_bridge import remember_decision
    remember_decision(org_id=shop.org_id, shop_id=shop.id, action=row.kind, approved=approve, note=note)
    return row


def approval_dict(row: CommerceApproval) -> dict[str, Any]:
    return {
        "id": row.id, "kind": row.kind, "target_type": row.target_type, "target_id": row.target_id,
        "payload": loads(row.payload_json, {}), "status": row.status, "requested_by": row.requested_by,
        "decided_by": row.decided_by, "decision_note": row.decision_note,
        "created_at": iso(row.created_at), "decided_at": iso(row.decided_at),
    }


def list_approvals(db: Session, shop: Shop, status: str | None = None) -> list[dict[str, Any]]:
    q = db.query(CommerceApproval).filter(CommerceApproval.shop_id == shop.id)
    if status:
        q = q.filter(CommerceApproval.status == status)
    return [approval_dict(r) for r in q.order_by(CommerceApproval.id.desc()).limit(100)]


def list_audit(db: Session, shop: Shop) -> list[dict[str, Any]]:
    rows = (db.query(CommerceAudit).filter(CommerceAudit.shop_id == shop.id)
            .order_by(CommerceAudit.id.desc()).limit(100).all())
    return [{
        "id": r.id, "actor": r.actor, "action": r.action, "classification": r.classification,
        "target": r.target, "detail": loads(r.detail_json, {}), "created_at": iso(r.created_at),
    } for r in rows]
