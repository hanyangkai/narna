"""Postgres metadata for companies, skills, and documents. Tenant files stay readable."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, Session, mapped_column

from .database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class WorkspaceCompany(Base):
    __tablename__ = "workspace_companies"
    __table_args__ = (UniqueConstraint("org_id", "company_id", name="uq_workspace_company"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    company_id: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(160), default="")
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class WorkspaceSkill(Base):
    __tablename__ = "workspace_skills"
    __table_args__ = (UniqueConstraint("org_id", "skill_id", name="uq_workspace_skill"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    skill_id: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(160), default="")
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class WorkspaceObject(Base):
    __tablename__ = "workspace_objects"
    __table_args__ = (UniqueConstraint("org_id", "kind", "object_id", name="uq_workspace_object"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(40))
    object_id: Mapped[str] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(Integer, default=1)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class WorkspaceDocument(Base):
    __tablename__ = "workspace_documents"
    __table_args__ = (UniqueConstraint("org_id", "doc_id", name="uq_workspace_document"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    doc_id: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(200), default="")
    source: Mapped[str] = mapped_column(String(160), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


def restore_workspace(db: Session, org_id: int, workspace: str | Path) -> None:
    root = Path(workspace)
    company_dir = root / ".uap" / "companies"
    company_dir.mkdir(parents=True, exist_ok=True)
    for row in db.query(WorkspaceCompany).filter(WorkspaceCompany.org_id == org_id).all():
        path = company_dir / f"{row.company_id}.json"
        if not path.exists() and row.payload_json:
            path.write_text(row.payload_json, encoding="utf-8")

    from uap.agent_skills import SkillStore
    from uap.knowledge_docs import KnowledgeDocStore

    skills = SkillStore(root)
    for row in db.query(WorkspaceSkill).filter(WorkspaceSkill.org_id == org_id).all():
        if skills.get(row.skill_id) is not None:
            continue
        try:
            payload = json.loads(row.payload_json or "{}")
        except Exception:
            continue
        if not payload.get("body"):
            continue
        skills.save(
            skill_id=row.skill_id,
            name=str(payload.get("name") or row.name or row.skill_id),
            body=str(payload.get("body") or ""),
            tags=[str(tag) for tag in (payload.get("tags") or [])][:8],
            description=str(payload.get("description") or ""),
            when_to_use=str(payload.get("whenToUse") or ""),
        )

    docs = KnowledgeDocStore(root)
    for row in db.query(WorkspaceDocument).filter(WorkspaceDocument.org_id == org_id).all():
        path = docs._path(row.doc_id)
        if path.exists():
            continue
        try:
            payload = json.loads(row.payload_json or "{}")
        except Exception:
            payload = {}
        if payload.get("docId") == row.doc_id:
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        elif row.body:
            docs.ingest(title=row.title or row.doc_id, text=row.body, visibility="tenant", source=row.source or None)

    restore_objects(db, org_id, workspace)


def restore_objects(db: Session, org_id: int, workspace: str | Path) -> None:
    """Write back missing employee files. Deleted employees stay deleted."""
    from uap.employees import EmployeeStore

    root = Path(workspace)
    store = EmployeeStore(root)
    deleted = store.deleted_ids()
    for row in db.query(WorkspaceObject).filter(WorkspaceObject.org_id == org_id, WorkspaceObject.kind == "employee").all():
        if row.deleted_at is not None or row.object_id in deleted:
            continue
        if store.get(row.object_id) is not None:
            continue
        try:
            payload = json.loads(row.payload_json or "{}")
        except Exception:
            continue
        if payload.get("employeeId") != row.object_id:
            continue
        store.save(payload)


def sync_objects(db: Session, org_id: int, workspace: str | Path) -> None:
    from uap.employees import EmployeeStore

    store = EmployeeStore(workspace)
    seen: set[str] = set()
    for employee in store.list_employees(include_archived=True):
        employee_id = str(employee.get("employeeId") or "")
        if not employee_id:
            continue
        seen.add(employee_id)
        row = (
            db.query(WorkspaceObject)
            .filter(
                WorkspaceObject.org_id == org_id,
                WorkspaceObject.kind == "employee",
                WorkspaceObject.object_id == employee_id,
            )
            .one_or_none()
        )
        if row is None:
            row = WorkspaceObject(org_id=org_id, kind="employee", object_id=employee_id)
            db.add(row)
        row.version = int(employee.get("publishedVersion") or 1)
        row.payload_json = json.dumps(employee, ensure_ascii=False)
        row.deleted_at = None
        row.updated_at = _utcnow()

    for employee_id in store.deleted_ids():
        row = (
            db.query(WorkspaceObject)
            .filter(
                WorkspaceObject.org_id == org_id,
                WorkspaceObject.kind == "employee",
                WorkspaceObject.object_id == employee_id,
            )
            .one_or_none()
        )
        if row is None:
            row = WorkspaceObject(org_id=org_id, kind="employee", object_id=employee_id, payload_json="{}")
            db.add(row)
        if row.deleted_at is None:
            row.deleted_at = _utcnow()
        row.updated_at = _utcnow()
    db.commit()


def sync_workspace(db: Session, org_id: int, workspace: str | Path) -> None:
    from uap.agent_skills import SkillStore
    from uap.company_store import CompanyStore
    from uap.knowledge_docs import KnowledgeDocStore

    root = Path(workspace)
    for company in CompanyStore(root).list_companies():
        company_id = str(company.get("companyId") or "")
        if not company_id:
            continue
        row = (
            db.query(WorkspaceCompany)
            .filter(WorkspaceCompany.org_id == org_id, WorkspaceCompany.company_id == company_id)
            .one_or_none()
        )
        if row is None:
            row = WorkspaceCompany(org_id=org_id, company_id=company_id)
            db.add(row)
        row.name = str(company.get("name") or "")[:160]
        row.payload_json = json.dumps(company, ensure_ascii=False)
        row.updated_at = _utcnow()

    skills = SkillStore(root)
    seen_skills: set[str] = set()
    for meta in skills.list_skills():
        skill_id = str(meta.get("skillId") or "")
        payload = skills.get(skill_id)
        if not skill_id or payload is None:
            continue
        seen_skills.add(skill_id)
        row = (
            db.query(WorkspaceSkill)
            .filter(WorkspaceSkill.org_id == org_id, WorkspaceSkill.skill_id == skill_id)
            .one_or_none()
        )
        if row is None:
            row = WorkspaceSkill(org_id=org_id, skill_id=skill_id)
            db.add(row)
        row.name = str(payload.get("name") or "")[:160]
        row.payload_json = json.dumps(payload, ensure_ascii=False)
        row.updated_at = _utcnow()

    seen_docs: set[str] = set()
    for doc in KnowledgeDocStore(root).list_docs():
        doc_id = str(doc.get("docId") or "")
        if not doc_id:
            continue
        seen_docs.add(doc_id)
        row = (
            db.query(WorkspaceDocument)
            .filter(WorkspaceDocument.org_id == org_id, WorkspaceDocument.doc_id == doc_id)
            .one_or_none()
        )
        if row is None:
            row = WorkspaceDocument(org_id=org_id, doc_id=doc_id)
            db.add(row)
        row.title = str(doc.get("title") or "")[:200]
        row.source = str(doc.get("source") or "")[:160]
        row.body = str(doc.get("text") or "")
        row.payload_json = json.dumps({k: v for k, v in doc.items() if k not in {"vector", "providerVector"}}, ensure_ascii=False)
        row.updated_at = _utcnow()
    db.commit()


def forget_skill(db: Session, org_id: int, skill_id: str) -> None:
    db.query(WorkspaceSkill).filter(WorkspaceSkill.org_id == org_id, WorkspaceSkill.skill_id == skill_id).delete()
    db.commit()


def forget_document(db: Session, org_id: int, doc_id: str) -> None:
    db.query(WorkspaceDocument).filter(WorkspaceDocument.org_id == org_id, WorkspaceDocument.doc_id == doc_id).delete()
    db.commit()
