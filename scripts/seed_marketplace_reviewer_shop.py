#!/usr/bin/env python3
"""Seed the marketplace-reviewer demo shop on a running API (production or local).

Requires env:
  DEMO_API_KEY   — Bearer key for demo-review@narna.org (or another allowlisted org)
Optional:
  DEMO_PASSWORD  — set/rotate email+password login for the org
  API_BASE       — default https://api.narna.org

Creates a shop (bebe preset), enables all skills, loads CRM demo fixtures,
and ensures product knowledge exists.

Does not print secrets. Passwords/keys must come from the environment.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

API_BASE = os.environ.get("API_BASE", "https://api.narna.org").rstrip("/")
API_KEY = os.environ.get("DEMO_API_KEY", "").strip()
PASSWORD = os.environ.get("DEMO_PASSWORD", "").strip()


def _req(method: str, path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        f"{API_BASE}{path}",
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode()
        raise SystemExit(f"{method} {path} → HTTP {exc.code}: {detail}") from exc


def main() -> None:
    if not API_KEY:
        raise SystemExit("Set DEMO_API_KEY to the reviewer org API key")

    me = _req("GET", "/v1/auth/me")
    print("org", me.get("orgId"), me.get("email"), "plan", me.get("plan"))

    if PASSWORD:
        out = _req("POST", "/v1/auth/password", {"password": PASSWORD})
        print("password set:", out.get("hasPassword"), "email", out.get("email"))

    shops = _req("GET", "/v1/shop/shops").get("shops") or []
    if shops:
        shop = shops[0]
        print("using existing shop", shop.get("id"), shop.get("name"))
    else:
        created = _req("POST", "/v1/shop/shops", {"preset": "bebe"})
        shop = created["shop"]
        print("created shop", shop.get("id"), shop.get("name"), "created=", created.get("created"))

    shop_id = shop["id"]

    knowledge = {
        "products": [
            {"name": "Áo thun Basic (mẫu demo)", "price": 199000, "unit": "cái", "sku": "DEMO-TEE"},
            {"name": "Quần jean Slim (mẫu demo)", "price": 449000, "unit": "cái", "sku": "DEMO-JEAN"},
            {"name": "Túi tote canvas (mẫu demo)", "price": 159000, "unit": "cái", "sku": "DEMO-TOTE"},
        ],
        "promos": [{"title": "Freeship đơn từ 299k (demo)", "detail": "Áp dụng nội thành"}],
        "faq": [{"q": "Đổi trả thế nào?", "a": "Đổi trả trong 7 ngày nếu còn tem (demo)."}],
    }
    _req("PUT", f"/v1/shop/shops/{shop_id}/knowledge", {"knowledge": knowledge})
    print("knowledge products:", len(knowledge["products"]))

    skills = _req("GET", f"/v1/shop/shops/{shop_id}/skills").get("skills") or []
    for skill in skills:
        key = skill["key"]
        _req("PUT", f"/v1/shop/shops/{shop_id}/skills/{key}", {"enabled": True})
    print("skills enabled:", len(skills))

    demo = _req("POST", f"/v1/shop/shops/{shop_id}/crm/demo-data?reset=true")
    print("demo seed:", {k: demo.get(k) for k in ("seeded", "reason", "orders", "customers", "conversations")})
    print("OK — login at https://app.narna.org/ with email", me.get("email"))


if __name__ == "__main__":
    main()
