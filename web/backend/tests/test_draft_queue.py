"""Posts of a company run wait for the owner one by one, and nothing is published by queueing them."""

from __future__ import annotations

from app.draft_queue import queue_run_drafts
from app.shop.affiliate.models import AffiliateItem, AffiliatePost
from app.shop.models import Shop, ShopPost
from uap.company_store import CompanyStore


def _setup(client, db, tmp_path, label: str, kind: str, drafts: list[dict]):
    body = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"}).json()
    org_id = int(body["orgId"])
    shop = Shop(org_id=org_id, name="Tiệm Na", plan="pro")  # posts require Pro+
    db.add(shop)
    db.commit()
    store = CompanyStore(tmp_path)
    company_id = store.deploy_from_template("affiliate-sales" if kind == "affiliate" else "online-shop-sales")["companyId"]
    objective = store.add_objective(company_id, title="Bán thêm")
    run = store.record_delegation(company_id, objective_id=objective["objectiveId"], task_ids=[], workforce_run_id=None)
    store.finish_delegation(company_id, run["delegationId"], status="completed",
                            outputs=[{"title": "Nội dung", "drafts": drafts, "draftsFor": kind}])

    def queue() -> dict:
        queue_run_drafts(tmp_path, org_id, company_id, run["delegationId"])
        return store.get(company_id)["delegations"][0]["queued"]

    return shop, queue, {"Authorization": f"Bearer {body['apiKey']}"}


def _draft(number: int, channel: str, product: str, text: str) -> dict:
    return {"number": number, "channel": channel, "product": product, "text": text}


def test_shop_posts_wait_for_approval(client, db, tmp_path):
    shop, queue, auth = _setup(client, db, tmp_path, "queue-shop", "shop", [
        _draft(1, "facebook", "Áo thun", "Áo thun 150.000đ. [chủ điền đặc điểm]"),
        _draft(2, "tiktok", "Áo thun", "0-3 giây: cầm áo lên."),
    ])
    assert queue() == {"shop": 1, "affiliate": 0, "report": 1}
    queue()
    assert db.query(ShopPost).filter(ShopPost.shop_id == shop.id).count() == 1
    base = f"/v1/shop/shops/{shop.id}"
    row = client.get(f"{base}/approvals", headers=auth).json()["approvals"][0]
    assert (row["status"], row["post"]["status"]) == ("pending", "draft")
    post_id = row["post"]["id"]
    decide = f"{base}/approvals/{row['id']}/decide"
    blocked = client.post(decide, headers=auth, json={"status": "approved"})
    assert blocked.status_code == 422 and "chỗ trống" in blocked.json()["detail"]
    assert client.post(f"{base}/posts/{post_id}/publish", headers=auth).json()["code"] == "has_blank"
    assert client.patch(f"{base}/posts/{post_id}", headers=auth, json={"message": "Áo thun 150.000đ."}).status_code == 200
    assert client.post(decide, headers=auth, json={"status": "approved"}).status_code == 200
    client.patch(f"{base}/posts/{post_id}", headers=auth, json={"message": "Áo thun 140.000đ."})
    row = client.get(f"{base}/approvals", headers=auth).json()["approvals"][0]
    assert (row["status"], row["post"]["message"]) == ("pending", "Áo thun 140.000đ.")


def test_affiliate_posts_join_their_product(client, db, tmp_path):
    shop, queue, auth = _setup(client, db, tmp_path, "queue-aff", "affiliate", [
        _draft(1, "facebook", "Tai nghe X1", "Tai nghe X1. [chủ điền trải nghiệm thật] Xem tại [link của bài]"),
        _draft(2, "tiktok", "Bình nước", "0-3 giây: cầm bình lên."),
    ])
    item = AffiliateItem(shop_id=shop.id, url="https://shopee.vn/x1", marketplace="shopee", name="Tai nghe X1")
    db.add(item)
    db.commit()
    db.add(AffiliatePost(shop_id=shop.id, item_id=item.id, channel="facebook", code="nrold", body="Bài cũ", tracking_url=item.url))
    db.commit()
    assert queue() == {"shop": 0, "affiliate": 1, "report": 1}
    post = db.query(AffiliatePost).filter(AffiliatePost.item_id == item.id, AffiliatePost.code != "nrold").one()
    assert post.status == "draft" and post.tracking_url == item.url
    assert "link bên dưới" in post.body and "link tiếp thị" in post.body
    url = f"/v1/shop/shops/{shop.id}/affiliate/items/{item.id}/approve"
    refused = client.post(url, headers=auth, json={"post_ids": [post.id], "scheduled_at": None})
    assert refused.status_code == 400 and refused.json()["code"] == "has_blank"
