"""Owner-initiated account deletion (App Store guideline 5.1.1(v)).

Deletes the organization and every row it owns: rows with an ``org_id``, rows hanging off one of
its shops (``shop_id``), and rows that reference those (e.g. messages of a conversation), found by
walking foreign keys. Children are deleted before parents. Also removes the org's tenant folder.
"""

from __future__ import annotations

import shutil
from typing import Any

from sqlalchemy import Table, delete, false, or_, select
from sqlalchemy.orm import Session

from .database import Base
from .models import Organization
from .tenants import cloud_data_root, tenant_id_for_org


def _owned_condition(table: Table, org_id: int, seen: frozenset[str] = frozenset()) -> Any | None:
    """SQL condition selecting the rows of ``table`` that belong to ``org_id`` (None = not owned)."""
    if table.name == "organizations":
        return table.c.id == org_id
    if "org_id" in table.c:
        return table.c.org_id == org_id
    seen = seen | {table.name}
    parts = []
    for fk in table.foreign_keys:
        parent = fk.column.table
        if parent.name in seen:
            continue
        cond = _owned_condition(parent, org_id, seen)
        if cond is not None:
            parts.append(fk.parent.in_(select(fk.column).where(cond)))
    if not parts:
        return None
    return or_(*parts) if len(parts) > 1 else parts[0]


def delete_account(db: Session, org: Organization) -> dict[str, Any]:
    org_id = int(org.id)
    counts: dict[str, int] = {}
    # Collect conditions first: once a parent is gone, subqueries on it match nothing.
    plan = []
    for table in Base.metadata.sorted_tables:
        cond = _owned_condition(table, org_id)
        if cond is not None:
            plan.append((table, cond))
    # What others shared with this account, and what it wrote there, belongs to them by org_id.
    from .shared_access import SharedAccess, SharedComment
    from .shared_app_models import SharedAppPass

    db.execute(delete(SharedAccess).where(SharedAccess.guest_org_id == org_id))
    db.execute(delete(SharedComment).where(SharedComment.author_org_id == org_id))
    db.execute(delete(SharedAppPass).where(SharedAppPass.guest_org_id == org_id))
    # Materialise ids parent-first, then delete child-first.
    resolved = []
    for table, cond in plan:
        pk = list(table.primary_key.columns)
        if len(pk) == 1:
            ids = [r[0] for r in db.execute(select(pk[0]).where(cond)).all()]
            resolved.append((table, pk[0].in_(ids) if ids else false(), len(ids)))
        else:
            resolved.append((table, cond, None))
    for table, cond, n in reversed(resolved):
        res = db.execute(delete(table).where(cond))
        count = n if n is not None else (res.rowcount or 0)
        if count:
            counts[table.name] = count
    db.commit()
    try:
        folder = cloud_data_root() / tenant_id_for_org(org_id)
        if folder.exists():
            shutil.rmtree(folder, ignore_errors=True)
    except Exception:  # noqa: BLE001 — row deletion already committed; folder cleanup is best effort
        pass
    return {"ok": True, "deleted": True, "rows": counts}
