"""Shared fixtures for the shop assistant test-suite. Everything runs in NANA_SHOP_MODE=mock:
no Meta, Telegram or LLM network access is ever attempted."""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="nana-shop-test-")
os.environ["UAP_DATABASE_URL"] = f"sqlite:///{_TMP}/shop_test.db"
os.environ["NARNA_DISABLE_JOB_WORKER"] = "1"
os.environ["NANA_FB_WEBHOOK_INLINE"] = "1"
os.environ["UAP_RATE_LIMIT_PER_MIN"] = "1000000"
os.environ["UAP_TENANT_ROOT"] = _TMP
for _hosted_key in (
    "NANA_GEMINI_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "UAP_GEMINI_API_KEY",
    "NANA_OPENROUTER_API_KEY",
):
    os.environ.pop(_hosted_key, None)
os.environ.update({
    "NANA_SHOP_MODE": "mock",
    "NANA_FB_APP_SECRET": "test-app-secret",
    "NANA_FB_VERIFY_TOKEN": "test-verify-token",
    "NANA_TOPUP_ENABLED": "1",
    "NANA_SEPAY_API_KEY": "sepay-test-key",
    "NANA_CASSO_SECURE_TOKEN": "casso-test-token",
    "NANA_SHOP_ADMIN_TOKEN": "admin-test-token",
    "NANA_VIETQR_BANK_ID": "970422",
    "NANA_VIETQR_ACCOUNT_NO": "0123456789",
    "NANA_VIETQR_ACCOUNT_NAME": "CONG TY NANA",
    "NANA_SHOP_SECRET_KEY": "unit-test-secret-key",
    # Tests set an explicit FX rate (no silent 25_000 default in production code).
    "NANA_USD_VND_RATE": "25000",
    "NANA_EXTRA_USAGE_ENABLED": "1",
})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, SessionLocal, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ApiKey, Organization  # noqa: E402
from app.shop import security  # noqa: E402
from app.shop.addons import telegram  # noqa: E402
from app.shop.llm import set_provider  # noqa: E402
from app.shop.services.facebook.graph import MockGraph, set_graph  # noqa: E402

APP_SECRET = os.environ["NANA_FB_APP_SECRET"]


def _make_org(db, name: str, key: str) -> Organization:
    org = Organization(name=name, plan="free", email=f"{name}@example.com")
    db.add(org)
    db.flush()
    db.add(ApiKey(org_id=org.id, key_prefix=key[:16], key_hash=hashlib.sha256(key.encode()).hexdigest()))
    db.commit()
    return org


@pytest.fixture(autouse=True)
def fresh_state():
    Base.metadata.drop_all(bind=engine)
    init_db()
    tenant_root = Path(os.environ["UAP_TENANT_ROOT"])
    if tenant_root.exists():
        for child in tenant_root.iterdir():
            if child.name == "shop_test.db" or child.name.endswith(".db"):
                continue
            if child.is_dir():
                import shutil

                shutil.rmtree(child)
            else:
                child.unlink()
    graph = MockGraph()
    set_graph(graph)
    set_provider(None)
    telegram.OUTBOX.clear()
    telegram.set_transport(None)
    yield
    try:
        from uap.browser_session import close_all_browser_sessions

        close_all_browser_sessions()
    except Exception:
        pass
    set_graph(None)
    set_provider(None)


@pytest.fixture()
def graph() -> MockGraph:
    from app.shop.services.facebook.graph import get_graph

    g = get_graph()
    assert isinstance(g, MockGraph)
    return g


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture()
def owner(db):
    key = "uap_live_owner_test_key_000000000001"
    org = _make_org(db, "owner", key)
    return {"org_id": org.id, "headers": {"Authorization": f"Bearer {key}"}}


@pytest.fixture()
def other_owner(db):
    key = "uap_live_other_test_key_000000000002"
    org = _make_org(db, "other", key)
    return {"org_id": org.id, "headers": {"Authorization": f"Bearer {key}"}}


class Shopper:
    """Tiny helper that drives the real HTTP API like the web UI does."""

    def __init__(self, client: TestClient, headers: dict, shop_id: int):
        self.c, self.h, self.id = client, headers, shop_id

    def url(self, path: str) -> str:
        return f"/v1/shop/shops/{self.id}{path}"

    def get(self, path: str, **kw):
        return self.c.get(self.url(path), headers=self.h, **kw)

    def post(self, path: str, body=None, **kw):
        return self.c.post(self.url(path), json=body or {}, headers=self.h, **kw)

    def put(self, path: str, body=None):
        return self.c.put(self.url(path), json=body or {}, headers=self.h)

    def patch(self, path: str, body=None):
        return self.c.patch(self.url(path), json=body or {}, headers=self.h)

    def connect_page(self, page_id: str, token: str = "EAAB-test-page-token-1234"):
        r = self.post("/pages", {"page_id": page_id, "access_token": token})
        assert r.status_code == 200, r.text
        return r.json()["page"]

    def set_plan(self, db, plan: str):
        from app.shop.models import Shop

        s = db.get(Shop, self.id)
        s.plan, s.plan_expires_at, s.is_trial = plan, None, False
        db.commit()


@pytest.fixture()
def make_shop(client, owner):
    def _make(preset: str = "huyenco", headers=None) -> Shopper:
        h = headers or owner["headers"]
        r = client.post("/v1/shop/shops", json={"preset": preset}, headers=h)
        assert r.status_code == 200, r.text
        return Shopper(client, h, r.json()["shop"]["id"])

    return _make


def exhaust_usage(db, shop, *, session=True, week=False):
    """Fill the Claude-style session and/or weekly usage windows so quota_status is exhausted."""
    from datetime import datetime, timezone

    from app.shop.models import Shop
    from app.shop.plans import plan_spec
    from app.shop.usage import get_billing

    if hasattr(shop, "org_id"):
        s = shop
    else:
        s = db.get(Shop, shop.id if hasattr(shop, "id") else shop)
    row = get_billing(db, s)
    now = datetime.now(timezone.utc)
    spec = plan_spec(s, now)
    if session:
        row.session_started_at = now
        row.session_used_micros = int(spec["session_micros"])
    if week:
        prepaid = max(int(getattr(row, "prepaid_credit_micros", 0) or 0), 0)
        row.week_used_micros = int(spec["weekly_micros"]) + prepaid + max(int(row.extra_usage_micros or 0), 0)
    db.commit()
    return row


def sign(body: bytes, secret: str = APP_SECRET) -> str:
    return security.meta_signature(secret, body)


def fb_post(client: TestClient, payload: dict, secret: str | None = APP_SECRET, headers: dict | None = None):
    body = json.dumps(payload).encode()
    h = {"Content-Type": "application/json", **(headers or {})}
    if secret is not None:
        h["X-Hub-Signature-256"] = sign(body, secret)
    return client.post("/v1/shop/facebook/webhook", content=body, headers=h)


_mid = iter(range(1, 10**9))


def msg_event(page_id: str, psid: str, text: str, mid: str | None = None) -> dict:
    return {"object": "page", "entry": [{"id": page_id, "time": 1, "messaging": [{
        "sender": {"id": psid}, "recipient": {"id": page_id}, "timestamp": 1,
        "message": {"mid": mid or f"m_{next(_mid)}", "text": text}}]}]}


def comment_event(page_id: str, comment_id: str, from_id: str, text: str, post_id: str | None = None,
                  from_name: str = "Khách A", parent_id: str | None = None) -> dict:
    post_id = post_id or f"{page_id}_post1"
    return {"object": "page", "entry": [{"id": page_id, "time": 1, "changes": [{"field": "feed", "value": {
        "item": "comment", "verb": "add", "comment_id": comment_id, "post_id": post_id,
        "parent_id": parent_id or post_id, "from": {"id": from_id, "name": from_name}, "message": text,
        "created_time": 1}}]}]}
