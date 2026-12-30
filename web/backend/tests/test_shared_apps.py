"""An app made in the chat opens by link for anyone, isolated from NARNA, and the owner or reports can stop it."""

from __future__ import annotations

import pytest

from uap.agent_artifacts import ArtifactStore

from app import shared_app_page as pages
from app.tenants import tenant_workspace

PAGE = "<!doctype html><html><head><title>Tính giá</title></head><body><button>Tính</button></body></html>"
ADMIN = {"X-Admin-Token": "admin-test-token"}


def _made(org_id: int, text: str = PAGE, kind: str = "html", title: str = "Tính giá ship") -> str:
    return ArtifactStore(tenant_workspace(org_id)).save(title=title, text=text, kind=kind)["artifactId"]


@pytest.fixture()
def share(client, owner):
    def _share(**body):
        body.setdefault("artifactId", _made(owner["org_id"]))
        return client.post("/v1/apps", json=body, headers=owner["headers"])

    return _share


def _path(response) -> str:
    assert response.status_code == 200, response.text
    return "/a/" + response.json()["app"]["id"]


def _report(client, path, address, reason="lừa đảo"):
    return client.post(f"{path}/report", json={"reason": reason}, headers={"X-Forwarded-For": address})


def test_anyone_opens_the_link_and_the_app_is_isolated(client, share, owner):
    path = _path(share())
    page = client.get(path)
    assert page.status_code == 200 and "Tính giá ship" in page.text
    assert f'sandbox="{pages.SANDBOX}"' in page.text and "allow-same-origin" not in page.text
    assert "frame-src 'self'" in page.headers["content-security-policy"]

    app = client.get(f"{path}/content")
    assert "<button>Tính</button>" in app.text and app.text.index("narna-app") < app.text.index("<title>")
    policy = app.headers["content-security-policy"]
    assert policy.startswith("sandbox allow-scripts") and "allow-same-origin" not in policy
    assert "connect-src 'none'" in policy and "form-action 'none'" in policy and "img-src data: blob:;" in policy
    assert client.get("/v1/apps", headers=owner["headers"]).json()["apps"][0]["opens"] == 1


def test_the_app_alone_goes_back_to_the_page_with_the_notice(client, share):
    path = _path(share())
    alone = client.get(f"{path}/content", headers={"Sec-Fetch-Dest": "document"}, follow_redirects=False)
    assert alone.status_code == 302 and alone.headers["location"] == path


def test_a_title_cannot_add_code_to_the_page(client, share):
    path = _path(share(title='</script><img src=x onerror=alert(1)>"'))
    for url in (path, f"{path}/icon.svg"):
        assert "<img" not in client.get(url).text
    assert client.get(f"{path}/manifest.webmanifest").json()["start_url"] == path


def test_what_cannot_be_shared(client, share, owner, other_owner):
    org = owner["org_id"]
    assert client.post("/v1/apps", json={"artifactId": _made(org)}).status_code == 401
    assert share(artifactId=_made(org, "a,b", "csv")).status_code == 400
    assert share(artifactId=_made(org, PAGE.replace("<button>", "<input type='password'><button>"))).status_code == 400
    assert share(artifactId=_made(org, PAGE + " " * 100_000)).status_code == 400
    assert share(artifactId=_made(other_owner["org_id"])).status_code == 404


def test_a_new_version_keeps_the_link(client, share, owner, other_owner):
    path = _path(share())
    app_id = path[3:]
    newer = _made(owner["org_id"], PAGE.replace("Tính<", "Tính lại<"))
    assert _path(share(artifactId=newer, appId=app_id)) == path
    assert "Tính lại" in client.get(f"{path}/content").text
    theirs = client.post("/v1/apps", json={"artifactId": _made(other_owner["org_id"]), "appId": app_id}, headers=other_owner["headers"])
    assert theirs.status_code == 404


def test_only_the_owner_turns_it_off(client, share, owner, other_owner):
    path = _path(share())
    url = f"/v1/apps/{path[3:]}"
    assert client.patch(url, json={"on": False}, headers=other_owner["headers"]).status_code == 404
    assert client.patch(url, json={"on": False}, headers=owner["headers"]).status_code == 200
    for part in ("", "/content", "/manifest.webmanifest", "/icon.svg"):
        assert client.get(path + part).status_code == 404
    client.patch(url, json={"on": True}, headers=owner["headers"])
    assert client.get(path).status_code == 200


def test_five_visitors_pause_an_app_until_the_operator_decides(client, share, owner):
    path = _path(share())
    url = f"/v1/apps/{path[3:]}"
    # One visitor counts once, also when it makes up earlier addresses.
    for fake in range(8):
        assert _report(client, path, f"10.9.9.{fake}, 203.0.113.1").status_code == 200
    assert client.get(path).status_code == 200
    for last in range(2, 6):
        _report(client, path, f"203.0.113.{last}")
    assert client.get(path).status_code == 404
    assert client.patch(url, json={"on": True}, headers=owner["headers"]).status_code == 409
    assert share(appId=path[3:]).status_code == 409

    assert client.get("/v1/apps/admin/reported").status_code == 401
    listed = client.get("/v1/apps/admin/reported", headers=ADMIN).json()["apps"]
    assert listed[0]["reports"] == 5 and "lừa đảo" in listed[0]["reasons"]
    assert client.post(f"/v1/apps/admin/{path[3:]}", json={"block": False}, headers=ADMIN).status_code == 200
    _report(client, path, "203.0.113.9")
    assert client.get(path).status_code == 200


def test_deleting_the_account_removes_its_apps(client, share, owner):
    path = _path(share())
    _report(client, path, "203.0.113.1")
    assert client.delete("/v1/auth/account", headers=owner["headers"]).status_code == 200
    assert client.get(path).status_code == 404
