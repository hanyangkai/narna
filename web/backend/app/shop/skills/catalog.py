"""Built-in Nana agent skills. Channel connectors are not skills and are not listed here."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Skill:
    key: str
    name: str
    agent: str  # sales | care
    trigger: str
    intents: tuple[str, ...]
    inputs: tuple[str, ...]
    steps: tuple[str, ...]
    tools: tuple[str, ...]  # orders | crm | shipping | vietqr
    templates: dict[str, str]


AGENTS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("sales", "Bán hàng", ("consult_close", "faq_script", "reengage_customers")),
    ("care", "Chăm sóc khách hàng", ("order_status", "returns_exchange", "followup_abandoned")),
)


SKILLS: dict[str, Skill] = {}


def _add(skill: Skill) -> None:
    SKILLS[skill.key] = skill


_add(Skill(
    key="consult_close",
    name="Tư vấn và chốt đơn",
    agent="sales",
    trigger="Khách hỏi giá, còn hàng, hoặc gửi đủ tên, số điện thoại và địa chỉ để mua.",
    intents=("giá bao nhiêu", "bao nhiêu tiền", "còn hàng", "tư vấn", "chốt đơn", "đặt hàng", "lấy", "mua", "chuyển khoản", "how much", "in stock", "place order", "buy"),
    inputs=("tin nhắn", "sản phẩm trong kiến thức shop"),
    steps=(
        "Khớp sản phẩm trong kiến thức shop",
        "Hỏi nốt tên, số điện thoại, địa chỉ nếu còn thiếu",
        "Tạo đơn khi đã đủ thông tin và gửi VietQR nếu có số tiền",
    ),
    tools=("orders", "vietqr"),
    templates={
        "consult": "Dạ {product} bên em còn hàng, giá {price}. Mình lấy mấy {unit} ạ?",
        "close": "Dạ em chốt đơn {summary} cho {name}, giao {address}. Tổng {total}.",
        "payment": "Mình chuyển khoản giúp em qua VietQR: {vietqr_url} (nội dung {ref}).",
        "need_info": "Dạ mình cho em xin {missing} để em tư vấn và chốt đơn ạ.",
    },
))

_add(Skill(
    key="faq_script",
    name="Trả lời theo kịch bản shop",
    agent="sales",
    trigger="Câu hỏi trùng câu trong FAQ hoặc kịch bản shop.",
    intents=("kịch bản", "faq", "hỏi đáp", "script"),
    inputs=("tin nhắn", "FAQ và kịch bản trong kiến thức shop"),
    steps=("Tìm câu FAQ khớp nhất", "Trả lời đúng câu shop đã soạn, không bịa thêm"),
    tools=(),
    templates={
        "answer": "{answer}",
        "unknown": "Dạ em chưa có thông tin này trong kịch bản shop, để em hỏi chủ shop ạ.",
    },
))

_add(Skill(
    key="order_status",
    name="Kiểm tra đơn và vận chuyển",
    agent="care",
    trigger="Khách hỏi đơn hàng, mã vận đơn, hoặc hàng giao tới đâu.",
    intents=("đơn hàng", "mã đơn", "vận đơn", "giao tới đâu", "giao hàng", "tra cứu đơn", "ship", "order status", "tracking", "where is my order"),
    inputs=("số điện thoại hoặc mã đơn", "đơn hàng", "vận đơn"),
    steps=("Tìm đơn theo số điện thoại hoặc mã đơn", "Đọc trạng thái vận đơn GHN/GHTK đang lưu", "Trả lời trạng thái, không gọi mạng"),
    tools=("orders", "shipping", "crm"),
    templates={
        "status": "Dạ đơn #{order_id} ({status_label}) của {name}. Vận chuyển {carrier} mã {tracking}: {shipping_status}.",
        "missing": "Dạ em chưa thấy đơn nào khớp. Mình gửi lại số điện thoại hoặc mã đơn giúp em nhé.",
    },
))

_add(Skill(
    key="returns_exchange",
    name="Đổi trả",
    agent="care",
    trigger="Khách muốn đổi hàng, trả hàng, hoặc báo hàng lỗi.",
    intents=("đổi trả", "đổi hàng", "hoàn hàng", "trả hàng", "hàng lỗi", "hàng hỏng", "return", "exchange", "damaged"),
    inputs=("mã đơn hoặc số điện thoại", "lý do", "chính sách đổi trả"),
    steps=("Tìm đơn và hồ sơ khách", "Áp dụng số ngày đổi trả trong kiến thức shop", "Ghi nhận lý do bằng mẫu trả lời"),
    tools=("orders", "crm"),
    templates={
        "policy": "Dạ shop hỗ trợ đổi trả trong {days} ngày nếu hàng còn nguyên. Đơn #{order_id} của {name} em ghi nhận: {reason}.",
        "need_order": "Dạ mình gửi giúp em mã đơn hoặc số điện thoại để em kiểm tra đổi trả ạ.",
    },
))

_add(Skill(
    key="followup_abandoned",
    name="Nhắc hội thoại bỏ dở",
    agent="care",
    trigger="Khách nhắn cuối cùng rồi im, hoặc chủ shop yêu cầu nhắc các hội thoại bỏ dở.",
    intents=("nhắc khách", "hội thoại bỏ dở", "khách im", "nhắc lại chat", "follow up", "unanswered chat"),
    inputs=("hội thoại mở", "tin nhắn cuối của khách", "đơn nháp nếu có"),
    steps=("Liệt kê hội thoại khách nhắn sau cùng", "Lấy tên khách và đơn đang mở", "Soạn một lời nhắc cho từng hội thoại"),
    tools=("orders", "crm"),
    templates={
        "followup": "Dạ {name} ơi, mình còn cần em hỗ trợ {summary} không ạ?",
        "none": "Dạ hiện không có hội thoại nào khách nhắn xong rồi im.",
    },
))

_add(Skill(
    key="reengage_customers",
    name="Chăm lại khách đã mua",
    agent="sales",
    trigger="Khách đã có đơn hoàn thành, hoặc chủ shop yêu cầu chăm lại khách cũ.",
    intents=("chăm lại khách", "khách cũ", "mua lại", "past customers", "buy again"),
    inputs=("đơn đã hoàn thành", "hồ sơ CRM", "số tiền đơn gần nhất"),
    steps=("Lấy khách có đơn hoàn thành", "Ghép tên trong CRM", "Gửi lời mời mua lại kèm VietQR"),
    tools=("crm", "orders", "vietqr"),
    templates={
        "reengage": "Dạ {name} ơi, lần trước mình mua {product}. Đợt này shop còn hàng, mình lấy thêm không ạ? Chuyển khoản: {vietqr_url}.",
        "none": "Dạ chưa có khách nào đã hoàn thành đơn để chăm lại.",
    },
))


AGENT_EN = {"sales": "Sales", "care": "Customer care"}

SKILL_EN: dict[str, dict[str, object]] = {
    "consult_close": {
        "name": "Consult and close the order",
        "trigger": "The customer asks the price, stock, or sends a name, phone, and address to buy.",
        "inputs": ("message", "products in shop knowledge"),
        "steps": (
            "Match a product in shop knowledge",
            "Ask for any missing name, phone, or address",
            "Create the order when the details are complete and send VietQR when an amount exists",
        ),
    },
    "faq_script": {
        "name": "Answer from the shop script",
        "trigger": "The question matches an FAQ or a scripted shop answer.",
        "inputs": ("message", "FAQ and scripts in shop knowledge"),
        "steps": ("Find the closest FAQ", "Reply with the shop's saved answer and add nothing new"),
    },
    "order_status": {
        "name": "Check the order and shipping",
        "trigger": "The customer asks about an order, a tracking code, or where the parcel is.",
        "inputs": ("phone number or order id", "order", "shipment"),
        "steps": ("Find the order by phone or order id", "Read the stored GHN/GHTK shipment status", "Reply with the status"),
    },
    "returns_exchange": {
        "name": "Returns and exchanges",
        "trigger": "The customer wants to exchange, return, or report a damaged item.",
        "inputs": ("order id or phone number", "reason", "return policy"),
        "steps": ("Find the order and customer profile", "Apply the return window in shop knowledge", "Record the reason with the reply template"),
    },
    "followup_abandoned": {
        "name": "Follow up an unfinished chat",
        "trigger": "The customer sent the last message and went quiet, or the owner asks to follow unfinished chats.",
        "inputs": ("open conversations", "customer's last message", "draft order if any"),
        "steps": ("List conversations where the customer wrote last", "Read the customer name and any open order", "Draft one follow-up per conversation"),
    },
    "reengage_customers": {
        "name": "Re-engage past customers",
        "trigger": "A customer has a completed order, or the owner asks to contact past customers.",
        "inputs": ("completed orders", "CRM profile", "latest order amount"),
        "steps": ("Take customers with a completed order", "Match the CRM name", "Offer a repeat purchase with VietQR"),
    },
}


SKILL_TEMPLATES_EN: dict[str, dict[str, str]] = {
    "consult_close": {
        "consult": "{product} is in stock at {price}. How many {unit} would you like?",
        "close": "Order {summary} for {name}, delivery to {address}. Total {total}.",
        "payment": "Please pay by VietQR: {vietqr_url} (reference {ref}).",
        "need_info": "Please send {missing} so I can advise and close the order.",
    },
    "faq_script": {
        "answer": "{answer}",
        "unknown": "This is not in the shop script yet. I will ask the shop owner.",
    },
    "order_status": {
        "status": "Order #{order_id} ({status_label}) for {name}. Shipping {carrier} {tracking}: {shipping_status}.",
        "missing": "I could not find a matching order. Please send the phone number or order id again.",
    },
    "returns_exchange": {
        "policy": "The shop accepts returns within {days} days if the item is unused. I recorded order #{order_id} for {name}: {reason}.",
        "need_order": "Please send the order id or phone number so I can check the return.",
    },
    "followup_abandoned": {
        "followup": "{name}, do you still need help with {summary}?",
        "none": "No conversation is waiting after the customer's last message.",
    },
    "reengage_customers": {
        "reengage": "{name}, last time you bought {product}. The shop still has stock. Would you like more? Pay by VietQR: {vietqr_url}.",
        "none": "No customer has a completed order to follow up yet.",
    },
}


def preview_templates(skill: Skill, templates: dict[str, str], lang: str) -> dict[str, str]:
    if (lang or "vi").lower() != "en":
        return templates
    english = SKILL_TEMPLATES_EN.get(skill.key) or {}
    shown = dict(templates)
    for name, value in templates.items():
        if value == skill.templates.get(name) and name in english:
            shown[name] = english[name]
    return shown


def localized_skill(skill: Skill, lang: str) -> dict[str, object]:
    en = (lang or "vi").lower() == "en"
    overlay = SKILL_EN.get(skill.key) if en else None
    return {
        "name": (overlay or {}).get("name", skill.name),
        "trigger": (overlay or {}).get("trigger", skill.trigger),
        "inputs": list((overlay or {}).get("inputs", skill.inputs)),
        "steps": list((overlay or {}).get("steps", skill.steps)),
    }


def localized_agent_name(key: str, name: str, lang: str) -> str:
    if (lang or "vi").lower() == "en":
        return AGENT_EN.get(key, name)
    return name


def skills_for_agent(agent: str | None) -> list[Skill]:
    if agent is None:
        return list(SKILLS.values())
    keys = next((ks for key, _name, ks in AGENTS if key == agent), None)
    if keys is None:
        raise KeyError(agent)
    return [SKILLS[k] for k in keys]
