"""Run one skill, or the first matching skill of an agent. No channel sends happen here."""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy.orm import Session

from ..knowledge import match_products
from ..models import Shop
from ..orders import draft_missing, has_order_intent
from ..textutil import format_vnd, has_phrase, normalize
from .catalog import SKILLS, Skill, skills_for_agent
from .connectors import enabled_connectors
from .models import ShopSkillSetting
from . import tools

_RETURN_DAYS = re.compile(r"(\d+)\s*ngày")


def list_state(db: Session, shop: Shop, lang: str | None = None) -> dict[str, Any]:
    from .catalog import AGENTS, localized_agent_name

    language = lang or "vi"
    return {
        "agents": [{"key": key, "name": localized_agent_name(key, name, language), "skills": list(keys)} for key, name, keys in AGENTS],
        "connectors": enabled_connectors(db, shop),
        "skills": [_public(skill, _setting(db, shop, skill.key), language) for skill in SKILLS.values()],
    }


def update_setting(db: Session, shop: Shop, key: str, *, enabled: bool | None, templates: dict[str, str] | None) -> dict[str, Any]:
    skill = SKILLS.get(key)
    if skill is None:
        raise KeyError(key)
    row = _setting(db, shop, key)
    if enabled is not None:
        row.enabled = enabled
    if templates is not None:
        current = _overrides(row)
        for name, value in templates.items():
            if name not in skill.templates:
                raise ValueError(name)
            if value.strip() and value != skill.templates[name]:
                current[name] = value.strip()
            else:
                current.pop(name, None)
        row.templates_json = json.dumps(current, ensure_ascii=False)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _public(skill, row)


def run(db: Session, shop: Shop, *, text: str = "", agent: str | None = None, skill: str | None = None, lang: str | None = None) -> dict[str, Any]:
    connectors = enabled_connectors(db, shop)
    if skill:
        chosen = SKILLS.get(skill)
        if chosen is None:
            raise KeyError(skill)
        if agent and chosen.agent != agent:
            return _idle(connectors, reason="wrong_agent")
        if not _enabled(db, shop, chosen.key):
            return _idle(connectors, reason="disabled", skill=chosen)
        return _execute(db, shop, chosen, text, connectors, lang)
    try:
        pool = skills_for_agent(agent)
    except KeyError:
        raise
    ranked = [s for s in pool if _enabled(db, shop, s.key)]
    chosen = _match(ranked, text, db, shop)
    if chosen is None:
        return _idle(connectors, reason="no_match")
    return _execute(db, shop, chosen, text, connectors, lang)


def render(template: str, values: dict[str, Any]) -> str:
    def repl(match: re.Match[str]) -> str:
        return str(values.get(match.group(1), ""))

    return re.sub(r"\{(\w+)\}", repl, template).strip()


def _execute(db: Session, shop: Shop, skill: Skill, text: str, connectors: list[str], lang: str | None = None) -> dict[str, Any]:
    from .catalog import localized_skill, preview_templates

    templates = preview_templates(skill, _effective_templates(db, shop, skill), lang or "vi")
    log = tools.ToolLog()
    replies = _dispatch(db, shop, skill, text, templates, log, lang or "vi")
    unknown = set(log.used) - set(skill.tools)
    if unknown:
        raise RuntimeError(f"{skill.key} called tools it does not declare: {sorted(unknown)}")
    shown = localized_skill(skill, lang or "vi")
    return {
        "matched": True,
        "reason": "ok",
        "skill": skill.key,
        "agent": skill.agent,
        "name": shown["name"],
        "reply": replies[0] if replies else "",
        "replies": replies,
        "steps": list(skill.steps),
        "tools_allowed": list(skill.tools),
        "tools": log.used,
        "connectors": connectors,
    }


def _dispatch(db: Session, shop: Shop, skill: Skill, text: str, templates: dict[str, str], log: tools.ToolLog, lang: str = "vi") -> list[str]:
    if skill.key == "consult_close":
        return _consult_close(db, shop, text, templates, log, lang)
    if skill.key == "faq_script":
        return _faq(db, shop, text, templates)
    if skill.key == "order_status":
        return _order_status(db, shop, text, templates, log)
    if skill.key == "returns_exchange":
        return _returns(db, shop, text, templates, log)
    if skill.key == "followup_abandoned":
        return _followup(db, shop, templates, log)
    if skill.key == "reengage_customers":
        return _reengage(db, shop, templates, log)
    return [templates.get("unknown", "")]


def _consult_close(db: Session, shop: Shop, text: str, templates: dict[str, str], log: tools.ToolLog, lang: str = "vi") -> list[str]:
    k = tools.knowledge_of(db, shop)
    draft = tools.draft_from_message(db, shop, text)
    items = draft.get("items") or []
    if not items:
        matched, _amb = match_products(k, text)
        if matched:
            product = matched[0]
            items = [{"name": product["name"], "qty": 1, "unit_price": product.get("price") or 0, "unit": product.get("unit") or ""}]
    if not items:
        missing_product = "product name" if lang == "en" else "tên sản phẩm"
        return [render(templates["need_info"], {"missing": missing_product})]
    product = items[0]
    values = {
        "product": product["name"],
        "price": format_vnd(product.get("unit_price") or 0),
        "unit": product.get("unit") or ("item" if lang == "en" else "sản phẩm"),
    }
    if not has_order_intent(text):
        return [render(templates["consult"], values)]
    missing = draft_missing({**draft, "items": items})
    if lang == "en":
        labels = {"sản phẩm/số lượng": "product and quantity", "họ tên": "full name", "số điện thoại": "phone number", "địa chỉ nhận hàng": "delivery address"}
        missing = [labels.get(item, item) for item in missing]
    if missing:
        return [render(templates["need_info"], {"missing": ", ".join(missing)})]
    order = tools.create_order(db, shop, {**draft, "items": items}, log)
    bits = tools.order_bits(order)
    lines = [render(templates["close"], {**values, "summary": bits["product"], "name": bits["name"], "address": order.address, "total": bits["total"]})]
    url = tools.vietqr_for(order.total_amount, f"DH{order.id}", log)
    if url:
        lines.append(render(templates["payment"], {"vietqr_url": url, "ref": f"DH{order.id}"}))
    return lines


def _faq(db: Session, shop: Shop, text: str, templates: dict[str, str]) -> list[str]:
    hit = _best_faq(tools.knowledge_of(db, shop), text)
    if hit is None:
        return [render(templates["unknown"], {})]
    return [render(templates["answer"], {"answer": hit["a"]})]


def _order_status(db: Session, shop: Shop, text: str, templates: dict[str, str], log: tools.ToolLog) -> list[str]:
    order = tools.find_order(db, shop, text, log)
    if order is None:
        return [render(templates["missing"], {})]
    bits = tools.order_bits(order)
    bits["name"] = tools.customer_name(db, shop, order.phone, bits["name"], log)
    ship = tools.shipment_status(db, shop, order, log)
    return [render(templates["status"], {**bits, **ship})]


def _returns(db: Session, shop: Shop, text: str, templates: dict[str, str], log: tools.ToolLog) -> list[str]:
    order = tools.find_order(db, shop, text, log)
    if order is None:
        return [render(templates["need_order"], {})]
    k = tools.knowledge_of(db, shop)
    days = "7"
    found = _RETURN_DAYS.search(k.get("return_policy") or "")
    if found:
        days = found.group(1)
    bits = tools.order_bits(order)
    bits["name"] = tools.customer_name(db, shop, order.phone, bits["name"], log)
    reason = text.strip() or "đổi trả"
    return [render(templates["policy"], {**bits, "days": days, "reason": reason})]


def _followup(db: Session, shop: Shop, templates: dict[str, str], log: tools.ToolLog) -> list[str]:
    rows = tools.abandoned_chats(db, shop, log)
    if not rows:
        return [render(templates["none"], {})]
    return [render(templates["followup"], row) for row in rows]


def _reengage(db: Session, shop: Shop, templates: dict[str, str], log: tools.ToolLog) -> list[str]:
    orders = tools.completed_orders(db, shop, log)
    if not orders:
        return [render(templates["none"], {})]
    seen: set[str] = set()
    replies: list[str] = []
    for order in orders:
        if order.phone in seen:
            continue
        seen.add(order.phone)
        bits = tools.order_bits(order)
        name = tools.customer_name(db, shop, order.phone, bits["name"], log)
        url = tools.vietqr_for(order.total_amount, f"DH{order.id}", log)
        replies.append(render(templates["reengage"], {"name": name, "product": bits["product"], "vietqr_url": url}))
    return replies


def _match(pool: list[Skill], text: str, db: Session, shop: Shop) -> Skill | None:
    nt = normalize(text)
    best: tuple[int, Skill] | None = None
    for skill in pool:
        score = 0
        for phrase in skill.intents:
            if has_phrase(nt, phrase):
                score += max(1, len(normalize(phrase).split()))
        if score and (best is None or score > best[0]):
            best = (score, skill)
    if best is not None:
        return best[1]
    faq = next((s for s in pool if s.key == "faq_script"), None)
    if faq is not None and _best_faq(tools.knowledge_of(db, shop), text) is not None:
        return faq
    return None


def _best_faq(k: dict[str, Any], text: str) -> dict[str, str] | None:
    nt = normalize(text)
    asked = set(nt.split())
    best: tuple[int, dict[str, str]] | None = None
    for row in k.get("faq") or []:
        question = normalize(row.get("q") or "")
        if not question:
            continue
        score = len(asked & set(question.split()))
        if question in nt or nt in question:
            score += 5
        if score >= 2 and (best is None or score > best[0]):
            best = (score, row)
    return None if best is None else best[1]


def _public(skill: Skill, row: ShopSkillSetting, lang: str = "vi") -> dict[str, Any]:
    from .catalog import localized_skill

    shown = localized_skill(skill, lang)
    return {
        "key": skill.key,
        "name": shown["name"],
        "agent": skill.agent,
        "trigger": shown["trigger"],
        "inputs": shown["inputs"],
        "steps": shown["steps"],
        "tools": list(skill.tools),
        "enabled": bool(row.enabled),
        "templates": _effective_templates_from(skill, row),
    }


def _effective_templates(db: Session, shop: Shop, skill: Skill) -> dict[str, str]:
    return _effective_templates_from(skill, _setting(db, shop, skill.key))


def _effective_templates_from(skill: Skill, row: ShopSkillSetting) -> dict[str, str]:
    merged = dict(skill.templates)
    merged.update(_overrides(row))
    return merged


def _overrides(row: ShopSkillSetting) -> dict[str, str]:
    try:
        data = json.loads(row.templates_json or "{}")
    except json.JSONDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): str(v) for k, v in data.items() if isinstance(v, str) and v.strip()}


def _setting(db: Session, shop: Shop, key: str) -> ShopSkillSetting:
    row = (
        db.query(ShopSkillSetting)
        .filter(ShopSkillSetting.shop_id == shop.id, ShopSkillSetting.skill_key == key)
        .one_or_none()
    )
    if row is None:
        row = ShopSkillSetting(shop_id=shop.id, skill_key=key, enabled=True, templates_json="{}")
    return row


def _enabled(db: Session, shop: Shop, key: str) -> bool:
    return bool(_setting(db, shop, key).enabled)


def _idle(connectors: list[str], *, reason: str, skill: Skill | None = None) -> dict[str, Any]:
    return {
        "matched": False,
        "reason": reason,
        "skill": skill.key if skill else "",
        "agent": skill.agent if skill else "",
        "name": skill.name if skill else "",
        "reply": "",
        "replies": [],
        "steps": list(skill.steps) if skill else [],
        "tools_allowed": list(skill.tools) if skill else [],
        "tools": [],
        "connectors": connectors,
    }
