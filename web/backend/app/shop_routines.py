"""Four ready-made routines for a shop: order report, quiet customers, weekly posts, low stock.

Every figure comes from stored records. What is not stored is named as missing. Nothing here sends a
message or publishes a post: the owner copies the text or asks for it to be sent, which needs approval.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from uap.shop_work import READY_KINDS, save_shop_work, uses_shop_work

from .auth import get_org_optional
from .database import get_db
from .models import Organization

router = APIRouter()

QUIET_AFTER = timedelta(hours=2)
LOOK_BACK = timedelta(days=7)
MAX_CUSTOMERS = 10
CHANNEL_NAMES = {
    "messenger": "Messenger", "facebook": "Facebook", "instagram": "Instagram", "zalo": "Zalo", "shopee": "Shopee",
    "lazada": "Lazada", "tiktok": "TikTok Shop", "tiktok_shop": "TikTok Shop", "manual": "Nhập tay", "threads": "Threads",
}
NO_SHOP = "Chưa có shop nào trong tài khoản, nên chưa có số liệu để báo."

ROUTINES: list[dict[str, str]] = [
    {
        "id": "orders_day",
        "name": "Báo cáo đơn mỗi sáng",
        "schedule": "daily 07:30",
        "title": "Báo cáo đơn hôm qua",
        "prompt": "Báo số đơn, doanh thu, kênh bán và món bán chạy của hôm qua từ đơn đã lưu.",
    },
    {
        "id": "follow_up",
        "name": "Nhắc khách chưa chốt",
        "schedule": "daily 10:00",
        "title": "Khách hỏi mà chưa chốt",
        "prompt": "Liệt kê khách đã hỏi mà chưa đặt, kèm tin nhắn gợi ý. Không tự gửi tin cho khách.",
    },
    {
        "id": "week_posts",
        "name": "Viết bài tuần này",
        "schedule": "every monday 08:00",
        "title": "Ba bài đăng cho tuần này",
        "prompt": (
            "Viết 3 bài đăng Facebook cho tuần này bằng tiếng Việt, mỗi bài về một sản phẩm khác nhau trong dữ liệu bên dưới. "
            "Mỗi bài dưới 80 từ, có câu mở đầu, một lý do nên mua và lời mời nhắn tin. "
            "Chỉ dùng sản phẩm, giá và khuyến mãi có trong dữ liệu. Chỗ nào thiếu thì bỏ qua, không tự nghĩ ra. "
            "Đây là bản nháp, không đăng và không gọi công cụ nào."
        ),
    },
    {
        "id": "low_stock",
        "name": "Báo hàng sắp hết",
        "schedule": "daily 08:00",
        "title": "Hàng sắp hết",
        "prompt": "Báo món còn từ 5 trở xuống và món chưa ghi tồn kho.",
    },
]


def _money(value: Any, currency: str) -> str:
    amount = f"{int(value or 0):,}".replace(",", ".")
    return f"{amount}đ" if currency in {"", "VND"} else f"{amount} {currency}"


def _channel(key: str) -> str:
    return CHANNEL_NAMES.get(key, key or "Khác")


def _orders_day(db: Session, shop: Any, now: datetime) -> str:
    from .shop.crm.dashboard import build_dashboard, today_local
    from .shop.crm.records import use_shop_timezone
    from .shop.models import ShopOrder

    use_shop_timezone(shop)
    day = today_local(now) - timedelta(days=1)
    label = day.strftime("%d/%m/%Y")
    if not db.query(ShopOrder.id).filter(ShopOrder.shop_id == shop.id).first():
        return "Chưa có đơn nào được lưu trong NARNA, nên chưa có số liệu để báo."
    board = build_dashboard(db, shop, day, day, now=now)
    kpis = board["kpis"]
    currency = str(board.get("currency") or "")
    before = kpis["previous"]
    waiting = db.query(ShopOrder.id).filter(ShopOrder.shop_id == shop.id, ShopOrder.status == "new").count()
    if kpis["orders"]:
        lines = [
            f"Hôm qua ({label}) có **{kpis['orders']} đơn**, doanh thu **{_money(kpis['revenue'], currency)}**. "
            f"Hôm trước đó có {before['orders']} đơn, {_money(before['revenue'], currency)}."
        ]
        lines += [f"- {_channel(row['channel'])}: {row['orders']} đơn, {_money(row['revenue'], currency)}" for row in board["by_channel"] if row["orders"]]
        top = [f"{row['name']} ({row['qty']})" for row in board["top_products"][:3]]
        if top:
            lines.append(f"- Bán chạy: {', '.join(top)}")
    else:
        lines = [f"Hôm qua ({label}) không có đơn nào được lưu. Hôm trước đó có {before['orders']} đơn, {_money(before['revenue'], currency)}."]
    if kpis.get("canceled_orders"):
        lines.append(f"- Đơn hủy: {kpis['canceled_orders']}, không tính vào doanh thu")
    if waiting:
        lines.append(f"- Đang chờ xác nhận: {waiting} đơn")
    return "\n".join(lines)


def _follow_up(db: Session, shop: Any, now: datetime) -> str:
    from .shop.channels.windows import WindowError, plan_owner_reply
    from .shop.models import ShopConversation, ShopOrder
    from .shop.orders import load_draft
    from .shop.plans import aware

    bought = {
        row[0]
        for row in db.query(ShopOrder.conversation_id).filter(
            ShopOrder.shop_id == shop.id, ShopOrder.conversation_id.isnot(None), ShopOrder.status != "canceled"
        )
    }
    rows = (
        db.query(ShopConversation)
        .filter(
            ShopConversation.shop_id == shop.id,
            ShopConversation.channel != "playground",
            ShopConversation.status != "closed",
            ShopConversation.last_customer_at.isnot(None),
        )
        .order_by(ShopConversation.last_customer_at.desc())
        .limit(200)
        .all()
    )
    quiet = [
        row for row in rows
        if row.id not in bought and QUIET_AFTER <= now - aware(row.last_customer_at) <= LOOK_BACK
    ]
    if not rows:
        return "Chưa có cuộc trò chuyện nào với khách, nên chưa có ai để nhắc."
    if not quiet:
        return "Trong 7 ngày qua không có khách nào hỏi mà chưa đặt."
    reachable, late = [], []
    for row in quiet:
        items = [str(item.get("name") or "") for item in load_draft(row).get("items") or [] if isinstance(item, dict) and item.get("name")]
        name = (row.customer_name or "").strip()
        hours = int((now - aware(row.last_customer_at)).total_seconds() // 3600)
        about = f", đang hỏi {', '.join(items[:2])}" if items else ""
        ago = f"{hours} giờ" if hours < 48 else f"{hours // 24} ngày"
        head = f"**{name or 'Khách chưa có tên'}** ({_channel(row.channel)}), nhắn lần cuối {ago} trước{about}"
        try:
            plan_owner_reply(row, now)
        except WindowError:
            late.append(f"- {head}")
            continue
        greeting = f"Dạ {name} ơi" if name else "Dạ mình ơi"
        want = f"{items[0]}" if items else "sản phẩm bên em"
        reachable.append(f"- {head}\n  Tin gợi ý: \"{greeting}, mình còn quan tâm {want} không ạ? Cần tư vấn thêm gì mình cứ nhắn em nhé.\"")
    lines = [f"Có {len(quiet)} khách hỏi trong 7 ngày qua mà chưa đặt. Em chưa gửi tin nào."]
    if reachable:
        lines += ["", f"Còn trong hạn nhắn tin ({len(reachable)}):", *reachable[:MAX_CUSTOMERS]]
        if len(reachable) > MAX_CUSTOMERS:
            lines.append(f"- và {len(reachable) - MAX_CUSTOMERS} khách nữa trong Hộp thư")
    if late:
        lines += ["", f"Đã quá hạn nhắn tin của nền tảng, chờ khách nhắn lại ({len(late)}):", *late[:5]]
        if len(late) > 5:
            lines.append(f"- và {len(late) - 5} khách nữa")
    return "\n".join(lines)


def _low_stock(db: Session, shop: Any, _now: datetime) -> str:
    from .shop.commerce.catalog import LOW_STOCK, catalog_products

    products = catalog_products(db, shop)
    if not products:
        return "Shop chưa có sản phẩm nào trong danh mục, nên chưa kiểm được tồn kho."
    known = [row for row in products if row["stock"] is not None]
    unknown = [str(row["name"]) for row in products if row["stock"] is None]
    if not known:
        return f"Cả {len(products)} sản phẩm đều chưa ghi tồn kho, nên em chưa biết món nào sắp hết. Anh/chị điền số tồn ở Bán hàng, mục Tồn kho."
    low = sorted((row for row in known if row["stock"] <= LOW_STOCK), key=lambda row: int(row["stock"]))
    if low:
        lines = [f"Có {len(low)} món còn từ {LOW_STOCK} trở xuống:"]
        lines += [f"- {row['name']}: " + (f"còn {int(row['stock'])}" if int(row["stock"]) > 0 else "hết hàng") for row in low[:20]]
    else:
        lines = [f"Không có món nào còn từ {LOW_STOCK} trở xuống, trong {len(known)} món có ghi tồn kho."]
    if unknown:
        more = "" if len(unknown) <= 5 else f" và {len(unknown) - 5} món nữa"
        lines.append(f"- Chưa ghi tồn kho: {', '.join(unknown[:5])}{more}")
    return "\n".join(lines)


def _week_posts(db: Session, shop: Any, _now: datetime) -> str:
    from .shop.knowledge import load_knowledge

    data = load_knowledge(db, shop.id)
    currency = str(shop.currency or "")
    products = [row for row in data["products"] if row.get("stock") is None or int(row["stock"]) > 0]
    if not products:
        return ""
    lines = [f"Shop: {shop.name}"]
    if data.get("description"):
        lines.append(f"Giới thiệu: {str(data['description'])[:400]}")
    for row in products[:12]:
        price = f", giá {_money(row['price'], currency)}" if row.get("price") else ", chưa có giá"
        note = f", {str(row['note'])[:160]}" if row.get("note") else ""
        lines.append(f"- {row['name']}{price}{note}")
    lines += [f"Khuyến mãi: {promo[:200]}" for promo in data["promos"][:5]] or ["Khuyến mãi: không có"]
    return "\n".join(lines)


_BUILDERS = {"orders_day": _orders_day, "follow_up": _follow_up, "low_stock": _low_stock, "week_posts": _week_posts}


def shop_texts(db: Session, org_id: int, *, now: datetime | None = None) -> dict[str, str]:
    from .shop.models import Shop

    moment = now or datetime.now(timezone.utc)
    shops = db.query(Shop).filter(Shop.org_id == org_id).order_by(Shop.id.asc()).limit(3).all()
    texts: dict[str, str] = {}
    for kind, build in _BUILDERS.items():
        if not shops:
            texts[kind] = NO_SHOP if kind in READY_KINDS else ""
            continue
        parts = [(shop.name, build(db, shop, moment)) for shop in shops]
        parts = [(name, text) for name, text in parts if text]
        texts[kind] = parts[0][1] if len(shops) == 1 and parts else "\n\n".join(f"**{name}**\n\n{text}" for name, text in parts)
    return texts


def refresh_shop_work(db: Session, org_id: int, workspace: Any) -> None:
    """Write fresh figures before routines run. Does nothing for an account without a shop routine."""
    if uses_shop_work(workspace):
        save_shop_work(workspace, shop_texts(db, org_id))


def _nodes(row: dict[str, str], zone: str) -> list[dict[str, Any]]:
    return [
        {"nodeId": "step_1", "type": "trigger", "title": "Bắt đầu", "prompt": row["schedule"], "schedule": row["schedule"], "timezone": zone},
        {"nodeId": "step_2", "type": "action", "title": row["title"], "prompt": row["prompt"], "shopData": row["id"]},
    ]


def _shop_zone(db: Session, org_id: int) -> str:
    from .shop.models import Shop

    shop = db.query(Shop).filter(Shop.org_id == org_id).order_by(Shop.id.asc()).first()
    return str(shop.timezone or "Asia/Ho_Chi_Minh") if shop else "Asia/Ho_Chi_Minh"


@router.get("/v1/shop-routines")
def shop_routines(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from uap.agent_workflows import WorkflowStore

    from .agent_os_api import _require

    resolved, ws, _principal = _require(request, org, db, "workspace.read")
    saved = {
        node.get("shopData"): row["workflowId"]
        for row in WorkflowStore(ws).list_workflows()
        for node in row.get("nodes") or []
        if node.get("shopData")
    }
    zone = _shop_zone(db, resolved.id)
    return {
        "ok": True,
        "routines": [
            {**{key: row[key] for key in ("id", "name", "schedule")}, "timezone": zone, "nodes": _nodes(row, zone), "workflowId": saved.get(row["id"])}
            for row in ROUTINES
        ],
    }


@router.post("/v1/shop-routines/{routine_id}/try")
def try_shop_routine(
    routine_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Show what the routine would report now. Nothing is scheduled or sent."""
    from .agent_os_api import _require

    resolved, ws, principal = _require(request, org, db, "workspace.write")
    row = next((item for item in ROUTINES if item["id"] == routine_id), None)
    if row is None:
        raise HTTPException(status_code=404, detail="routine not found")
    text = shop_texts(db, resolved.id).get(routine_id) or ""
    if routine_id in READY_KINDS:
        return {"ok": True, "text": text}
    if not text:
        return {"ok": True, "text": "Shop chưa có sản phẩm nào trong danh mục, nên em chưa có gì để viết bài."}
    from uap.execution_integrity import execution_block_reason
    from uap.narna_agent import NarnaAgent

    from .main import _router_for_org
    from .tenants import tenant_id_for_org

    agent = NarnaAgent(workspace=ws, tenant_id=tenant_id_for_org(resolved.id), router=_router_for_org(resolved))
    try:
        result = agent.ask(f"{row['prompt']}\n\n{text}", channel="workflow", capture_skill=False, use_tools=False, principal=principal)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Mô hình đang bận. Anh/chị thử lại sau ít phút.") from exc
    if execution_block_reason(result):
        raise HTTPException(status_code=409, detail="Chưa có mô hình trực tiếp nên em chưa viết bài được.")
    return {"ok": True, "text": str(result.get("answer") or "")}
