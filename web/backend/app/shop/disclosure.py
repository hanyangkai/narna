"""Tells customers they are talking to an AI (Law 134/2025/QH15 on artificial intelligence, art. 11).

* The bot's first message in a conversation, and its first one after a person has written, opens with INTRO.
* A customer who asks "bot hay người?" gets AI_ANSWER, never a handoff or a model reply.
* `claims_human` finds replies in which the model says it is a person.
"""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy.orm import Session

from .guardrails import CANCEL, COMPLAINT
from .models import ShopConversation, ShopMessage
from .textutil import first_phrase, normalize

META_KEY = "ai_intro"  # in ShopMessage.meta_json: how many characters of the text are the introduction
PUBLIC_NOTE = "(Trợ lý AI của shop trả lời tự động)"


def _name(k: dict[str, Any]) -> str:
    return (k.get("shop_name") or "shop").strip()[:60]


def intro(k: dict[str, Any], *, handoff: bool = False) -> str:
    """Line placed above the reply. A handoff already brings a person, so it does not offer one."""
    if handoff:
        return f"[Tin tự động từ trợ lý AI của {_name(k)}]\n"
    return f"[Mình là trợ lý AI của {_name(k)}. Cần gặp người, bạn nhắn \"gặp nhân viên\" nhé]\n"


def ai_answer(k: dict[str, Any]) -> str:
    return (f"Dạ mình là trợ lý AI của {_name(k)}, không phải người thật ạ. "
            "Bạn cần gặp người thì nhắn \"gặp nhân viên\", còn không cứ hỏi mình về sản phẩm và đơn hàng nhé!")


def without_intro(m: ShopMessage) -> str:
    """The reply itself: for the model's history and one-line previews."""
    return m.text[json.loads(m.meta_json or "{}").get(META_KEY, 0):]


def needs_intro(db: Session, conv: ShopConversation) -> bool:
    def last(*where: Any) -> int:
        row = (db.query(ShopMessage.id).filter(ShopMessage.conversation_id == conv.id, *where)
               .order_by(ShopMessage.id.desc()).first())
        return row[0] if row else 0

    told = last(ShopMessage.role == "bot", ShopMessage.meta_json.like(f'%"{META_KEY}":%'))
    return not told or last(ShopMessage.role == "owner") > told


_BOT = r"(?:bot|chatbot|robot|ai|tri tue nhan tao|tro ly ao)"
_PERSON = r"(?:nguoi(?: that)?|nhan vien(?: that)?|admin|chu shop)"
_YOU = r"(?:ban|em|shop|ad|admin|minh|ben (?:ban|minh|em|shop)|page|day)"
_END = r"(?: (?:a|ah|ak|ha|h|k|ko|khong|hong|vay|the|day|nhi|nhe|phai khong|phai ko|dung khong|hay sao|shop|ban|em|oi))*$"
_ASKS = re.compile(
    rf"\b{_BOT} hay(?: la)? {_PERSON}\b"
    rf"|\b{_PERSON} hay(?: la)? {_BOT}\b|\bnguoi that hay(?: la)? may\b"
    rf"|\b{_YOU} (?:co )?(?:phai )?(?:dang )?la (?:phai )?(?:con )?(?:bot|chatbot|robot|ai){_END}"
    rf"|(?:\b{_YOU} co|^co) phai (?:la )?(?:con )?(?:bot|chatbot|robot|nguoi that){_END}"
    rf"|\b{_YOU} (?:co )?(?:phai )?la (?:phai )?nguoi that{_END}"
    rf"|^(?:chat ?bot|bot|robot) (?:a|ah|ak|ha|h|phai khong){_END}"
    rf"|\b(?:chat|noi chuyen|nhan tin|tra loi) (?:voi|bang|la|boi) (?:con )?(?:bot|chatbot|robot|ai|may){_END}"
    r"|\b(?:are you|is this) (?:an? )?(?:real )?(?:bot|robot|ai|human|person|real)\b"
)
# "bột" (flour) and "bớt" (discount) also become "bot" without accents
_OTHER_BOT = re.compile(r"b[ộớọóỏòốồổợờởôơ]t", re.I)
_WANTS_PERSON = re.compile(r"\b(?:gap|chuyen (?:cho|sang|qua|may)|(?:muon|can|cho (?:minh|em|toi|a|anh|c|chi)) (?:duoc )?noi chuyen)\b")
MAX_WORDS = 16  # a longer message has another question in it, which the normal flow must answer


def asks_if_ai(text: str) -> bool:
    plain = normalize(text)
    if len(plain.split()) > MAX_WORDS or _OTHER_BOT.search(text or ""):
        return False
    if first_phrase(text, COMPLAINT + CANCEL):  # those go to a person, whatever else is asked
        return False
    return bool(_ASKS.search(plain)) and not _WANTS_PERSON.search(plain)


_CLAIMS = re.compile(
    r"\b(?:em|minh|toi|day) (?:chinh )?la (?:nguoi that|con nguoi|nhan vien(?: that| tu van| ban hang| cskh| cham soc| ho tro| cua| shop|$))"
    r"|\b(?:em|minh|toi|day) (?:khong|ko|k|dau) phai(?: la)? (?:con )?(?:bot|chatbot|robot|may|tro ly ao|ai(?! cung| het))\b"
)


def claims_human(reply: str) -> bool:
    return any(_CLAIMS.search(normalize(s)) for s in re.split(r"[\n.!?,;]", reply or ""))
