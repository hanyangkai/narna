"""Signed read-only stats for Agent OS."""

import base64
import hashlib
import time
import uuid

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.shop import stats
from app.shop.models import ShopConversation, ShopMessage

PATH = "/v1/shop/stats/summary"


def _signed(key, path=PATH, ts=None, nonce=None):
    ts = str(int((ts or time.time()) * 1000))
    nonce = nonce or uuid.uuid4().hex
    payload = "\n".join([ts, nonce, "GET", path, hashlib.sha256(b"").hexdigest()]).encode()
    return {"x-os-ts": ts, "x-os-nonce": nonce, "x-os-sig": base64.b64encode(key.sign(payload)).decode()}


def _use_key(tmp_path, monkeypatch):
    key = Ed25519PrivateKey.generate()
    pem = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    p = tmp_path / "os.pub.pem"
    p.write_bytes(pem)
    monkeypatch.setattr(stats, "_KEY_PATH", p)
    return key


def test_stats_require_a_valid_fresh_signature(client, tmp_path, monkeypatch):
    key = _use_key(tmp_path, monkeypatch)
    assert client.get(PATH).status_code == 401
    other = Ed25519PrivateKey.generate()
    assert client.get(PATH, headers=_signed(other)).status_code == 401
    assert client.get(PATH, headers=_signed(key, ts=time.time() - 600)).status_code == 401
    h = _signed(key)
    assert client.get(PATH, headers=h).status_code == 200
    assert client.get(PATH, headers=h).status_code == 401, "replay"


def test_stats_missing_public_key_is_503_not_500(client, tmp_path, monkeypatch):
    """Production: missing keys/agent-os.pub.pem must not raise FileNotFoundError → HTTP 500."""
    missing = tmp_path / "does-not-exist" / "agent-os.pub.pem"
    monkeypatch.setattr(stats, "_KEY_PATH", missing)
    monkeypatch.setattr(stats, "_cached_key", None)
    monkeypatch.setattr(stats, "_cached_key_mtime", None)
    key = Ed25519PrivateKey.generate()
    r = client.get(PATH, headers=_signed(key))
    assert r.status_code == 503
    assert "public key" in r.json()["detail"].lower()


def test_packaged_agent_os_pubkey_exists():
    from pathlib import Path

    packaged = Path(stats.__file__).parent / "keys" / "agent-os.pub.pem"
    assert packaged.is_file(), "Dockerfile copies this PEM so /stats/summary never hits FileNotFoundError"
    assert b"BEGIN PUBLIC KEY" in packaged.read_bytes()


def test_stats_count_real_customer_conversations_only(client, make_shop, db, tmp_path, monkeypatch):
    key = _use_key(tmp_path, monkeypatch)
    before = client.get(PATH, headers=_signed(key)).json()
    shop = make_shop("bebe")
    sid = shop.id
    play = ShopConversation(shop_id=sid, psid="p1", channel="playground")
    real = ShopConversation(shop_id=sid, psid="c1", channel="messenger")
    db.add_all([play, real])
    db.flush()
    db.add_all([ShopMessage(conversation_id=play.id, role="bot", text="hi"), ShopMessage(conversation_id=real.id, role="bot", text="dạ")])
    db.commit()
    body = client.get(PATH, headers=_signed(key)).json()
    assert body["shops_total"] == before["shops_total"] + 1
    assert body["active_shops_7d"] == before["active_shops_7d"] + 1, "playground chats do not count"
    assert body["ai_replies_7d"] == before["ai_replies_7d"] + 1
    assert body["paying_shops"] == before["paying_shops"]
