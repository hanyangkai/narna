"""Workspace APIs reject anonymous, forged, and cross-tenant access."""

from __future__ import annotations

import hashlib
import io
import zipfile

from app.models import ApiKey, OrgMember
from app.passwords import hash_password


WORKSPACE_READS = [
    "/v1/agent/sessions",
    "/v1/agent/tasks",
    "/v1/agent/knowledge/documents",
    "/v1/companies",
    "/v1/agent/members",
    "/v1/agent/organization",
    "/v1/agent/workspace/export",
    "/v1/knowledge/entities",
    "/v1/agent/audit",
]


def _signup(client, email: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": email, "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}


def _assert_unauthenticated(response) -> None:
    assert response.status_code == 401, response.text
    body = response.text.lower()
    assert "narna-workspace" not in body
    assert "sessionid" not in body


def test_anonymous_workspace_apis_are_rejected(client):
    for path in WORKSPACE_READS:
        _assert_unauthenticated(client.get(path))
    _assert_unauthenticated(client.post("/v1/agent/tasks", json={"title": "nope"}))
    _assert_unauthenticated(client.post("/v1/companies", json={"name": "Nope"}))
    _assert_unauthenticated(client.post("/v1/agent/ask", json={"message": "nope"}))


def test_anonymous_workspace_export_is_rejected(client):
    response = client.get("/v1/agent/workspace/export")
    _assert_unauthenticated(response)
    assert response.headers.get("content-type", "").startswith("application/json")


def test_invalid_and_malformed_credentials_are_rejected(client):
    for header in (
        "Bearer uap_live_not_a_real_key",
        "Bearer malformed",
        "Basic abc",
        "Bearer ",
    ):
        response = client.get("/v1/agent/sessions", headers={"Authorization": header})
        _assert_unauthenticated(response)
        exported = client.get("/v1/agent/workspace/export", headers={"Authorization": header})
        _assert_unauthenticated(exported)


def test_forged_identity_headers_do_not_open_a_workspace(client):
    forged = {
        "X-Narna-Device": "forged-device",
        "X-Workspace-Id": "1",
        "X-Org-Id": "1",
        "X-User-Id": "owner",
        "X-Forwarded-For": "203.0.113.10",
    }
    _assert_unauthenticated(client.get("/v1/agent/sessions", headers=forged))
    _assert_unauthenticated(client.get("/v1/agent/workspace/export", headers=forged))


def test_expired_or_inactive_member_credential_is_rejected(client, db, owner):
    member = OrgMember(
        org_id=owner["org_id"],
        email="inactive-member@example.com",
        password_hash=hash_password("password12"),
        role="viewer",
        status="disabled",
    )
    db.add(member)
    db.flush()
    key = "uap_live_inactive_member_key_00000001"
    db.add(
        ApiKey(
            org_id=owner["org_id"],
            key_prefix=key[:16],
            key_hash=hashlib.sha256(key.encode()).hexdigest(),
            member_id=member.id,
            role="viewer",
        )
    )
    db.commit()
    headers = {"Authorization": f"Bearer {key}"}
    _assert_unauthenticated(client.get("/v1/agent/sessions", headers=headers))
    _assert_unauthenticated(client.get("/v1/agent/workspace/export", headers=headers))


def test_user_cannot_read_or_export_another_users_workspace(client):
    owner = _signup(client, "workspace-a@example.com")
    other = _signup(client, "workspace-b@example.com")
    created = client.post(
        "/v1/agent/sessions",
        headers=owner,
        json={"channel": "app", "title": "alpha-only-session"},
    )
    assert created.status_code == 200, created.text
    session_id = created.json()["session"]["sessionId"]

    hidden = client.get(f"/v1/agent/sessions/{session_id}", headers=other)
    assert hidden.status_code == 404
    listed = client.get("/v1/agent/sessions", headers=other)
    assert listed.status_code == 200
    assert all(row["sessionId"] != session_id for row in listed.json()["sessions"])

    exported = client.get("/v1/agent/workspace/export", headers=other)
    assert exported.status_code == 200, exported.text
    archive = zipfile.ZipFile(io.BytesIO(exported.content))
    blob = b"".join(archive.read(name) for name in archive.namelist())
    assert b"alpha-only-session" not in blob
    assert session_id.encode() not in blob

    forged = dict(other)
    forged.update({"X-Narna-Device": "owner-device", "X-Workspace-Id": "1", "X-Org-Id": "1"})
    still_hidden = client.get(f"/v1/agent/sessions/{session_id}", headers=forged)
    assert still_hidden.status_code == 404


def test_viewer_member_cannot_export_workspace(client, db, owner):
    member = OrgMember(
        org_id=owner["org_id"],
        email="viewer-member@example.com",
        password_hash=hash_password("password12"),
        role="viewer",
        status="active",
    )
    db.add(member)
    db.flush()
    key = "uap_live_viewer_member_key_0000000001"
    db.add(
        ApiKey(
            org_id=owner["org_id"],
            key_prefix=key[:16],
            key_hash=hashlib.sha256(key.encode()).hexdigest(),
            member_id=member.id,
            role="viewer",
        )
    )
    db.commit()
    headers = {"Authorization": f"Bearer {key}"}
    readable = client.get("/v1/agent/sessions", headers=headers)
    assert readable.status_code == 200, readable.text
    denied = client.get("/v1/agent/workspace/export", headers=headers)
    assert denied.status_code == 403, denied.text
    write = client.post("/v1/agent/tasks", json={"title": "viewer write"}, headers=headers)
    assert write.status_code == 403, write.text


def test_authorized_user_can_read_and_export_own_workspace(client):
    headers = _signup(client, "workspace-owner@example.com")
    created = client.post(
        "/v1/agent/sessions",
        headers=headers,
        json={"channel": "app", "title": "own-session"},
    )
    assert created.status_code == 200, created.text
    listed = client.get("/v1/agent/sessions", headers=headers)
    assert listed.status_code == 200, listed.text
    assert any(row.get("title") == "own-session" for row in listed.json()["sessions"])
    exported = client.get("/v1/agent/workspace/export", headers=headers)
    assert exported.status_code == 200, exported.text
    assert exported.content[:2] == b"PK"
    audit = client.get("/v1/agent/audit", headers=headers)
    assert audit.status_code == 200, audit.text
    assert any(row.get("kind") == "workspace.exported" for row in audit.json()["events"])


def test_quality_diagnostics_are_not_public(client):
    response = client.get("/v1/quality/summary")
    assert response.status_code == 404
    assert "features" not in response.text
    forged = client.get("/v1/quality/summary", headers={"X-Narna-Quality-Token": "guess"})
    assert forged.status_code == 404
