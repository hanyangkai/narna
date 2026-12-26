"""Live wrappers around existing Nana adapters, plus pending connectors for platforms
that do not yet have partner access. Capability rows are taken from the existing adapters
whenever those adapters already exist — this file does not invent support.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from .. import config
from ..models import Shop, ShopAdAccount, ShopChannelAccount, ShopPage
from .sdk import (
    AVAILABLE, DEFERRED, FLAGGED, NOT_POSSIBLE, PENDING, PERMISSION, UNSUPPORTED,
    APPROVAL, PREPARE, READ, Capability, ConnectionHealth, Connector, ConnectorUnavailable,
    Credential, PendingConnector, cap,
)


def _iso(dt: Any) -> str | None:
    return dt.isoformat() if dt is not None else None


def _channel_caps(adapter: Any) -> dict[str, Capability]:
    c = adapter.capabilities
    mapping = {
        "inbound_messages": c.inbound_messages,
        "reply_messages": c.reply_messages,
        "inbound_comments": c.inbound_comments,
        "reply_comments": c.reply_comments,
        "private_reply": c.private_reply,
        "publish_post": c.publish_post,
        "schedule_post": c.schedule_post,
        "insights": c.insights,
        "poll_replies": c.poll_replies,
    }
    out: dict[str, Capability] = {}
    for key, on in mapping.items():
        klass = APPROVAL if key in ("reply_messages", "reply_comments", "private_reply", "publish_post") else READ
        if on:
            out[key] = cap(key, AVAILABLE, f"{adapter.title} đã triển khai.", klass)
        else:
            reason = next((u.reason for u in adapter.unsupported if u.capability == key), "Nền tảng không hỗ trợ hoặc chưa triển khai.")
            status = NOT_POSSIBLE if any(u.capability == key for u in adapter.unsupported) else UNSUPPORTED
            out[key] = cap(key, status, reason, klass)
    for u in adapter.unsupported:
        if u.capability not in out:
            out[u.capability] = cap(u.capability, NOT_POSSIBLE, u.reason, READ)
    return out


class ChannelConnector(Connector):
    def __init__(self, adapter_key: str, category: str = "social"):
        self.adapter_key = adapter_key
        self.category = category

    def _adapter(self):
        from ..channels import registry as channel_registry
        return channel_registry.get(self.adapter_key)

    @property
    def key(self) -> str:  # type: ignore[override]
        return self.adapter_key

    @property
    def title(self) -> str:  # type: ignore[override]
        return self._adapter().title

    @property
    def description(self) -> str:  # type: ignore[override]
        return self._adapter().description

    def capabilities(self) -> dict[str, Capability]:
        return _channel_caps(self._adapter())

    def credentials(self) -> tuple[Credential, ...]:
        return tuple(Credential(e.name, e.purpose, e.required_live, e.secret) for e in self._adapter().env_vars)

    def health(self, db: Session, shop: Shop) -> ConnectionHealth:
        from ..channels import registry as channel_registry
        st = channel_registry.status_of(db, shop, self._adapter())
        status = st.get("status") or "not_connected"
        missing = [e.name for e in self._adapter().env_vars if e.required_live and not config.env(e.name)]
        warnings = []
        if config.is_live() and missing:
            warnings.append("missing_credentials")
        return ConnectionHealth(
            status=status, accounts=list(st.get("accounts") or []),
            missing_credentials=missing if config.is_live() else [], warnings=warnings,
        )

    def describe(self) -> dict[str, Any]:
        d = super().describe()
        d["implementation"] = "live_adapter"
        d["adapter"] = self.adapter_key
        return d

    def sync(self, db: Session, shop: Shop, resource: str = "all", **kwargs: Any) -> dict[str, Any]:
        health = self.health(db, shop)
        if health.status != "connected":
            raise ConnectorUnavailable(self.key, "sync", f"{self.title} chưa kết nối.", PENDING)
        from .social_pull import pull_social

        pulled = pull_social(db, shop, self.key)
        pulled["resource"] = resource
        pulled["accounts"] = len(health.accounts)
        return pulled


class MarketplaceConnector(Connector):
    def __init__(self, channel: str):
        self.channel = channel
        self.key = channel
        self.category = "commerce"

    def _adapter(self):
        from ..channels.marketplace.registry import get_adapter
        from ..channels.marketplace.router import install_marketplaces  # noqa: F401
        from ..channels.marketplace import registry as mp_reg
        if self.channel not in mp_reg.channels():
            from ..channels.marketplace.router import install_marketplaces
            # registry fills on import of channel packages
            from ..channels import lazada, shopee  # noqa: F401
        return get_adapter(self.channel)

    def _ensure(self) -> None:
        from ..channels import lazada, shopee  # noqa: F401

    @property
    def title(self) -> str:  # type: ignore[override]
        self._ensure()
        return self._adapter().display_name

    @property
    def description(self) -> str:  # type: ignore[override]
        return f"Kết nối {self.title} qua API đối tác chính thức."

    def capabilities(self) -> dict[str, Capability]:
        self._ensure()
        out: dict[str, Capability] = {}
        for key, c in self._adapter().capabilities().items():
            klass = APPROVAL if key in ("chat", "reviews") else READ
            out[key] = cap(key, c.status, c.reason, klass, c.doc_url)
        out["inventory"] = cap("inventory", out.get("products", cap("products", DEFERRED)).status,
                               "Tồn kho đọc từ đồng bộ sản phẩm; không ghi đè kho khi dữ liệu cũ.", READ)
        return out

    def health(self, db: Session, shop: Shop) -> ConnectionHealth:
        from ..channels.marketplace.models import ShopMpAccount
        from ..channels.marketplace import service as mp_service
        rows = db.query(ShopMpAccount).filter(ShopMpAccount.shop_id == shop.id, ShopMpAccount.channel == self.channel).all()
        accounts = [mp_service.account_dict(r) for r in rows]
        if not rows:
            status = "not_connected"
        elif any(r.status == "reauth_required" for r in rows):
            status = "needs_reauth"
        elif all(r.status == "revoked" for r in rows):
            status = "not_connected"
        else:
            status = "connected"
        last = max((r.last_order_sync_at for r in rows if r.last_order_sync_at), default=None)
        err = next((r.last_error for r in rows if r.last_error), "")
        warnings = sorted({w for a in accounts for w in a.get("warnings") or []})
        return ConnectionHealth(status=status, accounts=accounts, last_success_at=_iso(last),
                                last_error=err, warnings=warnings)

    def describe(self) -> dict[str, Any]:
        d = super().describe()
        d["implementation"] = "live_adapter"
        return d

    def sync(self, db: Session, shop: Shop, resource: str = "all", **kwargs: Any) -> dict[str, Any]:
        from ..channels.marketplace.models import ShopMpAccount
        from ..channels.marketplace import service as mp_service
        self._ensure()
        adapter = self._adapter()
        query = db.query(ShopMpAccount).filter(
            ShopMpAccount.shop_id == shop.id, ShopMpAccount.channel == self.channel)
        account_id = kwargs.get("account_id")
        if account_id is not None:
            # Operator sync names one account so the adapter can return its real auth error.
            query = query.filter(ShopMpAccount.id == int(account_id))
        else:
            query = query.filter(ShopMpAccount.status == "connected")
        rows = query.all()
        if not rows:
            raise ConnectorUnavailable(self.key, "sync", f"Chưa kết nối {self.title}.", PENDING)
        days = int(kwargs.get("days") or 15)
        overwrite = bool(kwargs.get("overwrite_prices") or False)
        results = []
        for acc in rows:
            item: dict[str, Any] = {"account_id": acc.id}
            if resource in ("all", "orders"):
                item["orders"] = mp_service.sync_orders(db, acc, adapter, days=days)
            if resource in ("all", "products"):
                item["products"] = mp_service.sync_products(db, acc, adapter, overwrite_prices=overwrite)
            results.append(item)
        return {"ok": True, "connector": self.key, "results": results}


class TikTokShopConnector(Connector):
    key = "tiktok_shop"
    title = "TikTok Shop"
    category = "commerce"
    description = "Đồng bộ đơn, sản phẩm và chat (khi được duyệt) qua TikTok Shop Partner API."
    version = "1.0.0"

    def capabilities(self) -> dict[str, Capability]:
        return {
            "orders": cap("orders", AVAILABLE, "Đồng bộ đơn TikTok Shop.", READ),
            "products": cap("products", AVAILABLE, "Đồng bộ sản phẩm vào kiến thức shop.", READ),
            "inventory": cap("inventory", AVAILABLE, "Tồn kho đọc từ đồng bộ sản phẩm.", READ),
            "chat": cap("chat", PERMISSION, "Chat người mua cần scope seller.customer_service và TikTok duyệt.", APPROVAL),
            "publish_post": cap("publish_post", DEFERRED,
                                "Đăng video mua sắm cần creator token, không dùng seller token.", APPROVAL),
            "webhooks": cap("webhooks", AVAILABLE, "Xác thực chữ ký webhook TikTok Shop.", READ),
        }

    def credentials(self) -> tuple[Credential, ...]:
        return (
            Credential("NANA_TIKTOK_APP_KEY", "TikTok Shop app key"),
            Credential("NANA_TIKTOK_APP_SECRET", "TikTok Shop app secret", secret=True),
        )

    def health(self, db: Session, shop: Shop) -> ConnectionHealth:
        from ..channels.tiktok_shop.models import TikTokConnection
        rows = db.query(TikTokConnection).filter(TikTokConnection.shop_id == shop.id).all()
        accounts = [{"id": r.id, "external_id": r.tiktok_shop_id, "name": r.shop_name, "status": r.status} for r in rows]
        connected = [r for r in rows if r.status == "connected"]
        if connected:
            status = "connected"
        elif any(r.status == "reauth_required" for r in rows):
            status = "needs_reauth"
        else:
            status = "not_connected"
        last = None
        err = next((r.last_error for r in rows if r.last_error), "")
        return ConnectionHealth(status=status, accounts=accounts, last_success_at=last, last_error=err,
                                missing_credentials=self.missing_credentials())

    def describe(self) -> dict[str, Any]:
        d = super().describe()
        d["implementation"] = "live_adapter"
        return d

    def sync(self, db: Session, shop: Shop, resource: str = "all", **kwargs: Any) -> dict[str, Any]:
        health = self.health(db, shop)
        if health.status != "connected":
            raise ConnectorUnavailable(self.key, "sync", "Chưa kết nối TikTok Shop.", PENDING)
        from ..channels.tiktok_shop.client import get_client
        from ..channels.tiktok_shop.connection import connected_shops
        from ..channels.tiktok_shop.errors import TikTokError
        from ..channels.tiktok_shop.order_sync import sync_orders
        from ..channels.tiktok_shop.product_sync import sync_products
        wanted = kwargs.get("connection_id")
        conns = [c for c in connected_shops(db, shop) if wanted is None or c.id == wanted]
        if not conns:
            raise ConnectorUnavailable(self.key, "sync", "Chưa kết nối TikTok Shop này.", PENDING)
        client = get_client()
        out: dict[str, Any] = {"ok": True, "connector": self.key}
        failed: list[TikTokError] = []
        for conn in conns:
            try:
                if resource in ("all", "orders"):
                    out["orders"] = _add_counts(out.get("orders"), sync_orders(db, shop, conn, client))
                if resource in ("all", "products"):
                    out["products"] = _add_counts(out.get("products"), sync_products(db, shop, conn, client))
            except TikTokError as e:  # one shop's lapsed login must not stop the others
                db.rollback()
                conn.last_error = str(e)[:255]
                db.commit()
                failed.append(e)
        if len(failed) == len(conns):
            raise failed[0]
        if failed:
            out["ok"], out["failed_shops"] = False, len(failed)
        return out


def _add_counts(total: dict[str, Any] | None, part: dict[str, Any]) -> dict[str, Any]:
    if total is None:
        return dict(part)
    return {k: total[k] + v if k in total and k != "since" else v for k, v in part.items()}


class MetaAdsConnector(Connector):
    key = "meta_ads"
    title = "Meta Ads"
    category = "ads"
    description = "Báo cáo và nháp quảng cáo Facebook. Không có đường kích hoạt chi tiêu."

    def capabilities(self) -> dict[str, Capability]:
        return {
            "insights": cap("insights", AVAILABLE, "Đọc số liệu chiến dịch khi đã kết nối tài khoản quảng cáo.", READ),
            "draft_ads": cap("draft_ads", AVAILABLE, "Tạo nháp luôn ở trạng thái PAUSED.", PREPARE),
            "activate_ads": cap("activate_ads", NOT_POSSIBLE,
                                "Nana không kích hoạt quảng cáo. Chủ shop tự bật trên Meta Ads Manager.", APPROVAL),
            "roas": cap("roas", PERMISSION, "ROAS chỉ tính khi có doanh thu đơn hàng khớp chiến dịch; không bịa.", READ),
        }

    def health(self, db: Session, shop: Shop) -> ConnectionHealth:
        row = db.query(ShopAdAccount).filter(ShopAdAccount.shop_id == shop.id).first()
        if row is None:
            return ConnectionHealth(status="not_connected")
        return ConnectionHealth(
            status="connected" if row.status == "connected" else row.status,
            accounts=[{"id": row.id, "external_id": row.ad_account_id, "name": row.name, "status": row.status}],
        )

    def describe(self) -> dict[str, Any]:
        d = super().describe()
        d["implementation"] = "live_adapter"
        return d


class ShippingConnector(Connector):
    def __init__(self, provider: str, title: str):
        self.key = provider
        self.title = title
        self.category = "infrastructure"
        self.description = f"Tạo vận đơn {title} cho đơn nội địa."

    def capabilities(self) -> dict[str, Capability]:
        return {
            "create_shipment": cap("create_shipment", AVAILABLE, "Tạo vận đơn khi chủ shop yêu cầu.", APPROVAL),
            "track": cap("track", AVAILABLE, "Theo dõi trạng thái vận đơn.", READ),
        }

    def health(self, db: Session, shop: Shop) -> ConnectionHealth:
        from ..shipping.models import ShopShippingConnection
        row = db.query(ShopShippingConnection).filter(
            ShopShippingConnection.shop_id == shop.id, ShopShippingConnection.provider == self.key).first()
        if row is None:
            return ConnectionHealth(status="not_connected")
        return ConnectionHealth(
            status=row.status, last_error=row.last_error,
            accounts=[{"id": row.id, "external_id": row.shop_ref, "name": self.title, "status": row.status}],
        )

    def describe(self) -> dict[str, Any]:
        d = super().describe()
        d["implementation"] = "live_adapter"
        return d


class SheetsAddonConnector(Connector):
    key = "google_sheets"
    title = "Google Sheets"
    category = "infrastructure"
    description = "Xuất sự kiện shop qua add-on Webhook → Sheets. Kết nối thật khi chủ shop cấu hình URL."

    def capabilities(self) -> dict[str, Capability]:
        return {
            "export_events": cap("export_events", FLAGGED, "Bật add-on Webhook-Sheets trong Tiện ích mở rộng.", PREPARE),
            "read_sheet": cap("read_sheet", DEFERRED, "Chưa đọc ngược từ Google Sheets API.", READ),
        }

    def health(self, db: Session, shop: Shop) -> ConnectionHealth:
        from ..models import ShopAddon
        row = db.query(ShopAddon).filter(ShopAddon.shop_id == shop.id, ShopAddon.addon_key == "webhook_sheets").first()
        if row and row.enabled:
            return ConnectionHealth(status="connected", accounts=[{"id": row.id, "name": "Webhook Sheets", "status": "connected"}])
        return ConnectionHealth(status="not_connected", warnings=["configure_in_addons"])

    def describe(self) -> dict[str, Any]:
        d = super().describe()
        d["implementation"] = "addon"
        return d


def _pending(key: str, title: str, category: str, description: str, caps: dict[str, Capability],
             creds: tuple[Credential, ...], hint: str) -> PendingConnector:
    return PendingConnector(key, title, category, description, caps, creds, hint)


def pending_connectors() -> list[PendingConnector]:
    social_read = {
        "account": cap("account", PENDING, "Chưa có OAuth / partner access.", READ),
        "publish_post": cap("publish_post", PENDING, "Chưa triển khai đăng bài qua API chính thức.", APPROVAL),
        "insights": cap("insights", PENDING, "Chưa đọc analytics.", READ),
        "inbox": cap("inbox", PENDING, "Chưa đọc tin nhắn / bình luận.", READ),
    }
    commerce_pending = {
        "orders": cap("orders", PENDING, "Chưa có thông tin xác thực đối tác.", READ),
        "products": cap("products", PENDING, "Chưa đồng bộ catalog.", READ),
        "inventory": cap("inventory", PENDING, "Chưa đọc tồn kho.", READ),
        "webhooks": cap("webhooks", PENDING, "Chưa nhận webhook.", READ),
    }
    ads_pending = {
        "insights": cap("insights", PENDING, "Chưa kết nối tài khoản quảng cáo.", READ),
        "mutate": cap("mutate", PENDING, "Mọi thay đổi ngân sách cần phê duyệt và API chính thức.", APPROVAL),
    }
    return [
        _pending("facebook_groups", "Facebook Groups", "social",
                 "Meta hạn chế mạnh API Groups. Không tự động hóa nhóm khi API không cho phép.",
                 {"read_group": cap("read_group", DEFERRED, "Groups API bị hạn chế; chỉ dùng khi Meta cấp quyền chính thức.", READ),
                  "publish": cap("publish", NOT_POSSIBLE, "Không đăng bài nhóm khi API không hỗ trợ.", APPROVAL)},
                 (Credential("NANA_FB_APP_SECRET", "Meta app secret", secret=True),),
                 "Cần Meta App Review cho Groups API nếu còn được cấp."),
        _pending("tiktok", "TikTok (organic)", "social",
                 "Tài khoản TikTok Content Posting / Display API, tách biệt với TikTok Shop.",
                 social_read,
                 (Credential("NANA_TIKTOK_CLIENT_KEY", "TikTok for Developers client key"),
                  Credential("NANA_TIKTOK_CLIENT_SECRET", "TikTok client secret", secret=True)),
                 "Tạo app TikTok for Developers và xin Content Posting API."),
        _pending("youtube", "YouTube", "social",
                 "YouTube Data API cho kênh đã ủy quyền.",
                 {**social_read, "inbox": cap("inbox", UNSUPPORTED, "YouTube không có inbox DM thương mại tương đương Messenger.", READ)},
                 (Credential("NANA_GOOGLE_CLIENT_ID", "Google OAuth client id"),
                  Credential("NANA_GOOGLE_CLIENT_SECRET", "Google OAuth client secret", secret=True)),
                 "Bật YouTube Data API v3 và OAuth consent."),
        _pending("linkedin", "LinkedIn", "social",
                 "LinkedIn Community Management / Marketing APIs.",
                 social_read,
                 (Credential("NANA_LINKEDIN_CLIENT_ID", "LinkedIn client id"),
                  Credential("NANA_LINKEDIN_CLIENT_SECRET", "LinkedIn client secret", secret=True)),
                 "Tạo LinkedIn app và xin quyền tổ chức."),
        _pending("x", "X", "social",
                 "X API v2 cho tài khoản đã ủy quyền.",
                 social_read,
                 (Credential("NANA_X_CLIENT_ID", "X OAuth client id"),
                  Credential("NANA_X_CLIENT_SECRET", "X client secret", secret=True)),
                 "Tạo X developer app với OAuth 2.0."),
        _pending("pinterest", "Pinterest", "social",
                 "Pinterest API v5 cho tài khoản doanh nghiệp.",
                 social_read,
                 (Credential("NANA_PINTEREST_APP_ID", "Pinterest app id"),
                  Credential("NANA_PINTEREST_APP_SECRET", "Pinterest app secret", secret=True)),
                 "Tạo Pinterest app và kết nối tài khoản doanh nghiệp."),
        _pending("amazon", "Amazon", "commerce",
                 "Amazon Selling Partner API.",
                 commerce_pending,
                 (Credential("NANA_AMAZON_CLIENT_ID", "SP-API LWA client id"),
                  Credential("NANA_AMAZON_CLIENT_SECRET", "SP-API client secret", secret=True),
                  Credential("NANA_AMAZON_REFRESH_TOKEN", "SP-API refresh token", secret=True)),
                 "Đăng ký Amazon SP-API và ủy quyền seller."),
        _pending("shopify", "Shopify", "commerce",
                 "Shopify Admin API (custom app hoặc public app).",
                 commerce_pending,
                 (Credential("NANA_SHOPIFY_API_KEY", "Shopify API key"),
                  Credential("NANA_SHOPIFY_API_SECRET", "Shopify API secret", secret=True)),
                 "Tạo custom app trên Shopify admin và cấp scopes products/orders/inventory."),
        _pending("woocommerce", "WooCommerce", "commerce",
                 "WooCommerce REST API với consumer key của cửa hàng.",
                 commerce_pending,
                 (Credential("NANA_WOO_STORE_URL", "URL cửa hàng WooCommerce"),
                  Credential("NANA_WOO_CONSUMER_KEY", "Consumer key", secret=True),
                  Credential("NANA_WOO_CONSUMER_SECRET", "Consumer secret", secret=True)),
                 "Tạo REST API key trong WooCommerce → Settings → Advanced."),
        _pending("bigcommerce", "BigCommerce", "commerce",
                 "BigCommerce REST API.",
                 commerce_pending,
                 (Credential("NANA_BIGCOMMERCE_STORE_HASH", "Store hash"),
                  Credential("NANA_BIGCOMMERCE_ACCESS_TOKEN", "API access token", secret=True)),
                 "Tạo API account trên BigCommerce control panel."),
        _pending("tiktok_ads", "TikTok Ads", "ads", "TikTok Marketing API.", ads_pending,
                 (Credential("NANA_TIKTOK_ADS_APP_ID", "TikTok Marketing app id"),
                  Credential("NANA_TIKTOK_ADS_SECRET", "TikTok Marketing secret", secret=True)),
                 "Tạo TikTok Marketing API app."),
        _pending("google_ads", "Google Ads", "ads", "Google Ads API.", ads_pending,
                 (Credential("NANA_GOOGLE_ADS_DEVELOPER_TOKEN", "Developer token", secret=True),
                  Credential("NANA_GOOGLE_CLIENT_ID", "Google OAuth client id")),
                 "Xin Google Ads API developer token."),
        _pending("linkedin_ads", "LinkedIn Ads", "ads", "LinkedIn Marketing API.", ads_pending,
                 (Credential("NANA_LINKEDIN_CLIENT_ID", "LinkedIn client id"),),
                 "Xin quyền Advertising API."),
        _pending("amazon_ads", "Amazon Ads", "ads", "Amazon Advertising API.", ads_pending,
                 (Credential("NANA_AMAZON_ADS_CLIENT_ID", "Amazon Ads client id"),),
                 "Đăng ký Amazon Advertising API."),
        _pending("google_drive", "Google Drive", "infrastructure", "Google Drive API.",
                 {"files": cap("files", PENDING, "Chưa kết nối OAuth Google.", READ)},
                 (Credential("NANA_GOOGLE_CLIENT_ID", "Google OAuth client id"),),
                 "Bật Drive API."),
        _pending("gmail", "Gmail", "infrastructure", "Gmail API cho hộp thư cửa hàng.",
                 {"inbox": cap("inbox", PENDING, "Chưa kết nối Gmail.", READ),
                  "send": cap("send", PENDING, "Gửi thư cần phê duyệt.", APPROVAL)},
                 (Credential("NANA_GOOGLE_CLIENT_ID", "Google OAuth client id"),),
                 "Bật Gmail API."),
        _pending("ga4", "Google Analytics 4", "infrastructure", "GA4 Data API.",
                 {"reports": cap("reports", PENDING, "Chưa kết nối GA4 property.", READ)},
                 (Credential("NANA_GA4_PROPERTY_ID", "GA4 property id"),
                  Credential("NANA_GOOGLE_CLIENT_ID", "Google OAuth client id")),
                 "Cấp quyền Analytics Read."),
        _pending("crm_generic", "CRM", "infrastructure", "Kết nối CRM bên ngoài (HubSpot, v.v.).",
                 {"contacts": cap("contacts", PENDING, "CRM nội bộ Nana đã có; CRM ngoài chưa kết nối.", READ)},
                 (), "Chọn nhà cung cấp CRM và cung cấp OAuth."),
        _pending("erp_generic", "ERP", "infrastructure", "Đồng bộ ERP.",
                 {"inventory": cap("inventory", PENDING, "Chưa kết nối ERP.", READ)},
                 (), "Cung cấp endpoint ERP được ủy quyền."),
        _pending("payments", "Thanh toán", "infrastructure", "Cổng thanh toán ngoài VietQR nội bộ.",
                 {"status": cap("status", PENDING, "VietQR nội bộ đã có; cổng khác chưa kết nối.", READ)},
                 (), "Kết nối cổng thanh toán chính thức."),
        _pending("accounting", "Kế toán", "infrastructure", "Phần mềm kế toán.",
                 {"export": cap("export", PENDING, "Chưa kết nối phần mềm kế toán.", PREPARE)},
                 (), "Kết nối phần mềm kế toán được ủy quyền."),
    ]


def live_connectors() -> list[Connector]:
    return [
        ChannelConnector("facebook"),
        ChannelConnector("instagram"),
        ChannelConnector("zalo"),
        ChannelConnector("threads"),
        MarketplaceConnector("shopee"),
        MarketplaceConnector("lazada"),
        TikTokShopConnector(),
        MetaAdsConnector(),
        ShippingConnector("ghn", "GHN"),
        ShippingConnector("ghtk", "GHTK"),
        SheetsAddonConnector(),
    ]
