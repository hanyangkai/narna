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
    intents=("giá bao nhiêu", "bao nhiêu tiền", "còn hàng", "tư vấn", "chốt đơn", "đặt hàng", "lấy", "mua", "chuyển khoản"),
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
    intents=("kịch bản", "faq", "hỏi đáp"),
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
    intents=("đơn hàng", "mã đơn", "vận đơn", "giao tới đâu", "giao hàng", "tra cứu đơn", "ship"),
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
    intents=("đổi trả", "đổi hàng", "hoàn hàng", "trả hàng", "hàng lỗi", "hàng hỏng"),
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
    intents=("nhắc khách", "hội thoại bỏ dở", "khách im", "nhắc lại chat"),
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
    intents=("chăm lại khách", "khách cũ", "mua lại"),
    inputs=("đơn đã hoàn thành", "hồ sơ CRM", "số tiền đơn gần nhất"),
    steps=("Lấy khách có đơn hoàn thành", "Ghép tên trong CRM", "Gửi lời mời mua lại kèm VietQR"),
    tools=("crm", "orders", "vietqr"),
    templates={
        "reengage": "Dạ {name} ơi, lần trước mình mua {product}. Đợt này shop còn hàng, mình lấy thêm không ạ? Chuyển khoản: {vietqr_url}.",
        "none": "Dạ chưa có khách nào đã hoàn thành đơn để chăm lại.",
    },
))


def skills_for_agent(agent: str | None) -> list[Skill]:
    if agent is None:
        return list(SKILLS.values())
    keys = next((ks for key, _name, ks in AGENTS if key == agent), None)
    if keys is None:
        raise KeyError(agent)
    return [SKILLS[k] for k in keys]
