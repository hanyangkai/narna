"""Accesstrade publisher API.

Docs: https://developers.accesstrade.vn (campaigns, product_link/create, transactions,
TikTok Shop create_link v2). Network only when NANA_SHOP_MODE=live.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

from .. import config
from ..http import HttpError, Transport, urllib_transport

BASE = "https://api.accesstrade.vn"
WINDOW = timedelta(days=30)
PAGE_SIZE = 100
MAX_CALLS = 8  # the transactions API allows 10 requests a minute


class AccesstradeError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class Accesstrade(ABC):
    @abstractmethod
    def campaigns(self, token: str) -> list[dict[str, Any]]: ...

    @abstractmethod
    def create_link(self, token: str, url: str, code: str, channel: str, campaign_id: str | None) -> str:
        """A tracked link. `campaign_id` None means TikTok Shop, which has its own endpoint."""

    @abstractmethod
    def transactions(self, token: str, since: datetime, until: datetime) -> tuple[list[dict[str, Any]], bool]:
        """Raw rows, and whether every row in the period was read."""


class LiveAccesstrade(Accesstrade):
    def __init__(self, transport: Transport | None = None):
        self._t = transport or urllib_transport

    def _call(self, method: str, path: str, token: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            out = self._t(method, BASE + path, payload, {"Authorization": f"Token {token}"})
        except HttpError as e:
            if e.status in (401, 403):
                raise AccesstradeError("bad_key", "Accesstrade không nhận khóa API này") from e
            if e.status == 429:
                raise AccesstradeError("rate_limited", "Accesstrade đang giới hạn lượt gọi, thử lại sau một phút") from e
            raise AccesstradeError("upstream", f"Accesstrade trả lỗi {e.status}") from e
        except (OSError, ValueError) as e:
            raise AccesstradeError("upstream", "Không kết nối được Accesstrade") from e
        if not isinstance(out, dict):
            raise AccesstradeError("upstream", "Accesstrade trả dữ liệu lạ")
        return out

    def campaigns(self, token):
        found: list[dict[str, Any]] = []
        read = 0
        for page in range(1, 6):
            out = self._call("GET", "/v1/campaigns?" + urlencode(
                {"approval": "successful", "limit": 100, "page": page}), token)
            rows = out.get("data")
            if not isinstance(rows, list):
                raise AccesstradeError("upstream", "Accesstrade không trả danh sách chiến dịch")
            read += len(rows)
            found += [
                {"id": str(r["id"]), "name": str(r.get("name") or ""), "merchant": str(r.get("merchant") or "")}
                for r in rows
                if isinstance(r, dict) and r.get("id") and str(r.get("approval") or "successful") == "successful"
                and str(r.get("status", 1)) == "1"  # 1: running
            ]
            if not rows or read >= (_money(out.get("total")) or 0):
                break
        return found

    def create_link(self, token, url, code, channel, campaign_id):
        tags = {"utm_source": "narna", "utm_medium": channel, "utm_content": code, "sub1": code}
        if campaign_id is None:
            out = self._call("POST", "/v2/tiktokshop_product_feeds/create_link?minify=true", token, {"product_url": url, **tags})
            data = out.get("data") if isinstance(out.get("data"), dict) else out
            link = data.get("aff_short_url") or data.get("aff_url")
        else:
            out = self._call("POST", "/v1/product_link/create", token,
                             {"campaign_id": campaign_id, "urls": [url], "url_enc": True, **tags})
            data = out.get("data") if isinstance(out.get("data"), dict) else {}
            first = next(iter(data.get("success_link") or []), None) or {}
            link = first.get("short_link") or first.get("aff_link")
        if not link or not str(link).startswith("https://"):
            raise AccesstradeError("no_link", "Accesstrade không tạo được link cho sản phẩm này")
        return str(link)

    def transactions(self, token, since, until):
        rows: list[dict[str, Any]] = []
        calls, end = 0, until
        while end > since:  # newest first, so a cut-off drops the oldest rows
            start = max(since, end - WINDOW)
            page = 1
            while True:
                if calls >= MAX_CALLS:
                    return rows, False
                calls += 1
                out = self._call("GET", "/v1/transactions?" + urlencode({
                    "since": start.strftime("%Y-%m-%dT%H:%M:%SZ"), "until": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "page": page, "limit": PAGE_SIZE}), token)
                batch = out.get("data")
                if not isinstance(batch, list):
                    raise AccesstradeError("upstream", "Accesstrade không trả danh sách giao dịch")
                rows += [r for r in batch if isinstance(r, dict)]
                if len(batch) < PAGE_SIZE:
                    break
                page += 1
            end = start
        return rows, True


class MockAccesstrade(Accesstrade):
    """No network. Links use the reserved `.invalid` domain so they can never pass for real ones."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []
        self.campaign_rows = [{"id": "c-shopee", "name": "Shopee (thử nghiệm)", "merchant": "shopee"}]
        self.fail: AccesstradeError | None = None
        self.links: list[dict[str, Any]] = []

    def _maybe_fail(self) -> None:
        if self.fail:
            raise self.fail

    def campaigns(self, token):
        self._maybe_fail()
        return list(self.campaign_rows)

    def create_link(self, token, url, code, channel, campaign_id):
        self._maybe_fail()
        self.links.append({"url": url, "code": code, "channel": channel, "campaign_id": campaign_id})
        return f"https://accesstrade.invalid/{code}"

    def transactions(self, token, since, until):
        self._maybe_fail()
        return list(self.rows), True


_client: Accesstrade | None = None


def get_client() -> Accesstrade:
    global _client
    if _client is None:
        _client = LiveAccesstrade() if config.is_live() else MockAccesstrade()
    return _client


def set_client(client: Accesstrade | None) -> None:
    global _client
    _client = client


def parse_time(raw: Any) -> datetime | None:
    try:
        value = datetime.fromisoformat(str(raw or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _money(raw: Any) -> int | None:
    try:
        return round(float(raw))
    except (TypeError, ValueError):
        return None


def parse_row(row: dict[str, Any]) -> dict[str, Any] | None:
    """Normalise a transaction. Times carry no zone and are read as UTC. None when it has no id, time or commission: never count a guess."""
    order_id = str(row.get("transaction_id") or row.get("order_id") or "").strip()
    when = parse_time(row.get("transaction_time") or row.get("sales_time") or row.get("click_time"))
    commission = next((m for k in ("commission", "pub_commission") if (m := _money(row.get(k))) is not None), None)
    if not order_id or when is None or commission is None:
        return None
    line = row.get("conversion_id") or row.get("product_id") or ""
    status = row.get("status") if row.get("status") is not None else row.get("is_confirmed")
    return {
        "external_id": f"{order_id}:{line}"[:160], "order_id": order_id[:80],
        "codes": [str(row.get(k) or "").strip() for k in ("utm_content", "sub1", "_utm_content")],
        "marketplace": str(row.get("merchant") or ""),
        "status": {"1": "approved", "2": "rejected"}.get(str(status), "hold"),
        "commission": commission, "ordered_at": when,
    }
