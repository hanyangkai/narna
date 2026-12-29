"""Channel-agnostic conversation engine: memory, quota, handoff, orders, guardrails."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import config, disclosure, guardrails, order_lookup, reply_check, wording
from .addons import emit
from .agent import agent_mode_enabled, run_agent
from .care import buttons as care_buttons
from .care import rules as care_rules
from .channels import windows
from .knowledge import build_system_prompt, match_products
from .crm import leads
from .loyalty import chat as loyalty_chat
from .loyalty import vouchers as loyalty_vouchers
from .llm import ReplyRequest, get_provider
from .llm.routing import is_hard, reply_cache
from .models import Shop, ShopConversation, ShopMessage, ShopPage, ShopOrder
from .orders import (
    compute_total,
    draft_missing,
    load_draft,
    merge_draft,
    order_dict,
    upsert_order_from_draft,
)
from .page_profiles import load_for_page
from .plans import aware, plan_allows
from .textutil import format_vnd
from .usage import consume, mark_exhausted_notified, quota_status

logger = logging.getLogger("nana-shop")

MEMORY_TURNS = 10  # one turn = one customer message plus the replies that followed it
DEFAULT_HANDOFF_MESSAGE = "Dạ vấn đề này mình xin phép chuyển nhân viên hỗ trợ trực tiếp, bạn vui lòng đợi chút nhé ạ."
SAFE_SERVICE_INTENTS = {"greeting", "faq", "redirect"}
QUOTA_FALLBACK = "Dạ nhân viên sẽ trả lời mình ngay ạ, bạn vui lòng đợi chút nhé."
FREE_FOOTER = "\n\nTrả lời bởi NARNA - narna.org"
# Hard wall-clock for one customer message (agent loop + optional legacy fallback).
OVERALL_BUDGET_S = 22.0
LEGACY_FALLBACK_CAP_S = 8.0

Sender = Callable[[str], Any]


@dataclass
class EngineResult:
    status: str  # replied | handoff | paused | duplicate | quota_exhausted | send_failed
    conversation_id: int | None = None
    reply: str | None = None
    reason: str = ""
    order_id: int | None = None
    counted: bool = False
    order_created: bool = False


def _now() -> datetime:
    return datetime.now(timezone.utc)


def get_or_create_conversation(
    db: Session, shop: Shop, page: ShopPage | None, psid: str, channel: str = "messenger", name: str = "",
    account_id: str = "",
) -> ShopConversation:
    q = db.query(ShopConversation).filter(
        ShopConversation.shop_id == shop.id, ShopConversation.psid == psid,
        ShopConversation.page_pk == (page.id if page else None),
    )
    if account_id:  # the same person can write to two of the shop's accounts
        q = q.filter(func.coalesce(ShopConversation.account_id, "").in_(["", account_id])).order_by(
            ShopConversation.account_id.desc())
    conv = q.first()
    if conv is None:
        conv = ShopConversation(shop_id=shop.id, page_pk=page.id if page else None, psid=psid,
                                account_id=account_id, channel=channel, customer_name=name)
        db.add(conv)
        db.flush()
    elif name and not conv.customer_name:
        conv.customer_name = name
    if account_id and not conv.account_id:
        conv.account_id = account_id
    return conv


def add_message(db: Session, conv: ShopConversation, role: str, text: str, mid: str | None = None,
                meta: dict[str, Any] | None = None, now: datetime | None = None) -> ShopMessage:
    msg = ShopMessage(conversation_id=conv.id, role=role, text=text, mid=mid,
                      meta_json=json.dumps(meta or {}, ensure_ascii=False), created_at=now or _now())
    db.add(msg)
    conv.last_message_at = now or _now()
    db.flush()
    return msg


def recent_history(db: Session, conv: ShopConversation, exclude_id: int | None = None) -> list[dict[str, str]]:
    rows = db.query(ShopMessage).filter(ShopMessage.conversation_id == conv.id).order_by(ShopMessage.id.desc()).all()
    picked: list[ShopMessage] = []
    customers = 0
    for m in rows:
        if m.id == exclude_id or '"injection": true' in (m.meta_json or ""):
            continue
        if m.role == "customer":
            customers += 1
            if customers > MEMORY_TURNS:
                break
        picked.append(m)
    picked.reverse()
    return [{"role": m.role, "text": disclosure.without_intro(m)} for m in picked]


def is_paused(conv: ShopConversation, now: datetime) -> bool:
    if not conv.bot_paused:
        return False
    until = aware(conv.paused_until)
    if until is not None and until <= now:
        conv.bot_paused = False
        conv.paused_until = None
        if conv.status == "needs_human":
            conv.status = "open"
        return False
    return True


def _pause(conv: ShopConversation, now: datetime, status: str, reason: str) -> None:
    conv.handoff_reason = reason
    if conv.channel == "playground":  # owner test traffic: never sticky, never alerts
        return
    hours = config.handoff_pause_hours()
    conv.status = status
    conv.bot_paused = True
    conv.paused_until = now + timedelta(hours=hours) if hours > 0 else None


def _with_free_footer(shop: Shop, text: str, meta: dict[str, Any]) -> str:
    """Free plan: every AI reply ends with a short NARNA footer (removed on paid plans)."""
    if meta.get("handoff") or meta.get("quota_exhausted"):
        return text
    if not plan_allows(shop, "branded_footer"):
        return text
    if FREE_FOOTER.strip() in text:
        return text
    return text.rstrip() + FREE_FOOTER


def _deliver(db: Session, conv: ShopConversation, k: dict[str, Any], send: Sender, text: str, now: datetime,
             meta: dict[str, Any], shop: Shop | None = None) -> bool:
    if disclosure.META_KEY not in meta and disclosure.needs_intro(db, conv):
        line = disclosure.intro(k, handoff=bool(meta.get("handoff") or meta.get("quota_exhausted")))
        text, meta = line + text, {**meta, disclosure.META_KEY: len(line)}
    if shop is not None:
        text = _with_free_footer(shop, text, meta)
    try:
        send(text)
        ok = True
    except Exception as e:  # noqa: BLE001
        logger.warning("send failed for conversation %s: %s", conv.id, e)
        meta = {**meta, "send_error": str(e)[:200]}
        meta.pop(disclosure.META_KEY, None)  # the customer has not seen it: say it again next time
        ok = False
    add_message(db, conv, "bot", text, meta=meta, now=now)
    return ok


def _handoff(db: Session, shop: Shop, conv: ShopConversation, k: dict[str, Any], send: Sender,
             text: str, reason: str, now: datetime, *, reply: str = "",
             meta: dict[str, Any] | None = None) -> EngineResult:
    _pause(conv, now, "needs_human", reason)
    reply = reply or k.get("handoff_message") or (wording.gap_reply(k, text) if wording.is_gap(reason) else DEFAULT_HANDOFF_MESSAGE)
    _deliver(db, conv, k, send, reply, now, {**(meta or {}), "handoff": reason}, shop=shop)
    db.commit()
    if conv.channel != "playground":
        emit(db, shop, "handoff", {"psid": conv.psid, "customer_name": conv.customer_name, "reason": reason,
                                   "text": text, "conversation_id": conv.id})
    return EngineResult("handoff", conv.id, reply, reason)


def _resolve_items(k: dict[str, Any], items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for it in items:
        it = dict(it)
        if it.get("unit_price") is None:
            matches, amb = match_products(k, it.get("name", ""))
            if matches and not amb:
                it["name"] = matches[0]["name"]
                it["unit_price"] = matches[0].get("price")
        out.append(it)
    return out


def _order_noted(k: dict[str, Any], order: ShopOrder) -> str:
    """Tell the customer their order is saved before a person takes over. Every word comes from the record."""
    d = order_dict(order)
    items = [i for i in d["items"] if i.get("name")]
    parts = [f"Dạ shop đã ghi nhận đơn #{order.id}: " + ", ".join(f"{i.get('qty') or 1} x {i['name']}" for i in items) + "."]
    combos = {p["name"] for p in k.get("products", []) if p.get("combos")}
    priced = all(i.get("unit_price") for i in items) and not any(
        i["name"] in combos and int(i.get("qty") or 1) > 1 for i in items)  # a combo price may apply: a person decides
    fee_known = bool(k.get("shipping_policy"))
    if priced:
        parts.append(f"Tạm tính {format_vnd(order.total_amount)}{'' if fee_known else ', chưa gồm phí ship'}.")
    if order.address:
        parts.append(f"Giao tới {order.address}, SĐT {order.phone}.")
    missing = draft_missing(d)
    if missing:
        parts.append(f"Mình cho shop xin thêm {', '.join(missing)} nhé.")
    ask = [x for x, on in (("tổng tiền", not priced), ("phí ship", not fee_known)) if on]
    parts.append(f"Nhân viên sẽ nhắn mình xác nhận đơn{' và báo ' + ', '.join(ask) if ask else ''} ngay ạ.")
    return " ".join(parts)


def handle_customer_message(
    db: Session, shop: Shop, *, page: ShopPage | None, psid: str, text: str, mid: str | None,
    send: Sender, now: datetime | None = None, channel: str = "messenger", customer_name: str = "",
    force_handoff: str | None = None, account_id: str = "",
    knowledge: dict[str, Any] | None = None,
    payload: str = "", send_buttons: care_buttons.ButtonSender | None = None,
) -> EngineResult:
    """Answer one customer message, then keep the phone or email in it even when no order came out of it."""
    now = now or _now()
    k = knowledge if knowledge is not None else load_for_page(db, shop, page)
    contacts = leads.unsaved(db, shop, channel, psid, text, k)
    res = _handle_message(db, shop, k, page=page, psid=psid, text=text, mid=mid, send=send, now=now, channel=channel,
                          customer_name=customer_name, force_handoff=force_handoff, account_id=account_id,
                          lead_line=leads.confirm_line(db, shop, contacts), payload=payload, send_buttons=send_buttons)
    if contacts and res.conversation_id and res.status != "duplicate":
        leads.capture(db, shop, res.conversation_id, contacts, now, order_created=res.order_created)
    return res


def _handle_message(
    db: Session, shop: Shop, k: dict[str, Any], *, page: ShopPage | None, psid: str, text: str, mid: str | None,
    send: Sender, now: datetime, channel: str, customer_name: str,
    force_handoff: str | None, account_id: str, lead_line: str,
    payload: str, send_buttons: care_buttons.ButtonSender | None,
) -> EngineResult:
    if mid and db.query(ShopMessage.id).filter(ShopMessage.mid == mid).first():
        return EngineResult("duplicate")

    conv = get_or_create_conversation(db, shop, page, psid, channel, customer_name, account_id)
    msg = add_message(db, conv, "customer", text, mid=mid, now=now)
    conv.last_customer_at = now

    if is_paused(conv, now):
        db.commit()
        return EngineResult("paused", conv.id, reason=conv.handoff_reason)

    # A tapped button does what the owner tied to it, whatever words its title has.
    tap = None if force_handoff else care_buttons.resolve(db, shop, conv, payload)
    if tap is not None and tap.kind == "human":
        return _handoff(db, shop, conv, k, send, text, "human_requested", now)

    def fixed(reply: str, why: str, meta: dict[str, Any], style: str, items: list[dict[str, Any]],
              to_person: bool = False) -> EngineResult:
        """Send the owner's own words. Not an AI reply: no quota is needed and none is used."""
        shown = care_buttons.usable(db, shop, items, conv.page_pk)
        out = care_buttons.with_buttons(send, send_buttons, style, shown)
        meta = {**meta, "trace": {"path": "rule"}, **({"buttons": [b["title"] for b in shown]} if shown else {})}
        if to_person:
            return _handoff(db, shop, conv, k, out, text, why, now, reply=reply, meta=meta)
        sent = _deliver(db, conv, k, out, reply, now, meta, shop=shop)
        db.commit()
        return EngineResult("replied" if sent else "send_failed", conv.id, reply, why)

    if tap is not None and tap.kind == "started":
        return fixed(care_rules.render(shop, conv, tap.text, k), "get_started", {"intent": "greeting"}, tap.style, tap.buttons)

    asks_if_ai = not (force_handoff or tap) and disclosure.asks_if_ai(text)
    reason = force_handoff or (None if asks_if_ai or tap else guardrails.detect_handoff(k, text))
    order_question = order_lookup.asks_order_status(text)
    rule = tap.rule if tap else None if force_handoff or asks_if_ai else care_rules.match_message(db, shop, conv, text)
    # A demo shop's vouchers are not offers of a Page whose owner has confirmed nothing.
    foreign = shop.is_demo and k.get("unconfirmed")
    loyal = None if force_handoff or asks_if_ai or rule or foreign else loyalty_chat.detect(db, shop, conv, msg, text, now)
    if k.get("unconfirmed") and not (reason or asks_if_ai or order_question or rule or loyal or wording.is_greeting(text)):
        reason = "no_profile"  # no confirmed facts about this Page: nothing for a model to answer from
    if reason and not ((order_question or rule or loyal) and reason.startswith("unknown_")):
        return _handoff(db, shop, conv, k, send, text, reason, now)

    if rule is not None:
        return fixed(care_rules.message_reply(db, shop, conv, rule), "keyword_rule", {"rule_id": rule.id},
                     rule.button_style, care_buttons.load(rule.buttons_json), to_person=rule.handoff)

    quota = quota_status(db, shop, now)
    if quota["exhausted"]:
        _pause(conv, now, "needs_human", "quota_exhausted")
        _deliver(db, conv, k, send, QUOTA_FALLBACK, now, {"quota_exhausted": True}, shop=shop)
        notify = mark_exhausted_notified(db, shop, now)
        db.commit()
        if notify:
            emit(db, shop, "quota_exhausted", {**quota, "upgrade_path": "/billing"})
        if conv.channel != "playground":
            emit(db, shop, "handoff", {"psid": psid, "customer_name": conv.customer_name,
                                       "reason": "quota_exhausted", "text": text, "conversation_id": conv.id})
        return EngineResult("quota_exhausted", conv.id, QUOTA_FALLBACK, "quota_exhausted")

    def answer(reply: str, why: str, meta: dict[str, Any]) -> EngineResult:
        """Send a reply that needed no model call."""
        if lead_line:
            reply = f"{reply}\n{lead_line}"
        sent = _deliver(db, conv, k, send, reply, now, meta, shop=shop)
        _row, crossed = consume(db, shop, now, source="rule")
        db.commit()
        if crossed:
            emit(db, shop, "quota_warning", quota_status(db, shop, now))
        return EngineResult("replied" if sent else "send_failed", conv.id, reply, why, counted=True)

    if asks_if_ai:
        return answer(disclosure.ai_answer(k), "ai_disclosure",
                      {"intent": "faq", disclosure.META_KEY: 0, "trace": {"path": "rule"}})

    loyal_note = ""
    if loyal is not None:
        said, loyal_note = loyalty_chat.act(db, shop, conv, loyal, now)
        if said:
            return answer(said, "loyalty", {"intent": "loyalty", "trace": {"path": "loyalty"}})

    if k.get("unconfirmed") and not order_question:
        if loyal is None:
            return answer(wording.greeting(k), "greeting", {"intent": "greeting", "trace": {"path": "rule"}})
        return _handoff(db, shop, conv, k, send, text, "no_profile", now)  # an order with a code: a person takes it

    redirect = guardrails.detect_redirect(k, text)
    if redirect:
        return answer(redirect, "redirect", {"redirect": True, "trace": {"path": "rule"}})

    if order_question:
        found = order_lookup.status_reply(db, conv, text)
        if found is None:
            return _handoff(db, shop, conv, k, send, text, "order_not_in_chat", now, reply=order_lookup.NOT_FOUND,
                            meta={"trace": {"path": "orders"}})
        return answer(found, "order_status", {"intent": "order_status", "trace": {"path": "orders"}})

    if reply_check.looks_like_injection(text):
        msg.meta_json = json.dumps({**json.loads(msg.meta_json or "{}"), "injection": True})  # left out of what the model sees later
        return answer(reply_check.INJECTION_REPLY, "injection", {"trace": {"path": "rule"}})

    draft = load_draft(conv)
    known = None if draft else guardrails.exact_faq(k, text)
    if known:
        return answer(known, "faq", {"intent": "faq", "trace": {"path": "faq"}})

    k = {**k, "promos": [*k.get("promos", []), *loyalty_chat.facts(db, shop, conv, now)]}
    system_prompt, history = build_system_prompt(k), recent_history(db, conv, exclude_id=msg.id)
    cache_key = None if draft or history else reply_cache.key(shop.id, system_prompt, text)
    kept = reply_cache.get(cache_key)
    if kept:
        return answer(kept[0], "", {"intent": kept[1], "trace": {"path": "cache"}})

    provider = get_provider()
    agent_fallback = False
    overall_deadline: float | None = None
    if agent_mode_enabled(db, shop):
        overall_deadline = time.monotonic() + OVERALL_BUDGET_S
        agent_budget = min(20.0, max(0.5, overall_deadline - time.monotonic()))
        agent = run_agent(
            db, shop, conv, knowledge=k, history=history, user_text=text, provider=provider,
            now=now, draft=draft, budget_s=agent_budget,
        )
        if not agent.fallback:
            return _finish_model_reply(
                db, shop, conv, k, send, text, now, history=history, lead_line=lead_line,
                loyal_note=agent.loyal_note or loyal_note,
                reply_text=agent.reply_text, intent=agent.intent, handoff=agent.handoff,
                handoff_reason=agent.handoff_reason, order_obj=agent.order, created=agent.order_created,
                extra_allowed=set(agent.allowed_amounts),
                extra_allowed_links=set(agent.allowed_links),
                payment_qr_url=agent.payment_qr_url,
                payment_qr_amount=agent.payment_qr_amount,
                payment_qr_order_id=agent.payment_qr_order_id,
                trace={"trace": agent.trace},
                cache_key=None,  # agent replies depend on tools; do not cache
                noted_from_tools=True,
                send_buttons=send_buttons, buttons=agent.buttons, button_style=agent.button_style,
                prefer_shop_handoff=True,
            )
        agent_fallback = True
        # Agent fell back: only run legacy if wall-clock remains.
        if overall_deadline - time.monotonic() < 1.0:
            return _handoff(db, shop, conv, k, send, text, "provider_timeout", now)

    req = ReplyRequest(
        system_prompt=system_prompt, history=history, user_text=text, knowledge=k, order_draft=draft,
        hard=is_hard(text, draft),
    )
    try:
        if agent_fallback and overall_deadline is not None:
            # Cap only on the agent→legacy fallback path; agent-off shops keep previous behaviour.
            legacy_left = min(LEGACY_FALLBACK_CAP_S, max(0.5, overall_deadline - time.monotonic()))
            result = provider.generate_reply_within(req, timeout_s=legacy_left)
            if time.monotonic() > overall_deadline:
                logger.warning("legacy reply arrived after overall deadline — discarding")
                return _handoff(db, shop, conv, k, send, text, "provider_timeout", now)
        else:
            result = provider.generate_reply(req)
    except Exception as e:  # noqa: BLE001
        logger.warning("provider failed: %s", e)
        reason = "provider_timeout" if isinstance(e, TimeoutError) else "provider_error"
        return _handoff(db, shop, conv, k, send, text, reason, now)

    trace = {"trace": {"path": "model", "level": "hard" if req.hard else "easy", **result.trace}}
    order_obj: ShopOrder | None = None
    created = False
    extra_allowed: set[int] = set()
    # When agent mode is off, keep previous legacy order extraction for all business types.
    # When the agent fell back on a service/creator page, do not create orders from JSON.
    allow_legacy_orders = (k.get("business_type") == "retail") or (not agent_fallback)
    if result.order and allow_legacy_orders:
        new = dict(result.order)
        if new.get("items"):
            new["items"] = _resolve_items(k, new["items"])
        merged = merge_draft(draft, new)
        conv.order_draft_json = json.dumps(merged, ensure_ascii=False)
        if merged.get("customer_name") and not conv.customer_name:
            conv.customer_name = merged["customer_name"]
        order_obj, created = upsert_order_from_draft(db, conv, merged)
        for i in merged.get("items", []):
            if i.get("unit_price"):
                extra_allowed.add(int(i["unit_price"]) * int(i.get("qty") or 1))
        extra_allowed.add(compute_total(merged.get("items", [])))
        if order_obj is not None:
            loyal_note = loyalty_vouchers.on_order(db, conv, order_obj, now) or loyal_note

    return _finish_model_reply(
        db, shop, conv, k, send, text, now, history=history, lead_line=lead_line,
        loyal_note=loyal_note,
        reply_text=result.reply_text, intent=result.intent, handoff=result.handoff,
        handoff_reason=result.handoff_reason, order_obj=order_obj, created=created,
        extra_allowed=extra_allowed, trace=trace, cache_key=cache_key,
        noted_from_tools=False,
        had_order_extract=bool(result.order and any(result.order.values()) and allow_legacy_orders),
    )


def _safe_customer_text(
    k: dict[str, Any], text: str, *, customer_facts: str, extra_allowed: set[int], intent: str,
    extra_allowed_links: set[str] | None = None,
) -> tuple[str, str, str | None]:
    """Apply service-page guard + reply_check. Returns (text, intent, block_reason)."""
    if (k.get("business_type") != "retail" and k.get("redirect_rules")
            and intent not in SAFE_SERVICE_INTENTS):
        logger.warning("service-page guard replaced a free-form model reply (intent=%s)", intent)
        text = k["redirect_rules"][0]["reply"] or guardrails.default_redirect_reply(k)
        intent = "redirect"
    bad = reply_check.reply_problem(
        k, text, customer_facts=customer_facts, extra_allowed=extra_allowed,
        extra_allowed_links=extra_allowed_links,
    )
    return text, intent, bad


def _fresh_payment_qr(
    db: Session, shop: Shop, order_obj: ShopOrder | None,
    payment_qr_url: str, payment_qr_amount: int, payment_qr_order_id: int = 0,
) -> tuple[str, int]:
    """Verify VietQR against the exact order id/total it was minted for; drop if mismatched."""
    if not payment_qr_url:
        return "", 0
    oid = int(payment_qr_order_id or 0) or (order_obj.id if order_obj is not None else 0)
    if not oid:
        logger.warning("dropping payment QR — no order id recorded at mint time")
        return "", 0
    if order_obj is not None and order_obj.id != oid:
        logger.warning("dropping payment QR — reply order %s ≠ QR order %s", order_obj.id, oid)
        return "", 0
    from . import payout as shop_payout

    order = db.get(ShopOrder, oid)
    if order is None or order.shop_id != shop.id:
        logger.warning("dropping payment QR — order %s missing", oid)
        return "", 0
    payout = shop_payout.load_payout(db, shop.id)
    ok, _reason, amount, _note = shop_payout.order_payment_eligibility(db, order, payout)
    if not ok or amount <= 0:
        logger.warning("dropping payment QR — order no longer eligible (order=%s)", order.id)
        return "", 0
    if payment_qr_amount and amount != payment_qr_amount:
        logger.warning(
            "dropping payment QR — amount drifted (%s → %s) for order %s",
            payment_qr_amount, amount, order.id,
        )
        return "", 0
    try:
        fresh = shop_payout.shop_vietqr_url(payout, amount, f"DH{order.id}")
    except ValueError:
        return "", 0
    return fresh, amount


def _merge_qr_button(
    model_buttons: list[dict[str, Any]], pay_btn: dict[str, Any],
) -> list[dict[str, Any]]:
    """Keep the server QR button; drop model buttons that clash on URL/title or fill the template."""
    max_n = care_buttons.MAX_BUTTONS.get(care_buttons.TEMPLATE, 3)
    pay_url = (pay_btn.get("url") or "").strip()
    pay_title = (pay_btn.get("title") or "").strip().casefold()
    others: list[dict[str, Any]] = []
    for b in model_buttons:
        if b.get("type") == "url" and (b.get("url") or "").strip() == pay_url:
            continue
        if (b.get("title") or "").strip().casefold() == pay_title:
            continue  # title clash — keep QR, drop model
        others.append(b)
    if len(others) + 1 > max_n:
        return [pay_btn]
    return [*others, pay_btn]


def _filter_buttons(
    db: Session, shop: Shop, conv: ShopConversation, k: dict[str, Any], *,
    buttons: list[dict[str, Any]], button_style: str, said: str,
    extra_allowed: set[int], extra_allowed_links: set[str],
    qr_url: str = "",
) -> tuple[list[dict[str, Any]], str]:
    """Validate button titles + URLs (shop-own hosts or exact order QR only).

    If model buttons are invalid as a set, keep the exact QR button alone rather than dropping all.
    """
    style = button_style
    # URL buttons need template style
    if any(b.get("type") == "url" for b in buttons) and style != care_buttons.TEMPLATE:
        style = care_buttons.TEMPLATE
    max_items = care_buttons.MAX_BUTTONS.get(style, care_buttons.MAX_BUTTONS[care_buttons.QUICK])
    cleaned, why = care_buttons.check(
        db, shop, buttons, conv.page_pk, max_items=max_items, max_title=care_buttons.MAX_TITLE,
        urls=(style == care_buttons.TEMPLATE),
    )
    if why:
        logger.warning("agent buttons rejected: %s", why)
        cleaned = []
        if qr_url:
            for b in buttons:
                if b.get("type") == "url" and (b.get("url") or "").strip() == qr_url:
                    cleaned = [dict(b)]
                    style = care_buttons.TEMPLATE
                    break
    safe: list[dict[str, Any]] = []
    qr_kept: dict[str, Any] | None = None
    for b in cleaned:
        is_qr = bool(qr_url) and b.get("type") == "url" and (b.get("url") or "").strip() == qr_url
        title_bad = reply_check.reply_problem(
            k, b.get("title") or "", customer_facts=said, extra_allowed=extra_allowed,
            extra_allowed_links=extra_allowed_links,
        )
        if title_bad:
            logger.warning("agent button title blocked (%s)", title_bad)
            if is_qr:
                # Server QR title is fixed/safe — still keep it if somehow flagged.
                qr_kept = b
            continue
        url = (b.get("url") or "").strip()
        if url:
            url_bad = reply_check.reply_problem(
                k, url, customer_facts=said, extra_allowed=extra_allowed,
                extra_allowed_links=extra_allowed_links,
            )
            if url_bad:
                logger.warning("agent button url blocked (%s)", url_bad)
                if is_qr:
                    qr_kept = b
                continue
        if is_qr:
            qr_kept = b
        safe.append(b)
    # Prefer QR over a full/invalid model set.
    if qr_url and qr_kept is None:
        for b in buttons:
            if b.get("type") == "url" and (b.get("url") or "").strip() == qr_url:
                qr_kept = b
                break
    if qr_kept is not None and not any(
        (b.get("url") or "").strip() == qr_url for b in safe if b.get("type") == "url"
    ):
        # Model buttons invalid/clashing — keep QR alone.
        safe = [qr_kept]
        style = care_buttons.TEMPLATE
    return care_buttons.usable(db, shop, safe, conv.page_pk), style


def _finish_model_reply(
    db: Session, shop: Shop, conv: ShopConversation, k: dict[str, Any], send: Sender, text: str,
    now: datetime, *, history: list[dict[str, str]], lead_line: str, loyal_note: str,
    reply_text: str, intent: str, handoff: bool, handoff_reason: str,
    order_obj: ShopOrder | None, created: bool, extra_allowed: set[int], trace: dict[str, Any],
    cache_key: str | None, noted_from_tools: bool = False, had_order_extract: bool = False,
    send_buttons: care_buttons.ButtonSender | None = None,
    buttons: list[dict[str, Any]] | None = None, button_style: str = "quick",
    prefer_shop_handoff: bool = False,
    extra_allowed_links: set[str] | None = None,
    payment_qr_url: str = "",
    payment_qr_amount: int = 0,
    payment_qr_order_id: int = 0,
) -> EngineResult:
    """Shared post-model path: order note, service guard, reply_check, deliver, consume once."""
    noted = ""
    if order_obj is not None and (noted_from_tools or had_order_extract):
        noted = _order_noted(k, order_obj)
    if noted and loyal_note:
        noted = f"{noted}\n{loyal_note}"
    elif loyal_note and not noted:
        noted = loyal_note

    said = "\n".join([text, *(m["text"] for m in history if m["role"] == "customer")])
    allowed_links = set(extra_allowed_links or set())

    # Verify QR against the exact order id/total recorded at mint time.
    payment_qr_url, payment_qr_amount = _fresh_payment_qr(
        db, shop, order_obj, payment_qr_url, payment_qr_amount, payment_qr_order_id,
    )

    # Server attaches the exact generated QR — never rely on the model to paste it.
    pay_btn: dict[str, Any] | None = None
    if payment_qr_url:
        allowed_links.add(payment_qr_url)
        if payment_qr_amount:
            extra_allowed = set(extra_allowed) | {payment_qr_amount}
        if payment_qr_url not in (reply_text or ""):
            amount_bit = f" {format_vnd(payment_qr_amount)}" if payment_qr_amount else ""
            reply_text = (
                f"{(reply_text or '').strip()}\n"
                f"QR thanh toán{amount_bit}: {payment_qr_url}"
            ).strip()
        pay_btn = {"title": "Thanh toán QR", "type": "url", "url": payment_qr_url}
        # Prefer the QR button: if model already filled the template slots, drop model buttons.
        buttons = _merge_qr_button(buttons or [], pay_btn)
        button_style = care_buttons.TEMPLATE

    shop_handoff = k.get("handoff_message") or DEFAULT_HANDOFF_MESSAGE

    if handoff or not (reply_text or "").strip():
        # Prefer the shop's configured handoff copy; never show unchecked model handoff text.
        # Drop all *model* buttons on handoff; server QR may still be attached below.
        handoff_body = noted or shop_handoff
        if prefer_shop_handoff:
            handoff_body = noted or shop_handoff
        elif reply_text.strip():
            checked, _, bad = _safe_customer_text(
                k, reply_text, customer_facts=said, extra_allowed=extra_allowed,
                extra_allowed_links=allowed_links, intent=intent or "handoff")
            handoff_body = noted or (checked if not bad else shop_handoff)
        out_send = send
        if payment_qr_url and pay_btn is not None:
            if payment_qr_url not in handoff_body:
                amount_bit = f" {format_vnd(payment_qr_amount)}" if payment_qr_amount else ""
                handoff_body = f"{handoff_body}\nQR thanh toán{amount_bit}: {payment_qr_url}".strip()
            safe_btns, style = _filter_buttons(
                db, shop, conv, k, buttons=[pay_btn], button_style=care_buttons.TEMPLATE,
                said=said, extra_allowed=extra_allowed, extra_allowed_links=allowed_links,
                qr_url=payment_qr_url,
            )
            if safe_btns and send_buttons is not None:
                out_send = care_buttons.with_buttons(send, send_buttons, style, safe_btns)
                trace = {**trace, "buttons": [b["title"] for b in safe_btns]}
        res = _handoff(
            db, shop, conv, k, out_send, text, handoff_reason or "model_handoff", now,
            reply=handoff_body, meta=trace,
        )
        res.order_id = order_obj.id if order_obj else None
        res.order_created = created
        _emit_order(db, shop, order_obj, created and conv.channel != "playground")
        return res

    reply_text, intent, bad = _safe_customer_text(
        k, reply_text, customer_facts=said, extra_allowed=extra_allowed,
        extra_allowed_links=allowed_links, intent=intent)
    if bad or intent == "redirect":
        # Drop all model buttons when reply is blocked or service-redirected.
        if bad:
            logger.warning("reply check blocked a reply (%s)", bad)
            res = _handoff(db, shop, conv, k, send, text, bad, now, reply=noted or shop_handoff,
                           meta={**trace, "blocked_reply": reply_text[:1000]})
        else:
            # Redirected: deliver redirect text without model buttons.
            out_send = send
            sent = _deliver(db, conv, k, out_send, reply_text, now, {"intent": intent, **trace}, shop=shop)
            counted = False
            crossed = False
            if sent:
                _, crossed = consume(db, shop, now, trace=(trace.get("trace") or {}), source="agent")
                counted = True
            db.commit()
            if crossed:
                emit(db, shop, "quota_warning", quota_status(db, shop, now))
            res = EngineResult("replied" if sent else "send_failed", conv.id, reply_text,
                               order_id=order_obj.id if order_obj else None, counted=counted,
                               order_created=created)
        res.order_id = order_obj.id if order_obj else None
        res.order_created = created
        _emit_order(db, shop, order_obj, created and conv.channel != "playground")
        return res

    safe_buttons: list[dict[str, Any]] = []
    style = button_style
    if buttons:
        safe_buttons, style = _filter_buttons(
            db, shop, conv, k, buttons=buttons, button_style=button_style, said=said,
            extra_allowed=extra_allowed, extra_allowed_links=allowed_links,
            qr_url=payment_qr_url,
        )
    out_send = send
    if safe_buttons and send_buttons is not None:
        out_send = care_buttons.with_buttons(send, send_buttons, style, safe_buttons)
        trace = {**trace, "buttons": [b["title"] for b in safe_buttons]}

    extra = loyal_note or loyalty_chat.notice(db, shop, conv, now)
    if lead_line and order_obj is None:
        extra = f"{extra}\n{lead_line}".strip()
    if extra and extra not in reply_text:
        reply_text = f"{reply_text}\n{extra}"
    model_trace = (trace.get("trace") or {}) if isinstance(trace.get("trace"), dict) else {}
    source = "agent" if model_trace.get("path") == "agent" else "model"
    sent = _deliver(db, conv, k, out_send, reply_text, now, {"intent": intent, **trace}, shop=shop)
    counted = False
    crossed = False
    if sent:
        if cache_key and not order_obj and not extra:
            reply_cache.put(cache_key, reply_text, intent)
        _, crossed = consume(db, shop, now, trace=model_trace, source=source)
        counted = True
    db.commit()
    if crossed:
        emit(db, shop, "quota_warning", quota_status(db, shop, now))
    _emit_order(db, shop, order_obj, created and conv.channel != "playground")
    return EngineResult("replied" if sent else "send_failed", conv.id, reply_text,
                        order_id=order_obj.id if order_obj else None, counted=counted, order_created=created)


def _emit_order(db: Session, shop: Shop, order: ShopOrder | None, created: bool) -> None:
    if order is not None and created:
        db.commit()
        d = order_dict(order)
        emit(db, shop, "new_order", {"order_id": order.id, **d})


def owner_reply(db: Session, shop: Shop, conv: ShopConversation, text: str, send: Sender,
                now: datetime | None = None, send_tagged: Callable[[str, str], Any] | None = None) -> None:
    """Human reply from the web inbox. Enforces the channel's messaging window (see channels.windows)."""
    now = now or _now()
    mode = windows.plan_owner_reply(conv, now)
    meta: dict[str, Any] = {}
    if mode == windows.HUMAN_AGENT:
        if send_tagged is None:
            raise windows.WindowError("outside_24h_window", "Kênh này chưa hỗ trợ trả lời có thẻ Human Agent")
        send_tagged(text, "HUMAN_AGENT")
        meta["human_agent"] = True
    else:
        send(text)
        if mode == windows.PAID:
            meta["billable"] = True
    add_message(db, conv, "owner", text, meta=meta or None, now=now)
    conv.bot_paused = True
    conv.paused_until = None
    db.commit()


def set_takeover(db: Session, conv: ShopConversation, human: bool) -> None:
    if human:
        conv.bot_paused = True
        conv.paused_until = None
        conv.handoff_reason = conv.handoff_reason or "owner_takeover"
    else:
        conv.bot_paused = False
        conv.paused_until = None
        conv.status = "open"
        conv.handoff_reason = ""
    db.commit()
