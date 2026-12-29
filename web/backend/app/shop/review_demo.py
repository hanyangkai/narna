"""Create (or refresh) the App Store review demo account. Run on the server, inside the API container:

    docker compose exec api python -m app.shop.review_demo --email appreview@narna.org

Creates the org if needed, a "BEBE STORE" sample shop with clearly fake customers, chats and orders,
and prints a NEW API key once (older keys of this org keep working). Paste that key into
App Store Connect → App Review Information → Notes; the reviewer signs in with "Đã có API key".
"""

from __future__ import annotations

import argparse
import json

from ..account import _issue_api_key, normalize_email
from ..database import SessionLocal, init_db
from ..models import Organization
from .crm import mock_data
from .seed import seed_preset


def ensure_review_account(db, email: str) -> dict:
    email = normalize_email(email)
    org = db.query(Organization).filter(Organization.email == email).first()
    if org is None:
        org = Organization(name="App Review demo", plan="free", email=email)
        db.add(org)
        db.flush()
    key = _issue_api_key(db, org, label="app-review")
    db.commit()
    shop, _ = seed_preset(db, org.id, "bebe")
    shop.is_demo = True
    demo = mock_data.seed_demo(db, shop, reset=True)
    db.commit()
    return {"org_id": org.id, "email": email, "shop_id": shop.id, "api_key": key,
            "demo": {k: demo.get(k) for k in ("customers", "orders", "conversations", "messages")}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--email", default="appreview@narna.org")
    args = ap.parse_args()
    init_db()
    db = SessionLocal()
    try:
        print(json.dumps(ensure_review_account(db, args.email), ensure_ascii=False, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
