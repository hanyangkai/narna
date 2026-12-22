"""Dashboard API for Nana skills. Mounted under /v1/shop, next to channels but not inside them."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..access import get_shop_org
from ...database import get_db
from ...models import Organization
from ..models import Shop
from .catalog import AGENTS, SKILLS
from .runner import list_state, run, update_setting

router = APIRouter(prefix="/v1/shop", tags=["shop-skills"])

_AGENTS = {key for key, _name, _skills in AGENTS}


def _shop(db: Session, org: Organization, shop_id: int) -> Shop:
    shop = db.get(Shop, shop_id)
    if shop is None or shop.org_id != org.id:
        raise HTTPException(status_code=404, detail="shop not found")
    return shop


class SkillUpdate(BaseModel):
    enabled: bool | None = None
    templates: dict[str, str] | None = None


class RunBody(BaseModel):
    text: str = Field(default="", max_length=2000)
    agent: str | None = None
    skill: str | None = None
    lang: str | None = None


@router.get("/shops/{shop_id}/skills")
def get_skills(shop_id: int, lang: str | None = None, org: Organization = Depends(get_shop_org),
               db: Session = Depends(get_db)) -> dict:
    shop = _shop(db, org, shop_id)
    return list_state(db, shop, lang)


@router.put("/shops/{shop_id}/skills/{key}")
def put_skill(shop_id: int, key: str, body: SkillUpdate, org: Organization = Depends(get_shop_org),
              db: Session = Depends(get_db)) -> dict:
    shop = _shop(db, org, shop_id)
    if key not in SKILLS:
        raise HTTPException(status_code=404, detail="skill not found")
    if body.templates:
        for value in body.templates.values():
            if len(value) > 2000:
                raise HTTPException(status_code=422, detail="template too long")
    try:
        skill = update_setting(db, shop, key, enabled=body.enabled, templates=body.templates)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"unknown template: {exc}") from exc
    return {"skill": skill}


@router.post("/shops/{shop_id}/skills/run")
def run_skill(shop_id: int, body: RunBody, org: Organization = Depends(get_shop_org),
              db: Session = Depends(get_db)) -> dict:
    shop = _shop(db, org, shop_id)
    if body.agent is not None and body.agent not in _AGENTS:
        raise HTTPException(status_code=422, detail="unknown agent")
    if body.skill is not None and body.skill not in SKILLS:
        raise HTTPException(status_code=404, detail="skill not found")
    result = run(db, shop, text=body.text, agent=body.agent, skill=body.skill, lang=body.lang)
    from ..workspace.service import record_skill_run
    record_skill_run(db, shop, body.text, result)
    return result
